"""Offline unit tests: release resolution, plan (retention), verification, reconcile (I5)."""
from __future__ import annotations

import copy
import datetime as dt
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from helpers import FakeUpstream, load_cfg, updater

U = updater
NOW = U.parse_time("2026-02-01T00:00:00Z")


def gh(tag, draft=False, pre=False, day=1, names=()):
    return {"tag_name": tag, "draft": draft, "prerelease": pre, "published_at": f"2026-01-{day:02d}T00:00:00Z",
            "assets": [{"name": n, "browser_download_url": f"https://x/{n}", "digest": None} for n in names]}


def empty_state(cfg):
    return {"release_sha256": {}, "packages": {a: "" for a in cfg["repo"]["architectures"]}, "retirements": []}


def stanza(pkg, ver, arch, comp="main"):
    fn = U.pool_path(comp, pkg, ver, arch)
    return f"Package: {pkg}\nArchitecture: {arch}\nVersion: {ver}\nFilename: {fn}\nSize: 1\nSHA256: {'a' * 64}\n"


def state_with(cfg, items, retirements=()):
    st = empty_state(cfg)
    for pkg, ver in items:
        for arch in cfg["repo"]["architectures"]:
            st["packages"][arch] += stanza(pkg, ver, arch) + "\n"
    st["retirements"] = list(retirements)
    return st


class ResolveTests(unittest.TestCase):
    tool = {"name": "x", "source": {"type": "github", "repo": "o/x"}}

    def versions(self, raw, keep=3):
        return [r["version"] for r in U.desired_releases(self.tool, raw, keep)]

    def test_semver_not_date_order_and_old_branch_patch(self):
        # 1.9.5 is a patch on an old branch published AFTER 2.1.0: must not displace newer versions
        raw = [gh("v1.9.5", day=9), gh("v2.1.0", day=5), gh("v2.0.1", day=4), gh("v2.0.0", day=3), gh("v1.9.4", day=1)]
        self.assertEqual(self.versions(raw), ["2.1.0", "2.0.1", "2.0.0"])

    def test_old_branch_patch_enters_when_it_ranks(self):
        raw = [gh("v1.9.5", day=9), gh("v2.0.0", day=5), gh("v1.9.4", day=1), gh("v1.8.0")]
        self.assertEqual(self.versions(raw), ["2.0.0", "1.9.5", "1.9.4"])

    def test_draft_prerelease_and_odd_tags_skipped(self):
        raw = [gh("v3.0.0", draft=True), gh("v2.9.0", pre=True), gh("v2.8.0-rc.1"),  # rc with prerelease=false
               gh("v2.7.1-rc.2"), gh("nightly"), gh("v2.7"), gh("release-2.6.0"), gh("2.6.0"), gh("v2.5.0"),
               gh("v2.4.0+build"), gh("v2.3.0")]
        self.assertEqual(self.versions(raw), ["2.6.0", "2.5.0", "2.3.0"])

    def test_gitlab_upcoming_skipped(self):
        tool = {"name": "glab", "source": {"type": "gitlab", "project": "g/c"}}
        raw = [{"tag_name": t, "upcoming_release": up, "released_at": "2026-01-01T00:00:00Z", "assets": {"links": []}}
               for t, up in (("v1.4.0", True), ("v1.3.0", False), ("v1.2.0", False), ("v1.1.0", False))]
        self.assertEqual([r["version"] for r in U.desired_releases(tool, raw, 3)], ["1.3.0", "1.2.0", "1.1.0"])

    def test_many_releases_between_runs(self):
        raw = [gh(f"v1.{i}.0", day=i + 1) for i in range(10)]
        self.assertEqual(self.versions(raw), ["1.9.0", "1.8.0", "1.7.0"])

    def test_fewer_than_keep_and_none(self):
        self.assertEqual(self.versions([gh("v1.0.0"), gh("v1.1.0-beta")]), ["1.0.0"])
        with self.assertRaises(U.ToolError):
            self.versions([gh("v1.1.0-beta"), gh("v2.0.0", pre=True)])

    def test_duplicate_tag_forms(self):
        self.assertEqual(self.versions([gh("v1.0.0"), gh("1.0.0")]), ["1.0.0"])


