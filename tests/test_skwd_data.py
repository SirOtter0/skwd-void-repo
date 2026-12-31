"""Tests for the user data helper. They run in a private /proc view with invented homes."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("skwd_data", Path(__file__).parents[1] / "scripts/skwd-data.py")
data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data)


class UserData(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.out = self.root / "out"
        self.out.mkdir()
        self.environment = {"HOME": str(self.home)}
        for name, value in (("stop", lambda: None), ("session_environment", lambda: self.environment),
                            ("print", lambda *a: None)):
            patch = mock.patch.object(data, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, path, content):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def saved(self):
        data.backup(self.out)
        return max(self.out.iterdir(), key=lambda path: path.stat().st_mtime_ns)

    def test_custom_directories_return_to_their_place(self):
        cache, state, config = self.root / "fast/cache", self.root / "state", self.root / "conf"
        self.environment |= {"SKWD_WALL_V2_CONFIG": str(config), "SKWD_WALL_V2_STATE": str(state),
                             "XDG_DATA_HOME": str(self.root / "share")}
        self.write(config / "config.json", json.dumps({"paths": {"cache": str(cache)}}))
        self.write(cache / "history.json", "[1]")
        self.write(self.home / ".cache/skwd-wall-v2/thumbs/a", "thumb")
        self.write(self.root / "share/skwd-wall-v2/wall.sqlite", "db4")
        archive = self.saved()
        self.write(state / "history.json", "[2]")
        self.write(self.root / "share/skwd-wall-v2/wall.sqlite", "db5")
        (cache / "history.json").unlink()
        data.restore(archive)
        self.assertEqual((cache / "history.json").read_text(), "[1]")
        self.assertEqual((self.root / "share/skwd-wall-v2/wall.sqlite").read_text(), "db4")
        self.assertEqual((self.home / ".cache/skwd-wall-v2/thumbs/a").read_text(), "thumb")
        self.assertFalse(state.exists(), "newer state must not outlive the restore")
        kept = [path for path in self.root.iterdir() if path.name.startswith("state.before-restore-")]
        self.assertEqual((kept[0] / "history.json").read_text(), "[2]")

    def test_settings_behind_a_link(self):
        real = self.write(self.home / "dotfiles/skwd.json", '{"old": 1}')
        link = self.home / ".config/skwd-wall-v2/config.json"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        archive = self.saved()
        real.write_text('{"new": 1}')
        data.restore(archive)
        self.assertEqual(real.read_text(), '{"old": 1}')
        self.assertTrue(link.is_symlink())

    def test_unreadable_file_stops_the_backup(self):
        secret = self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        broken = self.write(secret.with_name("other"), "x")
        broken.chmod(0)
        with self.assertRaises(PermissionError):
            data.backup(self.out)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_damaged_archive_changes_nothing(self):
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        archive = self.saved()
        archive.write_bytes(archive.read_bytes()[:-40])
        settings.write_text('{"now": 1}')
        with self.assertRaises((EOFError, data.Failure, OSError, data.tarfile.TarError)):
            data.restore(archive)
        self.assertEqual(settings.read_text(), '{"now": 1}')

    def test_backups_never_replace_each_other(self):
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        data.backup(self.out)
        data.backup(self.out)
        self.assertEqual(len(list(self.out.iterdir())), 2)
        self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in self.out.iterdir()))

    def test_home_is_never_a_root(self):
        self.environment["SKWD_WALL_V2_CACHE"] = str(self.home)
        with self.assertRaises(data.Failure):
            data.backup(self.out)

    def test_nothing_to_save(self):
        with self.assertRaises(data.Failure):
            data.backup(self.out)


if __name__ == "__main__":
    unittest.main()
