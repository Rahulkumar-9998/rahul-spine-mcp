"""Wrappers around the licensed Spine command-line tool (headless).

Spine.com is the console launcher on Windows (Spine.exe is GUI-only and prints
nothing). Override the location with the SPINE_BIN environment variable.

Spine licence stays the user's own; nothing here bundles any Spine code.
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
from pathlib import Path

_DEFAULTS = {
    "Windows": [r"C:\Program Files\Spine\Spine.com", r"C:\Program Files\Spine\Spine.exe"],
    "Darwin": ["/Applications/Spine.app/Contents/MacOS/Spine"],
    "Linux": ["/opt/Spine/Spine", "/usr/local/bin/Spine"],
}
_NOISE = ("Spine Launcher", "Esoteric Software", "Starting:", "Licensed to:", "Windows ", "Mac OS", "Linux ")


def spine_bin() -> str | None:
    env = os.environ.get("SPINE_BIN")
    if env:
        return env if Path(env).exists() else None
    for c in _DEFAULTS.get(platform.system(), []):
        if Path(c).exists():
            return c
    return None


def available() -> bool:
    return spine_bin() is not None


def _run(args: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    b = spine_bin()
    if not b:
        raise RuntimeError("Spine not found. Install Spine or set the SPINE_BIN environment variable.")
    return subprocess.run([b, *args], capture_output=True, text=True, timeout=timeout)


def _clean(out: str) -> str:
    return "\n".join(l for l in out.splitlines() if l.strip() and not l.startswith(_NOISE)).strip()


def _log(r: subprocess.CompletedProcess) -> str:
    return _clean((r.stdout or "") + "\n" + (r.stderr or ""))


def version() -> dict:
    """Editor version/edition (e.g. 4.3.26 Enterprise). Licensee details are deliberately not returned."""
    r = _run(["--version"])
    text = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"^Spine (\d+\.\d+\.\d+)\s*(\w+)?", text, re.M)
    launcher = re.search(r"Spine Launcher (\S+)", text)
    return {"version": m.group(1) if m else None, "edition": m.group(2) if m else None,
            "launcher": launcher.group(1) if launcher else None}


def info(path: str) -> str:
    """Bones/slots/animations of a .spine project or skeleton .json (via `-i`)."""
    return _log(_run(["-i", path]))


def pack_atlas(images_dir: str, out_dir: str, name: str) -> dict:
    """Pack PNGs into <name>.atlas + <name>.png using Spine's packer.

    maxWidth/maxHeight 4096: the 2048 default splits large rigs onto two pages,
    and exports that copy only the first page silently break. Settings are passed
    as flags so nothing is written into the caller's images folder.
    """
    os.makedirs(out_dir, exist_ok=True)
    r = _run(["-i", images_dir, "-o", out_dir, "-n", name, "-p", name,
              "--set", "maxWidth=4096", "--set", "maxHeight=4096", "--set", "pot=false"])
    atlas = Path(out_dir) / f"{name}.atlas"
    pages = 0
    if atlas.exists():
        pages = sum(1 for l in atlas.read_text(encoding="utf-8").splitlines() if l.strip().lower().endswith(".png"))
    return {"ok": atlas.exists(), "atlas": str(atlas), "pages": pages, "log": _log(r)}


def make_project(skeleton_json: str, out_spine: str, scale: float = 1.0) -> dict:
    """Import a skeleton .json into a (new or existing) editable .spine project."""
    Path(out_spine).parent.mkdir(parents=True, exist_ok=True)
    args = ["-i", skeleton_json, "-o", out_spine, "-r"]
    if scale != 1.0:
        args[4:4] = ["-s", str(scale)]
    r = _run(args)
    return {"ok": Path(out_spine).exists() and r.returncode == 0, "project": out_spine, "log": _log(r)}


def export_project(project: str, out_dir: str, fmt: str = "json+pack", clean: bool = False) -> dict:
    """Export a .spine project to runtime data. fmt: json | binary | json+pack | binary+pack,
    or a path to an export-settings JSON."""
    os.makedirs(out_dir, exist_ok=True)
    args = ["-i", project, "-o", out_dir, "-e", fmt]
    if clean:
        args.insert(2, "-m")
    r = _run(args)
    return {"ok": r.returncode == 0, "out_dir": out_dir, "files": sorted(p.name for p in Path(out_dir).glob("*")), "log": _log(r)}


def cleanup_animations(project: str) -> dict:
    """Run Spine's animation clean-up (-m) and save the project in place."""
    r = _run(["-i", project, "-m"])
    return {"ok": r.returncode == 0, "log": _log(r)}