class VersionAndDeb822Tests(unittest.TestCase):
    def test_vercmp(self):
        for a, b in (("1.10.0", "1.9.0"), ("8.30.1-2", "8.30.1-1"), ("1:0.1", "9.9"), ("1.0", "1.0~rc1"),
                     ("1.135.0", "1.99.0"), ("2.7.1-1", "2.7.0-10")):
            self.assertGreater(U.vercmp(a, b), 0, (a, b))
            self.assertLess(U.vercmp(b, a), 0, (a, b))
        self.assertEqual(U.vercmp("1.0-1", "1.0-1"), 0)

    def test_deb822_multiline_roundtrip(self):
        text = "Package: a\nDescription: x\n more\n .\n end\n\n\nPackage: b\nVersion: 1\n"
        st = U.parse_deb822(text)
        self.assertEqual([s["fields"]["Package"] for s in st], ["a", "b"])
        self.assertEqual(st[0]["fields"]["Description"], "x\n more\n .\n end")
        self.assertEqual(U.parse_deb822(U.render_packages(st)), st)


class ConfigTests(unittest.TestCase):
    def test_full_config_adr007_rules(self):
        base = load_cfg(None)
        self.assertEqual(U.validate_config(base), [])
        names = [t["name"] for t in base["tools"]]
        i_pipx, i_rclone = names.index("pipx"), names.index("rclone")
        cases = [
            (lambda c: c["tools"][i_pipx].update(checksums="x"), "do not combine"),
            (lambda c: c["tools"][i_pipx].update(digest_only="yes"), "digest_only"),
            (lambda c: c["tools"][i_rclone].pop("checksums"), "checksums"),
            (lambda c: c["tools"][i_pipx].update(architecture="any"), "only 'all'"),
            (lambda c: c["tools"][i_pipx].update(arch_map={"amd64": "x", "arm64": "y"}), "takes no arch_map"),
            (lambda c: c["tools"][i_pipx].update(install_mode=0o777), "install_mode"),
            (lambda c: c["tools"][i_pipx].update(depends=["python3; rm -rf /"]), "depends"),
            (lambda c: c["tools"][i_pipx]["extra_files"][0].update(src="../etc/passwd"), "src"),
            (lambda c: c["tools"][i_pipx]["extra_files"][0].update(dst="/usr/lib/pipx/pipx.pyz"), "dst"),
            (lambda c: c["tools"][i_pipx]["extra_files"][0].update(mode=0o4755), "mode"),
            (lambda c: c["tools"][0].update(digest_only=True), "only for github"),
            (lambda c: c["tools"][i_pipx].update(depends=["python3\n"]), "depends"),
            (lambda c: c["tools"][i_pipx]["extra_files"][0].update(dst="/usr//bin/pipx"), "dst"),
            (lambda c: c["tools"][i_pipx].update(install_as="/usr/lib/../../etc/x"), "install_as"),
            (lambda c: c["tools"][i_rclone].update(depends=["python3"]), "not used by passthrough"),
        ]
        for mutate, needle in cases:
            c = copy.deepcopy(base)
            mutate(c)
            errs = U.validate_config(c)
            self.assertTrue(any(needle in e for e in errs), (needle, errs))

    def test_repo_config_valid(self):
        self.assertEqual(U.validate_config(load_cfg()), [])

    def test_invalid_configs(self):
        base = load_cfg()
        cases = [
            (lambda c: c["repo"]["retention"].update(grace_hours=12), "grace_hours"),
            (lambda c: c["tools"][1].pop("binary_in_archive"), "binary_in_archive"),
            (lambda c: c["tools"][0]["arch_map"].pop("arm64"), "arch_map.arm64"),
            (lambda c: c["tools"].append(copy.deepcopy(c["tools"][0])), "duplicate"),
            (lambda c: c["tools"][2].update(install_as="usr/bin/x"), "install_as"),
            (lambda c: c["tools"][0].update(strategy="magic"), "strategy"),
        ]
        for mutate, needle in cases:
            c = copy.deepcopy(base)
            mutate(c)
            errs = U.validate_config(c)
            self.assertTrue(any(needle in e for e in errs), (needle, errs))


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.up = FakeUpstream(Path(self.tmp.name))
        self.cfg = load_cfg()

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, state, now=NOW):
        return U.make_plan(self.cfg, state, self.up.fixtures, now, False)

    def test_bootstrap_builds_everything(self):
        self.up.standard({"glab": ["1.0.0", "1.1.0", "1.2.0", "1.3.0"], "gitleaks": ["8.0.0"],
                          "osv-scanner": ["2.0.0", "2.1.0"]})
        p = self.plan(empty_state(self.cfg))
        self.assertEqual(p["mode"], "publish")
        self.assertEqual(p["tools"]["glab"]["desired"], ["1.3.0", "1.2.0", "1.1.0"])
        self.assertEqual(len(p["tools"]["glab"]["build"]), 6)
        self.assertEqual(p["tools"]["gitleaks"]["desired"], ["8.0.0-1"])
        self.assertEqual(len(p["tools"]["osv-scanner"]["build"]), 4)

    def test_noop_when_published_matches(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        st = state_with(self.cfg, [("glab", "1.0.0"), ("gitleaks", "8.0.0-1"), ("osv-scanner", "2.0.0-1")])
        p = self.plan(st)
        self.assertEqual(p["mode"], "noop")

    def test_new_releases_retire_old(self):
        self.up.standard({"glab": ["1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.4.0"], "gitleaks": ["8.0.0"],
                          "osv-scanner": ["2.0.0"]})
        st = state_with(self.cfg, [("glab", v) for v in ("1.0.0", "1.1.0", "1.2.0")] +
                        [("gitleaks", "8.0.0-1"), ("osv-scanner", "2.0.0-1")])
        g = self.plan(st)["tools"]["glab"]
        self.assertEqual(sorted({b["version"] for b in g["build"]}), ["1.3.0", "1.4.0"])
        self.assertEqual(g["retire"], sorted(U.pool_path("main", "glab", v, a)
                                             for v in ("1.0.0", "1.1.0") for a in ("amd64", "arm64")))

    def test_missing_arch_published_only_builds_missing(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        st = state_with(self.cfg, [("gitleaks", "8.0.0-1"), ("osv-scanner", "2.0.0-1")])
        st["packages"]["amd64"] += stanza("glab", "1.0.0", "amd64") + "\n"
        g = self.plan(st)["tools"]["glab"]
        self.assertEqual([(b["version"], b["arch"]) for b in g["build"]], [("1.0.0", "arm64")])

    def test_missing_arch_asset_fails_tool_only(self):
        self.up.standard({"glab": ["1.0.0"], "osv-scanner": ["2.0.0"]})
        self.up.add("gitleaks", "8.1.0", archs=("amd64",))
        st = state_with(self.cfg, [("gitleaks", "8.0.0-1")])
        p = self.plan(st)
        self.assertEqual(p["tools"]["gitleaks"]["status"], "error")
        self.assertIn("missing", p["tools"]["gitleaks"]["error"])
        self.assertEqual(p["tools"]["gitleaks"]["retire"], [])  # keeps 8.0.0-1 published
        self.assertEqual(len(p["tools"]["glab"]["build"]), 2)
        self.assertEqual(p["mode"], "publish")

    def test_api_failure_isolated(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"]})
        (self.up.fixtures / "osv-scanner.releases.json").write_text("{not json")
        st = state_with(self.cfg, [("osv-scanner", "2.0.0-1")])
        p = self.plan(st)
        self.assertEqual(p["tools"]["osv-scanner"]["status"], "error")
        self.assertEqual(U.plan_errors(p), ["osv-scanner"])

    def test_revision_bump_rebuilds_and_retires(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        self.cfg["tools"][1]["revision"] = 2
        st = state_with(self.cfg, [("glab", "1.0.0"), ("gitleaks", "8.0.0-1"), ("osv-scanner", "2.0.0-1")])
        g = self.plan(st)["tools"]["gitleaks"]
        self.assertEqual({b["deb_version"] for b in g["build"]}, {"8.0.0-2"})
        self.assertEqual(len(g["retire"]), 2)

    def test_removed_tool_retired(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        st = state_with(self.cfg, [("glab", "1.0.0"), ("gitleaks", "8.0.0-1"), ("osv-scanner", "2.0.0-1"),
                                   ("oldtool", "0.1-1")])
        p = self.plan(st)
        self.assertEqual(len(p["removed"]), 2)
        self.assertEqual(p["mode"], "publish")

    def test_due_and_grace(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        old = "pool/main/g/glab/glab_0.9.0_amd64.deb"
        items = [("glab", "1.0.0"), ("gitleaks", "8.0.0-1"), ("osv-scanner", "2.0.0-1")]
        for hours, mode in ((23, "noop"), (24, "delete-only")):
            ret = [{"key": old, "retired_at": U.iso(NOW - dt.timedelta(hours=hours)), "reason": "x"}]
            self.assertEqual(self.plan(state_with(self.cfg, items, ret))["mode"], mode, hours)
        # a retirement record for something still in the index is never due (I5)
        live = U.pool_path("main", "glab", "1.0.0", "amd64")
        ret = [{"key": live, "retired_at": "2025-01-01T00:00:00Z", "reason": "bogus"}]
        self.assertEqual(self.plan(state_with(self.cfg, items, ret))["mode"], "noop")


class ArchAllPlanTests(unittest.TestCase):  # ADR-007
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.up = FakeUpstream(Path(self.tmp.name))
        self.cfg = load_cfg(("pipx", "rclone"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_arch_all_built_once_and_noop_when_listed(self):
        self.up.standard({"pipx": ["1.21.0", "1.21.1"], "rclone": ["1.70.0"]})
        p = U.make_plan(self.cfg, empty_state(self.cfg), self.up.fixtures, NOW, False)
        b = p["tools"]["pipx"]["build"]
        self.assertEqual([(x["deb_version"], x["arch"], x["filename"]) for x in b],
                         [("1.21.0-1", "all", "pool/main/p/pipx/pipx_1.21.0-1_all.deb"),
                          ("1.21.1-1", "all", "pool/main/p/pipx/pipx_1.21.1-1_all.deb")])
        self.assertIsNone(b[0]["checksums_url"])
        self.assertEqual(len(p["tools"]["rclone"]["build"]), 2)
        st = empty_state(self.cfg)
        for arch in ("amd64", "arm64"):
            st["packages"][arch] = "".join(stanza("pipx", v, "all") + "\n" for v in ("1.21.0-1", "1.21.1-1")) + \
                "".join(stanza("rclone", "1.70.0", arch) + "\n" for _ in [0])
        self.assertEqual(U.make_plan(self.cfg, st, self.up.fixtures, NOW, False)["mode"], "noop")

    def test_digest_only_plan_rules(self):
        self.up.add("pipx", "1.21.0", immutable=False)
        self.up.standard({"rclone": ["1.70.0"]})
        p = U.make_plan(self.cfg, empty_state(self.cfg), self.up.fixtures, NOW, False)
        self.assertIn("not immutable", p["tools"]["pipx"]["error"])
        self.up.add("pipx", "1.21.0", no_digest=True)
        p = U.make_plan(self.cfg, empty_state(self.cfg), self.up.fixtures, NOW, False)
        self.assertIn("no sha256 API digest", p["tools"]["pipx"]["error"])
        self.assertEqual(p["tools"]["rclone"]["status"], "ok")


class VerifyTests(unittest.TestCase):
    item = {"asset": "t_1.0.0_linux_amd64.tar.gz", "checksums": "sums.txt", "digest": None}

    def test_checksum_rules(self):
        data = b"payload"
        good = {self.item["asset"]: U.sha256(data)}
        U.verify_asset(self.item, data, good)
        with self.assertRaisesRegex(U.ToolError, "mismatch"):
            U.verify_asset(self.item, b"tampered", good)
        with self.assertRaisesRegex(U.ToolError, "not listed"):
            U.verify_asset(self.item, data, {"other": U.sha256(data)})
        with self.assertRaisesRegex(U.ToolError, "API digest"):
            U.verify_asset(dict(self.item, digest="sha256:" + "0" * 64), data, good)

    def test_digest_only_rules(self):
        data = b"zipapp"
        item = {"asset": "pipx.pyz", "checksums": None, "digest": "sha256:" + U.sha256(data)}
        U.verify_asset(item, data, None)
        with self.assertRaisesRegex(U.ToolError, "mismatch with API digest"):
            U.verify_asset(item, b"tampered", None)
        for bad in (None, "", "sha1:" + "a" * 40, "sha256:XYZ"):
            with self.assertRaisesRegex(U.ToolError, "no sha256 API digest"):
                U.verify_asset(dict(item, digest=bad), data, None)

    def test_checksum_file_parsing(self):
        h = "a" * 64
        sums = U.parse_checksums(f"{h}  foo.tar.gz\n{h.upper()} *bar\nnot a line\n")
        self.assertEqual(sums, {"foo.tar.gz": h, "bar": h})
        with self.assertRaises(U.ToolError):
            U.parse_checksums(f"{h}  foo\n{'b' * 64}  foo\n")
        self.assertNotIn("foo", U.parse_checksums(f"{h}  foo.sig\n"))  # exact name only

    def _tar(self, members):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for name, kind in members:
                ti = tarfile.TarInfo(name)
                if kind == "sym":
                    ti.type, ti.linkname = tarfile.SYMTYPE, "/etc/passwd"
                    tf.addfile(ti)
                else:
                    ti.size = 3
                    tf.addfile(ti, io.BytesIO(b"bin"))
        return buf.getvalue()

    def test_extract_binary(self):
        tool = {"binary_in_archive": "gitleaks"}
        self.assertEqual(U.extract_binary(tool, self._tar([("README", "f"), ("./gitleaks", "f")])), b"bin")
        with self.assertRaisesRegex(U.ToolError, "not found"):
            U.extract_binary(tool, self._tar([("other", "f")]))
        with self.assertRaisesRegex(U.ToolError, "regular file"):
            U.extract_binary(tool, self._tar([("gitleaks", "sym")]))


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_cfg()
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, state):
        return {"config": self.cfg, "now": U.iso(NOW), "state": state}

    def write_repo(self, items) -> Path:
        st = state_with(self.cfg, items)
        d = Path(self.tmp.name, "repo")
        dists = d / "dists" / "stable"
        lines = []
        for arch, text in st["packages"].items():
            p = dists / "main" / f"binary-{arch}" / "Packages"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
            lines.append(f" {U.sha256(text.encode())} {len(text)} main/binary-{arch}/Packages")
        (dists / "Release").write_text("Suite: stable\nSHA256:\n" + "\n".join(lines) + "\n")
        return d

    def test_retire_rereference_orphan_and_due(self):
        a, b, c = (U.pool_path("main", "glab", v, "amd64") for v in ("1.0.0", "1.1.0", "1.2.0"))
        st = state_with(self.cfg, [("glab", "1.0.0"), ("glab", "1.1.0")], retirements=[
            {"key": c, "retired_at": "2026-01-01T00:00:00Z", "reason": "old"},          # re-referenced -> dropped
            {"key": "pool/main/x/x/x_1_amd64.deb", "retired_at": U.iso(NOW - dt.timedelta(hours=30)), "reason": "r"},
            {"key": "pool/main/x/x/x_2_amd64.deb", "retired_at": U.iso(NOW - dt.timedelta(hours=2)), "reason": "r"},
        ])
        repo = self.write_repo([("glab", "1.1.0"), ("glab", "1.2.0")])
        listing = [a, b, c, "pool/main/z/z/orphan.deb", "dists/stable/main/binary-amd64/by-hash/SHA256/" + "e" * 64]
        res = U.reconcile(self.plan(st), repo, listing)
        keys = {e["key"]: e for e in res["pre"]["entries"]}
        self.assertNotIn(c, keys)                                     # rule 8
        self.assertEqual(keys[a]["retired_at"], U.iso(NOW))            # newly retired, upsert now
        self.assertEqual(keys["pool/main/z/z/orphan.deb"]["reason"], "orphan")
        self.assertEqual(res["due"], ["pool/main/x/x/x_1_amd64.deb"])  # only past grace
        self.assertNotIn("pool/main/x/x/x_1_amd64.deb", {e["key"] for e in res["post"]["entries"]})
        self.assertIn("pool/main/x/x/x_2_amd64.deb", {e["key"] for e in res["post"]["entries"]})

    def test_never_deletes_referenced_or_foreign_keys(self):
        live = U.pool_path("main", "glab", "1.0.0", "amd64")
        st = state_with(self.cfg, [("glab", "1.0.0")], retirements=[
            {"key": live, "retired_at": "2020-01-01T00:00:00Z", "reason": "bogus"}])
        res = U.reconcile(self.plan(st), None, ["dists/stable/InRelease", "duo-apt.asc", "state/retirements.json"])
        self.assertEqual(res["due"], [])
        self.assertEqual(res["pre"]["entries"], [])

    def test_illegal_retirement_keys_rejected(self):
        for key in ("dists/stable/InRelease", "duo-apt.asc", "pool/main/../../x", "state/retirements.json"):
            raw = ('{"format": 1, "entries": [{"key": "%s", "retired_at": "2026-01-01T00:00:00Z"}]}' % key).encode()
            with self.assertRaises(U.Fatal, msg=key):
                U.parse_retirements(raw, self.cfg)


class CiConfigTests(unittest.TestCase):
    def test_script_items_are_strings(self):
        # "--only-binary=:all: -r" unquoted parses as a mapping; GitLab rejects it (Phase 3 finding)
        import yaml
        ci = yaml.safe_load((Path(__file__).resolve().parent.parent / ".gitlab-ci.yml").read_text())
        for name, job in ci.items():
            if isinstance(job, dict) and "script" in job:
                for item in job["script"]:
                    self.assertIsInstance(item, str, f"{name}: {item!r}")


if __name__ == "__main__":
    unittest.main()
