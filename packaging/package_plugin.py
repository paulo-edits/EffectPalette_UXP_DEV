"""Build the UXP plugin package (.ccx) from the plugin's runtime files.

A .ccx is a plain zip of the plugin folder: deflate-compressed files, no directory entries, no
signature (that is what UDT's Package command produced). UDT, though, packages the whole folder
holding manifest.json - the repository root - so its .ccx shipped .git, companion/ and every doc.
This builds the package from exactly what scripts/stage-plugin.js stages into packaging/plugin-src/
(the files the plugin loads at runtime), and moves the previous package aside as
<name>.ccx.stale-<its version> so packaging/dist/ keeps exactly one .ccx for build_release.ps1.

    python packaging/package_plugin.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / "packaging" / "plugin-src"
CCX = ROOT / "packaging" / "dist" / "com.effectpalette.uxp_premierepro.ccx"


def stage() -> None:
    subprocess.run(["node", str(ROOT / "scripts" / "stage-plugin.js")], cwd=ROOT, check=True)


def set_previous_aside(ccx: Path) -> None:
    if not ccx.exists():
        return
    try:
        with zipfile.ZipFile(ccx) as old:
            version = json.loads(old.read("manifest.json"))["version"]
    except (KeyError, ValueError, zipfile.BadZipFile):
        version = "unknown"
    stale = ccx.with_name(f"{ccx.name}.stale-{version}")
    stale.unlink(missing_ok=True)
    ccx.rename(stale)


def build_ccx(staged: Path, ccx: Path) -> list[str]:
    """Zip every file under `staged` into `ccx`, paths relative to `staged`; returns the entry names."""
    files = sorted(path for path in staged.rglob("*") if path.is_file())
    ccx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ccx, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for path in files:
            package.write(path, path.relative_to(staged).as_posix())
    with zipfile.ZipFile(ccx) as package:
        if package.testzip() is not None:
            raise RuntimeError(f"{ccx} failed its own integrity check")
        return package.namelist()


def main() -> int:
    stage()
    manifest = json.loads((STAGED / "manifest.json").read_text(encoding="utf-8"))
    set_previous_aside(CCX)
    names = build_ccx(STAGED, CCX)
    print(f"Packaged plugin {manifest['id']} {manifest['version']}: {len(names)} files, "
          f"{CCX.stat().st_size / 1024:.0f} KB -> {CCX}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
