"""Test helpers: fake upstream releases (file:// assets), throwaway model-A GPG key."""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import updater  # noqa: E402

TOOLCHAIN = ROOT / "work" / "toolchain" / "bin"


def tool_env() -> dict:
    env = dict(os.environ)
    if TOOLCHAIN.is_dir():
        env["PATH"] = f"{TOOLCHAIN}:{env['PATH']}"
    env.pop("BOOTSTRAP", None)
    env.pop("GITHUB_TOKEN", None)
    return env


def have(*cmds: str) -> bool:
    path = tool_env()["PATH"]
    return all(shutil.which(c, path=path) for c in cmds)


CORE = ("glab", "gitleaks", "osv-scanner")  # tools the original tests were written for


def load_cfg(only: tuple[str, ...] | None = CORE) -> dict:
    """tools.yaml; by default restricted to CORE so older tests keep exact expectations.
    only=None -> every tool (pipx, rclone included, ADR-007)."""
    cfg = updater.load_config(ROOT / "tools.yaml")
    if only is not None:
        cfg["tools"] = [t for t in cfg["tools"] if t["name"] in only]
    return cfg


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def script(name: str, version: str, arch: str, salt: str = "") -> bytes:
    return f"#!/bin/sh\necho '{name} version {version} ({arch}){salt}'\n".encode()


class FakeUpstream:
    """Builds <tool>.releases.json fixtures whose asset URLs are file:// paths."""

    TS = "2026-01-{day:02d}T00:00:00Z"

    def __init__(self, root: Path):
        self.root = root
        self.assets = root / "assets"
        self.fixtures = root / "fixtures"
        self.assets.mkdir(parents=True, exist_ok=True)
        self.fixtures.mkdir(parents=True, exist_ok=True)
        self.releases: dict[str, list[dict]] = {"glab": [], "gitleaks": [], "osv-scanner": [], "rclone": [],
                                                "pipx": []}
        self.salt: dict[tuple, str] = {}   # (tool, version, arch) -> content salt (same-version change)

    def url(self, p: Path) -> str:
        return p.resolve().as_uri()

    # -- asset builders -------------------------------------------------------------
    def _glab_deb(self, version: str, arch: str, out: Path, salt: str, pkg: str = "glab") -> None:
        d = self.root / "work" / f"{pkg}-{version}-{arch}"
        if d.exists():
            shutil.rmtree(d)
        (d / "DEBIAN").mkdir(parents=True)
        (d / "usr" / "bin").mkdir(parents=True)
        (d / "DEBIAN" / "control").write_text(
            f"Package: {pkg}\nVersion: {version}\nSection: \nPriority: optional\nArchitecture: {arch}\n"
            f"Maintainer: Test <t@example.invalid>\nDescription: fake {pkg}\n")
        b = d / "usr" / "bin" / pkg
        b.write_bytes(script(pkg, version, arch, salt))
        b.chmod(0o755)
        env = dict(os.environ, SOURCE_DATE_EPOCH="1767225600")
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "--build", str(d), str(out)],
                       check=True, capture_output=True, env=env)

    def _tar(self, version: str, arch: str, salt: str) -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for name, data, mode in (("README.md", b"readme\n", 0o644),
                                     ("gitleaks", script("gitleaks", version, arch, salt), 0o755)):
                ti = tarfile.TarInfo(name)
                ti.size, ti.mode, ti.mtime = len(data), mode, 1767225600
                tf.addfile(ti, io.BytesIO(data))
        return buf.getvalue()

    def add(self, tool: str, version: str, *, tag: str | None = None, day: int = 1, draft=False,
            prerelease=False, upcoming=False, archs=("amd64", "arm64"), bad_checksum_arch=None,
            omit_from_checksums=None, bad_digest=False, immutable=True, no_digest=False) -> None:
        tag = tag if tag is not None else (version if tool == "pipx" else f"v{version}")
        rdir = self.assets / tool / tag
        rdir.mkdir(parents=True, exist_ok=True)
        cfg = {t["name"]: t for t in load_cfg(None)["tools"]}[tool]
        sums, assets = [], {}
        if cfg.get("architecture") == "all":
            archs = ("all",)
        for arch in archs:
            up = "all" if arch == "all" else cfg["arch_map"][arch]
            name = cfg["asset"].format(version=version, arch=up)
            p = rdir / name
            salt = self.salt.get((tool, version, arch), "")
            if tool in ("glab", "rclone"):
                self._glab_deb(version, arch, p, salt, pkg=tool)
            elif tool == "pipx":
                p.write_bytes(b"#!/usr/bin/env python3\nPK fake zipapp " + version.encode() + salt.encode() + b"\n")
            elif tool == "gitleaks":
                p.write_bytes(self._tar(version, arch, salt))
            else:
                p.write_bytes(script("osv-scanner", version, arch, salt))
            h = sha(p.read_bytes())
            if bad_checksum_arch == arch:
                h = "0" * 64
            if omit_from_checksums != arch:
                sums.append(f"{h}  {name}\n")
            digest = None if no_digest else "sha256:" + ("1" * 64 if bad_digest else sha(p.read_bytes()))
            assets[name] = (self.url(p), digest)
        if not cfg.get("digest_only"):
            sname = cfg["checksums"].format(version=version, arch="")
            sp = rdir / sname
            sp.write_text("".join(sums) + f"{'f' * 64}  {tool}_other_file.txt\n")
            assets[sname] = (self.url(sp), None)
        if tool == "osv-scanner":
            pp = rdir / "multiple.intoto.jsonl"
            pp.write_text('{"fake": "provenance"}\n')
            assets["multiple.intoto.jsonl"] = (self.url(pp), None)
        ts = self.TS.format(day=day)
        if tool == "glab":
            rel = {"tag_name": tag, "upcoming_release": upcoming, "released_at": ts,
                   "assets": {"links": [{"name": n, "direct_asset_url": u} for n, (u, _) in assets.items()]}}
        else:
            rel = {"tag_name": tag, "draft": draft, "prerelease": prerelease, "published_at": ts,
                   "immutable": immutable,
                   "assets": [{"name": n, "browser_download_url": u, "digest": dg if n.endswith(
                       ("tar.gz", "amd64", "arm64", ".deb", ".pyz")) else None} for n, (u, dg) in assets.items()]}
        self.releases[tool] = [r for r in self.releases[tool] if r["tag_name"] != tag]
        self.releases[tool].insert(0, rel)  # API lists newest first (by date)
        self.write()

    def write(self) -> None:
        for tool, rels in self.releases.items():
            (self.fixtures / f"{tool}.releases.json").write_text(json.dumps(rels, indent=1))

    def standard(self, versions: dict[str, list[str]]) -> None:
        for tool, vs in versions.items():
            for i, v in enumerate(vs):
                self.add(tool, v, day=i + 1)


