from __future__ import annotations

import argparse
import multiprocessing
import uvicorn

from app.main import app


def main() -> None:
    # Required for PyInstaller frozen executables on Windows
    multiprocessing.freeze_support()

    parser = argparse.ArgumentParser(description="FinSystems Desktop Engine")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=18765, help="Bind port")
    args = parser.parse_args()

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="info",
        access_log=False,
    )


if __name__ == "__main__":
    main()
