"""MCP server for Spine 2D skeleton data files (.json, Spine 3.8 - 4.x format).

Stateless: every tool takes the path of a skeleton .json file, reads it, and
(for editing tools) writes it back. The first edit of a file creates a .bak copy.
Works offline - the Spine editor does not need to be running.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

import spine_cli

mcp = FastMCP("spine")

_backed_up: set[str] = set()


# ---------------------------------------------------------------- helpers
def _load(path: str) -> dict:
    p = Path(path)
    if p.suffix.lower() != ".json":
        raise ValueError("Only Spine JSON skeleton files (.json) are supported, not binary .skel.")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(path: str, data: dict) -> None:
    p = Path(path)
    if str(p) not in _backed_up and p.exists():
        shutil.copyfile(p, p.with_suffix(p.suffix + ".bak"))
        _backed_up.add(str(p))
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _bone(data: dict, name: str) -> dict:
    for b in data.get("bones", []):
        if b["name"] == name:
            return b
    raise ValueError(f"Bone '{name}' not found")


def _slot(data: dict, name: str) -> dict:
    for s in data.get("slots", []):
        if s["name"] == name:
            return s
    raise ValueError(f"Slot '{name}' not found")


def _anim(data: dict, name: str) -> dict:
    anims = data.get("animations", {})
    if name not in anims:
        raise ValueError(f"Animation '{name}' not found. Existing: {list(anims)}")
    return anims[name]


def _descendants(data: dict, name: str) -> set[str]:
    out = {name}
    changed = True
    while changed:
        changed = False
        for b in data.get("bones", []):
            if b.get("parent") in out and b["name"] not in out:
                out.add(b["name"])
                changed = True
    return out


def _anim_duration(anim: dict) -> float:
    t = 0.0

    def walk(node: Any) -> None:
        nonlocal t
        if isinstance(node, list):
            for item in node:
                if isinstance(item, dict) and "time" in item:
                    t = max(t, float(item["time"]))
                else:
                    walk(item)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)

    walk(anim)
    return t


# ---------------------------------------------------------------- read tools
@mcp.tool()
def spine_summary(path: str) -> dict:
    """Overview of a Spine skeleton file: version, size, and counts/names of bones, slots, skins, animations, events."""
    d = _load(path)
    sk = d.get("skeleton", {})
    return {
        "spine_version": sk.get("spine"),
        "width": sk.get("width"),
        "height": sk.get("height"),
        "images_path": sk.get("images"),
        "bones": len(d.get("bones", [])),
        "slots": len(d.get("slots", [])),
        "skins": [s.get("name") for s in d.get("skins", [])] if isinstance(d.get("skins"), list) else list(d.get("skins", {})),
        "animations": {n: round(_anim_duration(a), 4) for n, a in d.get("animations", {}).items()},
        "events": list(d.get("events", {})),
        "ik_constraints": [c["name"] for c in d.get("ik", [])],
        "transform_constraints": [c["name"] for c in d.get("transform", [])],
        "path_constraints": [c["name"] for c in d.get("path", [])],
    }


@mcp.tool()
def spine_bone_tree(path: str) -> str:
    """Indented text tree of the bone hierarchy with length, position and rotation."""
    d = _load(path)
    bones = d.get("bones", [])
    kids: dict[Optional[str], list[dict]] = {}
    for b in bones:
        kids.setdefault(b.get("parent"), []).append(b)
    lines: list[str] = []

    def rec(parent: Optional[str], depth: int) -> None:
        for b in kids.get(parent, []):
            lines.append(
                f"{'  ' * depth}{b['name']}  len={b.get('length', 0)} "
                f"pos=({b.get('x', 0)},{b.get('y', 0)}) rot={b.get('rotation', 0)}"
            )
            rec(b["name"], depth + 1)

    rec(None, 0)
    return "\n".join(lines) or "(no bones)"


@mcp.tool()
def spine_list_slots(path: str) -> list[dict]:
    """List slots in draw order with their bone, setup attachment and blend mode."""
    return [
        {"name": s["name"], "bone": s["bone"], "attachment": s.get("attachment"), "blend": s.get("blend", "normal")}
        for s in _load(path).get("slots", [])
    ]


@mcp.tool()
def spine_get_animation(path: str, animation: str) -> dict:
    """Return the full JSON of one animation."""
    return _anim(_load(path), animation)


@mcp.tool()
def spine_validate(path: str) -> list[str]:
    """Check for common errors: missing parents, duplicate names, slots/animations referencing missing bones or slots."""
    d = _load(path)
    problems: list[str] = []
    bone_names = [b["name"] for b in d.get("bones", [])]
    if len(set(bone_names)) != len(bone_names):
        problems.append("Duplicate bone names")
    for i, b in enumerate(d.get("bones", [])):
        if i == 0 and "parent" in b:
            problems.append(f"First bone '{b['name']}' must be the root (no parent)")
        if "parent" in b and b["parent"] not in bone_names:
            problems.append(f"Bone '{b['name']}' has missing parent '{b['parent']}'")
        if "parent" in b and b["parent"] in bone_names and bone_names.index(b["parent"]) > i:
            problems.append(f"Bone '{b['name']}' is listed before its parent '{b['parent']}'")
    slot_names = [s["name"] for s in d.get("slots", [])]
    if len(set(slot_names)) != len(slot_names):
        problems.append("Duplicate slot names")
    for s in d.get("slots", []):
        if s["bone"] not in bone_names:
            problems.append(f"Slot '{s['name']}' references missing bone '{s['bone']}'")
    for c in d.get("ik", []):
        for bn in c.get("bones", []) + [c.get("target")]:
            if bn not in bone_names:
                problems.append(f"IK constraint '{c.get('name')}' references missing bone '{bn}'")
    skins = d.get("skins", [])
    for skin in skins if isinstance(skins, list) else []:
        for sn, atts in skin.get("attachments", {}).items():
            if sn not in slot_names:
                problems.append(f"Skin '{skin.get('name')}' attaches to missing slot '{sn}'")
            for an_, att in atts.items():
                if att.get("type", "region") == "region" and (att.get("width", 1) <= 0 or att.get("height", 1) <= 0):
                    problems.append(f"Attachment '{an_}' in slot '{sn}' has non-positive size")
    for an, a in d.get("animations", {}).items():
        for bn in a.get("bones", {}):
            if bn not in bone_names:
                problems.append(f"Animation '{an}' animates missing bone '{bn}'")
        for sn in a.get("slots", {}):
            if sn not in slot_names:
                problems.append(f"Animation '{an}' animates missing slot '{sn}'")
        for kind in ("bones", "slots"):
            for target, timelines in a.get(kind, {}).items():
                for tl, frames in timelines.items():
                    times = [f.get("time", 0) for f in frames]
                    if times != sorted(times):
                        problems.append(f"Animation '{an}' {kind[:-1]} '{target}' timeline '{tl}' has unsorted keyframes")
    return problems or ["OK - no problems found"]


# ---------------------------------------------------------------- create / bones
@mcp.tool()
def spine_create_skeleton(path: str, width: float = 0, height: float = 0, spine_version: str = "4.2.0", overwrite: bool = False) -> str:
    """Create a new skeleton file containing only a 'root' bone."""
    p = Path(path)
    if p.exists() and not overwrite:
        raise ValueError(f"{path} exists; pass overwrite=true to replace it")
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "skeleton": {"spine": spine_version, "x": 0, "y": 0, "width": width, "height": height},
        "bones": [{"name": "root"}],
        "slots": [],
        "skins": [{"name": "default", "attachments": {}}],
        "animations": {},
    }
    _save(path, data)
    return f"Created {path}"


@mcp.tool()
def spine_add_bone(
    path: str, name: str, parent: str, length: float = 0, x: float = 0, y: float = 0,
    rotation: float = 0, scale_x: float = 1, scale_y: float = 1,
) -> str:
    """Add a bone as a child of `parent`."""
    d = _load(path)
    if any(b["name"] == name for b in d["bones"]):
        raise ValueError(f"Bone '{name}' already exists")
    _bone(d, parent)
    b: dict[str, Any] = {"name": name, "parent": parent}
    for key, val, default in (("length", length, 0), ("x", x, 0), ("y", y, 0), ("rotation", rotation, 0), ("scaleX", scale_x, 1), ("scaleY", scale_y, 1)):
        if val != default:
            b[key] = val
    d["bones"].append(b)
    _save(path, d)
    return f"Added bone '{name}' under '{parent}'"


@mcp.tool()
def spine_update_bone(path: str, name: str, properties: dict) -> str:
    """Set setup-pose properties on a bone. Keys use Spine names: length, x, y, rotation, scaleX, scaleY, shearX, shearY, transform, parent. Values equal to Spine defaults are removed."""
    d = _load(path)
    b = _bone(d, name)
    allowed = {"length", "x", "y", "rotation", "scaleX", "scaleY", "shearX", "shearY", "transform", "parent"}
    bad = set(properties) - allowed
    if bad:
        raise ValueError(f"Unknown properties {sorted(bad)}; allowed: {sorted(allowed)}")
    if "parent" in properties:
        if properties["parent"] in _descendants(d, name):
            raise ValueError("Cannot parent a bone to itself or its descendant")
        _bone(d, properties["parent"])
    defaults = {"length": 0, "x": 0, "y": 0, "rotation": 0, "scaleX": 1, "scaleY": 1, "shearX": 0, "shearY": 0}
    for k, v in properties.items():
        if k in defaults and v == defaults[k]:
            b.pop(k, None)
        else:
            b[k] = v
    _save(path, d)
    return f"Updated bone '{name}': {b}"


@mcp.tool()
def spine_remove_bone(path: str, name: str) -> str:
    """Remove a bone, all its descendants, and the slots, constraints and animation timelines that reference them."""
    d = _load(path)
    _bone(d, name)
    if d["bones"][0]["name"] == name:
        raise ValueError("Cannot remove the root bone")
    gone = _descendants(d, name)
    d["bones"] = [b for b in d["bones"] if b["name"] not in gone]
    dead_slots = {s["name"] for s in d.get("slots", []) if s["bone"] in gone}
    d["slots"] = [s for s in d.get("slots", []) if s["name"] not in dead_slots]
    for skin in d.get("skins", []) if isinstance(d.get("skins"), list) else []:
        for s in dead_slots:
            skin.get("attachments", {}).pop(s, None)
    for key in ("ik", "transform", "path"):
        if key in d:
            d[key] = [c for c in d[key] if not (set(c.get("bones", [])) & gone or c.get("target") in gone)]
    for a in d.get("animations", {}).values():
        for g in gone:
            a.get("bones", {}).pop(g, None)
        for s in dead_slots:
            a.get("slots", {}).pop(s, None)
    _save(path, d)
    return f"Removed bones {sorted(gone)} and slots {sorted(dead_slots)}"


# ---------------------------------------------------------------- slots
@mcp.tool()
def spine_add_slot(path: str, name: str, bone: str, attachment: Optional[str] = None, color: Optional[str] = None, blend: Optional[str] = None) -> str:
    """Add a slot (appended on top of the draw order). color is RRGGBBAA hex; blend is normal/additive/multiply/screen."""
    d = _load(path)
    _bone(d, bone)
    if any(s["name"] == name for s in d.get("slots", [])):
        raise ValueError(f"Slot '{name}' already exists")
    s: dict[str, Any] = {"name": name, "bone": bone}
    if color:
        s["color"] = color
    if attachment:
        s["attachment"] = attachment
    if blend and blend != "normal":
        s["blend"] = blend
    d.setdefault("slots", []).append(s)
    _save(path, d)
    return f"Added slot '{name}' on bone '{bone}'"


@mcp.tool()
def spine_add_region_attachment(path: str, slot: str, name: str, width: float, height: float, x: float = 0, y: float = 0, rotation: float = 0, skin: str = "default", image_path: Optional[str] = None) -> str:
    """Add a region (image) attachment for a slot in a skin."""
    d = _load(path)
    _slot(d, slot)
    skins = d.setdefault("skins", [{"name": "default", "attachments": {}}])
    target = next((s for s in skins if s.get("name") == skin), None)
    if target is None:
        raise ValueError(f"Skin '{skin}' not found")
    att: dict[str, Any] = {"width": width, "height": height}
    if image_path:
        att["path"] = image_path
    for k, v in (("x", x), ("y", y), ("rotation", rotation)):
        if v:
            att[k] = v
    target.setdefault("attachments", {}).setdefault(slot, {})[name] = att
    _save(path, d)
    return f"Added attachment '{name}' to slot '{slot}' in skin '{skin}'"


# ---------------------------------------------------------------- animations
@mcp.tool()
def spine_add_animation(path: str, name: str) -> str:
    """Create an empty animation."""
    d = _load(path)
    if name in d.setdefault("animations", {}):
        raise ValueError(f"Animation '{name}' already exists")
    d["animations"][name] = {}
    _save(path, d)
    return f"Added animation '{name}'"


@mcp.tool()
def spine_set_bone_keyframes(path: str, animation: str, bone: str, timeline: str, keyframes: list[dict]) -> str:
    """Replace one bone timeline in an animation.

    timeline: 'rotate' | 'translate' | 'scale' | 'shear'.
    keyframes: list of dicts, e.g.
      rotate:    {"time": 0.5, "value": 30}            (4.x: 'value'; 3.x: 'angle')
      translate: {"time": 0.5, "x": 10, "y": 5}
      scale:     {"time": 0.5, "x": 1.2, "y": 1.2}
      shear:     {"time": 0.5, "x": 5, "y": 0}
    Optional per-key "curve": "stepped" or a number (bezier c1 etc., as per Spine docs).
    """
    if timeline not in ("rotate", "translate", "scale", "shear"):
        raise ValueError("timeline must be rotate, translate, scale or shear")
    d = _load(path)
    _bone(d, bone)
    a = _anim(d, animation)
    frames = sorted(keyframes, key=lambda k: k["time"])
    for f in frames:
        if "time" not in f:
            raise ValueError("every keyframe needs 'time'")
    a.setdefault("bones", {}).setdefault(bone, {})[timeline] = frames
    _save(path, d)
    return f"Set {len(frames)} '{timeline}' keys on '{bone}' in '{animation}' (duration now {_anim_duration(a):.3f}s)"


@mcp.tool()
def spine_set_slot_keyframes(path: str, animation: str, slot: str, timeline: str, keyframes: list[dict]) -> str:
    """Replace one slot timeline. timeline: 'attachment' ({"time":0,"name":"img"} or name null) | 'rgba' ({"time":0,"color":"ffffffff"}) | 'rgb' ({"time":0,"color":"ffffff"})."""
    if timeline not in ("attachment", "rgba", "rgb", "alpha", "rgba2", "rgb2"):
        raise ValueError("unsupported slot timeline")
    d = _load(path)
    _slot(d, slot)
    a = _anim(d, animation)
    a.setdefault("slots", {}).setdefault(slot, {})[timeline] = sorted(keyframes, key=lambda k: k["time"])
    _save(path, d)
    return f"Set {len(keyframes)} '{timeline}' keys on slot '{slot}' in '{animation}'"


@mcp.tool()
def spine_remove_animation(path: str, name: str) -> str:
    """Delete an animation."""
    d = _load(path)
    _anim(d, name)
    del d["animations"][name]
    _save(path, d)
    return f"Removed animation '{name}'"


@mcp.tool()
def spine_duplicate_animation(path: str, source: str, new_name: str) -> str:
    """Copy an animation under a new name."""
    d = _load(path)
    src = _anim(d, source)
    if new_name in d["animations"]:
        raise ValueError(f"Animation '{new_name}' already exists")
    d["animations"][new_name] = json.loads(json.dumps(src))
    _save(path, d)
    return f"Duplicated '{source}' as '{new_name}'"


@mcp.tool()
def spine_retime_animation(path: str, animation: str, factor: float) -> str:
    """Scale every keyframe time in an animation by `factor` (2.0 = twice as slow, 0.5 = twice as fast)."""
    if factor <= 0:
        raise ValueError("factor must be > 0")
    d = _load(path)
    a = _anim(d, animation)

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                if isinstance(item, dict) and "time" in item:
                    item["time"] = round(float(item["time"]) * factor, 6)
                else:
                    walk(item)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)

    walk(a)
    _save(path, d)
    return f"Retimed '{animation}' by x{factor}; duration now {_anim_duration(a):.3f}s"


# ---------------------------------------------------------------- Spine CLI tools
@mcp.tool()
def spine_doctor() -> dict:
    """Report whether the Spine editor/CLI is found (and its version), plus Python deps. Run this first."""
    out: dict[str, Any] = {"spine_bin": spine_cli.spine_bin(), "cli_available": spine_cli.available()}
    if spine_cli.available():
        try:
            out.update(spine_cli.version())
        except Exception as e:  # noqa: BLE001
            out["version_error"] = str(e)
    else:
        out["hint"] = "Set SPINE_BIN to Spine.com (Windows) or the Spine binary. JSON editing tools work without it."
    return out


@mcp.tool()
def spine_project_info(path: str) -> str:
    """Bones/slots/animations of a .spine project or skeleton .json, as reported by Spine itself (needs Spine)."""
    return spine_cli.info(path)


@mcp.tool()
def spine_make_project(skeleton_json: str, out_spine: str, scale: float = 1.0) -> dict:
    """Import a skeleton .json into an editable .spine project (new or existing) so it opens in the Spine editor (needs Spine)."""
    return spine_cli.make_project(skeleton_json, out_spine, scale)


@mcp.tool()
def spine_export_project(project: str, out_dir: str, fmt: str = "json+pack", clean: bool = False) -> dict:
    """Export a .spine project to runtime data. fmt: json | binary | json+pack | binary+pack. clean=true runs animation clean-up first (needs Spine)."""
    return spine_cli.export_project(project, out_dir, fmt, clean)


@mcp.tool()
def spine_pack_atlas(images_dir: str, out_dir: str, name: str) -> dict:
    """Pack a folder of PNGs into <name>.atlas/.png with Spine's packer (4096 pages, so rigs stay on one page) (needs Spine)."""
    return spine_cli.pack_atlas(images_dir, out_dir, name)


