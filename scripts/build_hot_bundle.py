#!/usr/bin/env python3
"""Build lightweight In-App OTA Hot-Update Bundle (.tar.gz) & latest-manifest.json."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_OUT = ROOT / "frontend" / "out"
BACKEND_APP = ROOT / "backend" / "app"

MIN_SHELL_VERSION = "0.2.0"


def add_dir_to_tar(tar: tarfile.TarFile, src_dir: Path, arc_prefix: str) -> None:
    for file_path in sorted(src_dir.rglob("*")):
        if "__pycache__" in file_path.parts or file_path.suffix in (".pyc", ".pyo", ".DS_Store"):
            continue
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(src_dir).as_posix()
        arcname = f"{arc_prefix}/{rel}"
        info = tar.gettarinfo(str(file_path), arcname=arcname)
        info.uid = 0
        info.gid = 0
        info.uname = "root"
        info.gname = "root"
        with open(file_path, "rb") as fh:
            tar.addfile(info, fh)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build FinSystems OTA Hot Bundle")
    parser.add_argument("--version", required=True, help="Release version without v prefix (e.g. 0.2.0)")
    parser.add_argument("--repo", default="Kurisute/FinSystems", help="GitHub owner/repo")
    parser.add_argument("--out-dir", default=str(ROOT / "desktop" / "release-bundle"))
    parser.add_argument("--notes", default="", help="Release notes summary")
    parser.add_argument("--base-url", default="", help="Override download base URL (for local tests)")
    args = parser.parse_args()

    ver = args.version.lstrip("v")
    tag = f"v{ver}"
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not (FRONTEND_OUT / "index.html").exists():
        raise RuntimeError(f"Missing frontend static export at {FRONTEND_OUT}; run `pnpm --dir frontend build` first.")
    if not (BACKEND_APP / "__init__.py").exists():
        raise RuntimeError(f"Missing backend app package at {BACKEND_APP}.")

    bundle_filename = f"finsystems-bundle-{ver}.tar.gz"
    bundle_path = out_dir / bundle_filename

    with tarfile.open(bundle_path, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
        add_dir_to_tar(tar, FRONTEND_OUT, "ui")
        add_dir_to_tar(tar, BACKEND_APP, "backend/app")

    raw_bytes = bundle_path.read_bytes()
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    dl_base = args.base_url.rstrip("/") or f"https://github.com/{args.repo}/releases/download/{tag}"

    notes = args.notes.strip() or os.environ.get("RELEASE_NOTES", "").strip() or f"FinSystems {tag} 功能优化与体验升级。"

    manifest = {
        "version": ver,
        "minShellVersion": MIN_SHELL_VERSION,
        "publishedAt": datetime.now(timezone.utc).isoformat(),
        "bundleUrl": f"{dl_base}/{bundle_filename}",
        "bundleSize": len(raw_bytes),
        "sha256": sha256_hex,
        "releaseNotes": notes,
        "releaseUrl": f"https://github.com/{args.repo}/releases/tag/{tag}",
        "shellInstallers": {
            "darwin_arm64": f"{dl_base}/FinSystems-{ver}-mac-arm64.zip",
            "win32_x64": f"{dl_base}/FinSystems-Setup-{ver}-x64.exe",
        },
    }

    manifest_path = out_dir / "latest-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OTA Bundle] Created {bundle_path.name} ({len(raw_bytes) / 1024:.1f} KB, sha256={sha256_hex[:12]}...)")
    print(f"[OTA Manifest] Created {manifest_path}")


if __name__ == "__main__":
    main()
