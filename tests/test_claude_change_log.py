import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from check_claude_change_log import validate


class ChangeLogTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path.cwd()
        self.addCleanup(os.chdir, root)
        os.chdir(temporary.name)
        self.git("init", "--quiet")
        self.git("config", "user.name", "Contract Test")
        self.git("config", "user.email", "contract@example.invalid")
        Path("Claude/log").mkdir(parents=True)
        self.index = Path("Claude/README.md")
        self.index.write_bytes(b"# Changes\n\n## Historical record\n\nOriginal text.\n")
        self.base = self.commit()

    @staticmethod
    def git(*args):
        return subprocess.check_output(["git", *args]).decode().strip()

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "Test fixture")
        return self.git("rev-parse", "HEAD")

    @staticmethod
    def note(name="2026-12-01-per-pr-log.md"):
        path = Path("Claude/log", name)
        path.write_text("# Change note\n", encoding="utf-8")
        return path

    def test_accepts_new_note_with_real_date(self):
        path = self.note()
        self.assertEqual(validate(self.base, self.commit()), path.as_posix())

    def test_rejects_bad_date_and_multiple_notes(self):
        self.note("2026-02-31-collision.md")
        with self.assertRaisesRegex(ValueError, "real date"):
            validate(self.base, self.commit())
        self.note()
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate(self.base, self.commit())

    def test_index_callout_is_explicit_only_and_archive_never_changes(self):
        self.note()
        archived = self.index.read_bytes()
        self.index.write_bytes(archived.replace(b"# Changes\n\n", b"# Changes\n\n> New index.\n\n"))
        head = self.commit()
        with self.assertRaisesRegex(ValueError, "is an index"):
            validate(self.base, head)
        self.assertTrue(validate(self.base, head, allow_index_edit=True))
        self.index.write_bytes(self.index.read_bytes().replace(b"Original", b"Altered"))
        with self.assertRaisesRegex(ValueError, "byte-identical"):
            validate(self.base, self.commit(), allow_index_edit=True)

    def test_requires_note_and_rejects_nonregular_note(self):
        Path("other.txt").write_text("unrelated", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate(self.base, self.commit())
        Path("Claude/log/2026-12-01-link.md").symlink_to("../README.md")
        with self.assertRaisesRegex(ValueError, "regular Markdown"):
            validate(self.base, self.commit())


if __name__ == "__main__":
    unittest.main()
