import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from PIL import Image
import spine_psd as P
import server


def make_folder(tmp_path, layers, canvas=(200, 400), pivots=None):
    for n, (x, y, w, h) in layers.items():
        Image.new("RGBA", (w, h), (255, 0, 0, 255)).save(tmp_path / f"{n}.png")
    (tmp_path / "layout.json").write_text(json.dumps({
        "canvas": list(canvas), "pivots": pivots or {},
        "layers": [{"name": n, "x": v[0], "y": v[1]} for n, v in layers.items()]}))
    return str(tmp_path)


LAYERS = {"body": (70, 150, 60, 100), "head": (80, 80, 40, 60), "arm_left": (40, 150, 30, 90)}


def test_hierarchy_virtual_bones_and_order(tmp_path):
    ls, pv, w, h = P.layers_from_folder(make_folder(tmp_path, LAYERS))
    skel, unmapped = P.build_skeleton(ls, pv, w, h)
    names = [b["name"] for b in skel["bones"]]
    assert names == ["root", "hip", "torso", "chest", "neck", "head", "arm_left"]
    for i, b in enumerate(skel["bones"]):                      # parents precede children
        assert "parent" not in b or b["parent"] in names[:i]
    assert [s["name"] for s in skel["slots"]] == ["torso", "head", "arm_left"]   # input order = draw order; body -> torso
    assert unmapped == []


def test_pivot_is_joint_edge_and_attachment_offset(tmp_path):
    ls, pv, w, h = P.layers_from_folder(make_folder(tmp_path, LAYERS))
    skel, _ = P.build_skeleton(ls, pv, w, h)
    arm_att = skel["skins"][0]["attachments"]["arm_left"]["arm_left"]
    # arm box is 90 tall, pivot at its top edge -> image centre sits 45 below the bone
    assert arm_att["y"] == -45


def test_unmapped_layer_reported(tmp_path):
    d = dict(LAYERS, sparkle=(10, 10, 20, 20))
    ls, pv, w, h = P.layers_from_folder(make_folder(tmp_path, d))
    skel, unmapped = P.build_skeleton(ls, pv, w, h)
    assert unmapped == ["sparkle"]
    assert any(s["name"] == "sparkle" for s in skel["slots"])


def test_no_parts_raises(tmp_path):
    ls, pv, w, h = P.layers_from_folder(make_folder(tmp_path, {"foo": (0, 0, 10, 10)}))
    with pytest.raises(ValueError):
        P.build_skeleton(ls, pv, w, h)


def test_pivot_marker_override(tmp_path):
    ls, _, w, h = P.layers_from_folder(make_folder(tmp_path, LAYERS))
    skel, _ = P.build_skeleton(ls, {"head": (100, 100)}, w, h)
    assert skel["skins"][0]["attachments"]["head"]["head"]["y"] == pytest.approx((400 - 110) - (400 - 100))


def test_end_to_end_tool(tmp_path):
    src = make_folder(tmp_path / "src" if (tmp_path / "src").mkdir() is None else tmp_path, LAYERS)
    res = server.spine_import_psd(src, str(tmp_path / "out"), name="hero", make_project=True)
    assert res["problems"] == ["OK - no problems found"]
    assert (tmp_path / "out" / "hero.atlas").exists()
    assert (tmp_path / "out" / "hero.json").exists()