@mcp.tool()
def spine_cleanup_animations(project: str) -> dict:
    """Run Spine's animation clean-up on a .spine project and save it in place (needs Spine)."""
    return spine_cli.cleanup_animations(project)


# ---------------------------------------------------------------- PSD import
def _source_layers(source: str, images_dir: str):
    import spine_psd
    if source.lower().endswith(".psd"):
        return spine_psd.read_psd(source, images_dir)
    return spine_psd.layers_from_folder(source)


@mcp.tool()
def spine_inspect_psd(source: str) -> dict:
    """Preview how a .psd (or folder with layout.json + PNGs) would be rigged: which layers map to which bones, which are unmapped. Writes nothing outside a temp folder."""
    import tempfile
    import spine_psd
    layers, pivots, w, h = _source_layers(source, tempfile.mkdtemp())
    mapped = {l.name: spine_psd.canonical(l.name) for l in layers if spine_psd.canonical(l.name)}
    return {"canvas": [w, h], "layers": [l.name for l in layers], "mapped": mapped,
            "unmapped": [l.name for l in layers if l.name not in mapped], "pivot_markers": sorted(pivots)}


@mcp.tool()
def spine_import_psd(source: str, out_dir: str, name: str = "", make_project: bool = False, spine_version: str = "4.2.0") -> dict:
    """Rig a layered .psd into <name>.json + <name>.atlas/.png (+ optional editable .spine). Layers named head, neck, chest, body/torso, hip, arm_left/right, hand_*, leg_*, foot_* become a joint-pivoted bone hierarchy; PSD order becomes draw order. Optional '<part>[pivot]' marker layers override a pivot. Also accepts a folder (layout.json + PNGs)."""
    import spine_psd
    name = name or Path(source).stem
    out = Path(out_dir)
    images = out / "images"
    layers, pivots, w, h = _source_layers(source, str(images))
    skel, unmapped = spine_psd.build_skeleton(layers, pivots, w, h, spine_version)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / f"{name}.json"
    json_path.write_text(json.dumps(skel, indent=2), encoding="utf-8")
    atlas = spine_cli.pack_atlas(str(images), str(out), name) if spine_cli.available() else spine_psd.shelf_pack(str(images), str(out), name)
    if not atlas.get("ok"):
        atlas = spine_psd.shelf_pack(str(images), str(out), name)
    res: dict[str, Any] = {"skeleton": str(json_path), "atlas": atlas, "bones": [b["name"] for b in skel["bones"]],
                           "unmapped_layers": unmapped, "problems": spine_validate(str(json_path))}
    if make_project:
        res["project"] = spine_cli.make_project(str(json_path), str(out / f"{name}.spine"))
    return res


