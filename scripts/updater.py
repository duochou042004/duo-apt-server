#!/usr/bin/env python3
"""duo-apt updater (ARCHITECTURE §5-8).

Subcommands:
  validate  [tools.yaml]                          schema check
  plan      --state-url URL [--json FILE]          A1-A5: desired vs published, no writes to the remote
  build     --plan FILE [--out DIR]                B: download, verify (fail closed), package
  index     --plan FILE --build FILE --out DIR     C1-C2: merge Packages, by-hash, Release (unsigned)
  reconcile --plan FILE [--repo DIR] [--listing F] --out DIR   retirements + due deletions (I5)

Exit codes: 0 ok / no changes, 1 global failure (stop everything), 3 = some tool failed (ADR-002).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import cmp_to_key
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]+$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
EXIT_FAIL, EXIT_PARTIAL = 1, 3
PER_PAGE = 30


class Fatal(Exception):
    """Global-layer failure: stop, publish nothing more."""


class ToolError(Exception):
    """Failure isolated to one tool (ADR-002)."""


class NotFound(Exception):
    pass


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_hook(name: str) -> str | None:
    """Test-only env hooks are refused inside GitLab CI (review R2: a pipeline variable such as
    DUO_NOW must not be able to bypass the grace period)."""
    val = os.environ.get(name)
    if val and os.environ.get("GITLAB_CI") == "true":
        raise Fatal(f"{name} is a test-only hook and is refused in CI")
    return val


def utcnow() -> dt.datetime:
    env = test_hook("DUO_NOW")
    if env:
        return parse_time(env)
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def parse_time(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timestamp without timezone: {s}")
    return t.astimezone(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- config

def load_config(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    errors = validate_config(cfg)
    if errors:
        raise Fatal("invalid tools.yaml:\n  " + "\n  ".join(errors))
    return cfg


def validate_config(cfg) -> list[str]:
    e: list[str] = []
    if not isinstance(cfg, dict):
        return ["top level must be a mapping"]
    repo = cfg.get("repo")
    if not isinstance(repo, dict):
        return ["repo: missing"]
    for k in ("origin", "label", "suite", "codename", "component", "maintainer"):
        if not isinstance(repo.get(k), str) or not repo[k]:
            e.append(f"repo.{k}: required string")
    archs = repo.get("architectures")
    if not (isinstance(archs, list) and archs and all(isinstance(a, str) for a in archs)):
        e.append("repo.architectures: non-empty list required")
        archs = []
    ret = repo.get("retention") or {}
    if not (isinstance(ret.get("keep"), int) and ret["keep"] >= 1):
        e.append("repo.retention.keep: integer >= 1")
    if not (isinstance(ret.get("grace_hours"), (int, float)) and ret["grace_hours"] >= 24):
        e.append("repo.retention.grace_hours: number >= 24 (brief §4)")
    tools = cfg.get("tools")
    if not isinstance(tools, list) or not tools:
        return e + ["tools: non-empty list required"]
    seen = set()
    for i, t in enumerate(tools):
        p = f"tools[{i}]"
        if not isinstance(t, dict):
            e.append(f"{p}: mapping required")
            continue
        name = t.get("name")
        if not (isinstance(name, str) and NAME_RE.match(name)):
            e.append(f"{p}.name: invalid")
        elif name in seen:
            e.append(f"{p}.name: duplicate {name}")
        seen.add(name)
        src = t.get("source") or {}
        if src.get("type") == "gitlab":
            if not isinstance(src.get("project"), str):
                e.append(f"{p}.source.project: required for gitlab")
        elif src.get("type") == "github":
            if not (isinstance(src.get("repo"), str) and src["repo"].count("/") == 1):
                e.append(f"{p}.source.repo: owner/name required for github")
        else:
            e.append(f"{p}.source.type: gitlab|github")
        for k in ("asset", "homepage"):
            if not isinstance(t.get(k), str) or not t[k]:
                e.append(f"{p}.{k}: required string")
        # digest_only (ADR-007): upstream publishes no checksums file; the SHA-256 comes from the
        # GitHub API asset digest and the release must be immutable. Otherwise a checksums file is required.
        if t.get("digest_only") is True:
            if src.get("type") != "github":
                e.append(f"{p}.digest_only: only for github sources")
            if "checksums" in t:
                e.append(f"{p}.digest_only: do not combine with checksums")
        elif "digest_only" in t:
            e.append(f"{p}.digest_only: must be true or absent")
        elif not isinstance(t.get("checksums"), str) or not t["checksums"]:
            e.append(f"{p}.checksums: required string")
        arch_all = t.get("architecture") == "all"
        if "architecture" in t and not arch_all:
            e.append(f"{p}.architecture: only 'all' is supported")
        if arch_all:
            if "arch_map" in t or "{arch}" in str(t.get("asset", "")):
                e.append(f"{p}.architecture: 'all' takes no arch_map/{{arch}}")
        else:
            if "{arch}" not in str(t.get("asset", "")):
                e.append(f"{p}.asset: must contain {{arch}}")
            amap = t.get("arch_map") or {}
            for a in archs:
                if not isinstance(amap.get(a), str):
                    e.append(f"{p}.arch_map.{a}: required")
        strat = t.get("strategy")
        if strat == "passthrough":
            if not str(t.get("asset", "")).endswith(".deb"):
                e.append(f"{p}.asset: passthrough needs a .deb asset")
            for k in ("install_mode", "depends", "extra_files", "install_as", "binary_in_archive"):
                if k in t:
                    e.append(f"{p}.{k}: not used by passthrough (the upstream .deb is published unmodified)")
        elif strat == "repackage":
            for k in ("summary", "license"):
                if not isinstance(t.get(k), str) or not t[k]:
                    e.append(f"{p}.{k}: required for repackage")
            if not clean_usr_path(t.get("install_as")):
                e.append(f"{p}.install_as: normalized absolute path under /usr required")
            if not (isinstance(t.get("revision"), int) and t["revision"] >= 1):
                e.append(f"{p}.revision: integer >= 1")
            is_tar = str(t.get("asset", "")).endswith(".tar.gz")
            if is_tar != isinstance(t.get("binary_in_archive"), str):
                e.append(f"{p}.binary_in_archive: required iff asset is .tar.gz")
            e += validate_repackage_extras(p, t)
        else:
            e.append(f"{p}.strategy: passthrough|repackage")
        prov = t.get("provenance")
        if prov is not None:
            if not (isinstance(prov, dict) and prov.get("type") == "slsa"
                    and isinstance(prov.get("file"), str) and isinstance(prov.get("source_uri"), str)):
                e.append(f"{p}.provenance: {{type: slsa, file, source_uri}} required")
    return e


def clean_usr_path(x) -> bool:
    """Absolute, normalized path under /usr/ (no '..', no '//' or '/./' tricks)."""
    import posixpath
    return isinstance(x, str) and x.startswith("/usr/") and ".." not in x.split("/") and posixpath.normpath(x) == x


def validate_repackage_extras(p: str, t: dict) -> list[str]:
    """Optional repackage fields (ADR-007): install_mode, depends, extra_files."""
    e = []
    if t.get("install_mode", 0o755) not in (0o644, 0o755):
        e.append(f"{p}.install_mode: 0644 or 0755")
    deps = t.get("depends", [])
    if not (isinstance(deps, list) and all(isinstance(d, str) and re.fullmatch(r"[a-z0-9][a-z0-9.+-]*( \((>=|<=|=|>>|<<) [A-Za-z0-9.+~:-]+\))?", d)
                                           for d in deps)):
        e.append(f"{p}.depends: list of 'pkg' or 'pkg (op version)'")
    extra = t.get("extra_files", [])
    if not isinstance(extra, list):
        return e + [f"{p}.extra_files: list required"]
    dsts = {t.get("install_as")}
    for j, x in enumerate(extra):
        q = f"{p}.extra_files[{j}]"
        if not isinstance(x, dict):
            e.append(f"{q}: mapping required")
            continue
        src = x.get("src")
        if not (isinstance(src, str) and src.startswith("packaging/") and ".." not in src
                and (ROOT / src).is_file()):
            e.append(f"{q}.src: existing file under packaging/ required")
        dst = x.get("dst")
        if not clean_usr_path(dst) or dst in dsts:
            e.append(f"{q}.dst: unique absolute path under /usr required")
        dsts.add(dst)
        if x.get("mode") not in (0o644, 0o755):
            e.append(f"{q}.mode: 0644 or 0755")
    return e


def tool_archs(tool: dict, repo_archs: list[str]) -> list[str]:
    """Architecture: all packages are built once and listed in every binary-<arch> index (ADR-007)."""
    return ["all"] if tool.get("architecture") == "all" else list(repo_archs)


def deb_version(tool: dict, version: str) -> str:
    return version if tool["strategy"] == "passthrough" else f"{version}-{tool['revision']}"


def pool_path(component: str, package: str, debver: str, arch: str) -> str:
    return f"pool/{component}/{package[0]}/{package}/{package}_{debver}_{arch}.deb"


# --------------------------------------------------------------------------- fetch

class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlparse(newurl).scheme != "https":
            raise RuntimeError(f"refusing redirect to non-https URL {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HttpsOnlyRedirect)


def fetch(url: str, *, allow_404: bool = False, cache_bust: bool = False) -> bytes | None:
    """GET a URL. file:// is supported (local remote, fixtures). 404 -> None if allow_404."""
    p = urllib.parse.urlparse(url)
    if p.scheme == "file":
        path = Path(urllib.parse.unquote(p.path))
        if not path.is_file():
            if allow_404:
                return None
            raise NotFound(url)
        return path.read_bytes()
    if p.scheme != "https" and not (p.scheme == "http" and test_hook("DUO_ALLOW_HTTP") == "1"):
        raise Fatal(f"refusing non-https URL: {url}")
    if cache_bust:
        cb = f"{os.environ.get('CI_JOB_ID', 'local')}-{int(time.time())}"
        url += ("&" if p.query else "?") + "cb=" + cb
    headers = {"User-Agent": "duo-apt-updater"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and p.hostname == "api.github.com":
        headers["Authorization"] = f"Bearer {token}"
    last = None
    for attempt in range(3):
        if attempt:
            time.sleep(2 ** attempt)
        try:
            with _OPENER.open(urllib.request.Request(url, headers=headers), timeout=60) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status} (expected 200) for {url}")
                return r.read()
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                if allow_404:
                    return None
                raise NotFound(url) from None
            if ex.code < 500 and ex.code != 429:  # 429: r2.dev rate limit -> retry with backoff
                raise RuntimeError(f"HTTP {ex.code} for {url}") from None
            last = ex
        except (urllib.error.URLError, TimeoutError, ConnectionError) as ex:
            last = ex
    raise RuntimeError(f"fetch failed after retries: {url}: {last}")


