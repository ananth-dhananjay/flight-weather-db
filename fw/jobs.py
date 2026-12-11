"""Run pipeline and experiment commands in the background for the app.

A job is a subprocess whose output goes to data/logs/<name>.log. Its state
(pid, start time, exit code) is kept in data/logs/job.json, so the app can show
progress after a page change or a browser reload. One job runs at a time.
"""
import json
import os
import signal
import subprocess
import sys
import time

from .config import DATA, ROOT

LOGS = DATA / "logs"
STATE = LOGS / "job.json"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # reap if it is our finished child
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def current() -> dict | None:
    if not STATE.exists():
        return None
    job = json.loads(STATE.read_text())
    job["running"] = "exit_code" not in job and _alive(job["pid"])
    if not job["running"] and "exit_code" not in job:
        job["exit_code"] = -1  # killed before the wrapper could record a code
    return job


def start(name: str, args: list[str], env: dict | None = None) -> dict:
    job = current()
    if job and job["running"]:
        raise RuntimeError(f"'{job['name']}' is still running")
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"{name}.log"
    job = {"name": name, "args": args, "log": str(log), "started": time.time()}
    full_env = {**os.environ, **(env or {}), "PYTHONUNBUFFERED": "1"}
    with open(log, "w") as out:
        out.write(f"$ python {' '.join(args)}\n")
        out.flush()
        proc = subprocess.Popen([sys.executable, "-m", "fw.jobs", *args], cwd=ROOT,
                                stdout=out, stderr=subprocess.STDOUT, env=full_env,
                                start_new_session=True)
    job["pid"] = proc.pid
    STATE.write_text(json.dumps(job))
    return job


def stop() -> None:
    job = current()
    if job and job["running"]:
        os.killpg(job["pid"], signal.SIGTERM)


def tail(job: dict, lines: int = 40) -> str:
    try:
        text = open(job["log"]).read()
    except FileNotFoundError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


if __name__ == "__main__":
    # Wrapper: run the command, then record its exit code in job.json.
    code = subprocess.call([sys.executable, *sys.argv[1:]], cwd=ROOT)
    job = json.loads(STATE.read_text())
    job.update(exit_code=code, ended=time.time())
    STATE.write_text(json.dumps(job))
    print(f"\n[exit code {code}]")
    sys.exit(code)
