"""Run Uvicorn until the Windows launcher closes its stdin pipe."""

import _winapi
import msvcrt
import sys
from threading import Thread

import uvicorn

from src.apps.server.app import app


def main():
    server = uvicorn.Server(uvicorn.Config(
        app,
        host="127.0.0.1",
        port=int(sys.argv[1]),
        access_log=False,
        timeout_graceful_shutdown=5,
    ))

    def wait_for_stop():
        # Read the Windows handle directly so native libraries can inspect stdin
        # while the supervisor keeps the pipe open.
        try:
            _winapi.ReadFile(msvcrt.get_osfhandle(sys.stdin.fileno()), 1)
        except BrokenPipeError:
            pass
        finally:
            server.should_exit = True

    Thread(target=wait_for_stop, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
