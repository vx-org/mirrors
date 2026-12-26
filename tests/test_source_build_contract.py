"""Offline contract tests for FFmpeg mirror license metadata and source-build recipe."""
from __future__ import annotations

import contextlib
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


def _write_valid_tar(archive_path: Path, pkg_root: str, manifest: dict) -> None:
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


def _make_manifest(pkg_root: str, archive_name: str) -> dict:
    return {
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


def _make_index(pkg_root: str, archive_name: str, good_sha: str) -> dict:
    return {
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

    def test_verifier_cli_valid_and_rejects_escape_and_invalid_archive(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            asset_dir = root / "assets"
            asset_dir.mkdir()
            pkg_root = "ffmpeg/7.1.6"
            archive_name = "ffmpeg-7.1.6-vxbuild.1-windows-x86_64.rez.tar"
            archive_path = asset_dir / archive_name
            manifest = _make_manifest(pkg_root, archive_name)
            _write_valid_tar(archive_path, pkg_root, manifest)
            good_sha = verify_bundle.sha256_file(archive_path)

            index = _make_index(pkg_root, archive_name, good_sha)
            index_path = root / "index.json"
            index_path.write_text(json.dumps(index), encoding="utf-8")
            manifest_path = root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                rc = verify_bundle.main([
                    "--index", str(index_path),
                    "--asset-dir", str(asset_dir),
                    "--tool", "ffmpeg",
                    "--version", "7.1.6",
                    "--platform", "windows",
                    "--arch", "x86_64",
                    "--triple", "x86_64-w64-mingw32",
                    "--manifest", str(manifest_path),
                ])
            self.assertEqual(rc, 0, stderr.getvalue())
            self.assertEqual(json.loads(stdout.getvalue())["status"], "ok")

            # CLI must reject asset_name path traversal escaping --asset-dir
            outside = root / "outside.tar"
            _write_valid_tar(outside, pkg_root, manifest)
            for bad_name in ("../outside.tar", str(outside), "sub/file.tar", "..\\outside.tar"):
                bad_index = _make_index(pkg_root, bad_name, verify_bundle.sha256_file(outside))
                index_path.write_text(json.dumps(bad_index), encoding="utf-8")
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    rc = verify_bundle.main([
                        "--index", str(index_path),
                        "--asset-dir", str(asset_dir),
                        "--tool", "ffmpeg",
                        "--version", "7.1.6",
                        "--platform", "windows",
                        "--arch", "x86_64",
                        "--triple", "x86_64-w64-mingw32",
                    ])
                self.assertEqual(rc, 1)
                self.assertIn("VERIFICATION FAILED", stderr.getvalue())

            # CLI must run archive member validation even when checksum matches
            evil_tar = asset_dir / archive_name
            with tarfile.open(evil_tar, "w") as tf:
                info = tarfile.TarInfo(name=f"{pkg_root}/LICENSE")
                info.size = 4
                tf.addfile(info, io.BytesIO(b"test"))
            evil_index = _make_index(pkg_root, archive_name, verify_bundle.sha256_file(evil_tar))
            index_path.write_text(json.dumps(evil_index), encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                rc = verify_bundle.main([
                    "--index", str(index_path),
                    "--asset-dir", str(asset_dir),
                    "--tool", "ffmpeg",
                    "--version", "7.1.6",
                    "--platform", "windows",
                    "--arch", "x86_64",
                    "--triple", "x86_64-w64-mingw32",
                ])
            self.assertEqual(rc, 1)
            self.assertIn("missing required", stderr.getvalue())

            # Corrupt .tar.zst must fail cleanly with VerificationError / exit 1
            zst_name = "ffmpeg-7.1.6-vxbuild.1-windows-x86_64.rez.tar.zst"
            zst_path = asset_dir / zst_name
            zst_path.write_bytes(b"not-a-valid-zstd-stream")
            zst_index = _make_index(pkg_root, zst_name, verify_bundle.sha256_file(zst_path))
            index_path.write_text(json.dumps(zst_index), encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                rc = verify_bundle.main([
                    "--index", str(index_path),
                    "--asset-dir", str(asset_dir),
                    "--tool", "ffmpeg",
                    "--version", "7.1.6",
                    "--platform", "windows",
                    "--arch", "x86_64",
                    "--triple", "x86_64-w64-mingw32",
                ])
            self.assertEqual(rc, 1)
            self.assertIn("VERIFICATION FAILED", stderr.getvalue())

    def test_verify_tar_members_rejects_unsafe_paths_links_specials_and_missing_files(self):
        pkg_root = "ffmpeg/7.1.6"
        base_files = {
            f"{pkg_root}/package.py": b"name = 'ffmpeg'\n",
            f"{pkg_root}/LICENSE": b"LGPL\n",
            f"{pkg_root}/THIRD_PARTY_NOTICES.txt": b"notices\n",
            f"{pkg_root}/provenance.json": b"{}\n",
            f"{pkg_root}/manifest.json": b"{}\n",
            f"{pkg_root}/sha256sums.txt": b"",
        }

        def build_tar(path: Path, extra_info: tarfile.TarInfo | None = None, skip_file: str | None = None) -> None:
            with tarfile.open(path, "w") as tf:
                for name, data in base_files.items():
                    if name == skip_file:
                        continue
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    tf.addfile(info, io.BytesIO(data))
                if extra_info is not None:
                    if extra_info.isfile():
                        tf.addfile(extra_info, io.BytesIO(b"x" * extra_info.size))
                    else:
                        tf.addfile(extra_info)

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # Unsafe member paths
            unsafe_paths = [
                f"{pkg_root}/../escape.txt",
                "/etc/passwd",
                f"{pkg_root}\\evil.txt",
                "C:/evil.txt",
                "ffmpeg/7.1.6-other/file.txt",
                "other/file.txt",
                f"{pkg_root}/./file.txt",
                f"{pkg_root}//file.txt",
            ]
            for idx, bad_path in enumerate(unsafe_paths):
                tar_path = root / f"bad_path_{idx}.tar"
                info = tarfile.TarInfo(name=bad_path)
                info.size = 1
                build_tar(tar_path, extra_info=info)
                with self.assertRaises(verify_bundle.VerificationError, msg=bad_path):
                    verify_bundle.verify_tar_members(tar_path, pkg_root)

            # Links and special device/FIFO entries
            for kind, linkname in (
                (tarfile.SYMTYPE, "../outside"),
                (tarfile.LNKTYPE, f"{pkg_root}/LICENSE"),
                (tarfile.FIFOTYPE, ""),
                (tarfile.CHRTYPE, ""),
            ):
                tar_path = root / f"bad_type_{kind!r}.tar"
                info = tarfile.TarInfo(name=f"{pkg_root}/extra")
                info.type = kind
                info.linkname = linkname
                build_tar(tar_path, extra_info=info)
                with self.assertRaises(verify_bundle.VerificationError, msg=str(kind)):
                    verify_bundle.verify_tar_members(tar_path, pkg_root)

            # Missing required file
            tar_missing = root / "missing.tar"
            build_tar(tar_missing, skip_file=f"{pkg_root}/LICENSE")
            with self.assertRaises(verify_bundle.VerificationError):
                verify_bundle.verify_tar_members(tar_missing, pkg_root)

            # Directory masquerading as required file
            tar_dir = root / "dir_license.tar"
            dir_info = tarfile.TarInfo(name=f"{pkg_root}/LICENSE/")
            dir_info.type = tarfile.DIRTYPE
            build_tar(tar_dir, extra_info=dir_info, skip_file=f"{pkg_root}/LICENSE")
            with self.assertRaises(verify_bundle.VerificationError):
                verify_bundle.verify_tar_members(tar_dir, pkg_root)

            # Valid top-level directory entry inside package root is accepted
            tar_ok = root / "ok_with_dir.tar"
            ok_dir = tarfile.TarInfo(name=f"{pkg_root}/")
            ok_dir.type = tarfile.DIRTYPE
            build_tar(tar_ok, extra_info=ok_dir)
            self.assertIn(f"{pkg_root}/package.py", verify_bundle.verify_tar_members(tar_ok, pkg_root))

    def test_verify_manifest_rejects_missing_empty_and_unsafe_fields(self):
        pkg_root = "ffmpeg/7.1.6"
        archive_name = "ffmpeg-7.1.6-vxbuild.1-windows-x86_64.rez.tar"
        base_manifest = _make_manifest(pkg_root, archive_name)
        base_entry = _make_index(pkg_root, archive_name, "0" * 64)["bundles"][0]

        # Both manifest and entry missing the same required field must fail
        for field in ("tool", "version", "platform", "arch", "triple", "asset_name", "package_root"):
            m = dict(base_manifest)
            e = dict(base_entry)
            del m[field]
            del e[field]
            with self.assertRaises(verify_bundle.VerificationError, msg=f"missing {field}"):
                verify_bundle.verify_manifest(m, e)

        # Empty package_root and bool schema_version must fail
        for overrides in (
            {"schema_version": True},
            {"package_root": ""},
            {"package_root": "  "},
            {"package_root": "../ffmpeg"},
            {"payload_root": f"{pkg_root}/../payload"},
            {"payload_root": f"{pkg_root}\\payload"},
            {"payload_root": f"{pkg_root}/bin"},
            {"asset_name": "../evil.tar"},
        ):
            m = dict(base_manifest)
            e = dict(base_entry)
            m.update(overrides)
            for k in ("tool", "version", "platform", "arch", "triple", "asset_name", "package_root"):
                if k in overrides:
                    e[k] = overrides[k]
            with self.assertRaises(verify_bundle.VerificationError, msg=str(overrides)):
                verify_bundle.verify_manifest(m, e)


if __name__ == "__main__":
    unittest.main()
