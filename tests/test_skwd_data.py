"""Tests for the user data helper, with invented homes and stand-ins for Skwd's programs."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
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
        for patch in (mock.patch.dict(os.environ, {"HOME": str(self.home), "PATH": os.defpath}, clear=True),):
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in (("stop", lambda: None), ("still_stopped", lambda: None),
                            ("daemon_environments", lambda: [self.environment]), ("print", lambda *a: None)):
            patch = mock.patch.object(data, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, path, content):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def saved(self, *mine):
        data.backup(self.out, mine)
        return max(self.out.iterdir(), key=lambda path: path.stat().st_mtime_ns)

    def test_custom_directories_return_to_their_place(self):
        cache, state, config = self.root / "fast/cache", self.root / "state", self.root / "conf"
        self.environment |= {"SKWD_WALL_V2_CONFIG": str(config), "SKWD_WALL_V2_STATE": str(state),
                             "XDG_DATA_HOME": str(self.root / "share")}
        self.write(config / "config.json", json.dumps({"paths": {"cache": str(cache)}}))
        self.write(cache / "history.json", "[1]")
        self.write(self.home / ".cache/skwd-wall-v2/thumbs/a", "thumb")
        self.write(self.root / "share/skwd-wall-v2/wall.sqlite", "db4")
        archive = self.saved(config, state, cache)
        self.write(state / "history.json", "[2]")
        self.write(self.root / "share/skwd-wall-v2/wall.sqlite", "db5")
        (cache / "history.json").unlink()
        data.restore(archive, [config, state, cache])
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

    def test_restore_ignores_the_present_shell(self):
        """After a rollback no daemon runs, and a console may not know the session's directories."""
        custom = self.root / "conf"
        self.environment["SKWD_WALL_V2_CONFIG"] = str(custom)
        self.write(custom / "config.json", '{"old": 1}')
        archive = self.saved(custom)
        other = self.write(self.home / ".config/skwd-wall-v2/config.json", "not in the backup")
        self.environment = {"HOME": "/nonexistent"}
        self.write(custom / "config.json", '{"new": 1}')
        data.restore(archive, [custom])
        self.assertEqual((custom / "config.json").read_text(), '{"old": 1}')
        self.assertEqual(other.read_text(), "not in the backup")

    def test_unused_cache_setting_is_left_alone(self):
        shared = self.root / "shared"
        self.write(shared / "file", "someone else's")
        self.environment["SKWD_WALL_V2_CACHE"] = str(self.root / "cache")
        self.write(self.root / "cache/history.json", "[1]")
        self.write(self.home / ".config/skwd-wall-v2/config.json", json.dumps({"paths": {"cache": str(shared)}}))
        data.restore(self.saved(self.root / "cache"), [self.root / "cache"])
        self.assertEqual((shared / "file").read_text(), "someone else's")

    def test_linked_directory(self):
        first, second = self.root / "profile-a", self.root / "profile-b"
        self.write(first / "config.json", '{"a": 1}')
        self.write(second / "config.json", '{"b": 1}')
        link = self.home / ".config/skwd-wall-v2"
        link.parent.mkdir()
        link.symlink_to(first)
        archive = self.saved(first)
        self.write(first / "config.json", '{"changed": 1}')
        data.restore(archive, [first, second])
        self.assertEqual((link / "config.json").read_text(), '{"a": 1}')
        link.unlink()
        link.symlink_to(second)
        with self.assertRaises(data.Failure):
            data.restore(archive, [first, second])
        self.assertEqual((link / "config.json").read_text(), '{"b": 1}')

    def test_linked_database_is_refused(self):
        real = self.write(self.root / "elsewhere/wall.sqlite", "db")
        link = self.home / ".local/share/skwd-wall-v2/wall.sqlite"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        with self.assertRaises(data.Failure):
            data.backup(self.out)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_other_links_keep_their_target(self):
        outside = self.write(self.root / "notes", "before")
        self.write(self.home / ".cache/skwd-wall-v2/a", "a")
        (self.home / ".cache/skwd-wall-v2/link").symlink_to(outside)
        archive = self.saved()
        outside.write_text("after")
        data.restore(archive)
        self.assertEqual(outside.read_text(), "after")

    def test_unreachable_directory_stops_the_backup(self):
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        locked = self.root / "locked"
        self.write(locked / "state/history.json", "[]")
        self.environment["SKWD_WALL_V2_STATE"] = str(locked / "state")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        with self.assertRaises(PermissionError):
            data.backup(self.out)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_failed_restore_puts_everything_back(self):
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", '{"old": 1}')
        real = self.write(self.home / "dotfiles/skwd.json", '{"old": 1}')
        settings.unlink()
        settings.symlink_to(real)
        self.write(self.home / ".cache/skwd-wall-v2/history.json", "[1]")
        archive = self.saved()
        real.write_text('{"new": 1}')
        self.write(self.home / ".cache/skwd-wall-v2/history.json", "[2]")
        before = sorted(map(str, self.root.rglob("*")))
        rename, calls = Path.rename, []

        def flaky(path, target):
            calls.append(path)
            if len(calls) == failing:
                raise OSError("disk trouble")
            return rename(path, target)

        for failing in range(1, 7):
            calls.clear()
            with mock.patch.object(Path, "rename", flaky), self.assertRaises(OSError):
                data.restore(archive)
            self.assertEqual(sorted(map(str, self.root.rglob("*"))), before, failing)
            self.assertEqual(real.read_text(), '{"new": 1}')
            self.assertEqual((self.home / ".cache/skwd-wall-v2/history.json").read_text(), "[2]")

    def test_scene_settings(self):
        scene = self.write(self.home / ".local/state/skwd-paper/scene-storage/x/global.json", "{}")
        archive = self.saved()
        scene.write_text('{"new": 1}')
        data.restore(archive)
        self.assertEqual(scene.read_text(), "{}")

    def test_two_different_daemons(self):
        other = {"HOME": str(self.home), "XDG_CACHE_HOME": str(self.root / "other")}
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        with mock.patch.object(data, "daemon_environments", lambda: [self.environment, other]):
            with self.assertRaises(data.Failure):
                data.backup(self.out)

    def test_absent_directory_that_became_a_link(self):
        """It must not hide the saved directory that it now leads to."""
        cache = self.home / ".cache/skwd-wall-v2"
        self.write(cache / "history.json", "[1]")
        archive = self.saved()
        state = self.home / ".local/state/skwd-wall-v2"
        state.parent.mkdir(parents=True)
        for target in (cache, self.root / "unrelated"):
            self.write(target / "history.json", "[2]")
            state.symlink_to(target)
            with self.assertRaises(data.Failure):
                data.restore(archive)
            self.assertEqual((target / "history.json").read_text(), "[2]")
            state.unlink()
        data.restore(archive)
        self.assertEqual((cache / "history.json").read_text(), "[1]")

    def test_two_names_of_one_directory(self):
        """The second name is not a root of its own, but it must not change either."""
        cache, state = self.home / ".cache/skwd-wall-v2", self.home / ".local/state/skwd-wall-v2"
        self.write(cache / "history.json", "[1]")
        state.parent.mkdir(parents=True)
        state.symlink_to(cache)
        archive = self.saved()
        state.unlink()
        self.write(state / "history.json", "[2]")
        with self.assertRaises(data.Failure):
            data.restore(archive)
        self.assertEqual((state / "history.json").read_text(), "[2]")

    def test_parent_of_a_link(self):
        """Skwd reaches disk/cache through this path, not home/cache."""
        (self.root / "disk/profile").mkdir(parents=True)
        (self.home / "fast").symlink_to(self.root / "disk/profile")
        self.environment["SKWD_WALL_V2_CACHE"] = str(self.home / "fast/../cache")
        with self.assertRaises(data.Failure):
            data.backup(self.out, [self.root / "disk/cache"])
        used = self.write(self.root / "disk/cache/history.json", "[1]")
        other = self.write(self.home / "cache/history.json", "other")
        archive = self.saved(self.root / "disk/cache")
        used.write_text("[2]")
        data.restore(archive, [self.root / "disk/cache"])
        self.assertEqual((used.read_text(), other.read_text()), ("[1]", "other"))

    def test_only_the_settings_file_of_skwd(self):
        """A project in the cache can hold a link of the same name."""
        outside = self.write(self.root / "other/config.json", "before")
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        link = self.home / ".cache/skwd-wall-v2/project/config.json"
        link.parent.mkdir(parents=True)
        link.symlink_to(outside)
        archive = self.saved()
        outside.write_text("after")
        data.restore(archive)
        self.assertEqual(outside.read_text(), "after")

    def test_settings_link_through_a_moved_directory(self):
        first, second = self.write(self.root / "a/skwd.json", "a1"), self.write(self.root / "b/skwd.json", "b1")
        (self.root / "dotfiles").symlink_to(self.root / "a")
        link = self.home / ".config/skwd-wall-v2/config.json"
        link.parent.mkdir(parents=True)
        first.write_text('{"a": 1}')
        link.symlink_to(self.root / "dotfiles/skwd.json")
        archive = self.saved()
        first.write_text("a2")
        (self.root / "dotfiles").unlink()
        (self.root / "dotfiles").symlink_to(self.root / "b")
        before = sorted(map(str, self.root.rglob("*")))
        with self.assertRaises(data.Failure):
            data.restore(archive)
        self.assertEqual((first.read_text(), second.read_text()), ("a2", "b1"))
        self.assertEqual(sorted(map(str, self.root.rglob("*"))), before)

    def test_settings_link_without_target(self):
        link = self.home / ".config/skwd-wall-v2/config.json"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.root / "nowhere")
        with self.assertRaises(data.Failure):
            data.backup(self.out)

    def test_without_a_daemon(self):
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        with mock.patch.object(data, "daemon_environments", lambda: []), \
                mock.patch.dict(os.environ, self.environment, clear=True):
            with self.assertRaises(data.Failure):
                data.backup(self.out)
            self.assertEqual(list(self.out.iterdir()), [])
            data.backup(self.out, this_shell=True)
        settings.write_text('{"new": 1}')
        data.restore(next(self.out.iterdir()))
        self.assertEqual(settings.read_text(), "{}")

    def test_file_in_the_way_stops_the_backup(self):
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        self.write(self.home / ".local/state", "a file")
        with self.assertRaises(OSError):
            data.backup(self.out)

    def test_link_that_the_system_cannot_follow(self):
        """Python alone would say that it leads to the photos."""
        photo = self.write(self.root / "p/photos/one", "mine")
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        state = self.home / ".local/state/skwd-wall-v2"
        state.parent.mkdir(parents=True)
        state.symlink_to(self.root / "p/missing/../photos")
        with self.assertRaises(data.Failure):
            data.backup(self.out)
        self.assertEqual(list(self.out.iterdir()), [])
        state.unlink()
        archive = self.saved()
        state.symlink_to(self.root / "p/missing/../photos")
        with self.assertRaises(data.Failure):
            data.restore(archive)
        self.assertEqual(photo.read_text(), "mine")

    def test_settings_link_back_into_skwd(self):
        """It passes through an outside link that later leads to someone else's settings."""
        cache, hop = self.home / ".cache/skwd-wall-v2", self.root / "hop"
        self.write(cache / "profile/skwd.json", "{}")
        self.write(self.root / "other/skwd.json", "foreign")
        hop.symlink_to(cache / "profile")
        link = self.home / ".config/skwd-wall-v2/config.json"
        link.parent.mkdir(parents=True)
        link.symlink_to(hop / "skwd.json")
        archive = self.saved()
        hop.unlink()
        hop.symlink_to(self.root / "other")
        before = sorted(map(str, self.root.rglob("*")))
        with self.assertRaises(data.Failure):
            data.restore(archive)
        self.assertEqual(sorted(map(str, self.root.rglob("*"))), before)
        hop.unlink()
        hop.symlink_to(cache / "profile")
        (cache / "profile/skwd.json").write_text("new")
        with mock.patch.object(data.time, "strftime", lambda form: ".before-restore-later"):
            data.restore(archive)
        self.assertEqual(link.read_text(), "{}")

    def test_settings_saved_while_closing(self):
        """Wall saves when it closes. The cache it names then is the one that Skwd will use."""
        first, second = self.root / "first", self.root / "second"
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", json.dumps({"paths": {"cache": str(first)}}))
        self.write(first / "history.json", "[1]")
        used = self.write(second / "history.json", "[2]")

        def stop():
            settings.write_text(json.dumps({"paths": {"cache": str(second)}}))

        with mock.patch.object(data, "stop", stop):
            archive = self.saved(first, second)
        used.write_text("[3]")
        data.restore(archive, [second])
        self.assertEqual(used.read_text(), "[2]")

    def test_archive_link_that_the_system_cannot_follow(self):
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        other = self.saved().rename(self.root / "saved.tar.gz")
        settings.write_text('{"now": 1}')
        latest = self.root / "latest"
        latest.symlink_to(f"usb/../{other.name}")
        with self.assertRaises(OSError):
            data.restore(latest)
        self.assertEqual(settings.read_text(), '{"now": 1}')

    def test_settings_of_another_shape(self):
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        for text in ("[]", '{"paths": 3}', '{"paths": {"cache": 5}}', '{"paths": {"cache": null}}'):
            settings.write_text(text)
            data.backup(self.out)

    def test_directory_shared_with_other_programs(self):
        """A restore replaces whole directories, so each one must belong to Skwd alone."""
        self.write(self.home / ".config/user-dirs.dirs", 'XDG_PICTURES_DIR="$HOME/Im\u00e1genes"\n# x\nXDG_MUSIC_DIR="$HOME/"\n'
                   'XDG_VIDEOS_DIR = "$HOME/Art\\$2027"\n')
        link = self.root / "link"
        link.symlink_to(self.home / ".config")
        for name, path in (("SKWD_WALL_V2_CONFIG", self.home / ".config"), ("SKWD_WALL_V2_CONFIG", link),
                           ("SKWD_WALL_V2_STATE", self.home / ".local/state"), ("SKWD_WALL_V2_CACHE", self.home / ".local"),
                           ("SKWD_WALL_V2_CACHE", self.home / "Im\u00e1genes"), ("SKWD_WALL_V2_CACHE", self.home / "Art$2027"),
                           ("SKWD_WALL_V2_CACHE", self.home / "Documents"), ("SKWD_WALL_V2_CACHE", self.root / "xdg"),
                           ("SKWD_WALL_V2_CACHE", self.home / "Pictures/Wallpapers"), ("SKWD_WALL_V2_CACHE", "/var/tmp")):
            with self.subTest(name=name, path=path):
                environment = {"HOME": str(self.home), "XDG_DATA_HOME": str(self.root / "xdg"), name: str(path)}
                with self.assertRaisesRegex(data.Failure, "other programs|wallpaper folder"):
                    data.directories(environment)

    def test_cache_that_holds_wallpapers(self):
        settings = self.home / ".config/skwd-wall-v2/config.json"
        for paths, library in (({"cache": "~/w"}, {"folders": ["~/w/mine"]}), ({"cache": "~/w", "wallpaper": "~/w"}, {}),
                               ({"cache": "~/w", "videoWallpaper": "~/w/v"}, {}), ({"cache": "~/w", "steamWorkshop": "~/w"}, {}),
                               ({"cache": "~/w"}, {"folders": ["w"]}), ({"cache": "~/w"}, {"folders": ["~/gone/../w"]})):
            with self.subTest(paths=paths, library=library):
                self.write(settings, json.dumps({"paths": paths, "library": library}))
                with self.assertRaisesRegex(data.Failure, "wallpaper folder"):
                    data.backup(self.out, [self.home / "w"])  # Not even then.
        self.write(settings, json.dumps({"paths": {"cache": "~/w/cache", "wallpaper": "~/w"}, "library": {"folders": [3, ""]}}))
        data.backup(self.out, [self.home / "w/cache"])  # A directory of its own inside a wallpaper folder is fine.

    def test_directory_with_another_name(self):
        """Only the owner knows what it holds, so nothing happens until they say that only Skwd uses it."""
        cache = self.home / "Trips"
        self.write(cache / "beach.jpg", "a photograph")
        self.write(self.home / ".config/skwd-wall-v2/config.json", json.dumps({"paths": {"cache": "~/Trips"}}))
        stopped = mock.Mock()
        with mock.patch.object(data, "stop", stopped), self.assertRaisesRegex(data.Failure, f"--mine {cache}"):
            data.backup(self.out)
        stopped.assert_not_called()  # Skwd must still run for the second attempt.
        self.assertEqual(list(self.out.iterdir()), [])
        archive = self.saved(cache)
        with mock.patch.object(data, "stop", stopped), self.assertRaisesRegex(data.Failure, f"--mine {cache}"):
            data.restore(archive)
        stopped.assert_not_called()
        data.restore(archive, [cache])

    def test_directory_that_got_another_use(self):
        settings, media = self.home / ".config/skwd-wall-v2/config.json", self.home / "Media"
        self.write(settings, json.dumps({"paths": {"cache": "~/Media"}}))
        self.write(media / "history.json", "[1]")
        archive = self.saved(media)
        (media / "history.json").unlink()
        new = self.write(media / "new.jpg", "a wallpaper")
        for content in ({"library": {"folders": ["~/Media"]}}, {"paths": {"wallpaper": "Media"}}):
            self.write(settings, json.dumps(content))
            with self.subTest(content=content), self.assertRaisesRegex(data.Failure, "wallpaper folder"):
                data.restore(archive, [media])
            self.assertEqual((new.read_text(), json.loads(settings.read_text())), ("a wallpaper", content))

    def test_absent_directory_that_got_another_use(self):
        pictures = self.home / "Fotos"
        self.write(self.home / ".config/skwd-wall-v2/config.json", json.dumps({"paths": {"cache": "~/Fotos"}}))
        archive = self.saved(pictures)
        new = self.write(pictures / "new.jpg", "a photograph")
        self.write(self.home / ".config/user-dirs.dirs", 'XDG_PICTURES_DIR="$HOME/Fotos"\n')
        with self.assertRaisesRegex(data.Failure, "other programs"):
            data.restore(archive, [pictures])
        self.assertEqual(new.read_text(), "a photograph")

    def test_linked_settings_file_that_became_a_directory(self):
        link, real = self.home / ".config/skwd-wall-v2/config.json", self.home / "dotfiles/wall"
        self.write(real, '{"old": 1}')
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        archive = self.saved()
        real.unlink()
        photo = self.write(real / "images/new.jpg", "a wallpaper")
        link.unlink()
        link.symlink_to(self.write(real / "config.json", json.dumps({"library": {"folders": [str(real / "images")]}})))
        number, stopped = real.stat().st_ino, mock.Mock()
        with mock.patch.object(data, "stop", stopped), self.assertRaisesRegex(data.Failure, "was a file"):
            data.restore(archive)
        stopped.assert_not_called()
        self.assertEqual((real.stat().st_ino, photo.read_text()), (number, "a wallpaper"))

    def test_directory_that_became_a_file(self):
        cache = self.home / ".cache/skwd-wall-v2"
        self.write(cache / "history.json", "[1]")
        archive = self.saved()
        shutil.rmtree(cache)
        cache.write_text("something else")
        with self.assertRaisesRegex(data.Failure, "was a directory"):
            data.restore(archive)
        self.assertEqual(cache.read_text(), "something else")

    def test_undone_restore_leaves_no_empty_directories(self):
        cache = self.home / "deep/er/skwd-wall-v2"
        self.environment["SKWD_WALL_V2_CACHE"] = str(cache)
        self.write(cache / "history.json", "[1]")
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        archive = self.saved()
        shutil.rmtree(self.home / "deep")
        with mock.patch.object(data, "still_stopped", side_effect=data.Failure("Skwd started")), self.assertRaises(data.Failure):
            data.restore(archive)
        self.assertEqual(sorted(path.name for path in self.home.iterdir()), [".config"])
        data.restore(archive)
        self.assertEqual((cache / "history.json").read_text(), "[1]")

    def test_damaged_settings(self):
        settings = self.write(self.home / ".config/skwd-wall-v2/config.json", '{"good": 1}')
        good = self.saved()
        settings.write_text('{"paths": {"cac')
        with self.assertRaisesRegex(data.Failure, "damaged"):
            data.backup(self.out)
        self.environment["SKWD_WALL_V2_CACHE"] = str(self.root / "skwd-wall-v2")
        data.restore(self.saved())  # The variable tells where the cache is.
        self.assertEqual(settings.read_text(), '{"paths": {"cac')
        time.sleep(1.1)  # Restores are named by the second.
        data.restore(good)
        self.assertEqual(settings.read_text(), '{"good": 1}')

    def test_locale_without_utf8(self):
        settings = self.home / ".config/skwd-wall-v2/config.json"
        self.write(settings, json.dumps({"paths": {"cache": "~/Im\u00e1genes"}}, ensure_ascii=False))
        self.write(self.home / ".config/user-dirs.dirs", 'XDG_PICTURES_DIR="$HOME/Im\u00e1genes"\n')
        # Only asks for the directories. A test must never run the real commands: they close the owner's own Skwd.
        code = "import os, runpy, sys; runpy.run_path(sys.argv[1], run_name='helper')['directories'](dict(os.environ))"
        result = subprocess.run([sys.executable, "-c", code, data.__file__], capture_output=True,
                                env={"HOME": str(self.home), "LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"})
        self.assertIn(b"also used by other programs", result.stderr)

    def test_empty_variable(self):
        """Deck then keeps its catalogue in the directory where it was started."""
        self.write(self.home / ".config/skwd-wall-v2/config.json", "{}")
        for name in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "HOME"):
            with mock.patch.dict(self.environment, {name: ""}), self.assertRaises(data.Failure):
                data.backup(self.out)

    def test_nothing_to_save(self):
        with self.assertRaises(data.Failure):
            data.backup(self.out)


class Processes(unittest.TestCase):
    """Real processes under Skwd's names, in a private process namespace so that a real Skwd is never touched."""

    @unittest.skipUnless(shutil.which("bwrap") and subprocess.run(
        ["bwrap", "--unshare-all", "--ro-bind", "/", "/", "--proc", "/proc", "true"], capture_output=True).returncode == 0,
        "needs Bubblewrap and permission to use it")
    def test_stop_and_daemon_choice(self):
        script = Path(__file__).with_name("skwd-data-processes.py")
        result = subprocess.run(
            ["bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
             "--tmpfs", "/tmp", "--clearenv", "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/tmp",
             sys.executable, str(script), str(Path(data.__file__))], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class Random(unittest.TestCase):
    def test_random_layouts(self):
        script = Path(__file__).with_name("skwd-data-random.py")
        result = subprocess.run([sys.executable, str(script), str(Path(data.__file__)), "0", "500"],
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("'restored'", result.stdout)


if __name__ == "__main__":
    unittest.main()
