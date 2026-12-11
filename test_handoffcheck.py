from __future__ import annotations

import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


CLI = Path(__file__).with_name("handoffcheck.py")


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.path = Path(self.workspace.name) / "handoff.zip"

    def invoke(self, *args):
        output = subprocess.run(
            [sys.executable, str(CLI), str(self.path), *args], capture_output=True, check=False
        )
        self.assertFalse(output.stderr, output.stderr)
        return output.returncode, json.loads(output.stdout)

    def test_correct_package_and_wrong_digest(self):
        data = b"test receipt"
        with ZipFile(self.path, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("ui/index.html", b"<main>hello</main>")
            archive.writestr("REPORT.md", data)
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        code, result = self.invoke("--require", "ui/index.html", "--require", "REPORT.md", "--sha256", digest)
        self.assertEqual((code, result["status"]), (0, "pass"))
        self.assertEqual(result["required"][1]["sha256"], hashlib.sha256(data).hexdigest())
        code, result = self.invoke("--require", "REPORT.md", "--sha256", "0" * 64)
        self.assertEqual(code, 1)
        self.assertEqual(result["errors"], ["archive_sha256_mismatch"])

    def test_extra_root_and_case_mismatch_do_not_pass(self):
        with ZipFile(self.path, "w") as archive:
            archive.writestr("ui-export/UI/index.html", b"example")
        code, result = self.invoke("--require", "ui/index.html")
        self.assertEqual(code, 1)
        self.assertEqual(result["required"], [
            {"path": "ui/index.html", "status": "missing", "similar": ["ui-export/UI/index.html"]}
        ])

    def test_duplicate_and_symlink_are_not_regular_unique_entries(self):
        with ZipFile(self.path, "w") as archive:
            archive.writestr("REPORT.md", b"1")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr("REPORT.md", b"2")
            link = ZipInfo("ui/index.html")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "another.html")
        code, result = self.invoke("--require", "REPORT.md", "--require", "ui/index.html")
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in result["required"]], ["ambiguous", "not_regular_file"])

    def test_corrupted_required_file_and_read_budget(self):
        with ZipFile(self.path, "w") as archive:
            archive.writestr("REPORT.md", b"actual receipt")
            archive.writestr("large.txt", b"0" * (1024**2 + 1))
        self.path.write_bytes(self.path.read_bytes().replace(b"actual receipt", b"broken receipt", 1))
        code, result = self.invoke("--require", "REPORT.md", "--require", "large.txt", "--max-mib", "1")
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in result["required"]], ["unreadable", "over_limit"])

    def test_nonzip_fails_distinctly(self):
        self.path.write_text("not a zip")
        code, result = self.invoke("--require", "REPORT.md")
        self.assertEqual(code, 2)
        self.assertEqual(result["errors"], ["archive_unreadable"])


if __name__ == "__main__":
    unittest.main()
