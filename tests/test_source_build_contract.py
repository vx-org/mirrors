"""Offline contract tests for FFmpeg mirror license metadata and source-build recipe."""

import hashlib
import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_BUILD_DIR = ROOT / "source-builds" / "ffmpeg"
VERIFIER_PATH = SOURCE_BUILD_DIR / "verify_bundle.py"

SPEC = importlib.util.spec_from_file_location("verify_bundle", VERIFIER_PATH)
verify_bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_bundle)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SourceBuildContractTests(unittest.TestCase):
    def test_source_builds_do_not_affect_sync_matrix(self):
        sync_files = list((ROOT / "source-builds").rglob("sync.yml"))
        self.assertEqual(sync_files, [])

    def test_ffmpeg_mirror_declares_lgpl3_and_preserves_btbn_rule(self):
        text = (ROOT / "mirrors" / "ffmpeg" / "sync.yml").read_text(encoding="utf-8")
        self.assertIn("type: btbn_ffmpeg", text)
        self.assertIn('tag_prefix: "ffmpeg-"', text)
        self.assertIn("license: LGPL-3.0-or-later", text)
        self.assertNotIn("license: LGPL-2.1", text)
        self.assertIn("upstream_license_url:", text)
        self.assertIn("NOT self-built", text)

    def test_ffmpeg_recipe_enforces_pinned_lgpl21_source_build(self):
        recipe = json.loads((SOURCE_BUILD_DIR / "recipe.json").read_text(encoding="utf-8"))
        self.assertEqual(recipe["schema_version"], 1)
        self.assertEqual(recipe["tool"], "ffmpeg")
        self.assertEqual(recipe["version"], "7.1.6")
        self.assertEqual(recipe["build_id"], "ffmpeg-7.1.6-vxbuild.1")
        self.assertEqual(recipe["build_origin"], "source_build")

        prov = recipe["provenance"]
        self.assertEqual(prov["license"], "LGPL-2.1-or-later")
        self.assertEqual(len(prov["revision"]), 40)
        self.assertEqual(len(prov["source_sha256"]), 64)
        self.assertEqual(prov["external_libraries"], [])

        flags = recipe["configure_flags"]
        for required in ("--disable-gpl", "--disable-nonfree", "--disable-version3", "--disable-autodetect"):
            self.assertIn(required, flags)
        for forbidden in ("--enable-gpl", "--enable-nonfree", "--enable-version3"):
            self.assertNotIn(forbidden, flags)

        pkg_py = SOURCE_BUILD_DIR / recipe["package"]["definition"]["source"]
        self.assertEqual(
            _sha256_bytes(pkg_py.read_bytes()),
            recipe["package"]["definition"]["sha256"],
        )

        destinations = {m["destination"] for m in recipe["metadata"]}
        self.assertIn("LICENSE", destinations)
        self.assertIn("THIRD_PARTY_NOTICES.txt", destinations)

        unsupported = {t["triple"] for t in recipe["unsupported_targets"]}
        self.assertIn("x86_64-unknown-linux-gnu", unsupported)
        self.assertIn("aarch64-apple-darwin", unsupported)

    def test_verifier_accepts_valid_bundle_and_rejects_tamper_or_wrong_platform(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            pkg_root = "ffmpeg/7.1.6"
            archive_name = "ffmpeg-7.1.6-vxbuild.1-windows-x86_64.rez.tar"
            archive_path = root / archive_name

            manifest = {
                "schema_version": 1,
                "tool": "ffmpeg",
                "version": "7.1.6",
                "platform": "windows",
                "arch": "x86_64",
                "triple": "x86_64-w64-mingw32",
                "asset_name": archive_name,
                "package_root": pkg_root,
                "payload_root": f"{pkg_root}/platform-windows/arch-x86_64/payload",
            }
            files = {
                f"{pkg_root}/package.py": b'name = "ffmpeg"\nversion = "7.1.6"\n',
                f"{pkg_root}/LICENSE": b"LGPL-2.1\n",
                f"{pkg_root}/THIRD_PARTY_NOTICES.txt": b"FFmpeg notices\n",
                f"{pkg_root}/provenance.json": b"{}\n",
                f"{pkg_root}/manifest.json": json.dumps(manifest).encode("utf-8"),
                f"{pkg_root}/sha256sums.txt": b"",
            }
            with tarfile.open(archive_path, "w") as tf:
                for name, data in files.items():
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    tf.addfile(info, io.BytesIO(data))

            good_sha = verify_bundle.sha256_file(archive_path)
            index = {
                "schema_version": 1,
                "generated_at": "2026-12-26T00:00:00Z",
                "repository": "vx-org/mirrors",
                "release_tag": "ffmpeg-7.1.6-vxbuild.1",
                "bundles": [
                    {
                        "tool": "ffmpeg",
                        "version": "7.1.6",
                        "platform": "windows",
                        "arch": "x86_64",
                        "triple": "x86_64-w64-mingw32",
                        "asset_name": archive_name,
                        "download_url": f"file:///isolated/{archive_name}",
                        "sha256": good_sha,
                        "bundle_schema_version": 1,
                        "package_root": pkg_root,
                    }
                ],
                "unsupported_targets": [
                    {
                        "triple": "x86_64-unknown-linux-musl",
                        "status": "unsupported",
                        "reason": "not built",
                    }
                ],
            }

            entry = verify_bundle.verify_index_entry(
                index,
                tool="ffmpeg",
                version="7.1.6",
                platform="windows",
                arch="x86_64",
                triple="x86_64-w64-mingw32",
            )
            self.assertEqual(verify_bundle.verify_asset_checksum(entry, archive_path), good_sha)
            verify_bundle.verify_manifest(manifest, entry)
            self.assertTrue(verify_bundle.verify_tar_members(archive_path, pkg_root))

            # Unsupported / wrong platform must fail closed
            with self.assertRaises(verify_bundle.VerificationError):
                verify_bundle.verify_index_entry(
                    index,
                    tool="ffmpeg",
                    version="7.1.6",
                    platform="linux",
                    arch="x86_64",
                    triple="x86_64-unknown-linux-musl",
                )
            with self.assertRaises(verify_bundle.VerificationError):
                verify_bundle.verify_index_entry(
                    index,
                    tool="ffmpeg",
                    version="7.1.6",
                    platform="osx",
                    arch="arm_64",
                )

            # Tampered archive SHA-256 must fail closed
            archive_path.write_bytes(archive_path.read_bytes() + b"corrupt")
            with self.assertRaises(verify_bundle.VerificationError):
                verify_bundle.verify_asset_checksum(entry, archive_path)


if __name__ == "__main__":
    unittest.main()