@mcp.tool()
def spine_import_layers(source: str, out_dir: str, bones: list[dict], name: str = "", make_project: bool = False, spine_version: str = "4.2.0") -> dict:
    """Rig ANY layered .psd (or layout folder) from an explicit bone spec - for non-human characters.
    bones (parent-first): [{"name":"body","layer":"Torso","pivot":[390,1900]}, {"name":"arm","parent":"body","layer":"Hand","pivot":"top"}, {"name":"face","parent":"body","pivot":[470,830]}].
    pivot = [x,y] in PSD pixels (y down) or top|bottom|left|right|center of the layer box. A bone without 'layer' is a pure control bone. PSD layer order = draw order."""
    import spine_psd
    name = name or Path(source).stem
    out = Path(out_dir)
    images = out / "images"
    layers, _, w, h = _source_layers(source, str(images))
    skel, unmapped = spine_psd.build_custom_skeleton(layers, bones, w, h, spine_version)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / f"{name}.json"
    json_path.write_text(json.dumps(skel, indent=2), encoding="utf-8")
    atlas = spine_cli.pack_atlas(str(images), str(out), name) if spine_cli.available() else {"ok": False}
    if not atlas.get("ok"):
        atlas = spine_psd.shelf_pack(str(images), str(out), name)
    res: dict[str, Any] = {"skeleton": str(json_path), "atlas": atlas, "bones": [b["name"] for b in skel["bones"]],
                           "unmapped_layers": unmapped, "problems": spine_validate(str(json_path))}
    if make_project:
        res["project"] = spine_cli.make_project(str(json_path), str(out / f"{name}.spine"))
    return res


