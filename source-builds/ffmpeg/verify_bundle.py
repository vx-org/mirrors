#!/usr/bin/env python3
"""Offline verifier for schema-v1 self-built Rez bundle indexes and archives."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any, Iterator


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
_REQUIRED_BUNDLE_FILES = (
    "package.py",
    "LICENSE",
    "THIRD_PARTY_NOTICES.txt",
    "provenance.json",
    "manifest.json",
    "sha256sums.txt",
)


class VerificationError(RuntimeError):
    """Raised when bundle metadata, checksums, or target selection fail."""


def _is_schema_version_one(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == 1


def _require_non_empty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise VerificationError(f"{label} must be a non-empty string, got {value!r}")
    return value


def _validate_asset_name(value: Any) -> str:
    name = _require_non_empty_str(value, "asset_name")
    if name != name.strip() or "\x00" in name or "/" in name or "\\" in name or ":" in name:
        raise VerificationError(f"unsafe asset_name: {name!r}")
    if name in (".", "..") or Path(name).name != name:
        raise VerificationError(f"asset_name must be a single filename: {name!r}")
    return name


def _validate_relative_posix_path(
    value: Any,
    label: str,
    *,
    allow_trailing_slash: bool = False,
) -> tuple[str, tuple[str, ...]]:
    raw = _require_non_empty_str(value, label)
    if "\x00" in raw or "\\" in raw or _DRIVE_PREFIX_RE.match(raw) or raw.startswith("/"):
        raise VerificationError(f"unsafe {label}: {raw!r}")
    clean = raw[:-1] if allow_trailing_slash and raw.endswith("/") else raw
    if not clean:
        raise VerificationError(f"unsafe {label}: {raw!r}")
    parts = clean.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise VerificationError(f"unsafe {label}: {raw!r}")
    return clean, tuple(parts)


@contextmanager
def _open_tar_archive(tar_path: Path) -> Iterator[tarfile.TarFile]:
    is_zst = tar_path.name.lower().endswith(".zst")
    if is_zst and not hasattr(tarfile.TarFile, "zstopen"):
        with tempfile.TemporaryFile() as tmp:
            decompressed = False
            try:
                import zstandard  # type: ignore[import-not-found]
            except ImportError:
                zstandard = None
            if zstandard is not None:
                try:
                    with tar_path.open("rb") as fh:
                        zstandard.ZstdDecompressor().copy_stream(fh, tmp)
                    decompressed = True
                except Exception as exc:
                    raise VerificationError(f"failed to decompress {tar_path.name}: {exc}") from exc
            elif shutil.which("zstd"):
                proc = subprocess.run(
                    ["zstd", "-dc", "--", str(tar_path)],
                    stdout=tmp,
                    stderr=subprocess.PIPE,
                    check=False,
                )
                if proc.returncode != 0:
                    err = proc.stderr.decode("utf-8", errors="replace").strip()
                    raise VerificationError(
                        f"failed to decompress {tar_path.name} with zstd: {err or proc.returncode}"
                    )
                decompressed = True
            if not decompressed:
                raise VerificationError(
                    f"cannot verify .zst archive {tar_path.name}: install Python 3.14+, zstandard, or zstd CLI"
                )
            tmp.seek(0)
            try:
                with tarfile.open(fileobj=tmp, mode="r:*") as tf:
                    yield tf
            except (tarfile.TarError, OSError, EOFError, ValueError) as exc:
                raise VerificationError(f"invalid archive {tar_path.name}: {exc}") from exc
        return

    try:
        with tarfile.open(tar_path, "r:*") as tf:
            yield tf
    except (tarfile.TarError, OSError, EOFError, ValueError) as exc:
        raise VerificationError(f"invalid archive {tar_path.name}: {exc}") from exc


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_index_entry(
    index: dict[str, Any],
    *,
    tool: str,
    version: str,
    platform: str,
    arch: str,
    triple: str | None = None,
) -> dict[str, Any]:
    """Select an exact bundle entry and fail closed on unsupported targets."""
    if not isinstance(index, dict):
        raise VerificationError("index must be a JSON object")
    if not _is_schema_version_one(index.get("schema_version")):
        raise VerificationError(f"unsupported index schema_version: {index.get('schema_version')!r}")

    bundles = index.get("bundles")
    if not isinstance(bundles, list) or not bundles:
        raise VerificationError("index contains no bundles")

    unsupported = index.get("unsupported_targets", [])
    if triple is not None:
        for item in unsupported:
            if isinstance(item, dict) and item.get("triple") == triple:
                raise VerificationError(
                    f"target {triple} is explicitly unsupported: {item.get('reason', 'no reason')}"
                )

    matches = [
        b for b in bundles
        if isinstance(b, dict)
        and b.get("tool") == tool
        and b.get("version") == version
        and b.get("platform") == platform
        and b.get("arch") == arch
        and (triple is None or b.get("triple") == triple)
    ]
    if not matches:
        target_label = triple or f"{platform}/{arch}"
        raise VerificationError(
            f"no bundle matches {tool}@{version} for target {target_label}; refusing fallback"
        )
    if len(matches) > 1:
        raise VerificationError(f"ambiguous bundles match {tool}@{version} for {platform}/{arch}")
    entry = matches[0]
    if not _is_schema_version_one(entry.get("bundle_schema_version")):
        raise VerificationError(
            f"unsupported bundle_schema_version: {entry.get('bundle_schema_version')!r}"
        )
    _validate_asset_name(entry.get("asset_name"))
    _validate_relative_posix_path(entry.get("package_root"), "package_root")
    return entry


def verify_asset_checksum(entry: dict[str, Any], asset_path: Path) -> str:
    """Verify archive SHA-256 against the index entry."""
    expected = entry.get("sha256", "")
    if not isinstance(expected, str) or not _SHA256_RE.match(expected):
        raise VerificationError("index entry missing valid 64-hex sha256")
    if not asset_path.is_file():
        raise VerificationError(f"bundle asset not found: {asset_path.name}")
    actual = sha256_file(asset_path)
    if actual != expected:
        raise VerificationError(
            f"sha256 mismatch for {asset_path.name}: expected {expected}, got {actual}"
        )
    return actual


def verify_manifest(manifest: dict[str, Any], entry: dict[str, Any]) -> None:
    """Cross-check bundle manifest fields against the selected index entry."""
    if not isinstance(manifest, dict):
        raise VerificationError("manifest must be a JSON object")
    if not isinstance(entry, dict):
        raise VerificationError("index entry must be a JSON object")
    if not _is_schema_version_one(manifest.get("schema_version")):
        raise VerificationError(f"unsupported manifest schema_version: {manifest.get('schema_version')!r}")
    for field in ("tool", "version", "platform", "arch", "triple", "asset_name", "package_root"):
        manifest_val = _require_non_empty_str(manifest.get(field), f"manifest {field}")
        entry_val = _require_non_empty_str(entry.get(field), f"entry {field}")
        if manifest_val != entry_val:
            raise VerificationError(
                f"manifest {field} mismatch: {manifest_val!r} != {entry_val!r}"
            )
    _validate_asset_name(manifest["asset_name"])
    pkg_root, _ = _validate_relative_posix_path(manifest["package_root"], "manifest package_root")
    payload_root, _ = _validate_relative_posix_path(manifest.get("payload_root"), "manifest payload_root")
    if not payload_root.startswith(f"{pkg_root}/") or not payload_root.endswith("/payload"):
        raise VerificationError(f"invalid payload_root: {payload_root!r}")


def verify_tar_members(tar_path: Path, expected_package_root: str) -> list[str]:
    """Ensure every archive member is a safe file/dir under expected_package_root."""
    root_clean, root_parts = _validate_relative_posix_path(
        expected_package_root,
        "expected_package_root",
    )
    names: list[str] = []
    file_names: set[str] = set()
    with _open_tar_archive(tar_path) as tf:
        for member in tf.getmembers():
            raw_name = member.name
            if member.issym() or member.islnk():
                raise VerificationError(
                    f"archive member must be materialized without links: {raw_name!r}"
                )
            if not (member.isfile() or member.isdir()):
                raise VerificationError(
                    f"archive member must be a regular file or directory: {raw_name!r}"
                )
            clean_name, parts = _validate_relative_posix_path(
                raw_name,
                "archive member path",
                allow_trailing_slash=member.isdir(),
            )
            if parts[: len(root_parts)] != root_parts:
                raise VerificationError(
                    f"archive member outside expected package root {root_clean!r}: {raw_name!r}"
                )
            names.append(clean_name)
            if member.isfile():
                file_names.add(clean_name)

    required = tuple(f"{root_clean}/{filename}" for filename in _REQUIRED_BUNDLE_FILES)
    missing = [req for req in required if req not in file_names]
    if missing:
        raise VerificationError(f"archive missing required schema-v1 files: {missing}")
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True, help="Path to index.json")
    parser.add_argument("--asset-dir", type=Path, required=True, help="Directory holding bundle archives")
    parser.add_argument("--tool", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--platform", required=True, choices=("windows", "linux", "osx"))
    parser.add_argument("--arch", required=True, choices=("x86_64", "arm_64"))
    parser.add_argument("--triple", default=None)
    parser.add_argument("--manifest", type=Path, default=None, help="Optional extracted manifest.json")
    args = parser.parse_args(argv)

    try:
        index = json.loads(args.index.read_text(encoding="utf-8"))
        entry = verify_index_entry(
            index,
            tool=args.tool,
            version=args.version,
            platform=args.platform,
            arch=args.arch,
            triple=args.triple,
        )
        asset_name = _validate_asset_name(entry["asset_name"])
        asset_dir = args.asset_dir.resolve()
        asset_path = (asset_dir / asset_name).resolve()
        if asset_path.parent != asset_dir:
            raise VerificationError(f"asset path escapes asset directory: {asset_name!r}")
        digest = verify_asset_checksum(entry, asset_path)
        verify_tar_members(asset_path, entry["package_root"])
        if args.manifest is not None:
            manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
            verify_manifest(manifest, entry)
        print(json.dumps({
            "status": "ok",
            "tool": entry["tool"],
            "version": entry["version"],
            "triple": entry["triple"],
            "asset_name": asset_name,
            "sha256": digest,
        }))
        return 0
    except (VerificationError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
