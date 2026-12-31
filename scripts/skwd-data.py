#!/usr/bin/env python3
"""Stop Skwd, back up its user data, or put a backup back.

  skwd-data.py stop                 close every Skwd program of this user
  skwd-data.py backup [DIRECTORY]   stop, then write and verify a new archive (default: your home)
  skwd-data.py restore ARCHIVE      stop, move the present data aside, then restore every directory

Run it as your desktop user, not as root, in the session where Skwd runs. The directories come from the
running daemon's environment, or from this shell when none runs, plus the cache set in Skwd's own settings.
Nothing is deleted: a restore renames the present data. Wallpaper folders are not part of the backup.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import tarfile
import tempfile
import time

PROGRAMS = {"skwd-wall-v2", "skwd-walld", "skwd-helm", "skwd-paper-v2", "skwd-wall-still", "skwd-wall-vk",
            "skwd-wall-scan", "skwd-wall-effects", "skwd-wall-draw", "skwd-lens"}
MANIFEST = "skwd-backup.json"
NAME = "skwd-wall-v2"


class Failure(Exception):
    pass


def running():
    found = {}
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and entry.stat().st_uid == os.getuid():
                program = os.path.basename(os.readlink(entry / "exe").removesuffix(" (deleted)"))
                if program in PROGRAMS and entry.joinpath("stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
                    found[int(entry.name)] = program
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return found


def session_environment():
    for pid, program in running().items():
        if program == "skwd-walld":
            pairs = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
            print("Using the directories of the running daemon.")
            return dict(os.fsdecode(pair).split("=", 1) for pair in pairs if b"=" in pair)
    return dict(os.environ)


def stop():
    deadline, quiet = time.monotonic() + 20, None
    while time.monotonic() < deadline:
        programs = running()
        if programs:
            quiet = None
            for pid in programs:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        elif quiet is None:
            quiet = time.monotonic()
        elif time.monotonic() - quiet >= 3:
            print("Skwd is stopped.")
            return
        time.sleep(0.3)
    raise Failure(f"Still running: {', '.join(sorted(set(running().values()))) or 'a program that keeps restarting'}. "
                  "Stop whatever starts Skwd in your session, or log out, and try again.")


def directories(environment):
    """The same rules as Skwd 1.0.0beta29 and 1.0.1."""
    home = environment.get("HOME") or "/"

    def base(variable, default):
        return environment.get(variable) or f"{home}/{default}"

    data = base("XDG_DATA_HOME", ".local/share")
    state = environment.get("XDG_STATE_HOME") or ""
    if not state.startswith("/"):
        state = f"{home}/.local/state"
    config = environment.get("SKWD_WALL_V2_CONFIG") or f"{base('XDG_CONFIG_HOME', '.config')}/{NAME}"
    found = {
        "config": config,
        "cache": environment.get("SKWD_WALL_V2_CACHE") or f"{base('XDG_CACHE_HOME', '.cache')}/{NAME}",
        "default cache": f"{base('XDG_CACHE_HOME', '.cache')}/{NAME}",
        "data": f"{data}/{NAME}",
        "state": environment.get("SKWD_WALL_V2_STATE") or f"{state}/{NAME}",
    }
    settings = Path(config, "config.json")
    if settings.exists():
        cache = (json.loads(settings.read_text()).get("paths") or {}).get("cache")
        if cache:
            found["cache in settings"] = home + cache[1:] if cache == "~" or cache.startswith("~/") else cache
    roots = {}
    for name, path in found.items():
        path = Path(path)
        if not path.is_absolute():
            raise Failure(f"The {name} directory is not an absolute path: {path}")
        path = path.resolve()
        if path == Path(home).resolve() or path in Path(home).resolve().parents:
            raise Failure(f"The {name} directory contains your whole home: {path}")
        roots.setdefault(path, name)
    # A directory inside another one is already part of it.
    return {path: name for path, name in roots.items() if not any(other in path.parents for other in roots)}


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def fail(error):
    raise error


def backup(destination):
    roots = directories(session_environment())
    stop()
    present = [path for path in roots if path.is_dir()]
    if not present:
        raise Failure("No Skwd data found in: " + ", ".join(map(str, roots)))
    manifest = {"schema": 1, "roots": [], "absent": [str(path) for path in roots if not path.is_dir()],
                "linked": [], "files": {}}
    destination = Path(destination).resolve()
    if any(root == destination or root in destination.parents for root in present):
        raise Failure("Choose a destination outside Skwd's own directories")
    descriptor, name = tempfile.mkstemp(".tar.gz", time.strftime("skwd-backup-%Y%m%d-%H%M%S-"), destination)
    archive = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream, tarfile.open(fileobj=stream, mode="w:gz", compresslevel=1) as tar:
            linked = {}
            for number, root in enumerate(present):
                manifest["roots"].append({"path": str(root), "name": roots[root], "member": f"roots/{number}"})
                for directory, folders, files in os.walk(root, onerror=fail):
                    here = Path(directory)
                    tar.add(here, f"roots/{number}/{here.relative_to(root)}", recursive=False)
                    for entry in sorted(files + [folder for folder in folders if (here / folder).is_symlink()]):
                        path = here / entry
                        member = f"roots/{number}/{path.relative_to(root)}"
                        if path.is_symlink():
                            target = path.resolve()
                            if target.is_file() and not any(other in target.parents for other in present):
                                linked.setdefault(target, None)
                        elif path.is_file():
                            with path.open("rb") as content:
                                manifest["files"][member] = digest(content)
                        else:
                            print(f"Skipped, not a file: {path}")
                            continue
                        tar.add(path, member, recursive=False)
            for number, target in enumerate(linked):
                member = f"linked/{number}"
                manifest["linked"].append({"path": str(target), "member": member})
                with target.open("rb") as content:
                    manifest["files"][member] = digest(content)
                tar.add(target, member, recursive=False)
            with tempfile.NamedTemporaryFile("w", suffix=".json") as listing:
                json.dump(manifest, listing)
                listing.flush()
                tar.add(listing.name, MANIFEST, recursive=False)
            tar.close()
            stream.flush()
            os.fsync(stream.fileno())
        inspect(archive)
    except BaseException:
        archive.unlink()
        raise
    print(f"Saved and verified: {archive}")
    for row in manifest["roots"]:
        print(f"  {row['name']}: {row['path']}")
    for row in manifest["linked"]:
        print(f"  linked file: {row['path']}")


def inspect(archive):
    """Read the whole archive and compare every file with its record."""
    found, manifest = {}, None
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.name == MANIFEST:
                manifest = json.load(tar.extractfile(member))
            elif member.isreg() or member.islnk():
                found[os.path.normpath(member.name)] = digest(tar.extractfile(member))
    if not manifest or manifest.get("schema") != 1:
        raise Failure(f"Not a Skwd backup: {archive}")
    if found != {os.path.normpath(name): value for name, value in manifest["files"].items()}:
        raise Failure(f"The archive is damaged or incomplete: {archive}")
    return manifest


def restore(archive):
    archive = Path(archive).resolve()
    manifest = inspect(archive)
    now = directories(session_environment())
    paths = [Path(row["path"]) for row in manifest["roots"]]
    # Directories that did not exist then, or that Skwd uses only now, must not keep newer records.
    aside = [path for path in dict.fromkeys([*paths, *map(Path, manifest["absent"]), *now]) if path.exists()]
    for path in aside:
        if os.path.ismount(path):
            raise Failure(f"{path} is a mount point and cannot be moved aside. Restore it by hand from {archive}")
        if path in archive.parents:
            raise Failure("Move the archive out of Skwd's own directories first")
    stop()
    suffix = time.strftime(".before-restore-%Y%m%d-%H%M%S")
    staged, moved = {}, []
    try:
        # Unpack beside each destination first, so that a full disk or a bad archive changes nothing.
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            for row, path in zip(manifest["roots"], paths):
                path.parent.mkdir(parents=True, exist_ok=True)
                staged[path] = Path(tempfile.mkdtemp(prefix=f".{path.name}.restore-", dir=path.parent))
                prefix = row["member"] + "/"
                tar.extractall(staged[path], [member for member in members if member.name == row["member"]
                                              or member.name.startswith(prefix)], filter="tar")
            linked = [(Path(row["path"]), tar.extractfile(row["member"]).read()) for row in manifest["linked"]]
        for path in aside:
            path.rename(path.with_name(path.name + suffix))
            moved.append(path)
        for row, path in zip(manifest["roots"], paths):
            (staged[path] / row["member"]).rename(path)
    except BaseException:
        for path in reversed(moved):
            if path.exists():
                path.rename(path.with_name(path.name + ".incomplete-restore"))
            path.with_name(path.name + suffix).rename(path)
        raise
    for path, content in linked:
        if path.exists() and path.read_bytes() == content:
            continue
        if path.exists():
            path.with_name(path.name + suffix).write_bytes(path.read_bytes())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    for path, directory in staged.items():
        for leftover in (directory / "roots", directory):
            leftover.rmdir()
    print(f"Restored from {archive}")
    for path in moved:
        print(f"  previous data kept in {path}{suffix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stop")
    commands.add_parser("backup").add_argument("directory", nargs="?", default=os.path.expanduser("~"))
    commands.add_parser("restore").add_argument("archive")
    args = parser.parse_args()
    if os.getuid() == 0:
        parser.error("run this as your desktop user, not as root")
    os.umask(0o077)
    if args.command == "stop":
        stop()
    elif args.command == "backup":
        backup(args.directory)
    else:
        restore(args.archive)


if __name__ == "__main__":
    try:
        main()
    except (Failure, OSError, EOFError, ValueError, tarfile.TarError) as error:
        sys.exit(f"skwd-data: {error}")
