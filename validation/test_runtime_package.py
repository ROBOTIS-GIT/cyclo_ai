"""Install archives must contain intact dependencies and no escaping entries."""

import hashlib
from unittest.mock import patch
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from package_runtime import bundle, verify_files, extract_runtime


class RuntimePackage(unittest.TestCase):
    def test_bundle_requires_binary_wheels_and_hashes(self):
        with tempfile.TemporaryDirectory() as tmp, patch("package_runtime.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "Missing runtime"):
                bundle(Path(tmp), Path(tmp))
            export, install = [call.args[0] for call in run.call_args_list]
            self.assertIn("--locked", export)
            self.assertIn("--no-dev", export)
            self.assertIn("--require-hashes", install)
            self.assertEqual(install[install.index("--only-binary") + 1], ":all:")
            self.assertIn("--target", install)

    def test_runtime_inventory_detects_modified_and_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = b"runtime bytes"
            (root / "server.py").write_bytes(data)
            (root / "runtime-files.json").write_text(
                json.dumps(
                    {
                        "server.py": hashlib.sha256(data).hexdigest(),
                    }
                )
            )
            verify_files(root)
            (root / "server.py").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "hash"):
                verify_files(root)
            (root / "server.py").write_bytes(data)
            (root / "private.local.json").write_text("customer data")
            with self.assertRaisesRegex(ValueError, "inventory"):
                verify_files(root)

    def test_unsafe_archive_paths_are_rejected_before_extraction(self):
        for name in [
            "cyclo-ai/../escape",
            "elsewhere/file",
            "cyclo-ai/dir\\escape",
            "cyclo-ai/file\x00suffix",
        ]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                archive = Path(tmp) / "test.zip"
                with zipfile.ZipFile(archive, "w") as z:
                    # ZipInfo's constructor normalizes backslashes on Windows.
                    entry = zipfile.ZipInfo()
                    entry.filename = name
                    z.writestr(entry, "bad")
                with zipfile.ZipFile(archive) as z:
                    self.assertEqual(z.infolist()[0].orig_filename, name)
                output = Path(tmp) / "output"
                with self.assertRaisesRegex(ValueError, "path"):
                    extract_runtime(archive, output)
                self.assertFalse(output.exists())

    def test_duplicate_and_symlink_entries_are_rejected(self):
        for kind in ["duplicate", "symlink"]:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                archive = Path(tmp) / "test.zip"
                with zipfile.ZipFile(archive, "w") as z:
                    if kind == "duplicate":
                        import warnings

                        with warnings.catch_warnings():
                            warnings.simplefilter("ignore", UserWarning)
                            z.writestr("cyclo-ai/file", "one")
                            z.writestr("cyclo-ai/file", "two")
                    else:
                        info = zipfile.ZipInfo("cyclo-ai/file")
                        info.create_system = 3
                        info.external_attr = 0o120777 << 16
                        z.writestr(info, "outside")
                with self.assertRaisesRegex(ValueError, "path"):
                    extract_runtime(archive, Path(tmp) / "output")
