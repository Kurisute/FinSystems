#!/usr/bin/env python3
"""Cross-platform packager (Windows .exe & macOS .dmg/.app) for FinSystems."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
DESKTOP_DIR = ROOT / "desktop"
BACKEND_DIST = DESKTOP_DIR / "backend-dist"
BACKEND_APP_OUT = DESKTOP_DIR / "backend-app"
DESKTOP_UI = DESKTOP_DIR / "ui"


def resolve_executable(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if sys.platform == "win32":
        for ext in (".cmd", ".exe", ".bat"):
            alt = shutil.which(f"{name}{ext}")
            if alt:
                return alt
    return name


def run_cmd(cmd: list[str], cwd: Path) -> None:
    resolved = [resolve_executable(cmd[0]), *cmd[1:]]
    if sys.platform == "win32" and resolved[0].lower().endswith((".cmd", ".bat")):
        resolved = ["cmd.exe", "/c", *resolved]
    print(f"[Package] ({cwd.name}) $ {' '.join(resolved)}", flush=True)
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    subprocess.run(resolved, cwd=str(cwd), check=True, env=env)


def build_python_engine() -> None:
    print("==> Step 1/3: Freezing Python Runtime Shell & Exporting App Package...", flush=True)
    if BACKEND_DIST.exists():
        shutil.rmtree(BACKEND_DIST)
    BACKEND_DIST.mkdir(parents=True, exist_ok=True)

    # Freeze runtime_boot.py with all third-party libraries while keeping `app` external
    # so in-app OTA updates can hot-swap `app.*` modules inside userData without reinstalling!
    pyinstaller_cmd = [
        "uv",
        "run",
        "pyinstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "finsystems-engine",
        "--distpath",
        str(BACKEND_DIST),
        "--workpath",
        str(BACKEND_DIR / "build_pyinstaller"),
        "--specpath",
        str(BACKEND_DIR / "build_pyinstaller"),
        "--exclude-module",
        "app",
        "--collect-submodules",
        "uvicorn",
        "--collect-submodules",
        "fastapi",
        "--collect-submodules",
        "starlette",
        "--collect-submodules",
        "apscheduler",
        "--collect-submodules",
        "duckdb",
        "--hidden-import",
        "scipy.optimize",
        "--hidden-import",
        "pydantic_settings",
        "--hidden-import",
        "akshare",
        "--collect-data",
        "akshare",
        "runtime_boot.py",
    ]
    run_cmd(pyinstaller_cmd, BACKEND_DIR)

    if BACKEND_APP_OUT.exists():
        shutil.rmtree(BACKEND_APP_OUT)
    shutil.copytree(
        BACKEND_DIR / "app",
        BACKEND_APP_OUT / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )


def build_static_ui() -> None:
    print("==> Step 2/3: Building Static Offline UI Bundle...", flush=True)
    run_cmd(["pnpm", "build"], FRONTEND_DIR)
    if DESKTOP_UI.exists():
        shutil.rmtree(DESKTOP_UI)
    shutil.copytree(FRONTEND_DIR / "out", DESKTOP_UI)


def build_electron_installer() -> None:
    print("==> Step 3/3: Packaging Native Desktop Installer via electron-builder...", flush=True)
    target_script = "dist:win" if sys.platform == "win32" else "dist:mac"
    if "--dir-only" in sys.argv:
        target_script = "pack:dir"
    run_cmd(["pnpm", "run", target_script], DESKTOP_DIR)
    print(f"\n[Success] Desktop installer artifacts ready in: {DESKTOP_DIR / 'dist'}", flush=True)


def main() -> None:
    build_python_engine()
    build_static_ui()
    build_electron_installer()


if __name__ == "__main__":
    main()
