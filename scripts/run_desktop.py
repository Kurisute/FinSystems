#!/usr/bin/env python3
"""Cross-platform launcher (Windows & macOS) for FinSystems Electron Desktop App."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
FRONTEND_OUT = FRONTEND_DIR / "out"
DESKTOP_DIR = ROOT / "desktop"
DESKTOP_UI = DESKTOP_DIR / "ui"


def run_step(cmd: list[str], cwd: Path) -> None:
    is_win = sys.platform == "win32"
    print(f"[FinSystems] ({cwd.name}) $ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd), check=True, shell=is_win)


def sync_ui_bundle(force_rebuild: bool = False) -> None:
    if force_rebuild or not (FRONTEND_OUT / "index.html").exists():
        run_step(["pnpm", "build"], FRONTEND_DIR)
    if DESKTOP_UI.exists():
        shutil.rmtree(DESKTOP_UI)
    shutil.copytree(FRONTEND_OUT, DESKTOP_UI)
    print(f"[FinSystems] Synced static UI bundle -> {DESKTOP_UI}")


def main() -> None:
    force = "--rebuild-ui" in sys.argv
    sync_ui_bundle(force_rebuild=force)
    electron_bin = (
        DESKTOP_DIR / "node_modules" / ".bin" / ("electron.cmd" if sys.platform == "win32" else "electron")
    )
    if not electron_bin.exists():
        run_step(["pnpm", "install"], DESKTOP_DIR)

    # Clear ELECTRON_RUN_AS_NODE in case parent IDE/terminal sets it!
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    extra_args = [a for a in sys.argv[1:] if a != "--rebuild-ui"]
    subprocess.run([str(electron_bin), ".", *extra_args], cwd=str(DESKTOP_DIR), check=True, env=env)


if __name__ == "__main__":
    main()
