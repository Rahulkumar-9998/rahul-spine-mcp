"""PSD (or folder of cut-out PNGs) -> Spine skeleton JSON + atlas.

Conventions (ideas from spine2d-animation-mcp):
  * Layers named after body parts map to bones: head, neck, chest, torso/body, hip/pelvis,
    arm_left/right, hand_left/right, leg_left/right, foot_left/right.
  * Fixed hierarchy root > hip > torso > chest > neck > head; limbs off chest, legs off hip.
    Missing intermediate bones are created as empty positioned bones.
  * A bone pivots at the joint edge of its part (not the image centre), or at the centre of
    an optional marker layer named "<part>[pivot]".
  * PSD z-order becomes slot draw order. Unrecognised layers ride on the torso (or root) and
    are reported, never silently dropped.
Coordinates: origin = bottom-centre of canvas, +Y up (Spine).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = "root"
HIERARCHY = {
    "hip": ROOT, "torso": "hip", "chest": "torso", "neck": "chest", "head": "neck",
    "arm_left": "chest", "arm_right": "chest", "hand_left": "arm_left", "hand_right": "arm_right",
    "leg_left": "hip", "leg_right": "hip", "foot_left": "leg_left", "foot_right": "leg_right",
}
INTERMEDIATE = {"hip", "torso", "chest", "neck"}
ALIASES = {"body": "torso", "pelvis": "hip", "arm_l": "arm_left", "arm_r": "arm_right",
           "leg_l": "leg_left", "leg_r": "leg_right", "hand_l": "hand_left", "hand_r": "hand_right",
           "foot_l": "foot_left", "foot_r": "foot_right"}
# which edge of the part's box faces its parent joint
JOINT_SIDE = {"head": "bottom", "neck": "bottom", "arm_left": "top", "arm_right": "top",
              "hand_left": "top", "hand_right": "top", "leg_left": "top", "leg_right": "top",
              "foot_left": "top", "foot_right": "top"}
PIVOT_TAG = "[pivot]"


@dataclass
class Layer:
    name: str
    left: float
    top: float      # image-space (y down) box
    width: float
    height: float
    file: str       # png path


def _norm(n: str) -> str:
    return n.strip().lower().replace("-", "_").replace(" ", "_")


def canonical(name: str) -> str | None:
    k = _norm(name)
    return k if k in HIERARCHY else ALIASES.get(k)


def read_psd(psd_path: str, images_dir: str) -> tuple[list[Layer], dict[str, tuple[float, float]], int, int]:
    """Flatten each visible top-level layer to <images_dir>/<name>.png (bottom -> top order)."""
    from psd_tools import PSDImage

    psd = PSDImage.open(psd_path)
    Path(images_dir).mkdir(parents=True, exist_ok=True)
    layers: list[Layer] = []
    pivots: dict[str, tuple[float, float]] = {}
    for lay in psd:
        if not lay.is_visible():
            continue
        l, t, r, b = lay.bbox
        if r - l <= 0 or b - t <= 0:
            continue
        name = lay.name.strip()
        if name.lower().endswith(PIVOT_TAG):
            part = canonical(name[: -len(PIVOT_TAG)])
            if part:
                pivots[part] = ((l + r) / 2, (t + b) / 2)
            continue
        img = lay.composite()
        if img is None:
            continue
        f = str(Path(images_dir) / f"{name}.png")
        img.save(f)
        layers.append(Layer(name, l, t, r - l, b - t, f))
    return layers, pivots, psd.width, psd.height


def build_skeleton(layers: list[Layer], pivots: dict[str, tuple[float, float]], canvas_w: int,
                   canvas_h: int, spine_version: str = "4.2.0") -> tuple[dict, list[str]]:
    """Pure function: layers (+pivot overrides, image-space) -> (skeleton dict, unmapped layer names)."""

    def world(px: float, py: float) -> tuple[float, float]:   # image space -> spine space
        return px - canvas_w / 2, canvas_h - py

    parts: dict[str, Layer] = {}
    z: dict[str, int] = {}
    extra: list[Layer] = []
    for i, lay in enumerate(layers):
        p = canonical(lay.name)
        if p and p not in parts:
            parts[p] = lay
            z[p] = i
        else:
            extra.append(lay)
    if not parts:
        raise ValueError("No body-part layers recognised. Name layers like head, body, arm_left, leg_right...")

    needed: set[str] = set()
    for p in parts:
        cur = p
        needed.add(cur)
        while HIERARCHY[cur] != ROOT:
            cur = HIERARCHY[cur]
            needed.add(cur)
    chain = [p for p in HIERARCHY if p in needed]

    pivot_world: dict[str, tuple[float, float]] = {}
    for p in chain:                               # present parts first
        lay = parts.get(p)
        if p in pivots:
            pivot_world[p] = world(*pivots[p])
        elif lay:
            cx, cy = lay.left + lay.width / 2, lay.top + lay.height / 2
            side = JOINT_SIDE.get(p)
            if side == "top":
                cy = lay.top
            elif side == "bottom":
                cy = lay.top + lay.height
            pivot_world[p] = world(cx, cy)

    def descends(c: str, anc: str) -> bool:
        while c != ROOT:
            c = HIERARCHY[c]
            if c == anc:
                return True
        return False

    for p in chain:                               # virtual bones: average of present descendants
        if p not in pivot_world:
            ds = [pivot_world[c] for c in pivot_world if descends(c, p)]
            pivot_world[p] = (sum(x for x, _ in ds) / len(ds), sum(y for _, y in ds) / len(ds))

    bones: list[dict] = [{"name": ROOT}]
    for p in chain:
        par = HIERARCHY[p]
        px, py = pivot_world[p]
        ox, oy = (0.0, 0.0) if par == ROOT else pivot_world[par]
        b: dict = {"name": p, "parent": par}
        if round(px - ox, 3):
            b["x"] = round(px - ox, 3)
        if round(py - oy, 3):
            b["y"] = round(py - oy, 3)
        bones.append(b)

    slots: list[dict] = []
    atts: dict[str, dict] = {}
    anchor = "torso" if "torso" in needed else ROOT
    entries = [(z[p], p, parts[p], p) for p in parts] + [(i, lay.name, lay, anchor) for i, lay in enumerate(layers) if lay in extra]
    for _, name, lay, bone in sorted(entries, key=lambda e: e[0]):
        cx, cy = world(lay.left + lay.width / 2, lay.top + lay.height / 2)
        bx, by = pivot_world.get(bone, (0.0, 0.0))
        a: dict = {"name": name, "path": Path(lay.file).stem, "width": round(lay.width), "height": round(lay.height)}
        if round(cx - bx, 3):
            a["x"] = round(cx - bx, 3)
        if round(cy - by, 3):
            a["y"] = round(cy - by, 3)
        slots.append({"name": name, "bone": bone, "attachment": name})
        atts[name] = {name: a}

    skel = {
        "skeleton": {"spine": spine_version, "x": -canvas_w / 2, "y": 0, "width": canvas_w, "height": canvas_h},
        "bones": bones, "slots": slots,
        "skins": [{"name": "default", "attachments": atts}],
        "animations": {},
    }
    return skel, [l.name for l in extra]


def shelf_pack(images_dir: str, out_dir: str, name: str, max_size: int = 4096, pad: int = 2) -> dict:
    """Fallback atlas packer (Pillow, no Spine needed). Single page, Spine 4 atlas text format."""
    from PIL import Image

    files = sorted(Path(images_dir).glob("*.png"), key=lambda p: -Image.open(p).height)
    ims = [(p.stem, Image.open(p).convert("RGBA")) for p in files]
    x = y = row_h = page_w = 0
    placed = []
    for n, im in ims:
        w, h = im.size
        if x + w + pad > max_size:
            x, y, row_h = 0, y + row_h + pad, 0
        placed.append((n, im, x, y))
        x, row_h = x + w + pad, max(row_h, h)
        page_w = max(page_w, x)
    page_h = y + row_h
    if page_h > max_size:
        raise ValueError("Images do not fit on one 4096 page; use the Spine packer")
    page = Image.new("RGBA", (max(page_w, 1), max(page_h, 1)))
    lines = [f"{name}.png", f"\tsize: {page.width},{page.height}", "\tfilter: Linear,Linear", "\tpma: false"]
    for n, im, px, py in placed:
        page.paste(im, (px, py))
        lines += [n, f"\tbounds: {px},{py},{im.width},{im.height}"]
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    page.save(Path(out_dir) / f"{name}.png")
    (Path(out_dir) / f"{name}.atlas").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"ok": True, "atlas": str(Path(out_dir) / f"{name}.atlas"), "pages": 1, "log": "Pillow fallback packer"}


def layers_from_folder(folder: str) -> tuple[list[Layer], dict, int, int]:
    """Alternative input without a PSD: <folder>/layout.json {canvas:[w,h], layers:[{name,x,y}]} (x,y = top-left, y down)."""
    from PIL import Image

    lay = json.loads((Path(folder) / "layout.json").read_text(encoding="utf-8"))
    out = []
    for e in lay["layers"]:
        f = str(Path(folder) / f"{e['name']}.png")
        w, h = Image.open(f).size
        out.append(Layer(e["name"], e["x"], e["y"], w, h, f))
    return out, {k: tuple(v) for k, v in lay.get("pivots", {}).items()}, lay["canvas"][0], lay["canvas"][1]


def build_custom_skeleton(layers: list[Layer], bones: list[dict], canvas_w: int, canvas_h: int,
                          spine_version: str = "4.2.0") -> tuple[dict, list[str]]:
    """Rig arbitrary (non-human) art from an explicit bone spec.

    bones: [{"name", "parent" (default root), "layer" (optional, layer name -> slot+attachment on this bone),
             "pivot": [x, y] image px (y down) | "top"|"bottom"|"left"|"right"|"center" (edge of the layer box)}]
    Bones must be listed parent-first. Layers not named in the spec are reported and attached to root.
    Slot draw order = layer order.
    """
    def world(px: float, py: float) -> tuple[float, float]:
        return px - canvas_w / 2, canvas_h - py

    by_name = {l.name: l for l in layers}
    pivot_w: dict[str, tuple[float, float]] = {ROOT: (0.0, 0.0)}
    out_bones: list[dict] = [{"name": ROOT}]
    layer_bone: dict[str, str] = {}
    for spec in bones:
        n, par = spec["name"], spec.get("parent", ROOT)
        if par not in pivot_w:
            raise ValueError(f"Bone '{n}': parent '{par}' must be listed before it")
        lay = by_name.get(spec.get("layer")) if spec.get("layer") else None
        if spec.get("layer") and lay is None:
            raise ValueError(f"Bone '{n}': layer '{spec['layer']}' not found. Layers: {list(by_name)}")
        pv = spec.get("pivot", "center")
        if isinstance(pv, (list, tuple)):
            pw = world(float(pv[0]), float(pv[1]))
        else:
            if lay is None:
                raise ValueError(f"Bone '{n}': named pivot '{pv}' needs a layer; give [x, y] instead")
            cx, cy = lay.left + lay.width / 2, lay.top + lay.height / 2
            cx, cy = {"top": (cx, lay.top), "bottom": (cx, lay.top + lay.height), "left": (lay.left, cy),
                      "right": (lay.left + lay.width, cy), "center": (cx, cy)}[pv]
            pw = world(cx, cy)
        pivot_w[n] = pw
        ox, oy = pivot_w[par]
        b: dict = {"name": n, "parent": par}
        if round(pw[0] - ox, 3):
            b["x"] = round(pw[0] - ox, 3)
        if round(pw[1] - oy, 3):
            b["y"] = round(pw[1] - oy, 3)
        out_bones.append(b)
        if lay:
            layer_bone[lay.name] = n

    slots, atts, unmapped = [], {}, []
    for lay in layers:                                   # layer order = draw order
        bone = layer_bone.get(lay.name)
        if bone is None:
            unmapped.append(lay.name)
            bone = ROOT
        cx, cy = world(lay.left + lay.width / 2, lay.top + lay.height / 2)
        bx, by = pivot_w[bone]
        a: dict = {"path": Path(lay.file).stem, "width": round(lay.width), "height": round(lay.height)}
        if round(cx - bx, 3):
            a["x"] = round(cx - bx, 3)
        if round(cy - by, 3):
            a["y"] = round(cy - by, 3)
        slots.append({"name": lay.name, "bone": bone, "attachment": lay.name})
        atts[lay.name] = {lay.name: a}
    skel = {"skeleton": {"spine": spine_version, "x": -canvas_w / 2, "y": 0, "width": canvas_w, "height": canvas_h},
            "bones": out_bones, "slots": slots, "skins": [{"name": "default", "attachments": atts}], "animations": {}}
    return skel, unmapped