# --------------------------------------------------------------------------- deb822

def parse_deb822(text: str) -> list[dict]:
    """Parse stanzas. Each stanza: {"fields": {name: value}, "raw": original text}."""
    out, cur, raw, last = [], {}, [], None
    for line in text.splitlines() + [""]:
        if not line.strip():
            if cur:
                out.append({"fields": cur, "raw": "\n".join(raw)})
            cur, raw, last = {}, [], None
            continue
        raw.append(line)
        if line[0] in " \t":
            if last is None:
                raise ValueError("continuation line without field")
            cur[last] += "\n" + line
            continue
        k, sep, v = line.partition(":")
        if not sep:
            raise ValueError(f"malformed deb822 line: {line!r}")
        last = k.strip()
        cur[last] = v.strip()
    return out


def release_sha256(release_text: str) -> dict[str, tuple[str, int]]:
    st = parse_deb822(release_text)
    if len(st) != 1:
        raise Fatal("Release must contain exactly one stanza")
    out = {}
    for line in st[0]["fields"].get("SHA256", "").splitlines():
        parts = line.split()
        if len(parts) == 3 and SHA_RE.match(parts[0]):
            out[parts[2]] = (parts[0], int(parts[1]))
    return out


def _order(c: str) -> int:
    if c == "~":
        return -1
    if c.isdigit():
        return 0
    if c.isalpha():
        return ord(c)
    return ord(c) + 256


