"""Rig + animate Pencil.psd using the spine-mcp tool functions."""
import sys
sys.path.insert(0, r"D:/OTHER_FOLDERS/Claude/MCP/spine-mcp")
import server as s

PSD = r"C:/Users/RK114187/Downloads/vecteezy_cartoon-happy-pencil-character-giving-thumb-up_47105499_579/Pencil.psd"
OUT = r"D:/OTHER_FOLDERS/Claude/MCP/spine-mcp/rigs/pencil"
J = OUT + "/pencil.json"

bones = [
    {"name": "body", "layer": "Torso", "pivot": [390, 1900]},                 # pivots at the pencil tip
    {"name": "face", "parent": "body", "pivot": [470, 830]},                  # control bone, moves the whole face
    {"name": "hand_right", "parent": "body", "layer": "Right_Hand", "pivot": [275, 1000]},   # raised arm, shoulder
    {"name": "hand_left", "parent": "body", "layer": "Left_Hand", "pivot": [665, 1085]},     # hip arm, shoulder
    {"name": "eye_right", "parent": "face", "layer": "Right_Eye", "pivot": "center"},
    {"name": "eye_left", "parent": "face", "layer": "Left_Eye", "pivot": "center"},
    {"name": "brow_right", "parent": "face", "layer": "Right_Eye_Brow", "pivot": "center"},
    {"name": "brow_left", "parent": "face", "layer": "Left_Eye_Brow", "pivot": "center"},
    {"name": "mouth", "parent": "face", "layer": "Mouth", "pivot": "center"},
]
r = s.spine_import_layers(PSD, OUT, bones, name="pencil", make_project=False)
print({k: r[k] for k in ("bones", "unmapped_layers", "problems")}, r["atlas"]["ok"], r["atlas"]["pages"])

osc = lambda anim, bone, prop, amp, per, dur, **kw: s.spine_add_oscillation(J, anim, bone, prop, amp, per, dur, **kw)

# ---------------- idle (2.4 s loop): breathing sway, waving finger hand, eyes look around, blink
s.spine_add_animation(J, "idle")
D = 2.4
osc("idle", "body", "rotate", 1.5, D, D)
osc("idle", "body", "scale_y", 0.012, D, D)
osc("idle", "face", "rotate", 1.2, D, D, phase=0.25)
osc("idle", "hand_right", "rotate", 7, 1.2, D)                    # finger-wag wave
osc("idle", "hand_left", "rotate", 2, D, D, phase=0.5)
for e in ("eye_left", "eye_right"):
    osc("idle", e, "x", 5, D, D)                                  # look left/right
    osc("idle", e, "y", 2, D, D, phase=0.25)
    s.spine_set_bone_keyframes(J, "idle", e, "scale", [
        {"time": 0, "x": 1, "y": 1}, {"time": 1.7, "x": 1, "y": 1},
        {"time": 1.78, "x": 1.05, "y": 0.08}, {"time": 1.88, "x": 1, "y": 1}, {"time": D, "x": 1, "y": 1}])
for b in ("brow_left", "brow_right"):
    osc("idle", b, "y", 3, 1.2, D, phase=0.25)
osc("idle", "mouth", "scale_y", 0.03, 1.2, D)

# ---------------- blink (0.4 s): eyes only, meant to be layered on another track over any base animation
s.spine_add_animation(J, "blink")
for e in ("eye_left", "eye_right"):
    s.spine_set_bone_keyframes(J, "blink", e, "scale", [
        {"time": 0, "x": 1, "y": 1}, {"time": 0.1, "x": 1.05, "y": 0.08}, {"time": 0.2, "x": 1, "y": 1}])

