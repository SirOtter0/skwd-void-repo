"""Random layouts for skwd-data.py. Usage: skwd-data-random.py HELPER SEED COUNT

Every case makes directories, links and settings at random, saves them, changes things at random and restores.
The restore must either give back exactly what Skwd saw, or refuse and change nothing. It must never lose a file
or change one outside Skwd's directories."""
import atexit
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import shutil
import sys
import tempfile

spec = importlib.util.spec_from_file_location("skwd_data", sys.argv[1])
data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data)
data.still_stopped = lambda: None
NAMES = {"SKWD_WALL_V2_CONFIG": "conf", "SKWD_WALL_V2_CACHE": "cache", "SKWD_WALL_V2_STATE": "state",
         "XDG_DATA_HOME": "share"}


def tree(path):
    """All below path without following links: {relative path: link target, file content or None}."""
    found = {}
    for directory, folders, files in os.walk(path):
        for name in folders + files:
            entry = Path(directory, name)
            found[str(entry.relative_to(path))] = ("link", os.readlink(entry)) if entry.is_symlink() else \
                entry.read_text() if entry.is_file() else None
    return found


def paths(environment):
    """The directories as the programs choose them, written apart from the helper's own rules."""
    found = dict(environment)
    if "SKWD_WALL_V2_CACHE" not in found:
        found["default"] = found["HOME"] + "/.cache/skwd-wall-v2"
        found["SKWD_WALL_V2_CACHE"] = found["default"]
        with contextlib.suppress(OSError):
            settings = json.loads(Path(found["SKWD_WALL_V2_CONFIG"], "config.json").read_text())
            found["SKWD_WALL_V2_CACHE"] = settings.get("paths", {}).get("cache") or found["default"]
    return found


def view(environment):
    """What Skwd sees through its own paths, and its settings wherever they are."""
    seen = {}
    for name, path in paths(environment).items():
        if name != "HOME":
            path = path + "/skwd-wall-v2" if name == "XDG_DATA_HOME" else path
            seen[name] = tree(path) if os.path.isdir(path) else None
    settings = Path(environment["SKWD_WALL_V2_CONFIG"], "config.json")
    seen["settings"] = settings.read_text() if settings.is_file() else None
    return seen


def one(random, root):
    home, places = root / "home", [root / "home", root / "a", root / "a/deep", root / "b"]
    for place in places:
        place.mkdir(exist_ok=True)
        (place / "foreign").write_text(f"foreign {place.name}")
    hops = []
    for number in range(random.randrange(3)):
        hop = random.choice(places) / f"hop{number}"
        target = random.choice(places + hops)
        hop.symlink_to(random.choice([str(target), f"{target}/missing/..", f"{target}/../{target.name}"]))
        hops.append(hop)

    def somewhere(name):
        base = str(random.choice(places + hops))
        return base + random.choice(["/", "/../", "/./", "/gone/../", "/", "/"]) + random.choice([name, name, "shared"])

    environment = {"HOME": str(home)} | {name: somewhere(text) for name, text in NAMES.items()}

    if random.random() < 0.5:
        del environment["SKWD_WALL_V2_CACHE"]
    caches = [somewhere("cache"), somewhere("other")]

    def save(tag):
        settings = Path(environment["SKWD_WALL_V2_CONFIG"], "config.json")
        chosen = random.choice([{}, *({"paths": {"cache": cache}} for cache in caches)])
        with contextlib.suppress(OSError):
            settings.write_text(json.dumps({"tag": tag} | chosen))

    def fill(tag):
        save(tag)
        for name, path in paths(environment).items():
            if name == "HOME" or random.random() < 0.25:
                continue
            path = Path(path + "/skwd-wall-v2" if name == "XDG_DATA_HOME" else path)
            with contextlib.suppress(OSError):
                if not path.exists() and random.random() < 0.3:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.symlink_to(random.choice(places[1:] + hops))
                path.mkdir(parents=True, exist_ok=True)
                (path / random.choice(["history.json", "x", "sub"])).write_text(f"{tag} {name}")
        settings = Path(environment["SKWD_WALL_V2_CONFIG"], "config.json")
        with contextlib.suppress(OSError):
            if not os.path.lexists(settings) and random.random() < 0.4:
                target = Path(somewhere("linked.json"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("{}")
                settings.symlink_to(target)
        save(tag)

    fill("old")
    out = root / "out"
    out.mkdir()
    data.daemon_environments = lambda: [environment]
    closed = {}

    def stop():
        if random.random() < 0.4:
            save("closing")
        closed.update(view=view(environment), tree=tree(root))

    data.stop = stop
    untouched = tree(root)
    try:
        data.backup(out)
    except (data.Failure, OSError):
        assert tree(root) == closed.get("tree", untouched), "a refused backup changed something"
        return "backup refused"
    before = closed["view"]
    data.stop = lambda: None
    archive, = out.iterdir()
    archive = archive.rename(Path(tempfile.gettempdir(), f"archive-{os.getpid()}.tar.gz"))
    atexit.register(archive.unlink, missing_ok=True)
    for _ in range(random.randrange(4)):
        what = random.choice(["fill", "hop", "remove", "swap"])
        if what == "fill":
            fill("new")
        elif what == "hop" and hops:
            hop = random.choice(hops)
            hop.unlink(missing_ok=True)
            hop.symlink_to(random.choice(places))
        else:
            path = Path(paths(environment)[random.choice(list(NAMES))])
            with contextlib.suppress(OSError):
                if what == "remove" and path.resolve() not in places and root in path.resolve().parents:
                    shutil.rmtree(path.resolve())
                elif what == "swap" and path.is_symlink():
                    path.unlink()
                    path.symlink_to(random.choice(places))
    present = tree(root)
    try:
        data.restore(archive)
    except (data.Failure, OSError):
        assert tree(root) == present, "a refused restore changed something"
        return "restore refused"
    after = view(environment)
    assert after == before, f"restored something else\n{before}\n{after}"
    now = tree(root)
    kept = list(now.values())
    for name, content in present.items():
        assert content is None or content in kept, f"lost {name}"
    for place in places:
        assert (place / "foreign").read_text() == f"foreign {place.name}", f"changed {place}"
    return "restored"


def main():
    seed, count, totals = int(sys.argv[2]), int(sys.argv[3]), {}
    for number in range(seed, seed + count):
        with tempfile.TemporaryDirectory() as scratch, contextlib.redirect_stdout(io.StringIO()):
            try:
                result = one(random.Random(number), Path(scratch).resolve())
            except AssertionError as error:
                sys.exit(f"case {number}: {error}")
        totals[result] = totals.get(result, 0) + 1
    print(totals)


main()