def _cmp_str(a: str, b: str) -> int:
    i = j = 0
    while i < len(a) or j < len(b):
        while (i < len(a) and not a[i].isdigit()) or (j < len(b) and not b[j].isdigit()):
            ac = _order(a[i]) if i < len(a) else 0
            bc = _order(b[j]) if j < len(b) else 0
            if ac != bc:
                return ac - bc
            i += 1
            j += 1
        while i < len(a) and a[i] == "0":
            i += 1
        while j < len(b) and b[j] == "0":
            j += 1
        diff = 0
        while i < len(a) and a[i].isdigit() and j < len(b) and b[j].isdigit():
            diff = diff or (ord(a[i]) - ord(b[j]))
            i += 1
            j += 1
        if i < len(a) and a[i].isdigit():
            return 1
        if j < len(b) and b[j].isdigit():
            return -1
        if diff:
            return diff
    return 0


def vercmp(a: str, b: str) -> int:
    """dpkg version comparison (epoch:upstream-revision)."""
    def split(v):
        e, rest = v.split(":", 1) if ":" in v else ("0", v)
        up, rev = rest.rsplit("-", 1) if "-" in rest else (rest, "")
        return int(e), up, rev
    ea, ua, ra = split(a)
    eb, ub, rb = split(b)
    if ea != eb:
        return ea - eb
    return _cmp_str(ua, ub) or _cmp_str(ra, rb)


def stanza_sort_key():
    def cmp(x, y):
        fx, fy = x["fields"], y["fields"]
        if fx["Package"] != fy["Package"]:
            return -1 if fx["Package"] < fy["Package"] else 1
        return vercmp(fx["Version"], fy["Version"])
    return cmp_to_key(cmp)


# --------------------------------------------------------------------------- upstream

def releases_url(tool: dict) -> str:
    s = tool["source"]
    if s["type"] == "gitlab":
        return f"https://gitlab.com/api/v4/projects/{urllib.parse.quote(s['project'], safe='')}/releases?per_page={PER_PAGE}"
    return f"https://api.github.com/repos/{s['repo']}/releases?per_page={PER_PAGE}"


def list_releases(tool: dict, fixtures: Path | None) -> list:
    try:
        if fixtures:
            data = (fixtures / f"{tool['name']}.releases.json").read_bytes()
        else:
            data = fetch(releases_url(tool))
        raw = json.loads(data)
    except Exception as ex:  # noqa: BLE001 — any failure here is isolated to this tool
        raise ToolError(f"release API: {ex}") from None
    if not isinstance(raw, list) or not raw:
        raise ToolError("release API returned no releases")
    return raw


def normalize(tool: dict, raw: list) -> list[dict]:
    """Stable releases only, newest semver first. Each: version, tag, key, published, assets."""
    gitlab = tool["source"]["type"] == "gitlab"
    out, seen = [], set()
    for r in raw:
        tag = str(r.get("tag_name", ""))
        if gitlab:
            if r.get("upcoming_release"):
                log(f"[{tool['name']}] skip upcoming release {tag}")
                continue
            links = (r.get("assets") or {}).get("links") or []
            assets = {a["name"]: {"url": a.get("direct_asset_url") or a["url"], "digest": None} for a in links}
            published = r.get("released_at") or r.get("created_at")
            immutable = False
        else:
            if r.get("draft") or r.get("prerelease"):
                log(f"[{tool['name']}] skip draft/prerelease {tag}")
                continue
            assets = {a["name"]: {"url": a["browser_download_url"], "digest": a.get("digest")}
                      for a in r.get("assets") or []}
            published = r.get("published_at") or r.get("created_at")
            immutable = r.get("immutable") is True
        m = SEMVER.match(tag)
        if not m:
            log(f"[{tool['name']}] WARNING: skip non-stable or unparsable tag {tag!r}")
            continue
        key = tuple(int(x) for x in m.groups())
        if key in seen:
            log(f"[{tool['name']}] WARNING: duplicate version tag {tag!r} ignored")
            continue
        seen.add(key)
        out.append({"version": ".".join(m.groups()), "tag": tag, "key": key,
                    "published": iso(parse_time(published)), "assets": assets,
                    "immutable": immutable})
    out.sort(key=lambda x: x["key"], reverse=True)
    return out


def desired_releases(tool: dict, raw: list, keep: int) -> list[dict]:
    rels = normalize(tool, raw)
    if not rels:
        raise ToolError(f"no stable release among the newest {len(raw)}")
    if len(rels) < keep:
        log(f"[{tool['name']}] WARNING: only {len(rels)} stable release(s) found, wanted {keep}")
    return rels[:keep]


# --------------------------------------------------------------------------- state