# ---------------- happy_bounce (1.2 s loop): two squash-and-stretch hops, big wave, wide eyes, raised brows, open mouth
s.spine_add_animation(J, "happy_bounce")
D, P = 1.2, 0.6
osc("happy_bounce", "body", "y", 35, P, D, offset=35, phase=-0.25)          # hop: 0 at landing, 70 at apex
osc("happy_bounce", "body", "scale_y", 0.06, P, D, phase=-0.25)             # squash on landing, stretch at apex
osc("happy_bounce", "body", "scale_x", -0.04, P, D, phase=-0.25)
osc("happy_bounce", "body", "rotate", 4, D, D)
osc("happy_bounce", "hand_right", "rotate", 20, P, D)                       # big wave
osc("happy_bounce", "hand_left", "rotate", 8, P, D, phase=0.25)
for e in ("eye_left", "eye_right"):
    osc("happy_bounce", e, "scale_x", 0.06, P, D, phase=-0.25)
    osc("happy_bounce", e, "scale_y", 0.06, P, D, phase=-0.25)
for b in ("brow_left", "brow_right"):
    osc("happy_bounce", b, "y", 8, P, D, offset=6, phase=-0.25)
osc("happy_bounce", "mouth", "scale_y", 0.12, P, D, phase=-0.25)
osc("happy_bounce", "mouth", "scale_x", 0.05, P, D, phase=-0.25)

# ---------------- wave (1.6 s loop): friendly hello with the raised hand
s.spine_add_animation(J, "wave")
D = 1.6
osc("wave", "hand_right", "rotate", 22, 0.8, D)
osc("wave", "body", "rotate", 2, D, D)
osc("wave", "face", "rotate", 2, D, D, phase=0.25)
osc("wave", "hand_left", "rotate", 2, D, D, phase=0.5)
for e in ("eye_left", "eye_right"):
    osc("wave", e, "x", -4, D, D)
for b in ("brow_left", "brow_right"):
    osc("wave", b, "y", 2, 0.8, D, offset=5)
osc("wave", "mouth", "scale_y", 0.05, 0.8, D)

# ---------------- talk (1.0 s loop): mouth flaps, head nods, hands gesture
s.spine_add_animation(J, "talk")
D = 1.0
osc("talk", "mouth", "scale_y", 0.18, 0.5, D, offset=0.1)
osc("talk", "mouth", "scale_x", -0.05, 0.5, D, phase=0.25)
osc("talk", "face", "rotate", 1.5, D, D)
osc("talk", "face", "y", 3, 0.5, D, phase=0.25)
osc("talk", "body", "rotate", 1, D, D, phase=0.25)
for b in ("brow_left", "brow_right"):
    osc("talk", b, "y", 4, 0.5, D, offset=2, phase=0.25)
osc("talk", "hand_right", "rotate", 5, D, D)
osc("talk", "hand_left", "rotate", 2, D, D, phase=0.5)

# ---------------- look_around (3.2 s loop): curious glance, head tilt, one raised brow, a blink
s.spine_add_animation(J, "look_around")
D = 3.2
for e in ("eye_left", "eye_right"):
    osc("look_around", e, "x", 8, D, D)
    osc("look_around", e, "y", 3, 1.6, D)
    s.spine_set_bone_keyframes(J, "look_around", e, "scale", [
        {"time": 0, "x": 1, "y": 1}, {"time": 2.0, "x": 1, "y": 1},
        {"time": 2.08, "x": 1.05, "y": 0.08}, {"time": 2.18, "x": 1, "y": 1}, {"time": D, "x": 1, "y": 1}])
osc("look_around", "face", "rotate", 3, D, D, phase=0.25)
osc("look_around", "body", "rotate", 2, D, D, phase=0.25)
osc("look_around", "brow_right", "y", 6, D, D, offset=4, phase=0.25)
osc("look_around", "brow_left", "y", 2, D, D, phase=0.25)
osc("look_around", "hand_right", "rotate", 3, D, D)

print(s.spine_validate(J))
print(s.spine_summary(J)["animations"])
print(s.spine_bone_tree(J))
print(s.spine_make_project(J, OUT + "/pencil.spine"))
