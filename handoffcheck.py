from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as DeflateError


CHUNK = 1024 * 1024


def member_name(value: str) -> str:
    if "\\" in value or "\0" in value or any(p in ("", ".", "..") for p in value.split("/")):
        raise argparse.ArgumentTypeError("use an exact ZIP file path, e.g. ui/index.html")
    return value


def sha_arg(value: str) -> str:
    if not re.fullmatch(r"[0-9A-Fa-f]{64}", value):
        raise argparse.ArgumentTypeError("expected 64 SHA-256 hex digits")
    return value.lower()


def inspect(path: str, required: list[str], expected: str | None, limit: int) -> tuple[dict, int]:
    result = {"schema": 1, "status": "fail", "archive_sha256": None, "required": [], "errors": []}
    try:
        with open(path, "rb") as source, ZipFile(source) as archive:
            before = os.fstat(source.fileno())
            entries = {name: [] for name in required}
            similar = {name: [] for name in required}
            for info in archive.infolist():
                actual = info.orig_filename
                if actual in entries:
                    entries[actual].append(info)
                elif not info.is_dir():
                    folded = actual.casefold()
                    for name, hints in similar.items():
                        if len(hints) < 3 and (folded == name.casefold() or folded.endswith("/" + name.casefold())):
                            hints.append(actual)

            budget = limit
            for name, matches in entries.items():
                item = {"path": name, "status": "ok"}
                result["required"].append(item)
                if not matches:
                    item.update(status="missing", similar=similar[name])
                    continue
                if len(matches) != 1:
                    item.update(status="ambiguous", entries=len(matches))
                    continue
                info = matches[0]
                file_type = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
                if info.is_dir() or file_type not in (0, stat.S_IFREG):
                    item.update(status="not_regular_file")
                    continue
                if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    item.update(status="unsupported_compression", compression=info.compress_type)
                    continue
                if info.file_size > budget:
                    item.update(status="over_limit", declared_bytes=info.file_size)
                    continue
                digest = hashlib.sha256()
                count = 0
                try:
                    with archive.open(info) as member:
                        while block := member.read(CHUNK):
                            count += len(block)
                            if count > info.file_size or count > budget:
                                raise BadZipFile("member exceeds declared size or read limit")
                            digest.update(block)
                    if count != info.file_size:
                        raise BadZipFile("member ended before its declared size")
                except (BadZipFile, DeflateError, OSError, RuntimeError, NotImplementedError, EOFError, ValueError) as exc:
                    item.update(status="unreadable", detail=str(exc))
                else:
                    item.update(bytes=count, sha256=digest.hexdigest())
                # Count partial reads too, so a damaged member cannot replenish the budget.
                budget -= count

            source.seek(0)
            result["archive_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
            after = os.fstat(source.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                result["errors"].append("archive_changed_during_check")
            if expected is not None and result["archive_sha256"] != expected:
                result["errors"].append("archive_sha256_mismatch")
                result["expected_sha256"] = expected
    except (OSError, BadZipFile) as exc:
        result["errors"].append("archive_unreadable")
        result["detail"] = str(exc)
        return result, 2

    passed = not result["errors"] and all(item["status"] == "ok" for item in result["required"])
    if passed:
        result["status"] = "pass"
    return result, 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the exact files promised in a ZIP handoff, without extracting it.")
    parser.add_argument("zip")
    parser.add_argument("--require", type=member_name, action="append", required=True, metavar="PATH")
    parser.add_argument("--sha256", type=sha_arg, metavar="HEX", help="compare with a separately trusted ZIP fingerprint")
    parser.add_argument("--max-mib", type=int, default=64, help="total uncompressed required-file read budget (default: 64 MiB)")
    args = parser.parse_args()
    if args.max_mib < 1:
        parser.error("--max-mib must be at least 1")
    report, code = inspect(args.zip, list(dict.fromkeys(args.require)), args.sha256, args.max_mib * CHUNK)
    # Use ASCII escapes so JSON output is safe on non-UTF-8 Windows shells.
    json.dump(report, sys.stdout, indent=2)
    print()
    return code


if __name__ == "__main__":
    sys.exit(main())
