"""Tiny forward-kinematics preview renderer for Spine skeleton JSON (region attachments, rotate/translate/scale).
Not a Spine runtime: no meshes, curves (linear only), shear, IK. Good enough to sanity-check a rig."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image


def _sample(frames, t, kind):
    ident = (0.0,) if kind == "rotate" else ((1.0, 1.0) if kind == "scale" else (0.0, 0.0))
    if not frames:
        return ident

    def val(f):
        return (f.get("value", f.get("angle", 0.0)),) if kind == "rotate" else (f.get("x", ident[0]), f.get("y", ident[1]))

    if t <= frames[0]["time"]:
        return val(frames[0])
    for a, b in zip(frames, frames[1:]):
        if a["time"] <= t <= b["time"]:
            k = 0 if b["time"] == a["time"] else (t - a["time"]) / (b["time"] - a["time"])
            if a.get("curve") == "stepped":
                k = 0
            return tuple(x + (y - x) * k for x, y in zip(val(a), val(b)))
    return val(frames[-1])


def render(skeleton_json: str, images_dir: str, animation: str | None = None, t: float = 0.0, scale: float = 0.4) -> Image.Image:
    d = json.loads(Path(skeleton_json).read_text(encoding="utf-8"))
    sk = d["skeleton"]
    W, H = int(sk["width"]), int(sk["height"])
    anim = d.get("animations", {}).get(animation, {}).get("bones", {}) if animation else {}
    world: dict[str, np.ndarray] = {}
    for b in d["bones"]:
        tl = anim.get(b["name"], {})
        x, y = b.get("x", 0.0), b.get("y", 0.0)
        rot, sx, sy = b.get("rotation", 0.0), b.get("scaleX", 1.0), b.get("scaleY", 1.0)
        if "translate" in tl:
            dx, dy = _sample(tl["translate"], t, "translate"); x += dx; y += dy
        if "rotate" in tl:
            rot += _sample(tl["rotate"], t, "rotate")[0]
        if "scale" in tl:
            kx, ky = _sample(tl["scale"], t, "scale"); sx *= kx; sy *= ky
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        local = np.array([[c * sx, -s * sy, x], [s * sx, c * sy, y], [0, 0, 1]])
        world[b["name"]] = local if "parent" not in b else world[b["parent"]] @ local
    canvas = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    skin = next(s for s in d["skins"] if s["name"] == "default")["attachments"]
    for slot in d["slots"]:
        att = skin.get(slot["name"], {}).get(slot.get("attachment"))
        if not att:
            continue
        img = Image.open(Path(images_dir) / f"{att.get('path', slot['attachment'])}.png").convert("RGBA")
        w, h = img.size
        # image px (u,v) -> bone-local spine coords -> world -> canvas px
        P = np.array([[1, 0, att.get("x", 0) - w / 2], [0, -1, att.get("y", 0) + h / 2], [0, 0, 1]])
        F = np.array([[1, 0, W / 2 + 0.0], [0, -1, H], [0, 0, 1]]) @ world[slot["bone"]] @ P
        inv = np.linalg.inv(F)
        layer = img.transform((W, H), Image.AFFINE, tuple(inv[:2].flatten()), resample=Image.BICUBIC)
        canvas = Image.alpha_composite(canvas, layer)
    return canvas.resize((int(W * scale), int(H * scale)), Image.LANCZOS)