def read_state(base_url: str, keyring: Path, cfg: dict, bootstrap: bool) -> dict:
    """A1: read the published index. Anything but 200 is a global failure, except the
    explicit BOOTSTRAP=1 + 404 InRelease case (review B1)."""
    repo = cfg["repo"]
    base = base_url.rstrip("/")
    dists = f"{base}/dists/{repo['suite']}"
    empty = {"release_sha256": {}, "packages": {a: "" for a in repo["architectures"]}, "retirements": [],
             "inrelease_sha256": None}
    try:
        inrel = fetch(f"{dists}/InRelease", allow_404=True, cache_bust=True)
    except Exception as ex:  # noqa: BLE001
        raise Fatal(f"cannot read InRelease: {ex}") from None
    if inrel is None:
        if bootstrap:
            log("BOOTSTRAP=1 and no InRelease: starting from an empty repository")
            return empty
        raise Fatal("InRelease not found (404). Set BOOTSTRAP=1 only for the very first publish.")
    if bootstrap:
        raise Fatal("BOOTSTRAP=1 but InRelease exists: refusing to overwrite a live repository")
    release = verify_inrelease(inrel, keyring)
    rel = parse_deb822(release)[0]["fields"]
    if rel.get("Suite") != repo["suite"] or rel.get("Acquire-By-Hash", "").lower() != "yes":
        raise Fatal("InRelease Suite/Acquire-By-Hash mismatch")
    shas = release_sha256(release)
    packages = {}
    live_archs = rel.get("Architectures", "").split()
    for arch in repo["architectures"]:
        if arch not in live_archs:  # architecture newly added to tools.yaml (review R1)
            log(f"architecture {arch} not in the live Release yet: treating it as empty")
            packages[arch] = ""
            continue
        rel_path = f"{repo['component']}/binary-{arch}/Packages.xz"
        if rel_path not in shas:
            raise Fatal(f"Release does not list {rel_path}")
        h, size = shas[rel_path]
        url = f"{dists}/{repo['component']}/binary-{arch}/by-hash/SHA256/{h}"
        try:
            data = fetch(url)
        except Exception as ex:  # noqa: BLE001
            raise Fatal(f"cannot read {url}: {ex}") from None
        if sha256(data) != h or len(data) != size:
            raise Fatal(f"{rel_path}: hash/size mismatch with InRelease")
        text = lzma.decompress(data).decode("utf-8")
        plain = shas.get(f"{repo['component']}/binary-{arch}/Packages")
        if plain and sha256(text.encode()) != plain[0]:
            raise Fatal(f"{rel_path}: decompressed content does not match Packages hash")
        packages[arch] = text
    try:
        raw = fetch(f"{base}/state/retirements.json", cache_bust=True)
        retirements = parse_retirements(raw, cfg)
    except Fatal:
        raise
    except Exception as ex:  # noqa: BLE001
        raise Fatal(f"cannot read state/retirements.json: {ex}") from None
    return {"release_sha256": {k: list(v) for k, v in shas.items()}, "packages": packages,
            "retirements": retirements, "inrelease_sha256": sha256(inrel)}


