import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fimcheck


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fimcheck.main(argv)
    return code, out.getvalue(), err.getvalue()


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class TempTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def init(self, *extra):
        code, out, err = run(["init", self.root, *extra])
        self.assertEqual(code, 0, err)
        return out, err


class TestInitAndCheck(TempTree):
    def test_clean_tree_reports_no_changes(self):
        write(self.root, "a.txt", "hello")
        write(self.root, "sub/b.txt", "world")
        self.init()
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 0)
        self.assertIn("no changes", out)

    def test_added_file_detected(self):
        write(self.root, "a.txt", "hello")
        self.init()
        write(self.root, "new.txt", "brand new")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 1)
        self.assertIn("+ new.txt", out)
        self.assertIn("1 added, 0 changed, 0 removed", out)

    def test_changed_file_detected(self):
        write(self.root, "a.txt", "hello")
        self.init()
        write(self.root, "a.txt", "HELLO")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 1)
        self.assertIn("~ a.txt", out)

    def test_same_size_different_bytes_detected(self):
        write(self.root, "a.txt", "aaaa")
        self.init()
        write(self.root, "a.txt", "bbbb")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 1)
        self.assertIn("~ a.txt", out)

    def test_removed_file_detected(self):
        write(self.root, "a.txt", "hello")
        write(self.root, "gone.txt", "bye")
        self.init()
        os.unlink(os.path.join(self.root, "gone.txt"))
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 1)
        self.assertIn("- gone.txt", out)

    def test_nested_paths_use_relative_form(self):
        write(self.root, "x/y/z.txt", "deep")
        self.init()
        write(self.root, "x/y/z.txt", "deeper")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 1)
        self.assertIn("~ x%sy%sz.txt" % (os.sep, os.sep), out)

    def test_db_file_is_excluded_from_scan(self):
        write(self.root, "a.txt", "hello")
        self.init()
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 0)
        self.assertNotIn(fimcheck.DB_NAME, out)

    def test_git_directory_is_ignored(self):
        write(self.root, ".git/config", "secret")
        write(self.root, "a.txt", "hello")
        self.init()
        write(self.root, ".git/index", "more")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 0)

    def test_custom_exclude_glob(self):
        write(self.root, "a.log", "one")
        self.init("--exclude", "*.log")
        write(self.root, "a.log", "two")
        write(self.root, "b.log", "new")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 0)

    def test_custom_db_location(self):
        db = os.path.join(self.root, "state.json")
        write(self.root, "a.txt", "hello")
        code, _, _ = run(["init", self.root, "--db", db])
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(db))
        write(self.root, "a.txt", "changed")
        code, out, _ = run(["check", self.root, "--db", db])
        self.assertEqual(code, 1)
        self.assertIn("~ a.txt", out)

    def test_check_without_init_fails(self):
        write(self.root, "a.txt", "hello")
        code, _, err = run(["check", self.root])
        self.assertEqual(code, 2)
        self.assertIn("run init first", err)

    def test_missing_directory_fails(self):
        gone = os.path.join(self.root, "nope")
        code, _, err = run(["init", gone])
        self.assertEqual(code, 2)
        self.assertIn("not a directory", err)

    def test_json_report_shape(self):
        write(self.root, "a.txt", "hello")
        self.init()
        write(self.root, "b.txt", "added")
        write(self.root, "a.txt", "changed")
        code, out, _ = run(["check", self.root, "--json"])
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["added"], ["b.txt"])
        self.assertEqual(report["changed"], ["a.txt"])
        self.assertEqual(report["removed"], [])
        self.assertEqual(report["skipped"], [])

    def test_json_clean_exit_code(self):
        write(self.root, "a.txt", "hello")
        self.init()
        code, out, _ = run(["check", self.root, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["added"], [])

    def test_snapshot_records_root_and_version(self):
        write(self.root, "a.txt", "hello")
        self.init()
        data = fimcheck.load_db(os.path.join(self.root, fimcheck.DB_NAME))
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["root"], os.path.abspath(self.root))

    def test_corrupt_db_fails_cleanly(self):
        write(self.root, "a.txt", "hello")
        with open(os.path.join(self.root, fimcheck.DB_NAME), "w") as f:
            f.write("not json{")
        code, _, err = run(["check", self.root])
        self.assertEqual(code, 2)
        self.assertIn("cannot read snapshot", err)

    def test_unsupported_db_version_fails(self):
        write(self.root, "a.txt", "hello")
        with open(os.path.join(self.root, fimcheck.DB_NAME), "w") as f:
            json.dump({"version": 99, "files": {}}, f)
        code, _, err = run(["check", self.root])
        self.assertEqual(code, 2)
        self.assertIn("unsupported snapshot format", err)

    def test_binary_and_empty_files(self):
        with open(os.path.join(self.root, "bin.dat"), "wb") as f:
            f.write(bytes(range(256)) * 100)
        write(self.root, "empty.txt", "")
        self.init()
        with open(os.path.join(self.root, "bin.dat"), "ab") as f:
            f.write(b"x")
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 1)
        self.assertIn("~ bin.dat", out)
        self.assertNotIn("empty.txt", out)

    def test_scanned_files_are_not_modified(self):
        write(self.root, "a.txt", "hello")
        before = os.stat(os.path.join(self.root, "a.txt"))
        self.init()
        run(["check", self.root])
        after = os.stat(os.path.join(self.root, "a.txt"))
        self.assertEqual((before.st_mtime_ns, before.st_size),
                         (after.st_mtime_ns, after.st_size))

    def test_symlinks_are_skipped_with_warning(self):
        write(self.root, "real.txt", "hello")
        link = os.path.join(self.root, "link.txt")
        try:
            os.symlink(os.path.join(self.root, "real.txt"), link)
        except (OSError, NotImplementedError):
            self.skipTest("no symlink support")
        _, err = self.init()
        self.assertIn("skipped link.txt", err)
        code, out, _ = run(["check", self.root])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
