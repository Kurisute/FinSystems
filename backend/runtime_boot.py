"""Frozen PyInstaller runtime host for FinSystems.

Bundles Python 3.12 + heavy C/scientific dependencies (FastAPI, Uvicorn, DuckDB,
Pandas, NumPy, SciPy, HTTPX, APScheduler, AKShare) while loading `app.*` business
modules dynamically from `FINSYSTEMS_BACKEND_APP_DIR` so in-app OTA hot updates
can upgrade backend logic without reinstalling the native binary.
"""
from __future__ import annotations

import multiprocessing
import os
from pathlib import Path
import sys


def _preload_frozen_dependencies() -> None:
    """Ensure PyInstaller static analysis bundles all required stdlib & third-party packages."""
    import argparse  # noqa: F401
    import asyncio  # noqa: F401
    import base64  # noqa: F401
    import calendar  # noqa: F401
    import contextlib  # noqa: F401
    import copy  # noqa: F401
    import csv  # noqa: F401
    import dataclasses  # noqa: F401
    import datetime  # noqa: F401
    import decimal  # noqa: F401
    import hashlib  # noqa: F401
    import hmac  # noqa: F401
    import json  # noqa: F401
    import logging  # noqa: F401
    import math  # noqa: F401
    import sqlite3  # noqa: F401
    import statistics  # noqa: F401
    import threading  # noqa: F401
    import time  # noqa: F401
    import urllib.parse  # noqa: F401
    import uuid  # noqa: F401

    import anyio  # noqa: F401
    import apscheduler.schedulers.asyncio  # noqa: F401
    import apscheduler.triggers.interval  # noqa: F401
    import duckdb  # noqa: F401
    import fastapi  # noqa: F401
    import fastapi.middleware.cors  # noqa: F401
    import httpx  # noqa: F401
    import numpy  # noqa: F401
    import pandas  # noqa: F401
    import pydantic  # noqa: F401
    import pydantic_settings  # noqa: F401
    import scipy.optimize  # noqa: F401
    import starlette.websockets  # noqa: F401
    import uvicorn  # noqa: F401
    import uvicorn.lifespan.on  # noqa: F401
    import websockets  # noqa: F401
    try:
        import akshare  # noqa: F401
    except Exception:
        pass


def _resolve_app_code_dir() -> Path:
    env_dir = os.environ.get("FINSYSTEMS_BACKEND_APP_DIR", "").strip()
    if env_dir:
        p = Path(env_dir).resolve()
        if (p / "app" / "__init__.py").exists():
            return p

    # Default packaged layout: resources/backend-dist/finsystems-engine/<exe>
    # alongside resources/backend-app/app/__init__.py
    exe_dir = Path(sys.executable).resolve().parent
    candidates = [
        exe_dir.parent.parent / "backend-app",
        exe_dir.parent / "backend-app",
        Path(__file__).resolve().parent,
    ]
    for cand in candidates:
        if (cand / "app" / "__init__.py").exists():
            return cand

    raise RuntimeError(
        f"Unable to locate backend `app` package. Checked FINSYSTEMS_BACKEND_APP_DIR={env_dir!r} "
        f"and candidates={[str(c) for c in candidates]}"
    )


def main() -> None:
    multiprocessing.freeze_support()
    app_root = _resolve_app_code_dir()
    sys.path.insert(0, str(app_root))

    from app.desktop_entry import main as run_desktop_server

    run_desktop_server()


if __name__ == "__main__":
    main()
