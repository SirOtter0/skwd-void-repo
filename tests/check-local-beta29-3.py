#!/usr/bin/env python3
"""Verify the Pages and authenticated channel inputs with throwaway signatures."""

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("skwd-wall-v2-local", "skwd-deck-local", "skwd-lens-local", "skwd-paper-local")
VERSIONS = ("1.0.0beta29_2", "1.0.0beta29_3")


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(*args):
    return subprocess.check_output(args)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tag(version):
    return "xbps-beta" + version.split("beta")[1]


def sign(key, src, dest):
    run("openssl", "dgst", "-sha256", "-sign", key, "-out", dest, src)


def main(previous, candidate):
    native = load("build-native-pages")
    sync = load("sync-channel")
    with tempfile.TemporaryDirectory(prefix="skwd-beta29-3-disposable-") as directory:
        work = Path(directory)
        key = work / "test-only.pem"
        run("openssl", "genrsa", "-out", key, "4096")
        key.chmod(0o600)
        public = work / "test-public.pem"
        run("openssl", "pkey", "-in", key, "-pubout", "-out", public)
        spki = native.public_key_hash(public)
        native.SPKI = sync.SPKI = spki
        releases = work / "releases"
        policy = {"schema": 1, "releases": []}
        for version, incoming in zip(VERSIONS, (previous, candidate)):
            repo = releases / tag(version)
            repo.mkdir(parents=True)
            files = [repo / f"{package}-{version}.x86_64.xbps" for package in PACKAGES]
            for package in files:
                shutil.copyfile(incoming / package.name, package)
            run("xbps-rindex", "-a", *files)
            run("xbps-rindex", "--privkey", key, "--sign", "--signedby", "Skwd local TEST ONLY", repo)
            run("xbps-rindex", "--privkey", key, "--sign-pkg", *files)
            assets = sorted((*repo.glob("*.xbps"), *repo.glob("*.sig2"), repo / "x86_64-repodata"))
            manifest = repo / "SHA256SUMS"
            manifest.write_text("".join(f"{digest(path)}  {path.name}\n" for path in assets))
            sign(key, manifest, repo / "SHA256SUMS.sig")
            shutil.copyfile(public, repo / "xbps-public.pem")
            policy["releases"].append({"version": version, "manifest_sha256": digest(manifest)})
        policy_file = work / "policy.json"
        policy_file.write_text(json.dumps(policy))
        site = work / "site"
        native.build(policy_file, site, releases)
        assert len(list(site.iterdir())) == 17
        assert (site / "x86_64-repodata").read_bytes() == (repo / "x86_64-repodata").read_bytes()
        query = run("xbps-query", "-i", "-R", "--repository", repo, "-v", "-L")
        sync.FINGERPRINT = re.search(rb"(?:[0-9a-f]{2}:){15}[0-9a-f]{2}", query)[0].decode()
        now = int(time.time())
        payload = work / "payload"
        payload.write_text(json.dumps({"schema": 1, "version": version, "tag": tag(version),
                                       "sequence": 2, "issued": now - 60, "expires": now + 3600,
                                       "manifest_sha256": digest(manifest)}))
        signature = work / "signature"
        sign(key, payload, signature)
        envelope = work / "channel.json"
        envelope.write_text(json.dumps({"payload": base64.b64encode(payload.read_bytes()).decode(),
                                        "signature": base64.b64encode(signature.read_bytes()).decode()}))
        sync.CHANNEL = "https://local-test.invalid/channel.json"
        sync.RELEASES = "https://local-test.invalid/releases"

        def copy_fixture(url, target, limit):
            name = urlsplit(url).path.rsplit("/", 1)[-1]
            src = envelope if name == "channel.json" else repo / name
            assert src.stat().st_size <= limit
            shutil.copyfile(src, target)

        sync.fetch = copy_fixture
        snapshot = work / "snapshot"
        snapshot.mkdir()
        metadata, origin = sync.read_channel(snapshot)
        assert metadata["sequence"] == 2 and metadata["version"] == version
        sync.validate_snapshot(snapshot, metadata, origin)
        print("PASS native Pages assembly and authenticated snapshot on exact XBPS with disposable keys")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