def make_test_key(home: Path) -> tuple[Path, str, str]:
    """Model A: ed25519 certify-only primary + ed25519 signing subkey; returns
    (public key path, base64 of exported secret SUBKEYS only, primary fingerprint)."""
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    g = ["gpg", "--homedir", str(home), "--batch", "--pinentry-mode", "loopback", "--passphrase", ""]
    subprocess.run(g + ["--quick-gen-key", "Duo APT Test <test@duo-apt.invalid>", "ed25519", "cert", "2d"],
                   check=True, capture_output=True)
    out = subprocess.run(["gpg", "--homedir", str(home), "--batch", "--with-colons", "--list-keys"],
                         check=True, capture_output=True, text=True).stdout
    fpr = next(line.split(":")[9] for line in out.splitlines() if line.startswith("fpr:"))
    subprocess.run(g + ["--quick-add-key", fpr, "ed25519", "sign", "2d"], check=True, capture_output=True)
    pub = home.parent / "duo-apt-test.asc"
    pub.write_bytes(subprocess.run(["gpg", "--homedir", str(home), "--armor", "--export", fpr],
                                   check=True, capture_output=True).stdout)
    sec = subprocess.run(g + ["--export-secret-subkeys", fpr], check=True, capture_output=True).stdout
    import base64
    return pub, base64.b64encode(sec).decode(), fpr


SLSA_STUB = """#!/bin/sh
# test stub for slsa-verifier: checks the CLI shape; fails if DUO_SLSA_FAIL=1
[ "$1" = verify-artifact ] || exit 2
case "$*" in *--provenance-path*--source-uri\\ github.com/google/osv-scanner*--source-tag\\ v*) ;; *) exit 2;; esac
[ "${DUO_SLSA_FAIL:-0}" = 1 ] && { echo "FAILED: SLSA verification failed" >&2; exit 1; }
echo "PASSED: SLSA verification passed"
"""
