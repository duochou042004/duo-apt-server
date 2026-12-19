"""End-to-end: plan -> build -> publish.sh against a local rclone remote, signed with a throwaway
model-A key (certify-only primary + signing subkey). Requires apt-ftparchive, dpkg-deb, gpg, gpgv,
sqv, nfpm, rclone, jq (skipped otherwise). Covers invariants I1-I6, ADR-001 equivalence, ADR-002."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from helpers import ROOT, SLSA_STUB, FakeUpstream, have, load_cfg, make_test_key, tool_env, updater

U = updater
T0 = dt.datetime(2026, 1, 10, 3, 17, tzinfo=dt.timezone.utc)
NEEDED = ("apt-ftparchive", "dpkg-deb", "gpg", "gpgv", "sqv", "nfpm", "rclone", "jq")


def at(**kw) -> str:
    return U.iso(T0 + dt.timedelta(**kw))


@unittest.skipUnless(have(*NEEDED), f"needs {NEEDED}")
class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ktmp = tempfile.TemporaryDirectory()
        k = Path(cls.ktmp.name)
        cls.pub, cls.key_b64, cls.fpr = make_test_key(k / "gnupg")
        cls.stub = k / "slsa-verifier"
        cls.stub.write_text(SLSA_STUB)
        cls.stub.chmod(0o755)
        cls.rclone_conf = k / "rclone.conf"
        cls.rclone_conf.write_text("")

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["gpgconf", "--homedir", str(Path(cls.ktmp.name) / "gnupg"), "--kill", "all"],
                       capture_output=True)
        cls.ktmp.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.remote = self.root / "remote"
        self.remote.mkdir()
        self.up = FakeUpstream(self.root / "upstream")
        self.core_cfg = self.root / "tools-core.yaml"  # older tests: glab/gitleaks/osv-scanner only
        self.core_cfg.write_text(yaml.safe_dump(load_cfg()))

    def tearDown(self):
        self.tmp.cleanup()

    # -- pipeline (mirrors .gitlab-ci.yml job "update") -------------------------------
    def env(self, now, **extra):
        e = tool_env()
        e.update(DUO_NOW=now, KEYRING=str(self.pub), SLSA_VERIFIER=str(self.stub), RCLONE_CONFIG=str(self.rclone_conf),
                 RCLONE_REMOTE=str(self.remote), OUT_DIR=str(self.root / "out"))
        e.update(extra)
        return e

    def pipeline(self, now, bootstrap=False, stop=None, out=None, config=None, key=None, **extra) -> dict:
        out = out or self.root / "out"
        shutil.rmtree(out, ignore_errors=True)
        e = self.env(now, OUT_DIR=str(out), **extra)
        if bootstrap:
            e["BOOTSTRAP"] = "1"
        py = [sys.executable, str(ROOT / "scripts" / "updater.py")]
        cfg = ["--config", str(config or self.core_cfg)]
        r = subprocess.run(py + ["plan", "--state-url", self.remote.as_uri(), "--fixtures", str(self.up.fixtures),
                                 "--json", str(out / "plan.json")] + cfg, env=e, capture_output=True, text=True)
        res = {"plan": r.returncode, "log": r.stderr}
        if r.returncode != 0 or not (out / "plan.json").exists():
            return res
        r = subprocess.run(py + ["build", "--plan", str(out / "plan.json"), "--out", str(out)], env=e,
                           capture_output=True, text=True)
        res.update(build=r.returncode, log=res["log"] + r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        e["APT_SIGNING_KEY_B64"] = key or self.key_b64
        if stop:
            e["DUO_TEST_STOP_AFTER"] = stop
        r = subprocess.run([str(ROOT / "scripts" / "publish.sh"), str(out / "plan.json")], env=e,
                           capture_output=True, text=True)
        res.update(publish=r.returncode, log=res["log"] + r.stderr)
        return res

    # -- remote inspection -------------------------------------------------------------
    def snapshot(self) -> dict[str, str]:
        return {str(p.relative_to(self.remote)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self.remote.rglob("*")) if p.is_file()}

    def release(self) -> str:
        return U.verify_inrelease((self.remote / "dists/stable/InRelease").read_bytes(), self.pub)

    def packages(self, arch="amd64") -> set[tuple[str, str]]:
        text = (self.remote / f"dists/stable/main/binary-{arch}/Packages").read_text()
        return {(s["fields"]["Package"], s["fields"]["Version"]) for s in U.parse_deb822(text)}

    def retirements(self) -> dict[str, dict]:
        doc = json.loads((self.remote / "state/retirements.json").read_text())
        return {e["key"]: e for e in doc["entries"]}

    def assert_consistent(self, strict=True):
        """I2/I5: every object the live index references exists and matches; I4: no prerelease.
        strict=False after a simulated crash: canonical Packages paths may already be newer than
        InRelease (that window is why Acquire-By-Hash exists); by-hash copies must always match."""
        cfg = U.load_config(ROOT / "tools.yaml")
        rel = self.release()
        shas = U.release_sha256(rel)
        self.assertIn("Acquire-By-Hash: yes", rel)
        self.assertNotRegex(rel, r"(?m)^(MD5Sum|SHA1|SHA512):")
        pk = {a: lzma.decompress((self.remote / f"dists/stable/main/binary-{a}/by-hash/SHA256/"
                                  f"{shas[f'main/binary-{a}/Packages.xz'][0]}").read_bytes()).decode()
              for a in ("amd64", "arm64")}
        for key in U.index_refs(cfg, pk, shas):
            self.assertTrue((self.remote / key).is_file(), f"index references missing {key}")
        for text in pk.values():
            for s in U.parse_deb822(text):
                f = s["fields"]
                blob = (self.remote / f["Filename"]).read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(), f["SHA256"])
                self.assertRegex(f["Version"], r"^\d+\.\d+\.\d+(-\d+)?$")
        for path, (h, size) in shas.items():
            byhash = self.remote / "dists/stable" / os.path.dirname(path) / "by-hash/SHA256" / h
            self.assertEqual(hashlib.sha256(byhash.read_bytes()).hexdigest(), h)
            if strict:
                self.assertEqual(hashlib.sha256((self.remote / "dists/stable" / path).read_bytes()).hexdigest(), h)

    def assert_adr001_equivalent(self):
        """ADR-001 gate: merged Packages == apt-ftparchive over the whole retained pool (field by field)."""
        cfg = U.load_config(ROOT / "tools.yaml")
        for arch in ("amd64", "arm64"):
            text = (self.remote / f"dists/stable/main/binary-{arch}/Packages").read_text()
            live = U.parse_deb822(text)
            debs = {s["fields"]["Filename"]: self.remote / s["fields"]["Filename"] for s in live}
            full = U.ftparchive_packages(cfg, debs)
            key = lambda st: sorted(json.dumps(s["fields"], sort_keys=True) for s in st)  # noqa: E731
            self.assertEqual(key(live), key(full), arch)

    def initial(self):
        self.up.standard({"glab": ["1.0.0", "1.1.0", "1.2.0"], "gitleaks": ["8.0.0", "8.1.0"],
                          "osv-scanner": ["2.0.0"]})
        self.up.add("glab", "1.3.0", upcoming=True, day=20)
        self.up.add("gitleaks", "8.2.0", draft=True, day=20)
        self.up.add("osv-scanner", "2.1.0", prerelease=True, day=20)
        self.up.add("osv-scanner", "2.2.0-rc.1", tag="v2.2.0-rc.1", day=21)
        r = self.pipeline(at(), bootstrap=True)
        self.assertEqual((r["plan"], r["publish"]), (0, 0), r["log"])

    # -- tests -------------------------------------------------------------------------
    def test_lifecycle_retention_grace_and_deletion(self):
        self.initial()
        self.assertEqual(self.packages(), {("glab", "1.0.0"), ("glab", "1.1.0"), ("glab", "1.2.0"),
                                           ("gitleaks", "8.0.0-1"), ("gitleaks", "8.1.0-1"), ("osv-scanner", "2.0.0-1")})
        self.assertEqual(self.packages("arm64"), self.packages())
        self.assertEqual(self.retirements(), {})
        self.assert_consistent()
        self.assert_adr001_equivalent()
        snap = self.snapshot()

        r = self.pipeline(at(hours=1))  # nothing changed upstream: early exit, no writes
        self.assertEqual(r["plan"], 0)
        self.assertNotIn("publish", r)
        self.assertEqual(self.snapshot(), snap)

        r = self.pipeline(at(hours=2), bootstrap=True)  # BOOTSTRAP on a live repo is refused
        self.assertEqual(r["plan"], 1)
        self.assertIn("refusing", r["log"])

        self.up.add("glab", "1.3.0", day=22)  # two releases between runs
        self.up.add("glab", "1.4.0", day=23)
        r = self.pipeline(at(days=3))
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertEqual({v for p, v in self.packages() if p == "glab"}, {"1.2.0", "1.3.0", "1.4.0"})  # I3
        old = [f"pool/main/g/glab/glab_{v}_{a}.deb" for v in ("1.0.0", "1.1.0") for a in ("amd64", "arm64")]
        ret = self.retirements()
        for k in old:
            self.assertTrue((self.remote / k).is_file(), "kept during grace")
            self.assertEqual(ret[k]["retired_at"], at(days=3))
        self.assertTrue(any("/by-hash/SHA256/" in k for k in ret), "old by-hash copies retired too")
        self.assert_consistent()
        self.assert_adr001_equivalent()

        r = self.pipeline(at(days=3, hours=23))  # < 24 h: nothing due
        self.assertEqual(r["plan"], 0)
        self.assertNotIn("publish", r)

        inrelease = (self.remote / "dists/stable/InRelease").read_bytes()
        r = self.pipeline(at(days=4))  # >= 24 h: delete-only run, no re-sign
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertIn("mode: delete-only", r["log"])
        self.assertEqual((self.remote / "dists/stable/InRelease").read_bytes(), inrelease)
        for k in old:
            self.assertFalse((self.remote / k).exists())
        self.assertEqual(self.retirements(), {})
        self.assert_consistent()

    def test_tool_failure_isolation_exit3(self):
        self.initial()
        self.up.add("glab", "1.3.0", day=22)
        self.up.add("gitleaks", "8.3.0", day=22, bad_checksum_arch="arm64")
        self.up.add("osv-scanner", "2.3.0", day=22)
        r = self.pipeline(at(days=3), DUO_SLSA_FAIL="1")
        self.assertEqual(r["publish"], 3, r["log"])
        self.assertIn("SHA-256 mismatch", r["log"])
        self.assertIn("SLSA", r["log"])
        pk = self.packages()
        self.assertIn(("glab", "1.3.0"), pk)
        self.assertNotIn(("glab", "1.0.0"), pk)
        self.assertEqual({v for p, v in pk if p == "gitleaks"}, {"8.0.0-1", "8.1.0-1"})  # unchanged
        self.assertEqual({v for p, v in pk if p == "osv-scanner"}, {"2.0.0-1"})
        self.assertFalse(list(self.remote.glob("pool/main/g/gitleaks/*8.3.0*")))
        self.assert_consistent()

    def test_digest_and_missing_checksum_entry_fail_closed(self):
        self.initial()
        self.before = self.snapshot()
        self.up.add("gitleaks", "8.3.0", day=22, bad_digest=True)
        self.up.add("osv-scanner", "2.3.0", day=22, omit_from_checksums="amd64")
        r = self.pipeline(at(days=3))
        self.assertEqual(r["plan"], 0)
        self.assertEqual(r["publish"], 3, r["log"])
        self.assertIn("API digest", r["log"])
        self.assertIn("not listed", r["log"])
        self.assertIn("index unchanged", r["log"])
        snap = {k: v for k, v in self.snapshot().items() if k != "state/retirements.json"}
        self.assertEqual(snap, {k: v for k, v in self.before.items() if k != "state/retirements.json"})

    def test_interrupted_publish_recovers(self):
        self.initial()
        before = (self.remote / "dists/stable/InRelease").read_bytes()
        self.up.add("glab", "1.3.0", day=22)
        for stop in ("D1", "D2", "D3", "D4", "D5"):
            r = self.pipeline(at(days=3), stop=stop)
            self.assertEqual(r["publish"], 99, r["log"])
            self.assertEqual((self.remote / "dists/stable/InRelease").read_bytes(), before, stop)
            self.assert_consistent(strict=False)  # old index still fully served via by-hash
        r = self.pipeline(at(days=3, hours=1))
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertIn("same SHA-256 (resuming)", r["log"])
        self.assertIn(("glab", "1.3.0"), self.packages())
        self.assert_consistent()
        # crash after D6 (index live) but before deletions/D8: next runs converge
        self.up.add("glab", "1.4.0", day=23)
        r = self.pipeline(at(days=6), stop="D6")
        self.assertEqual(r["publish"], 99)
        self.assertIn(("glab", "1.4.0"), self.packages())
        self.assert_consistent()
        r = self.pipeline(at(days=7, hours=1))  # recovers: deletes what was due, rewrites state
        self.assertEqual(r["publish"], 0, r["log"])
        self.assert_consistent()

    def test_orphan_after_crash_is_retired_then_deleted(self):
        self.initial()
        self.up.add("glab", "1.3.0", day=22)
        r = self.pipeline(at(days=3), stop="D1")
        orphan = "pool/main/g/glab/glab_1.3.0_amd64.deb"
        self.assertTrue((self.remote / orphan).is_file())
        self.up.releases["glab"] = [x for x in self.up.releases["glab"] if x["tag_name"] != "v1.3.0"]
        self.up.write()  # upstream retracted 1.3.0
        self.up.add("gitleaks", "8.3.0", day=23)  # some other change -> publishing run lists prefixes
        r = self.pipeline(at(days=4))
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertEqual(self.retirements()[orphan]["reason"], "orphan")
        r = self.pipeline(at(days=5, hours=1))
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertFalse((self.remote / orphan).exists())
        self.assert_consistent()

    def test_same_version_content_change_never_overwrites(self):
        self.initial()
        self.up.add("glab", "1.3.0", day=22)
        self.up.add("gitleaks", "8.3.0", day=22)
        self.pipeline(at(days=3), stop="D1")
        key = "pool/main/g/gitleaks/gitleaks_8.3.0-1_amd64.deb"
        original = (self.remote / key).read_bytes()
        self.up.salt[("gitleaks", "8.3.0", "amd64")] = " rebuilt"  # upstream swapped the asset
        self.up.add("gitleaks", "8.3.0", day=22)
        r = self.pipeline(at(days=3, hours=1))
        self.assertEqual(r["publish"], 3, r["log"])
        self.assertIn("different content", r["log"])
        self.assertEqual((self.remote / key).read_bytes(), original)  # I1
        pk = self.packages()
        self.assertIn(("glab", "1.3.0"), pk)
        self.assertNotIn(("gitleaks", "8.3.0-1"), pk)
        self.assertIn(("gitleaks", "8.0.0-1"), pk)
        self.assert_consistent()

    def test_reproducible_nfpm_and_passthrough_bytes(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"], "rclone": ["1.70.0"],
                          "pipx": ["1.21.0"]})
        hashes = []
        for n in (1, 2):
            out = self.root / f"out{n}"
            e = self.env(at(), BOOTSTRAP="1")
            py = [sys.executable, str(ROOT / "scripts" / "updater.py")]
            subprocess.run(py + ["plan", "--state-url", self.remote.as_uri(), "--fixtures", str(self.up.fixtures),
                                 "--json", str(out / "plan.json"), "--config", str(ROOT / "tools.yaml")],
                           env=e, check=True, capture_output=True)
            subprocess.run(py + ["build", "--plan", str(out / "plan.json"), "--out", str(out)], env=e, check=True,
                           capture_output=True)
            hashes.append({str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in out.rglob("*.deb")})
        self.assertEqual(len(hashes[0]), 9)  # 3 tools x 2 arch + rclone x 2 + pipx (all) x 1
        self.assertEqual(hashes[0], hashes[1])
        self.assertIn("pool/main/p/pipx/pipx_1.21.0-1_all.deb", hashes[0])
        upstream = self.up.assets / "glab" / "v1.0.0" / "glab_1.0.0_linux_amd64.deb"
        self.assertEqual(hashes[0]["pool/main/g/glab/glab_1.0.0_amd64.deb"],
                         hashlib.sha256(upstream.read_bytes()).hexdigest())

    def test_state_read_rules(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        r = self.pipeline(at())  # empty remote without BOOTSTRAP -> global failure
        self.assertEqual(r["plan"], 1)
        self.assertIn("BOOTSTRAP=1", r["log"])
        self.assertEqual(self.pipeline(at(), bootstrap=True)["publish"], 0)
        self.up.add("glab", "1.1.0", day=5)
        ret = self.remote / "state/retirements.json"
        saved = ret.read_bytes()
        ret.unlink()
        r = self.pipeline(at(hours=1))
        self.assertEqual(r["plan"], 1)
        self.assertIn("retirements.json", r["log"])
        ret.write_bytes(saved)
        inrel = self.remote / "dists/stable/InRelease"
        good = inrel.read_bytes()
        inrel.write_bytes(good.replace(b"Suite: stable", b"Suite: stablX"))
        r = self.pipeline(at(hours=1))
        self.assertEqual(r["plan"], 1)
        self.assertIn("signature verification failed", r["log"])
        inrel.write_bytes(good)
        other_pub, _, _ = make_test_key(self.root / "other" / "gnupg")
        r = self.pipeline(at(hours=1), KEYRING=str(other_pub))
        self.assertEqual(r["plan"], 1)
        subprocess.run(["gpgconf", "--homedir", str(self.root / "other" / "gnupg"), "--kill", "all"],
                       capture_output=True)
        self.assertEqual(self.pipeline(at(hours=1))["publish"], 0)

    # -- review Phase 2 (R1-R7, T1-T3) ---------------------------------------------------
    def cfg_file(self, mutate, only=("glab", "gitleaks", "osv-scanner")) -> Path:
        cfg = load_cfg(only)
        mutate(cfg)
        p = self.root / "tools-test.yaml"
        p.write_text(yaml.safe_dump(cfg))
        return p

    def test_crash_after_d7_converges(self):
        self.initial()
        self.up.add("glab", "1.3.0", day=22)
        self.assertEqual(self.pipeline(at(days=3))["publish"], 0)
        self.up.add("glab", "1.4.0", day=23)
        r = self.pipeline(at(days=6), stop="D7")  # deleted, but retirements.json not rewritten
        self.assertEqual(r["publish"], 99, r["log"])
        self.assertFalse((self.remote / "pool/main/g/glab/glab_1.0.0_amd64.deb").exists())
        self.assertIn("pool/main/g/glab/glab_1.0.0_amd64.deb", self.retirements())
        r = self.pipeline(at(days=7, hours=1))
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertIn("already gone", r["log"])
        self.assertNotIn("pool/main/g/glab/glab_1.0.0_amd64.deb", self.retirements())
        self.assert_consistent()

    def test_removed_tool_retired_and_deleted(self):
        self.initial()
        cfg = self.cfg_file(lambda c: c.update(tools=[t for t in c["tools"] if t["name"] != "osv-scanner"]))
        r = self.pipeline(at(days=3), config=cfg)
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertFalse({p for p, _ in self.packages()} & {"osv-scanner"})
        r = self.pipeline(at(days=4), config=cfg)
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertFalse(list(self.remote.glob("pool/main/o/osv-scanner/*")))
        self.assert_consistent()

    def test_architecture_added_later(self):  # R1
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"]})
        amd = self.cfg_file(lambda c: c["repo"].update(architectures=["amd64"]))
        self.assertEqual(self.pipeline(at(), bootstrap=True, config=amd)["publish"], 0)
        self.assertNotIn("arm64", self.release().split("Architectures:")[1].splitlines()[0])
        r = self.pipeline(at(hours=1))  # real tools.yaml: amd64 + arm64
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertIn("not in the live Release yet", r["log"])
        self.assertEqual(len(self.packages("arm64")), 3)
        self.assert_consistent()

    def test_test_hooks_refused_in_ci(self):  # R2
        self.initial()
        r = self.pipeline(at(days=30), GITLAB_CI="true")
        self.assertEqual(r["plan"], 1)
        self.assertIn("test-only hook", r["log"])

    def test_stale_plan_and_bootstrap_over_live_bucket_refused(self):  # R3, R5
        self.initial()
        self.up.add("glab", "1.3.0", day=22)
        out = self.root / "out"
        e = self.env(at(days=3))
        py = [sys.executable, str(ROOT / "scripts" / "updater.py")]
        subprocess.run(py + ["plan", "--state-url", self.remote.as_uri(), "--fixtures", str(self.up.fixtures),
                             "--json", str(out / "plan.json"), "--config", str(self.core_cfg)],
                       env=e, check=True, capture_output=True)
        subprocess.run(py + ["build", "--plan", str(out / "plan.json"), "--out", str(out)], env=e, check=True,
                       capture_output=True)
        live = self.remote / "dists/stable/InRelease"
        good = live.read_bytes()
        live.write_bytes(good + b"\n")  # someone else published since the plan was read
        e["APT_SIGNING_KEY_B64"] = self.key_b64
        r = subprocess.run([str(ROOT / "scripts" / "publish.sh"), str(out / "plan.json")], env=e,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("stale", r.stderr)
        live.write_bytes(good)
        plan = json.loads((out / "plan.json").read_text())
        plan["state"]["inrelease_sha256"] = None  # a BOOTSTRAP plan made from a 404 public view
        (out / "plan.json").write_text(json.dumps(plan))
        r = subprocess.run([str(ROOT / "scripts" / "publish.sh"), str(out / "plan.json")], env=e,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("refusing to overwrite", r.stderr)
        self.assertEqual(live.read_bytes(), good)

    def test_primary_secret_refused_and_file_variable_path(self):  # R7, R6
        self.initial()
        home = Path(self.ktmp.name) / "gnupg"
        full = subprocess.run(["gpg", "--homedir", str(home), "--batch", "--pinentry-mode", "loopback",
                               "--passphrase", "", "--export-secret-keys", self.fpr], check=True,
                              capture_output=True).stdout
        self.up.add("glab", "1.3.0", day=22)
        r = self.pipeline(at(days=3), key=base64.b64encode(full).decode())
        self.assertEqual(r["publish"], 1, r["log"])
        self.assertIn("PRIMARY secret", r["log"])
        tmpdir = self.root / "tmp"
        tmpdir.mkdir()
        keyfile = self.root / "APT_SIGNING_KEY_B64"
        keyfile.write_text(self.key_b64)
        r = self.pipeline(at(days=3), key=str(keyfile), TMPDIR=str(tmpdir))
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertFalse(keyfile.exists(), "File-variable copy removed after import")
        self.assertEqual(list(tmpdir.iterdir()), [], "GNUPGHOME/TMP cleaned up")
        self.assertIn(("glab", "1.3.0"), self.packages())



    # -- ADR-007: rclone (passthrough, github) + pipx (Architecture: all, digest_only) -------------
    def full_initial(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"],
                          "rclone": ["1.70.0", "1.71.0"], "pipx": ["1.20.0", "1.21.0", "1.21.1"]})
        r = self.pipeline(at(), bootstrap=True, config=ROOT / "tools.yaml")
        self.assertEqual((r["plan"], r["publish"]), (0, 0), r["log"])

    def test_arch_all_listed_in_every_index_retired_once(self):
        self.full_initial()
        for arch in ("amd64", "arm64"):
            pk = self.packages(arch)
            self.assertTrue({("pipx", "1.20.0-1"), ("pipx", "1.21.0-1"), ("pipx", "1.21.1-1"),
                             ("rclone", "1.70.0"), ("rclone", "1.71.0")} <= pk, arch)
        self.assertEqual(len(list(self.remote.glob("pool/main/p/pipx/*.deb"))), 3)
        self.assertEqual(sorted(p.name for p in self.remote.glob("pool/main/p/pipx/*")),
                         [f"pipx_{v}-1_all.deb" for v in ("1.20.0", "1.21.0", "1.21.1")])
        deb = self.remote / "pool/main/p/pipx/pipx_1.21.1-1_all.deb"
        f = U.deb_fields(deb)
        self.assertEqual((f["Architecture"], f["Depends"]), ("all", "python3 (>= 3.11), python3-venv"))
        listing = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True, check=True).stdout
        self.assertRegex(listing, r"-rw-r--r-- root/root .* \./usr/lib/pipx/pipx\.pyz")
        self.assertRegex(listing, r"-rwxr-xr-x root/root .* \./usr/bin/pipx")
        self.assert_consistent()
        self.assert_adr001_equivalent()
        snap = self.snapshot()
        r = self.pipeline(at(hours=1), config=ROOT / "tools.yaml")  # no-op with arch-all present
        self.assertNotIn("publish", r, r["log"])
        self.assertEqual(self.snapshot(), snap)

        self.up.add("pipx", "1.21.2", tag="1.21.2", day=22)
        r = self.pipeline(at(days=3), config=ROOT / "tools.yaml")
        self.assertEqual(r["publish"], 0, r["log"])
        old = "pool/main/p/pipx/pipx_1.20.0-1_all.deb"
        for arch in ("amd64", "arm64"):
            self.assertEqual({v for p, v in self.packages(arch) if p == "pipx"}, {"1.21.0-1", "1.21.1-1", "1.21.2-1"})
        self.assertIn(old, self.retirements())
        self.assert_consistent()
        self.assert_adr001_equivalent()
        r = self.pipeline(at(days=4), config=ROOT / "tools.yaml")
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertFalse((self.remote / old).exists())
        self.assert_consistent()

    def test_digest_only_fail_closed(self):
        self.full_initial()
        before = self.snapshot()
        self.up.add("pipx", "1.22.0", tag="1.22.0", day=22, immutable=False)
        r = self.pipeline(at(days=3), config=ROOT / "tools.yaml")
        self.assertEqual(r["plan"], 3, r["log"])
        self.assertIn("not immutable", r["log"])
        self.up.add("pipx", "1.22.0", tag="1.22.0", day=22, no_digest=True)
        r = self.pipeline(at(days=3), config=ROOT / "tools.yaml")
        self.assertIn("no sha256 API digest", r["log"])
        self.up.add("pipx", "1.22.0", tag="1.22.0", day=22, bad_digest=True)
        r = self.pipeline(at(days=3), config=ROOT / "tools.yaml")
        self.assertEqual(r.get("publish"), 3, r["log"])
        self.assertIn("mismatch with API digest", r["log"])
        snap = {k: v for k, v in self.snapshot().items() if k != "state/retirements.json"}
        self.assertEqual(snap, {k: v for k, v in before.items() if k != "state/retirements.json"})

    def test_arch_all_revision_bump_removal_and_crash(self):
        self.full_initial()
        before = (self.remote / "dists/stable/InRelease").read_bytes()
        bump = self.cfg_file(lambda c: next(t for t in c["tools"] if t["name"] == "pipx").update(revision=2),
                             only=None)
        r = self.pipeline(at(days=3), config=bump, stop="D4")  # crash mid-publish: live index untouched
        self.assertNotEqual(r["publish"], 0)
        self.assertEqual((self.remote / "dists/stable/InRelease").read_bytes(), before)
        self.assert_consistent(strict=False)
        r = self.pipeline(at(days=3, hours=1), config=bump)  # rerun converges
        self.assertEqual(r["publish"], 0, r["log"])
        for arch in ("amd64", "arm64"):
            self.assertEqual({v for p, v in self.packages(arch) if p == "pipx"}, {"1.20.0-2", "1.21.0-2", "1.21.1-2"})
        ret = self.retirements()
        self.assertEqual(sorted(k for k in ret if "/pipx/" in k),
                         [f"pool/main/p/pipx/pipx_{v}-1_all.deb" for v in ("1.20.0", "1.21.0", "1.21.1")])
        self.assert_consistent()
        self.assert_adr001_equivalent()
        gone = self.cfg_file(lambda c: c.update(tools=[t for t in c["tools"] if t["name"] != "pipx"]), only=None)
        r = self.pipeline(at(days=5), config=gone)  # pipx removed from tools.yaml
        self.assertEqual(r["publish"], 0, r["log"])
        for arch in ("amd64", "arm64"):
            self.assertFalse({p for p, _ in self.packages(arch)} & {"pipx"}, arch)
        r = self.pipeline(at(days=7), config=gone)
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertFalse(list(self.remote.glob("pool/main/p/pipx/*")))
        self.assert_consistent()

    def test_arch_all_restored_when_architecture_added_later(self):
        self.up.standard({"glab": ["1.0.0"], "gitleaks": ["8.0.0"], "osv-scanner": ["2.0.0"], "rclone": ["1.70.0"],
                          "pipx": ["1.21.0"]})
        amd = self.cfg_file(lambda c: c["repo"].update(architectures=["amd64"]), only=None)
        self.assertEqual(self.pipeline(at(), bootstrap=True, config=amd)["publish"], 0)
        r = self.pipeline(at(hours=1), config=ROOT / "tools.yaml")
        self.assertEqual(r["publish"], 0, r["log"])
        self.assertIn(("pipx", "1.21.0-1"), self.packages("arm64"))
        self.assertEqual(len(self.packages("arm64")), 5)
        self.assert_consistent()
        self.assert_adr001_equivalent()


if __name__ == "__main__":
    unittest.main()
