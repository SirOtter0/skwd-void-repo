"""Run by test_skwd_data.py in its own process namespace: copies of Python stand in for Skwd's programs."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

spec = importlib.util.spec_from_file_location("skwd_data", sys.argv[1])
data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data)
data.QUIET = 1
log = Path("/tmp/log")
# Records each signal. The picker needs a second to save and must not be asked twice.
PROGRAM = """
import signal, sys, time
def on(number, frame):
    open('/tmp/log', 'a').write(sys.argv[0] + ' asked\\n')
    global asked; asked = True
asked = False
signal.signal(signal.SIGTERM, on)
open('/tmp/ready', 'a').write('x')
while not asked: time.sleep(0.02)
time.sleep(float(sys.argv[1]))
open('/tmp/log', 'a').write(sys.argv[0] + ' gone\\n')
"""
Path("/tmp/program").write_text(PROGRAM)


def start(name, delay, *arguments, **environment):
    # The first argument of the stand-in is its script, so only the helper's view of argv is replaced.
    path = Path("/tmp/bin", name)
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        shutil.copy(os.path.realpath(sys.executable), path)
    code = f"import sys; sys.argv = [{name!r}, '{delay}']; exec(open('/tmp/program').read())"
    return subprocess.Popen([str(path), "-c", code, *arguments], env=dict(os.environ, PYTHONHOME=sys.prefix, **environment))


picker, daemon = start("skwd-wall-v2", 1), start("skwd-walld", 0)
while not Path("/tmp/ready").exists() or len(Path("/tmp/ready").read_text()) < 2:
    time.sleep(0.02)
for child in (picker, daemon):
    threading.Thread(target=child.wait, daemon=True).start()
data.stop()
assert log.read_text().split("\n")[:-1] == ["skwd-wall-v2 asked", "skwd-wall-v2 gone", "skwd-walld asked",
                                            "skwd-walld gone"], log.read_text()
print("PASS stop order and single signals")

# Which daemon counts. Its arguments are read from a stand-in for /proc's command line.
data.SERVING |= {"-c"}
serving = start("skwd-walld", 0, "--wait-for-session", MARK="daemon")
worker = start("skwd-walld", 0, "--image-optimize-worker", MARK="worker")
time.sleep(0.5)
code = next(a for a in serving.args if a.startswith("import sys"))
data.SERVING |= {code}
marks = [environment["MARK"] for environment in data.daemon_environments()]
assert marks == ["daemon"], marks
print("PASS only the serving daemon counts")