def verify_inrelease(inrel: bytes, keyring: Path) -> str:
    if not keyring.is_file():
        raise Fatal(f"keyring not found: {keyring}")
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d, "InRelease"), Path(d, "Release")
        src.write_bytes(inrel)
        r = subprocess.run(["sqv", "--keyring", str(keyring), "--cleartext", "--output", str(out), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise Fatal(f"InRelease signature verification failed: {r.stderr.strip()}")
        return out.read_text(encoding="utf-8")


def deletable_prefixes(cfg: dict) -> tuple[str, ...]:
    repo = cfg["repo"]
    return (f"pool/{repo['component']}/", f"dists/{repo['suite']}/{repo['component']}/")


def parse_retirements(raw: bytes, cfg: dict) -> list[dict]:
    doc = json.loads(raw)
    if not isinstance(doc, dict) or doc.get("format") != 1 or not isinstance(doc.get("entries"), list):
        raise Fatal("state/retirements.json: unexpected format")
    out = []
    for ent in doc["entries"]:
        key = ent.get("key") if isinstance(ent, dict) else None
        if not isinstance(key, str) or not key.startswith(deletable_prefixes(cfg)) or ".." in key:
            raise Fatal(f"state/retirements.json: illegal key {key!r}")
        parse_time(ent["retired_at"])
        out.append({"key": key, "retired_at": ent["retired_at"], "reason": str(ent.get("reason", ""))})
    return out


def index_refs(cfg: dict, packages: dict[str, str], shas: dict) -> set[str]:
    """Every object key an index references: pool Filenames, dists files and their by-hash copies."""
    suite = cfg["repo"]["suite"]
    refs = set()
    for text in packages.values():
        for st in parse_deb822(text):
            refs.add(st["fields"]["Filename"])
    for path, (h, _size) in shas.items():
        refs.add(f"dists/{suite}/{path}")
        refs.add(f"dists/{suite}/{os.path.dirname(path)}/by-hash/SHA256/{h}")
    return refs


# --------------------------------------------------------------------------- plan

def make_plan(cfg: dict, state: dict, fixtures: Path | None, now: dt.datetime, bootstrap: bool) -> dict:
    repo = cfg["repo"]
    archs, comp, keep = repo["architectures"], repo["component"], repo["retention"]["keep"]
    tools = {t["name"]: t for t in cfg["tools"]}
    published: dict[str, dict[tuple[str, str], str]] = {}
    for arch, text in state["packages"].items():
        for st in parse_deb822(text):
            f = st["fields"]
            published.setdefault(f["Package"], {})[(f["Version"], f["Architecture"])] = f["Filename"]
    plan_tools = {}
    for name, tool in tools.items():
        entry = {"status": "ok", "error": None, "desired": [], "build": [], "retire": []}
        plan_tools[name] = entry
        try:
            rels = desired_releases(tool, list_releases(tool, fixtures), keep)
            want = {}
            for rel in rels:
                dv = deb_version(tool, rel["version"])
                entry["desired"].append(dv)
                for arch in tool_archs(tool, archs):
                    want[(dv, arch)] = (rel, arch)
            have = published.get(name, {})
            for (dv, arch), (rel, _) in sorted(want.items()):
                if (dv, arch) in have:
                    continue
                entry["build"].append(build_item(tool, rel, arch, dv, comp))
            entry["retire"] = sorted(fn for k, fn in have.items() if k not in want)
        except ToolError as ex:
            entry.update(status="error", error=str(ex), build=[], retire=[])
            log(f"[{name}] ERROR: {ex} — keeping its published packages unchanged")
    removed = sorted(fn for pkg, have in published.items() if pkg not in tools for fn in have.values())
    refs = index_refs(cfg, state["packages"], {k: tuple(v) for k, v in state["release_sha256"].items()})
    due = sorted(e["key"] for e in state["retirements"] if is_due(e, now, repo) and e["key"] not in refs)
    changes = removed or any(t["build"] or t["retire"] for t in plan_tools.values())
    mode = "publish" if changes else ("delete-only" if due else "noop")
    return {"format": 1, "now": iso(now), "bootstrap": bootstrap, "mode": mode, "config": cfg,
            "state": state, "tools": plan_tools, "removed": removed, "due": due}


def build_item(tool: dict, rel: dict, arch: str, dv: str, comp: str) -> dict:
    up_arch = "all" if arch == "all" else tool["arch_map"][arch]
    asset = tool["asset"].format(version=rel["version"], arch=up_arch)
    digest_only = tool.get("digest_only") is True
    sums = None if digest_only else tool["checksums"].format(version=rel["version"], arch=up_arch)
    for n in (asset, sums):
        if n is not None and n not in rel["assets"]:
            raise ToolError(f"{rel['tag']}: release asset {n!r} missing (arch {arch}) — fail closed")
    digest = rel["assets"][asset]["digest"]
    if digest_only:  # ADR-007: the API digest is the only checksum, so it must exist and be immutable
        if not rel.get("immutable"):
            raise ToolError(f"{rel['tag']}: release is not immutable (digest_only) — fail closed")
        algo, _, val = str(digest or "").partition(":")
        if algo != "sha256" or not SHA_RE.match(val):
            raise ToolError(f"{rel['tag']}: {asset} has no sha256 API digest (digest_only) — fail closed")
    item = {"package": tool["name"], "version": rel["version"], "tag": rel["tag"], "deb_version": dv,
            "arch": arch, "asset": asset, "url": rel["assets"][asset]["url"],
            "digest": digest, "checksums": sums, "digest_only": digest_only,
            "checksums_url": rel["assets"][sums]["url"] if sums else None, "published": rel["published"],
            "filename": pool_path(comp, tool["name"], dv, arch), "provenance_url": None}
    prov = tool.get("provenance")
    if prov:
        if prov["file"] not in rel["assets"]:
            raise ToolError(f"{rel['tag']}: provenance {prov['file']!r} missing — fail closed")
        item["provenance_url"] = rel["assets"][prov["file"]]["url"]
    return item


def is_due(entry: dict, now: dt.datetime, repo: dict) -> bool:
    age = now - parse_time(entry["retired_at"])
    return age >= dt.timedelta(hours=repo["retention"]["grace_hours"])


def plan_errors(plan: dict) -> list[str]:
    return [n for n, t in plan["tools"].items() if t["status"] != "ok"]


def print_plan(plan: dict) -> None:
    log(f"mode: {plan['mode']}  (now {plan['now']}, bootstrap={plan['bootstrap']})")
    for n, t in plan["tools"].items():
        if t["status"] != "ok":
            log(f"  {n}: ERROR {t['error']}")
            continue
        log(f"  {n}: desired {', '.join(t['desired'])}")
        for b in t["build"]:
            log(f"    build  {b['filename']}")
        for r in t["retire"]:
            log(f"    retire {r}")
    for r in plan["removed"]:
        log(f"  (removed tool) retire {r}")
    for d in plan["due"]:
        log(f"  delete (grace passed) {d}")


# --------------------------------------------------------------------------- build

def parse_checksums(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(\S.*?)\s*$", line)
        if not m:
            continue
        h, name = m.group(1).lower(), m.group(2)
        if name in out and out[name] != h:
            raise ToolError(f"checksums file lists {name} twice with different hashes")
        out[name] = h
    return out


def verify_asset(item: dict, data: bytes, sums: dict[str, str] | None) -> None:
    name = item["asset"]
    got = sha256(data)
    if sums is None:  # digest_only (ADR-007): the GitHub API digest is mandatory
        algo, _, val = str(item.get("digest") or "").partition(":")
        if algo != "sha256" or not SHA_RE.match(val):
            raise ToolError(f"{name}: no sha256 API digest (digest_only) — fail closed")
        if got != val:
            raise ToolError(f"{name}: SHA-256 mismatch with API digest ({val}, got {got})")
        return
    if name not in sums:
        raise ToolError(f"{name} not listed in {item['checksums']} — fail closed")
    if got != sums[name]:
        raise ToolError(f"{name}: SHA-256 mismatch (checksums file {sums[name]}, got {got})")
    dig = item.get("digest")
    if dig:
        algo, _, val = dig.partition(":")
        if algo == "sha256" and val.lower() != got:
            raise ToolError(f"{name}: SHA-256 mismatch with API digest")


def run(cmd: list[str], err: type[Exception] = ToolError, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise err(f"{Path(cmd[0]).name} failed ({r.returncode}): {(r.stderr or r.stdout).strip()[-500:]}")
    return r


def deb_fields(path: Path) -> dict:
    out = run(["dpkg-deb", "-f", str(path)]).stdout
    return parse_deb822(out)[0]["fields"]


def nfpm_config(tool: dict, item: dict, cfg: dict, binary: Path) -> dict:
    with open(ROOT / "packaging" / "nfpm.yaml", encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base.update({
        "name": tool["name"], "arch": item["arch"], "version": item["version"],
        "release": str(tool["revision"]), "maintainer": cfg["repo"]["maintainer"],
        "description": tool["summary"], "homepage": tool["homepage"], "license": tool["license"],
        "mtime": item["published"],
    })
    base["contents"][0]["src"] = str(binary)
    base["contents"][0]["dst"] = tool["install_as"]
    base["contents"][0]["file_info"]["mode"] = tool.get("install_mode", 0o755)
    for x in tool.get("extra_files", []):  # ADR-007, e.g. the pipx launcher
        base["contents"].append({"src": str(ROOT / x["src"]), "dst": x["dst"],
                                 "file_info": {"mode": x["mode"], "owner": "root", "group": "root"}})
    if tool.get("depends"):
        base["depends"] = list(tool["depends"])
    return base


def build_tool(tool: dict, items: list[dict], cfg: dict, out: Path, work: Path) -> list[dict]:
    results = []
    sums_cache: dict[str, dict[str, str]] = {}
    for item in items:
        try:
            if bool(item.get("digest_only")) != (item["checksums_url"] is None) or \
                    bool(item.get("digest_only")) != (tool.get("digest_only") is True):
                raise ToolError(f"{item['asset']}: plan item verification mode inconsistent — fail closed")
            if item["checksums_url"] and item["checksums_url"] not in sums_cache:
                sums_cache[item["checksums_url"]] = parse_checksums(fetch(item["checksums_url"]).decode())
            data = fetch(item["url"])
        except ToolError:
            raise
        except Exception as ex:  # noqa: BLE001
            raise ToolError(f"download {item['asset']}: {ex}") from None
        verify_asset(item, data, sums_cache[item["checksums_url"]] if item["checksums_url"] else None)
        d = Path(tempfile.mkdtemp(dir=work))
        asset_path = d / item["asset"]
        asset_path.write_bytes(data)
        if item["provenance_url"]:
            verify_slsa(tool, item, asset_path, d)
        target = out / item["filename"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if tool["strategy"] == "passthrough":
            f = deb_fields(asset_path)
            want = {"Package": tool["name"], "Version": item["deb_version"], "Architecture": item["arch"]}
            bad = {k: f.get(k) for k, v in want.items() if f.get(k) != v}
            if bad:
                raise ToolError(f"{item['asset']}: control fields {bad} != expected {want}")
            shutil.copyfile(asset_path, target)
        else:
            binary = d / "bin" / Path(tool["install_as"]).name
            binary.parent.mkdir()
            binary.write_bytes(extract_binary(tool, data) if tool.get("binary_in_archive") else data)
            conf = d / "nfpm.yaml"
            conf.write_text(yaml.safe_dump(nfpm_config(tool, item, cfg, binary)), encoding="utf-8")
            env = dict(os.environ, SOURCE_DATE_EPOCH=str(int(parse_time(item["published"]).timestamp())))
            run([os.environ.get("NFPM", "nfpm"), "pkg", "-f", str(conf), "-p", "deb", "-t", str(target)], env=env)
            f = deb_fields(target)
            if (f.get("Package"), f.get("Version"), f.get("Architecture")) != \
                    (tool["name"], item["deb_version"], item["arch"]):
                raise ToolError(f"nfpm produced unexpected control fields for {target.name}")
        shutil.rmtree(d)
        blob = target.read_bytes()
        results.append({"filename": item["filename"], "sha256": sha256(blob), "size": len(blob),
                        "package": tool["name"], "deb_version": item["deb_version"], "arch": item["arch"]})
        log(f"[{tool['name']}] built {item['filename']}")
    return results


def extract_binary(tool: dict, data: bytes) -> bytes:
    want = tool["binary_in_archive"]
    import io
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for m in tf.getmembers():
            if m.name in (want, f"./{want}"):
                if not m.isfile():
                    raise ToolError(f"{want} in archive is not a regular file")
                f = tf.extractfile(m)
                return f.read()
    raise ToolError(f"{want} not found in archive")


def verify_slsa(tool: dict, item: dict, artifact: Path, d: Path) -> None:
    prov = d / "provenance.intoto.jsonl"
    try:
        prov.write_bytes(fetch(item["provenance_url"]))
    except Exception as ex:  # noqa: BLE001
        raise ToolError(f"download provenance: {ex}") from None
    run([os.environ.get("SLSA_VERIFIER", "slsa-verifier"), "verify-artifact", str(artifact),
         "--provenance-path", str(prov), "--source-uri", tool["provenance"]["source_uri"],
         "--source-tag", item["tag"]])


def cmd_build(plan: dict, out: Path) -> dict:
    cfg = plan["config"]
    tools = {t["name"]: t for t in cfg["tools"]}
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="duo-build-"))
    result = {"tools": {}}
    try:
        for name, entry in plan["tools"].items():
            if entry["status"] != "ok":
                result["tools"][name] = {"status": "error", "error": entry["error"], "debs": []}
                continue
            try:
                debs = build_tool(tools[name], entry["build"], cfg, out, work)
                result["tools"][name] = {"status": "ok", "error": None, "debs": debs}
            except ToolError as ex:
                log(f"[{name}] ERROR: {ex} — keeping its published packages unchanged")
                for item in entry["build"]:
                    (out / item["filename"]).unlink(missing_ok=True)
                result["tools"][name] = {"status": "error", "error": str(ex), "debs": []}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return result


# --------------------------------------------------------------------------- index

def ftparchive_conf(cfg: dict) -> str:
    r = cfg["repo"]
    q = lambda s: s.replace('"', "")  # noqa: E731
    return f"""APT::FTPArchive::Release {{
  Origin "{q(r['origin'])}";
  Label "{q(r['label'])}";
  Suite "{q(r['suite'])}";
  Codename "{q(r['codename'])}";
  Architectures "{' '.join(r['architectures'])}";
  Components "{q(r['component'])}";
  Acquire-By-Hash "yes";
  MD5 "false"; SHA1 "false"; SHA512 "false";
}};
APT::FTPArchive::Packages {{ MD5 "false"; SHA1 "false"; SHA512 "false"; }};
APT::FTPArchive::DoByHash "false";
"""


def ftparchive_packages(cfg: dict, debs: dict[str, Path]) -> list[dict]:
    """apt-ftparchive packages over a tree that mimics the pool paths (so Filename is right)."""
    if not debs:
        return []
    with tempfile.TemporaryDirectory() as d:
        for fn, src in debs.items():
            dst = Path(d, fn)
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(src, dst)
            except OSError:
                shutil.copyfile(src, dst)
        conf = Path(d, "ftparchive.conf")
        conf.write_text(ftparchive_conf(cfg))
        r = run(["apt-ftparchive", "-c", str(conf), "packages", "pool"], err=Fatal, cwd=d)
    return parse_deb822(r.stdout)


def render_packages(stanzas: list[dict]) -> str:
    return "".join(s["raw"] + "\n\n" for s in stanzas)


def cmd_index(plan: dict, build: dict, pool_dir: Path, existing: Path | None, out: Path) -> dict:
    """C1-C2. Returns index.json content. Tools whose new object collides with a different
    existing remote object (I1/I6) are failed here and keep their published state."""
    cfg = plan["config"]
    repo = cfg["repo"]
    status = {n: dict(t) for n, t in build["tools"].items()}
    uploads = []
    for name, t in status.items():
        if t["status"] != "ok":
            continue
        for deb in t["debs"]:
            ex = existing / deb["filename"] if existing else None
            if ex and ex.is_file():
                if sha256(ex.read_bytes()) != deb["sha256"]:
                    t.update(status="error", debs=[],
                             error=f"{deb['filename']} already exists remotely with different content "
                                   f"(I1/I6) — not overwriting; bump revision if intended")
                    log(f"[{name}] ERROR: {t['error']}")
                    break
                log(f"[{name}] {deb['filename']} already uploaded with same SHA-256 (resuming)")
                deb["skip_upload"] = True
    retire = set(plan["removed"])
    for name, t in status.items():
        if t["status"] == "ok":
            retire.update(plan["tools"][name]["retire"])
            uploads += [d for d in t["debs"] if not d.get("skip_upload")]
    dists = out / "dists" / repo["suite"]
    if dists.exists():
        shutil.rmtree(dists)
    changed = False
    # Architecture: all stanzas belong in every binary-<arch> index (ADR-007): collect them from all
    # old indexes so an index that lacks one (e.g. an architecture added later) gets it back.
    arch_all: dict[str, dict] = {}
    for arch in repo["architectures"]:
        for s in parse_deb822(plan["state"]["packages"].get(arch, "")):
            if s["fields"].get("Architecture") == "all":
                prev = arch_all.setdefault(s["fields"]["Filename"], s)
                if prev["fields"] != s["fields"]:
                    raise Fatal(f"Architecture: all stanza differs between indexes: {s['fields']['Filename']}")
    for arch in repo["architectures"]:
        old_text = plan["state"]["packages"].get(arch, "")
        stanzas = [s for s in parse_deb822(old_text)
                   if s["fields"]["Filename"] not in retire and s["fields"].get("Architecture") != "all"]
        stanzas += [s for fn, s in sorted(arch_all.items()) if fn not in retire]
        new_debs = {d["filename"]: pool_dir / d["filename"]
                    for t in status.values() if t["status"] == "ok" for d in t["debs"] if d["arch"] in (arch, "all")}
        new = ftparchive_packages(cfg, new_debs)
        for s in new:
            deb = next(d for t in status.values() for d in t["debs"] if d["filename"] == s["fields"]["Filename"])
            if s["fields"]["SHA256"] != deb["sha256"]:
                raise Fatal(f"apt-ftparchive hash mismatch for {deb['filename']}")
        stanzas = merge_stanzas(stanzas, new)
        text = render_packages(stanzas)
        changed |= text != old_text
        write_packages(dists / repo["component"] / f"binary-{arch}", text)
    rel = run(["apt-ftparchive", "-c", "/dev/stdin", "release", str(dists)], err=Fatal,
              input=ftparchive_conf(cfg)).stdout
    (dists / "Release").write_text(rel, encoding="utf-8")
    errors = sorted(set(plan_errors(plan)) | {n for n, t in status.items() if t["status"] != "ok"})
    info = {"changed": changed, "uploads": sorted(d["filename"] for d in uploads), "errors": errors,
            "tool_errors": {n: t["error"] for n, t in status.items() if t["status"] != "ok"}}
    (out / "index.json").write_text(json.dumps(info, indent=2))
    return info


def merge_stanzas(old: list[dict], new: list[dict]) -> list[dict]:
    seen_fn, seen_pva = set(), set()
    out = []
    for s in old + new:
        f = s["fields"]
        pva = (f["Package"], f["Version"], f["Architecture"])
        if f["Filename"] in seen_fn or pva in seen_pva:
            raise Fatal(f"duplicate package in index: {pva}")
        seen_fn.add(f["Filename"])
        seen_pva.add(pva)
        out.append(s)
    return sorted(out, key=stanza_sort_key())


def write_packages(d: Path, text: str) -> None:
    d.mkdir(parents=True, exist_ok=True)
    raw = text.encode("utf-8")
    files = {"Packages": raw, "Packages.gz": gzip.compress(raw, mtime=0),
             "Packages.xz": lzma.compress(raw, preset=6)}
    (d / "by-hash" / "SHA256").mkdir(parents=True, exist_ok=True)
    for name, blob in files.items():
        (d / name).write_bytes(blob)
        (d / "by-hash" / "SHA256" / sha256(blob)).write_bytes(blob)


# --------------------------------------------------------------------------- reconcile

def repo_index(cfg: dict, repo_dir: Path) -> tuple[dict[str, str], dict]:
    r = cfg["repo"]
    dists = repo_dir / "dists" / r["suite"]
    packages = {a: (dists / r["component"] / f"binary-{a}" / "Packages").read_text(encoding="utf-8")
                for a in r["architectures"]}
    return packages, release_sha256((dists / "Release").read_text(encoding="utf-8"))


def reconcile(plan: dict, repo_dir: Path | None, listing: list[str] | None) -> dict:
    """Retirement bookkeeping (ARCHITECTURE §5.4-5.9). Returns pre/post retirements and due keys."""
    cfg = plan["config"]
    now = parse_time(plan["now"])
    state = plan["state"]
    old_refs = index_refs(cfg, state["packages"], {k: tuple(v) for k, v in state["release_sha256"].items()})
    if repo_dir is not None:
        pk, shas = repo_index(cfg, repo_dir)
        new_refs = index_refs(cfg, pk, shas)
    else:
        new_refs = old_refs
    prefixes = deletable_prefixes(cfg)
    entries = {e["key"]: dict(e) for e in state["retirements"]}
    for k in list(entries):
        if k in new_refs:  # referenced again (rule 8)
            del entries[k]
    for k in sorted(old_refs - new_refs):
        if k.startswith(prefixes):
            entries[k] = {"key": k, "retired_at": iso(now), "reason": "unreferenced"}
    for k in sorted(listing or []):
        if k.startswith(prefixes) and k not in new_refs and k not in entries:
            entries[k] = {"key": k, "retired_at": iso(now), "reason": "orphan"}
    due = sorted(k for k, e in entries.items() if is_due(e, now, cfg["repo"]) and k not in new_refs)
    for k in due:  # I5 + prefix guard, belt and braces
        if k in new_refs or not k.startswith(prefixes) or ".." in k:
            raise Fatal(f"refusing to delete {k}")
    pre = sorted(entries.values(), key=lambda e: e["key"])
    post = [e for e in pre if e["key"] not in set(due)]
    return {"pre": {"format": 1, "entries": pre}, "post": {"format": 1, "entries": post}, "due": due}


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("config", nargs="?", default=str(ROOT / "tools.yaml"))
    p = sub.add_parser("plan")
    p.add_argument("--config", default=str(ROOT / "tools.yaml"))
    p.add_argument("--state-url", default=os.environ.get("R2_PUBLIC_URL"))
    p.add_argument("--keyring", default=os.environ.get("KEYRING", str(ROOT / "keys" / "duo-apt.asc")))
    p.add_argument("--fixtures", help="read <tool>.releases.json from this dir instead of the API")
    p.add_argument("--json", help="write the plan here when there is something to do")
    p.add_argument("--dry-run", action="store_true", help="print the plan only")
    b = sub.add_parser("build")
    b.add_argument("--plan", required=True)
    b.add_argument("--out", default="out")
    i = sub.add_parser("index")
    i.add_argument("--plan", required=True)
    i.add_argument("--build", required=True)
    i.add_argument("--pool", default="out")
    i.add_argument("--existing", help="dir holding copies of new keys that already exist remotely")
    i.add_argument("--out", default="out/repo")
    r = sub.add_parser("reconcile")
    r.add_argument("--plan", required=True)
    r.add_argument("--repo", help="new index dir (omit for a delete-only run)")
    r.add_argument("--listing", help="file with remote keys under the deletable prefixes")
    r.add_argument("--out", default="out/state")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "validate":
            load_config(Path(a.config))
            log("tools.yaml OK")
            return 0
        if a.cmd == "plan":
            cfg = load_config(Path(a.config))
            bootstrap = os.environ.get("BOOTSTRAP") == "1"
            if a.state_url:
                state = read_state(a.state_url, Path(a.keyring), cfg, bootstrap)
            elif a.dry_run:
                log("no --state-url: dry run against an empty repository")
                state = {"release_sha256": {}, "packages": {x: "" for x in cfg["repo"]["architectures"]},
                         "retirements": []}
            else:
                raise Fatal("--state-url (or R2_PUBLIC_URL) is required")
            plan = make_plan(cfg, state, Path(a.fixtures) if a.fixtures else None, utcnow(), bootstrap)
            print_plan(plan)
            if plan["mode"] != "noop" and a.json and not a.dry_run:
                Path(a.json).parent.mkdir(parents=True, exist_ok=True)
                Path(a.json).write_text(json.dumps(plan, indent=1))
            if plan["mode"] == "noop":
                log("no changes")
                return EXIT_PARTIAL if plan_errors(plan) else 0
            return 0
        plan = json.loads(Path(a.plan).read_text())
        if a.cmd == "build":
            res = cmd_build(plan, Path(a.out))
            Path(a.out, "build.json").write_text(json.dumps(res, indent=1))
            return 0
        if a.cmd == "index":
            build = json.loads(Path(a.build).read_text())
            info = cmd_index(plan, build, Path(a.pool), Path(a.existing) if a.existing else None, Path(a.out))
            log(f"index: changed={info['changed']} uploads={len(info['uploads'])} errors={info['errors']}")
            return 0
        if a.cmd == "reconcile":
            listing = Path(a.listing).read_text().split() if a.listing else None
            res = reconcile(plan, Path(a.repo) if a.repo else None, listing)
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            (out / "retirements-pre.json").write_text(json.dumps(res["pre"], indent=1) + "\n")
            (out / "retirements-post.json").write_text(json.dumps(res["post"], indent=1) + "\n")
            (out / "due.txt").write_text("".join(k + "\n" for k in res["due"]))
            log(f"reconcile: {len(res['pre']['entries'])} retired, {len(res['due'])} due for deletion")
            return 0
    except Fatal as ex:
        log(f"FATAL: {ex}")
        return EXIT_FAIL
    return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
