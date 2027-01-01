#!/usr/bin/env python3
"""Stop Skwd, back up its user data, or put a backup back.

  skwd-data.py stop                 close every Skwd program of this user
  skwd-data.py backup [DIRECTORY]   stop, then write and verify a new archive (default: your home)
  skwd-data.py restore ARCHIVE      stop, move the present data aside, then restore every directory

Run it as your desktop user, not as root. Run "backup" while Skwd is running, because the running daemon tells
which directories it uses. If Skwd cannot run, add --this-shell to use the directories that this shell's
environment gives, after checking the list. A restore uses the directories recorded in the archive.
Both commands refuse a directory that other programs are known to use. One without Skwd's name needs --mine DIRECTORY.
Nothing is deleted: a restore renames the present data. The archive does not hold wallpaper folders, Lens and
drawing models, or files outside Skwd's directories, except a linked config.json.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import sys
import tarfile
import tempfile
import time

PICKERS = {"skwd-wall-v2", "skwd-lens"}
PROGRAMS = PICKERS | {"skwd-walld", "skwd-helm", "skwd-paper-v2", "skwd-wall-still", "skwd-wall-vk",
                      "skwd-wall-scan", "skwd-wall-effects", "skwd-wall-draw"}
SERVING = {"--wait-for-session", "--debug"}  # Any other argument makes skwd-walld a client or a worker.
MANIFEST = "skwd-backup.json"
SCHEMA = 3
NAME = "skwd-wall-v2"
QUIET = 6  # Seconds without any Skwd program. Longer than the restart delay of a usual supervisor.


class Failure(Exception):
    pass


def running():
    """Every Skwd program of this user, as {(process, start time): name}."""
    found = {}
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and entry.stat().st_uid == os.getuid():
                program = os.path.basename(os.readlink(entry / "exe").removesuffix(" (deleted)"))
                fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
                if program in PROGRAMS and fields[0] != "Z":
                    found[int(entry.name), fields[19]] = program
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return found


def daemon_environments():
    for (pid, _), program in running().items():
        if program != "skwd-walld":
            continue
        try:
            arguments = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[1:-1]
            pairs = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError):
            continue
        if {os.fsdecode(argument) for argument in arguments} <= SERVING:
            yield dict(os.fsdecode(pair).split("=", 1) for pair in pairs if b"=" in pair)


def session_environment(this_shell):
    found = list(daemon_environments())
    if any(directories(environment) != directories(found[0]) for environment in found):
        raise Failure("Several Skwd daemons use different directories. Close all but the one to back up.")
    if found:
        print("Using the directories of the running daemon.")
        return found[0]
    environment = dict(os.environ)
    roots = directories(environment)
    print("Skwd is not running. This shell's environment gives these directories:")
    for path, name in roots.items():
        print(f"  {name}: {path}{'' if kind(path) else ' (does not exist)'}")
    if not this_shell:
        raise Failure("Nothing was saved, because your session may use other directories. Start Skwd and run this "
                      "again. If Skwd cannot run and the list is right, add --this-shell.")
    return environment


def stop():
    """Ask each program once: a second signal would interrupt Wall while it saves its settings."""
    asked, quiet = set(), None
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        programs = running()
        if programs:
            quiet = None
            pickers = {key for key, program in programs.items() if program in PICKERS}
            for key in (pickers or set(programs)) - asked:  # Wall saves before its daemon goes.
                asked.add(key)
                try:
                    os.kill(key[0], signal.SIGTERM)
                except ProcessLookupError:
                    pass
        elif quiet is None:
            quiet = time.monotonic()
        elif time.monotonic() - quiet >= QUIET:
            print("Skwd is stopped.")
            return
        time.sleep(0.2)
    raise Failure(f"Still running: {', '.join(sorted(set(running().values()))) or 'a program that keeps restarting'}. "
                  "Stop whatever starts Skwd in your session, or log out, and try again.")


def still_stopped():
    if programs := running():
        raise Failure(f"Something started {', '.join(sorted(set(programs.values())))} again. Stop whatever starts Skwd "
                      "in your session and try again.")


def kind(path, follow=True):
    """The file type, or None only when nothing is there. Any other error stops the program."""
    try:
        return stat.S_IFMT(os.stat(path, follow_symlinks=follow).st_mode)
    except FileNotFoundError:
        return None


def real(path):
    """Where the system goes for this path, even if its last directories do not exist yet.

    Python would also answer for a path that the system cannot follow, and then name a different place."""
    here, rest = Path(path), []
    while kind(here) is None:
        if kind(here, follow=False):
            raise Failure(f"{here} is a link that leads nowhere. Remove or correct it first.")
        if here.name == "..":
            raise Failure(f"{path} passes through a directory that does not exist, so its place is uncertain.")
        rest.append(here.name)
        here = here.parent
    return here.resolve(strict=True).joinpath(*reversed(rest))


class Roots(dict):
    """{path as Skwd uses it: what it is}, without those that are part of another one.

    "places" also has the real directory behind every path, and "settings" the real path of the settings file."""


def native(text):
    """A path from a UTF-8 file, as the system calls of this locale need it."""
    return os.fsdecode(text.encode("utf-8", "surrogateescape"))


def shared(environment, home, settings):
    """{real directory: why it cannot be Skwd's alone}, as far as this session's settings tell."""
    others, holds = "is also used by other programs", "holds a wallpaper folder"
    found = {name: others for name in ("/tmp", "/var/tmp", f"{home}/.local")}
    found |= {f"{home}/{name}": others for name in ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Public",
                                                  "Templates", "Videos")}
    for variable, default in (("XDG_CONFIG_HOME", ".config"), ("XDG_CACHE_HOME", ".cache"),
                              ("XDG_DATA_HOME", ".local/share"), ("XDG_STATE_HOME", ".local/state")):
        found[f"{home}/{default}"] = others
        found[environment.get(variable) or f"{home}/{default}"] = others
    found[environment.get("XDG_RUNTIME_DIR") or "/tmp"] = others
    pictures = f"{home}/Pictures"
    with contextlib.suppress(OSError):
        listing = Path(environment.get("XDG_CONFIG_HOME") or f"{home}/.config", "user-dirs.dirs").read_bytes()
        for name, path in re.findall(r'^\s*XDG_(\w+)_DIR\s*=\s*"((?:[^"\\]|\\.)*)"', os.fsdecode(listing), re.MULTILINE):
            base, path = (home, path[5:]) if path.startswith("$HOME") else ("", path)
            path = base + re.sub(r"\\(.)", r"\1", path)
            found[path] = others
            pictures = path if name == "PICTURES" else pictures

    def section(name):
        return settings[name] if isinstance(settings.get(name), dict) else {}

    library = section("library").get("folders")
    for folder in (*(section("paths").get(name) for name in ("wallpaper", "videoWallpaper", "steamWorkshop")),
                   f"{home}/Pictures/Wallpapers", f"{pictures}/Wallpapers", *(library if isinstance(library, list) else ())):
        if isinstance(folder, str) and folder.strip():
            folder = native(folder)
            folder = home + folder[1:] if folder == "~" or folder.startswith("~/") else os.path.join(home, folder)
            found[folder] = found[os.path.normpath(folder)] = holds  # Deck removes ".." from the text itself.
    places = {}
    for path, reason in found.items():
        # A folder that is not reachable now, such as one on a network, cannot be compared.
        with contextlib.suppress(OSError, ValueError, Failure):
            if path.startswith("/"):
                places[real(path)] = reason
    return places


def refuse_shared(places, foreign):
    for place in places:
        for other, reason in foreign.items():
            if place == other or place in other.parents:
                raise Failure(f"{place} {reason}: {other}. A restore would replace all of it, so this is not done. "
                              "Give Skwd a directory of its own, or copy its files by hand.")


def refuse_unnamed(places, mine):
    """Only the owner knows what else is in a directory that does not have Skwd's name."""
    known = {real(Path(path).absolute()) for path in mine}
    unsure = [place for place in places if place not in known and place.name != NAME
              and place.parts[-2:] != ("skwd-paper", "scene-storage")]
    if unsure:
        raise Failure("These directories do not have Skwd's name, so they may hold other things too:\n"
                      + "".join(f"  {place}\n" for place in unsure)
                      + "A restore replaces all of each one. If only Skwd uses them, run this again with:\n  "
                      + " ".join(f"--mine {shlex.quote(str(place))}" for place in unsure))


def read_settings(path):
    """The settings, {} if there are none, or None if they are damaged."""
    if not kind(path):
        return {}
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return content if isinstance(content, dict) else {}


def directories(environment):
    """The directories of Skwd, by the same rules as Skwd 1.0.0beta29 and 1.0.1."""
    for name in ("HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        if environment.get(name) == "":
            raise Failure(f"{name} is set but empty, and then Skwd may use the directory where it was started. "
                          "Start Skwd without that variable.")
    home = environment.get("HOME") or "/"

    def base(variable, default):
        return environment.get(variable) or f"{home}/{default}"

    state = environment.get("XDG_STATE_HOME") or ""
    paper_state = f"{state or home + '/.local/state'}/skwd-paper/scene-storage"
    if not state.startswith("/"):
        state = f"{home}/.local/state"
    config = environment.get("SKWD_WALL_V2_CONFIG") or f"{base('XDG_CONFIG_HOME', '.config')}/{NAME}"
    default_cache = f"{base('XDG_CACHE_HOME', '.cache')}/{NAME}"
    cache = environment.get("SKWD_WALL_V2_CACHE")
    settings = Path(config, "config.json")
    content = read_settings(settings)
    if content is None:
        if not cache:
            raise Failure(f"{settings} is damaged, so the cache that it names is unknown. Repair it, or rename it in the same "
                          "directory: the backup will still hold it.")
        content = {}
    if not cache:  # The variable wins over the setting.
        chosen = content.get("paths")
        cache = chosen.get("cache") if isinstance(chosen, dict) else None
        if not isinstance(cache, str):
            cache = None
        cache = cache and native(cache)
        if cache and (cache == "~" or cache.startswith("~/")):
            cache = home + cache[1:]
    found = {
        "settings": config,
        "cache": cache or default_cache,
        "default cache": default_cache,
        "data": f"{base('XDG_DATA_HOME', '.local/share')}/{NAME}",
        "state": environment.get("SKWD_WALL_V2_STATE") or f"{state}/{NAME}",
        "scene settings": paper_state,
    }
    roots, seen = Roots(), {}
    roots.places = {}
    for name, path in found.items():
        path = Path(path)  # Not normalized: after a link, ".." is not the directory that the text suggests.
        if not path.is_absolute():
            raise Failure(f"The {name} directory is not an absolute path: {path}")
        place = real(path)
        if place == real(home) or place in real(home).parents:
            raise Failure(f"The {name} directory contains your whole home: {path}")
        if kind(path) not in (None, stat.S_IFDIR):
            raise Failure(f"The {name} path is not a directory: {path}")
        roots.places[str(path)] = str(place)
        if place not in seen:
            seen[place] = path
            roots[path] = name
    for place, path in seen.items():
        if any(other in place.parents for other in seen):
            del roots[path]  # Already part of the outer directory.
    roots.settings = real(config) / "config.json"
    refuse_shared(seen, shared(environment, home, content))
    return roots


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def fail(error):
    raise error


def backup(destination, mine=(), this_shell=False):
    destination = Path(destination).resolve(strict=True)
    environment = session_environment(this_shell)
    refuse_unnamed(map(real, directories(environment)), mine)
    stop()
    roots = directories(environment)  # Only now: Wall saves its settings when it closes, and they name the cache.
    refuse_unnamed(map(real, roots), mine)
    present = [path for path in roots if kind(path)]
    insides = [real(path) for path in present]

    def inside(place):
        return any(root in place.parents for root in insides)

    if not present:
        raise Failure("No Skwd data found in: " + ", ".join(map(str, roots)))
    if any(root in (destination, *destination.parents) for root in insides):
        raise Failure("Choose a destination outside Skwd's own directories")
    manifest = {"schema": SCHEMA, "roots": [], "absent": [str(path) for path in roots if path not in present],
                "places": roots.places, "links": {}, "linked": None, "files": {}}
    settings = real(roots.settings)
    manifest["links"][str(roots.settings)] = str(settings)
    if kind(settings) not in (None, stat.S_IFREG):
        raise Failure(f"The settings file is not a file: {roots.settings}")
    if settings != roots.settings and not inside(settings):
        manifest["linked"] = {"real": str(settings), "member": "linked"}
    descriptor, name = tempfile.mkstemp(".tar.gz", time.strftime("skwd-backup-%Y%m%d-%H%M%S-"), destination)
    archive = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream, tarfile.open(fileobj=stream, mode="w:gz", compresslevel=1) as tar:

            def add(path, member):
                with path.open("rb") as content:
                    manifest["files"][member] = digest(content)
                tar.add(path, member, recursive=False)

            for number, (root, place) in enumerate(zip(present, insides)):
                manifest["roots"].append({"path": str(root), "real": str(place), "name": roots[root],
                                          "member": f"roots/{number}"})
                for directory, folders, files in os.walk(place, onerror=fail):
                    here = Path(directory)
                    tar.add(here, f"roots/{number}/{here.relative_to(place)}", recursive=False)
                    for entry in sorted(files + [folder for folder in folders if (here / folder).is_symlink()]):
                        path = here / entry
                        member = f"roots/{number}/{path.relative_to(place)}"
                        what = kind(path, follow=False)
                        if what == stat.S_IFLNK:
                            tar.add(path, member, recursive=False)
                            target = path.resolve(strict=True) if kind(path) else None
                            if target and inside(target):
                                manifest["links"][str(path)] = str(target)
                            elif entry.startswith("wall.sqlite"):
                                raise Failure(f"{path} is a link to {target}. Move the database back into Skwd's "
                                              "directory first: its recent changes are in other files beside it.")
                            elif path != roots.settings:
                                print(f"  only the link is saved, not its target: {path} -> {os.readlink(path)}")
                        elif what == stat.S_IFREG:
                            add(path, member)
                        else:
                            print(f"  skipped, not a file: {path}")
            if linked := manifest["linked"]:
                add(Path(linked["real"]), linked["member"])
            with tempfile.NamedTemporaryFile("w", suffix=".json") as listing:
                json.dump(manifest, listing)
                listing.flush()
                tar.add(listing.name, MANIFEST, recursive=False)
            tar.close()
            stream.flush()
            os.fsync(stream.fileno())
        inspect(archive)
        still_stopped()
    except BaseException:
        archive.unlink()
        raise
    for row in manifest["roots"]:
        print(f"  {row['name']}: {row['path']}")
    for path in manifest["absent"]:
        print(f"  did not exist: {path}")
    if linked:
        print(f"  linked settings: {linked['real']}")
    print(f"Saved and verified: {archive}")


def inspect(archive):
    """Read the whole archive and compare every file with its record."""
    found, manifest = {}, None
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.name == MANIFEST:
                manifest = json.load(tar.extractfile(member))
            elif member.isreg() or member.islnk():
                found[os.path.normpath(member.name)] = digest(tar.extractfile(member))
    if not manifest or manifest.get("schema") != SCHEMA:
        raise Failure(f"Not a Skwd backup: {archive}")
    if found != {os.path.normpath(name): value for name, value in manifest["files"].items()}:
        raise Failure(f"The archive is damaged or incomplete: {archive}")
    return manifest


def same_places(places):
    """Every path must lead where it led when the backup was made, also those that did not exist."""
    for path, place in places.items():
        if (now := str(real(path))) != place:
            raise Failure(f"{path} led to {place} when you made the backup, and now to {now}. Point it back first.")


def restore(archive, mine=(), environment=None):
    archive = Path(archive).resolve(strict=True)
    manifest = inspect(archive)
    same_places(manifest["places"])
    # Every destination, and the member of the archive that belongs there. Directories that did not exist
    # then hold only newer records, so they are set aside with nothing in their place.
    linked = manifest["linked"]
    rows = [(row["real"], row["member"]) for row in manifest["roots"]]
    rows += [(linked["real"], linked["member"])] if linked else []
    rows += [(manifest["places"][path], None) for path in manifest["absent"]]
    wanted = {Path(path): member for path, member in rows}
    if len(wanted) != len(rows) or any(other in path.parents for path in wanted for other in wanted):
        raise Failure(f"The archive names one place twice: {archive}")
    # A directory may have got another use since the backup. Settings that are damaged now must not prevent a restore.
    environment = environment or dict(os.environ)
    home = environment.get("HOME") or "/"
    config = environment.get("SKWD_WALL_V2_CONFIG") or f"{environment.get('XDG_CONFIG_HOME') or home + '/.config'}/{NAME}"
    targets = [path for path in wanted if not linked or path != Path(linked["real"])]
    for directory in {config, *(row["path"] for row in manifest["roots"] if row["name"] == "settings")}:
        refuse_shared(targets, shared(environment, home, read_settings(Path(directory, "config.json")) or {}))
    refuse_unnamed(targets, mine)
    for path in wanted:
        expected = stat.S_IFDIR if path in targets else stat.S_IFREG
        if kind(path) not in (None, expected):
            raise Failure(f"{path} was a {'directory' if path in targets else 'file'} when you made the backup, and now it is "
                          "something else. Move it elsewhere first, or copy what you need from the archive by hand.")
        if os.path.ismount(path):
            raise Failure(f"{path} is a mount point and cannot be moved aside. Restore it by hand from {archive}")
        if path in archive.parents:
            raise Failure("Move the archive out of Skwd's own directories first")
    stop()
    suffix = time.strftime(".before-restore-%Y%m%d-%H%M%S")
    for path in wanted:
        if kind(path.with_name(path.name + suffix), follow=False):
            raise Failure("Another restore ran in this same second. Try again.")
    holds, ready, undo, made = [], {}, [], []
    try:
        # Unpack beside each destination first, so that a full disk or a bad archive changes nothing.
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            for path, top in wanted.items():
                if top is None:
                    continue
                for parent in reversed(path.parents):
                    if kind(parent) is None:
                        parent.mkdir()
                        made.append(parent)
                hold = Path(tempfile.mkdtemp(prefix=f".{path.name}.restore-", dir=path.parent))
                holds.append(hold)
                tar.extractall(hold, [member for member in members if member.name == top
                                      or member.name.startswith(top + "/")], filter="tar")
                ready[path] = hold / top
        still_stopped()
        for path in wanted:
            if kind(path, follow=False):
                path.rename(path.with_name(path.name + suffix))
                undo.append((path.with_name(path.name + suffix), path))
            if path in ready:
                ready[path].rename(path)
                undo.append((path, ready[path]))
        # The restored directories bring their own links back. They must still lead to what was restored.
        same_places(manifest["places"] | manifest["links"])
        made.clear()
    except BaseException:
        for source, target in reversed(undo):
            source.rename(target)
        raise
    finally:
        for hold in holds:
            shutil.rmtree(hold, ignore_errors=True)
        for parent in reversed(made):  # Only after a failure.
            with contextlib.suppress(OSError):
                parent.rmdir()
    print(f"Restored from {archive}")
    for path in wanted:
        if kind(path.with_name(path.name + suffix), follow=False):
            print(f"  previous data kept in {path}{suffix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stop")
    save = commands.add_parser("backup")
    save.add_argument("directory", nargs="?", default=os.path.expanduser("~"))
    save.add_argument("--this-shell", action="store_true", help="Skwd cannot run: use this shell's environment")
    back = commands.add_parser("restore")
    back.add_argument("archive")
    for command in (save, back):
        command.add_argument("--mine", action="append", default=[], metavar="DIRECTORY",
                             help="a directory with another name that only Skwd uses (repeatable)")
    args = parser.parse_args()
    if os.getuid() == 0:
        parser.error("run this as your desktop user, not as root")
    os.umask(0o077)
    if args.command == "stop":
        stop()
    elif args.command == "backup":
        backup(args.directory, args.mine, args.this_shell)
    else:
        restore(args.archive, args.mine)


if __name__ == "__main__":
    try:
        main()
    except (Failure, OSError, EOFError, ValueError, tarfile.TarError) as error:
        sys.exit(f"skwd-data: {error}")
