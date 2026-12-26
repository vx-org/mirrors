#!/usr/bin/env python3
"""Offline verifier for schema-v1 self-built Rez bundle indexes and archives."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
from pathlib import Path
from typing import Any


class VerificationError(RuntimeError):
    """Raised when bundle metadata, checksums, or target selection fail."""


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
    if index.get("schema_version") != 1:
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
    if entry.get("bundle_schema_version") != 1:
        raise VerificationError(
            f"unsupported bundle_schema_version: {entry.get('bundle_schema_version')!r}"
        )
    return entry


def verify_asset_checksum(entry: dict[str, Any], asset_path: Path) -> str:
    """Verify archive SHA-256 against the index entry."""
    expected = entry.get("sha256", "")
    if not isinstance(expected, str) or len(expected) != 64:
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
    if manifest.get("schema_version") != 1:
        raise VerificationError(f"unsupported manifest schema_version: {manifest.get('schema_version')!r}")
    for field in ("tool", "version", "platform", "arch", "triple", "asset_name", "package_root"):
        if manifest.get(field) != entry.get(field):
            raise VerificationError(
                f"manifest {field} mismatch: {manifest.get(field)!r} != {entry.get(field)!r}"
            )
    payload_root = manifest.get("payload_root", "")
    pkg_root = manifest.get("package_root", "")
    if not isinstance(payload_root, str) or not payload_root.startswith(f"{pkg_root}/") or not payload_root.endswith("/payload"):
        raise VerificationError(f"invalid payload_root: {payload_root!r}")


def verify_tar_members(tar_path: Path, expected_package_root: str) -> list[str]:
    """Ensure every archive member is relative and has no traversal or symlink escape."""
    names: list[str] = []
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            name = member.name
            if name.startswith("/") or ".." in Path(name).parts:
                raise VerificationError(f"unsafe archive member path: {name!r}")
            if member.issym() or member.islnk():
                raise VerificationError(f"archive member must be materialized without links: {name!r}")
            names.append(name)
    required = (
        f"{expected_package_root}/package.py",
        f"{expected_package_root}/LICENSE",
        f"{expected_package_root}/THIRD_PARTY_NOTICES.txt",
        f"{expected_package_root}/provenance.json",
        f"{expected_package_root}/manifest.json",
        f"{expected_package_root}/sha256sums.txt",
    )
    missing = [req for req in required if req not in names]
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
        asset_path = args.asset_dir / entry["asset_name"]
        digest = verify_asset_checksum(entry, asset_path)
        if args.manifest is not None:
            manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
            verify_manifest(manifest, entry)
        print(json.dumps({
            "status": "ok",
            "tool": entry["tool"],
            "version": entry["version"],
            "triple": entry["triple"],
            "asset_name": entry["asset_name"],
            "sha256": digest,
        }))
        return 0
    except VerificationError as exc:
        print(f"VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
