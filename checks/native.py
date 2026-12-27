"""Start the local Windows stack with the portable tools installed under .local."""

import argparse
import hashlib
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
PG = LOCAL / "pgsql" / "bin"
PACKAGED = (ROOT / ".venv/Scripts/python313._pth").is_file()
OLLAMA_HOST = "127.0.0.1:11435" if PACKAGED else "127.0.0.1:11434"


def pg_env(database="relay"):
    return {
        **os.environ,
        "PGHOST": "127.0.0.1",
        "PGPORT": "55432",
        "PGDATABASE": database,
        "PGUSER": "relay",
        "PGPASSWORD": (LOCAL / "pg.app").read_text().strip(),
        "RELAY_ENV": "development",
        "ALLOW_REGISTRATION": "1",
        "TRUST_TLS_PROXY": "0",
        "ALLOWED_HOSTS": "127.0.0.1,localhost",
        "RELAY_OLLAMA_URL": "http://127.0.0.1:11434/v1",
    }


def start_postgres():
    ctl = [str(PG / "pg_ctl.exe"), "-D", str(LOCAL / "pgdata")]
    if subprocess.run([*ctl, "status"], check=False, stdout=subprocess.DEVNULL).returncode:
        subprocess.run(
            [*ctl, "-l", str(LOCAL / "pg.log"), "-o", "-h 127.0.0.1 -p 55432", "-w", "start"],
            check=True,
            stdout=subprocess.DEVNULL,
        )


def launch_url(origin: str, folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.once"):
        try:
            if time.time() - old.stat().st_mtime > 90:
                old.unlink()
        except FileNotFoundError:
            pass  # The browser redeemed it during cleanup.
    ticket = secrets.token_hex(32)
    (folder / (hashlib.sha256(ticket.encode()).hexdigest() + ".once")).touch(exist_ok=False)
    return f"{origin}/#launch={ticket}"


def ready(client):
    try:
        response = client.get("/healthz")
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return False
    if not response.is_success or not response.json().get("desktop"):
        raise RuntimeError(f"Another app is using {client.base_url}. Close it and reopen Relay.")
    return True


def prepare(*, sqlite: bool) -> str:
    if sys.platform != "win32":
        raise RuntimeError("Use this desktop shortcut on Windows.")
    import msvcrt

    port = 18766 if PACKAGED else 8765 if sqlite else 8766
    origin = f"http://127.0.0.1:{port}"
    folder = Path(os.environ["LOCALAPPDATA"]) / "Relay" / str(port)
    folder.mkdir(parents=True, exist_ok=True)

    with (
        (folder / "startup.lock").open("a+b") as lock,
        httpx.Client(base_url=origin, trust_env=False, timeout=httpx.Timeout(20, connect=0.4)) as client,
    ):
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Relay is already starting.") from exc
        if not sqlite:
            start_postgres()
        if not ready(client):
            env = (
                {**os.environ, "PGHOST": "", "RELAY_OLLAMA_URL": f"http://{OLLAMA_HOST}/v1"}
                if sqlite
                else pg_env()
            )
            env.update(
                RELAY_DESKTOP_DIR=str(folder),
                RELAY_MANAGED_OLLAMA="1",
                RELAY_ENV="development",
                ALLOWED_HOSTS="127.0.0.1,localhost",
                TRUST_TLS_PROXY="0",
            )
            if PACKAGED:
                for key in ("DJANGO_SECRET_KEY", "VAULT_KEY", "SQLITE_PATH", "RELAY_EMBED_MODEL"):
                    env.pop(key, None)
            # The previous app process is gone, so any unfinished transfer is abandoned.
            for partial in (LOCAL / "imports").glob("*"):
                if partial.is_file() and re.fullmatch(r"\d+-[0-9a-f]{32}\.(part|gguf)", partial.name):
                    try:
                        partial.unlink()
                    except OSError:
                        pass
            python = ROOT / ".venv" / "Scripts" / "python.exe"
            with (LOCAL / f"relay-{port}.log").open("ab") as log:
                process = subprocess.Popen(
                    [python, "checks/native.py", "--serve", str(port)],
                    cwd=ROOT,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                for _ in range(150):
                    if process.poll() is not None:
                        raise RuntimeError(f"Relay could not start. See .local/relay-{port}.log")
                    if ready(client):
                        break
                    time.sleep(0.2)
                else:
                    raise RuntimeError("Relay took too long to start. Reopen the shortcut.")
        return launch_url(origin, folder)


def serve(port: int):
    # Reuse the initialized Django interpreter for both migrations and HTTP.
    import django
    import uvicorn
    from django.core.management import call_command

    sys.path.insert(0, str(ROOT))
    os.environ["DJANGO_SETTINGS_MODULE"] = "relay.settings"
    django.setup()
    call_command("migrate", interactive=False, verbosity=0)
    uvicorn.run(
        "relay.asgi:application",
        host="127.0.0.1",
        port=port,
        lifespan="off",
        access_log=False,
        proxy_headers=False,
    )


def desktop_session(sqlite: bool):
    if PACKAGED:
        # Own only this installation's child processes. Closing the app closes stdin.
        import win32api
        import win32job

        job = win32job.CreateJobObject(None, "Relay." + secrets.token_hex(16))
        kind = win32job.JobObjectExtendedLimitInformation
        info = win32job.QueryInformationJobObject(job, kind)
        info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, kind, info)
        win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    print(prepare(sqlite=sqlite), flush=True)
    if PACKAGED:
        sys.stdin.readline()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--sqlite", action="store_true", help="Use the original SQLite workspace at port 8765"
    )
    parser.add_argument("--serve", type=int, choices=(8765, 8766, 18766), help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.serve:
            serve(args.serve)
        elif args.prepare:
            if sys.stdout is None or sys.stdout.isatty():
                raise RuntimeError("Start Relay.exe to open the workspace.")
            desktop_session(args.sqlite)
        else:
            subprocess.Popen([LOCAL / "desktop" / "Relay.exe", *([] if args.sqlite else ["--postgres"])])
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, httpx.HTTPError) as exc:
        if args.prepare:
            sys.exit(str(exc))
        if sys.stderr is not None or sys.platform != "win32":
            raise
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, str(exc), "Relay could not start", 16)
        sys.exit(1)
