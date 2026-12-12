"""Launch the prebuilt UI and real examples together on loopback only."""

import argparse
import asyncio
import json
import os
import socket
import webbrowser
from http.client import HTTPConnection, HTTPException
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware


def running_here(port, index):
    """Reuse the same local build only. Never redirect into an unrelated service."""
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", "/")
        if connection.getresponse().read(65536) != index.read_bytes():
            return False
        connection.request("GET", "/api/v1/health")
        health = json.loads(connection.getresponse().read(16384))
        return health["status"] == "ok" and health["features"]["clean_analysis"] is False
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return False
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=5360)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    os.chdir(root)
    # A separate process and store, even when launched from a clean-analysis shell.
    os.environ.update(HOST="127.0.0.1", CLEAN_ANALYSIS="0", FLIGHT_ENABLED="1",
                      DATA_DIR=str(root / "local-data" / "showcase-rooms"))
    from src.apps.server.app import app

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    web = root / "src/apps/web/dist"
    app.mount("/", StaticFiles(directory=web, html=True))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError:
            if not running_here(args.port, web / "index.html"):
                raise
            url = f"http://127.0.0.1:{args.port}/"
            print(f"CourtVision is already running at {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return
        sock.listen()
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        print(f"CourtVision  {url}   Ctrl+C to stop", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
        # Chromium cancels old Range requests when seeking. On Windows the
        # proactor can call shutdown on the already closed socket (10054).
        if os.name == "nt":
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(server.serve(sockets=[sock]))
        else:
            server.run(sockets=[sock])
        if not server.started:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
