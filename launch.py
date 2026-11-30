"""Prepare a private Python environment once, then serve the prebuilt UI and API."""

import os
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    if not (3, 10) <= sys.version_info[:2] <= (3, 12):
        raise SystemExit(
            f"Python {sys.version_info.major}.{sys.version_info.minor} is not supported. Install 64-bit Python 3.10, 3.11 or 3.12."
        )
    print("Preparing Schedulr for Python", sys.version.split()[0], flush=True)
    env = ROOT / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Creating the local Python environment...", flush=True)
        venv.create(env, with_pip=True)
    req = ROOT / "backend/requirements.txt"
    marker = env / "schedulr-requirements"
    if not marker.exists() or marker.read_bytes() != req.read_bytes():
        print("Installing CPU PyTorch and project requirements. This can take a while on first run...", flush=True)
        if sys.platform != "darwin":
            subprocess.check_call(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--index-url",
                    "https://download.pytorch.org/whl/cpu",
                    "torch==2.6.0",
                ]
            )
        subprocess.check_call(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(req)]
        )
        marker.write_bytes(req.read_bytes())
    if "--setup" in sys.argv:
        return
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Missing frontend build. Extract the complete project ZIP.")
    url = "http://127.0.0.1:8000"

    def browser():
        for _ in range(90):
            try:
                with urllib.request.urlopen(url + "/api/health", timeout=1) as res:
                    if res.status == 200:
                        webbrowser.open(url)
                        return
            except OSError:
                time.sleep(0.5)

    threading.Thread(target=browser, daemon=True).start()
    print("Schedulr:", url, "  Stop with Ctrl+C.", flush=True)
    subprocess.check_call(
        [
            str(python),
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=ROOT / "backend",
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Startup stopped by user.", flush=True)
    except Exception as error:
        print(f"\nSchedulr start nahi ho saka: {error}", flush=True)
        raise