@mcp.tool()
def spine_add_oscillation(path: str, animation: str, bone: str, prop: str, amplitude: float, period: float,
                          duration: float, phase: float = 0.0, offset: float = 0.0, step: float = 0.1) -> str:
    """Smooth sine motion on one bone property, sampled into keyframes (loops cleanly when duration is a multiple of period).
    prop: rotate | x | y | scale_x | scale_y.  value(t) = base + offset + amplitude*sin(2*pi*(t/period + phase)).
    x/y/scale_* are offsets from the setup pose (scale is multiplicative around 1). Merges with an existing translate/scale timeline."""
    import math
    if prop not in ("rotate", "x", "y", "scale_x", "scale_y"):
        raise ValueError("prop must be rotate, x, y, scale_x or scale_y")
    if period <= 0 or duration <= 0 or step <= 0:
        raise ValueError("period, duration and step must be > 0")
    d = _load(path)
    _bone(d, bone)
    a = _anim(d, animation)
    n = max(1, round(duration / step))
    times = [round(duration * i / n, 6) for i in range(n + 1)]
    val = lambda t: round(offset + amplitude * math.sin(2 * math.pi * (t / period + phase)), 4)
    tl = {"rotate": "rotate", "x": "translate", "y": "translate", "scale_x": "scale", "scale_y": "scale"}[prop]
    base = 1.0 if tl == "scale" else 0.0
    store = a.setdefault("bones", {}).setdefault(bone, {})
    if tl == "rotate":
        store["rotate"] = [{"time": t, "value": val(t)} for t in times]
    else:
        old = {round(k["time"], 6): k for k in store.get(tl, [])}
        keys = []
        for t in times:
            k = dict(old.get(t, {"time": t}))
            k.setdefault("x", base)
            k.setdefault("y", base)
            ax = "x" if prop.endswith("x") else "y"
            k[ax] = round(base + val(t), 4) if tl == "scale" else val(t)
            k.pop("curve", None)
            keys.append(k)
        store[tl] = keys
    _save(path, d)
    return f"Added {prop} oscillation to '{bone}' in '{animation}' ({n + 1} keys)"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
