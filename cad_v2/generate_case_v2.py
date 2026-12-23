#!/usr/bin/env python3
"""
AGVoice Remote v2 — Slim 3D-Printed Case Generator (SolidCraft)
===============================================================
Designed specifically to house the Makera Z1 Single-Sided Carrier PCB v2
(38.0 x 114.0 x 1.6 mm), eliminating SwitchPlate and all loose internal wiring!

Size comparison:
  - v1 (hand-wired + SwitchPlate): 45.0 x 137.0 x 21.5 mm (132.5 cm^3, 7 parts)
  - v2 (Makera Z1 Carrier PCB)   : 43.2 x 119.2 x 18.0 mm ( 92.7 cm^3, 6 parts -> 30% smaller!)

Z-Stack (0.0 .. 18.0 mm):
  - Z =  0.0 ..  1.6 : BottomShell floor (1.6 mm)
  - Z =  1.6 ..  8.0 : PH 603048 LiPo battery bay (6.4 mm clear) + PCB perimeter ledges & 5x M2 standoffs
  - Z =  8.0 ..  9.6 : Makera Z1 Carrier PCB (1.6 mm FR-1/FR-4) — split seam at Z = 9.6!
  - Z =  9.6 .. 14.6 : 3x 6x6x5mm SMD-bent tactile switches, ESP32-S3, TP4056, SS12D00
  - Z =  9.6 .. 15.8 : GY-PCM5102 (3.5mm jack out left -X wall at Y=-50.5, Z=13.2)
  - Z = 14.6 .. 15.8 : Captured button cap flanges (0.6 mm travel below TopShell roof)
  - Z = 16.4 .. 18.0 : TopShell roof (1.6 mm) + INMP441 acoustic grille/collar + LED diffuser bar
  - Z = 18.0 .. 19.5 : Button cap tactile protrusion (+1.5 mm)
"""

import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPORTS = ROOT / "exports"
STL_DIR = EXPORTS / "stl"
RENDERS = ROOT / "renders"

# ---------------------------------------------------------------------------
# Master Dimensions (100% locked to pcb/generate_carrier_pcb.py!)
# ---------------------------------------------------------------------------
PCB_W = 38.0
PCB_L = 114.0
PCB_T = 1.6
PCB_CLEAR = 0.40

W = PCB_W + 2 * PCB_CLEAR + 2 * 2.2   # 43.2 mm (X: -21.6 .. +21.6)
L = PCB_L + 2 * PCB_CLEAR + 2 * 2.2   # 119.2 mm (Y: -59.6 .. +59.6)
H = 18.0                              # Total height (Z: 0.0 .. 18.0)
WALL = 2.2
FLOOR_T = 1.6
ROOF_T = 1.6
CORNER_R = 5.4
CHAMFER_EXT = 1.3

INNER_W = W - 2 * WALL                # 38.8 mm (X: -19.4 .. +19.4)
INNER_L = L - 2 * WALL                # 114.8 mm (Y: -57.4 .. +57.4)
INNER_R = CORNER_R - WALL             # 3.2 mm (matches PCB corner radius!)

PCB_Z0 = 8.0                          # Bottom of Carrier PCB (6.4mm clear above 1.6mm floor for 603048 LiPo!)
PCB_Z1 = PCB_Z0 + PCB_T               # 9.6 mm (top of Carrier PCB = split seam!)
SPLIT_Z = PCB_Z1                      # 9.6 mm
LIP_H = 1.2
LIP_W = 0.90
LIP_GAP = 0.20

# Exact M2 mounting holes matching pcb/generate_carrier_pcb.py MOUNT_HOLES!
BOSSES = [
    ("MH_TL", -16.0, +53.5),
    ("MH_TR", +14.8, +53.2),
    ("MH_ML", -16.0, +45.5),
    ("MH_MR", +15.6, -23.0),
    ("MH_BC",   0.0, -53.8),
]
BOSS_OD = 4.6
M2_CLEAR_D = 2.3
M2_CB_D = 4.4
M2_CB_DEPTH = 1.5
M2_PILOT_D = 1.75

# Exact button centers matching pcb/generate_carrier_pcb.py!
BTN_PTT    = (+0.5, +11.5)
BTN_PIN    = (-4.0,  -6.5)
BTN_CANCEL = (+9.2,  -6.5)

PTT_CAP_D = 17.5
SEC_CAP_D = 10.6
CAP_CLEAR = 0.40
CAP_FLANGE_EXTRA = 1.3
CAP_BASE_Z = PCB_Z1 + 5.0             # 14.6 mm (sits on 6x6x5.0mm switch plunger)
CAP_FLANGE_H = 1.2                    # 14.6 .. 15.8 mm (0.6mm below 16.4 roof)
CAP_TOP_Z = H + 1.5                   # 19.5 mm

# Port & feature positions (relative to PCB top Z = 9.6 mm)
ESP_Y_CTR = +37.0
ESP_USBC_Z = PCB_Z1 + 2.6             # 12.2 mm on RIGHT (+X) wall
SW_Y_CTR = +36.5
SW_Z_CTR = PCB_Z1 + 1.9               # 11.5 mm on LEFT (-X) wall
DAC_JACK_Y = -50.5
DAC_JACK_Z = PCB_Z1 + 3.6             # 13.2 mm on LEFT (-X) wall
TP_X_CTR = +9.9
TP_USBC_Z = PCB_Z1 + 2.6              # 12.2 mm on BOTTOM (-Y) wall
MIC_X, MIC_Y = 0.0, +49.0
LED_X, LED_Y = +4.6, +37.0


class Builder:
    def __init__(self):
        self.cmds = []
        self._sk_idx = 0

    def add(self, command: str, **params):
        self.cmds.append({"command": command, "params": params})

    def sk_name(self, prefix: str) -> str:
        self._sk_idx += 1
        return f"{prefix}_{self._sk_idx}"

    def rounded_rect_extrude(self, name, x0, y0, x1, y1, radius, z0, distance,
                             operation="new", body_name=None, targets=None, plane="XY"):
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane=plane, offset=round(z0, 4), name=sk)
        self.add("sketch.rectangle.rounded",
                 p0=[round(x0, 4), round(y0, 4)],
                 p1=[round(x1, 4), round(y1, 4)],
                 radius=round(radius, 4))
        self.add("sketch.finish")
        p = {"sketch": sk, "distance": round(distance, 4), "operation": operation, "name": name}
        if body_name:
            p["body_name"] = body_name
        if targets:
            p["targets"] = targets
        self.add("solid.extrude", **p)

    def rect_extrude(self, name, x0, y0, x1, y1, z0, distance,
                     operation="new", body_name=None, targets=None):
        p = {
            "corner": [round(x0, 4), round(y0, 4), round(z0, 4)],
            "length": round(x1 - x0, 4),
            "width": round(y1 - y0, 4),
            "height": round(distance, 4),
            "operation": operation,
            "name": name,
        }
        if body_name:
            p["body_name"] = body_name
        if targets:
            p["targets"] = targets
        self.add("solid.box", **p)

    def circle_extrude(self, name, cx, cy, diameter, z0, distance,
                       operation="new", body_name=None, targets=None, axis="Z"):
        p = {
            "base": [round(cx, 4), round(cy, 4), round(z0, 4)],
            "diameter": round(diameter, 4),
            "height": round(distance, 4),
            "operation": operation,
            "name": name,
        }
        if axis != "Z":
            p["axis"] = axis
        if body_name:
            p["body_name"] = body_name
        if targets:
            p["targets"] = targets
        self.add("solid.cylinder", **p)

    def slot_cut_xz(self, name, y_plane, cx, cz, slot_w, slot_h, depth, targets, direction="positive"):
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane="XZ", offset=round(y_plane, 4), name=sk)
        r = round(min(slot_w, slot_h) / 2.0 - 0.05, 4)
        self.add("sketch.rectangle.rounded",
                 p0=[round(cx - slot_w / 2.0, 4), round(-cz - slot_h / 2.0, 4)],
                 p1=[round(cx + slot_w / 2.0, 4), round(-cz + slot_h / 2.0, 4)],
                 radius=r)
        self.add("sketch.finish")
        self.add("solid.extrude", sketch=sk, distance=round(depth, 4), direction=direction,
                 operation="cut", targets=targets, name=name)

    def slot_cut_yz(self, name, x_plane, cy, cz, slot_w, slot_h, depth, targets, direction="negative"):
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane="YZ", offset=round(x_plane, 4), name=sk)
        r = round(min(slot_w, slot_h) / 2.0 - 0.05, 4)
        self.add("sketch.rectangle.rounded",
                 p0=[round(cy - slot_w / 2.0, 4), round(cz - slot_h / 2.0, 4)],
                 p1=[round(cy + slot_w / 2.0, 4), round(cz + slot_h / 2.0, 4)],
                 radius=r)
        self.add("sketch.finish")
        self.add("solid.extrude", sketch=sk, distance=round(depth, 4), direction=direction,
                 operation="cut", targets=targets, name=name)

    def set_color(self, body_name: str, hex_color: str):
        self.add("appearance.assign", bodies=[body_name], color=hex_color,
                 pbr={"metallic": 0.0, "roughness": 0.48, "dielectric_ior": 1.5})


def build_bottom_shell(b: Builder):
    # 1. Outer block Z = 0 .. SPLIT_Z (9.6 mm)
    b.rounded_rect_extrude("BotOuter", -W/2, -L/2, W/2, L/2, CORNER_R, 0.0, SPLIT_Z,
                           operation="new", body_name="BottomShell_v2")
    # 2. Alignment lip Z = SPLIT_Z .. SPLIT_Z + LIP_H
    b.rounded_rect_extrude("BotLipOut", -W/2 + LIP_W, -L/2 + LIP_W, W/2 - LIP_W, L/2 - LIP_W,
                           CORNER_R - LIP_W, SPLIT_Z, LIP_H,
                           operation="join", targets=["BottomShell_v2"])
    # 3. Hollow interior cavity Z = FLOOR_T (1.6) .. SPLIT_Z + LIP_H + 0.5
    b.rounded_rect_extrude("BotCavity", -INNER_W/2, -INNER_L/2, INNER_W/2, INNER_L/2, INNER_R,
                           FLOOR_T, SPLIT_Z + LIP_H - FLOOR_T + 0.5,
                           operation="cut", targets=["BottomShell_v2"])

    # 4. Internal PCB support ledges (Z = FLOOR_T .. PCB_Z0 = 8.0) along outer perimeter (clear of battery!)
    #    Left & right thin 1.6mm shelves below PCB edge (battery bay is X: -15.6 .. +15.6, shelves sit X: ±17.4 .. ±19.4)
    b.rect_extrude("LedgeL", -INNER_W/2, -52.0, -17.3, +42.0, FLOOR_T, PCB_Z0 - FLOOR_T,
                   operation="join", targets=["BottomShell_v2"])
    b.rect_extrude("LedgeR", +17.3, -52.0, +INNER_W/2, +48.0, FLOOR_T, PCB_Z0 - FLOOR_T,
                   operation="join", targets=["BottomShell_v2"])
    #    Low retention walls around PH 603048 LiPo battery bay (Y: -22.5 .. +26.5, height 3.0mm)
    b.rect_extrude("BattWallBot", -16.0, -23.5, +16.0, -22.2, FLOOR_T, 3.0,
                   operation="join", targets=["BottomShell_v2"])
    b.rect_extrude("BattWallTop", -16.0, +26.2, +16.0, +27.5, FLOOR_T, 3.0,
                   operation="join", targets=["BottomShell_v2"])

    # 5. 5x M2 PCB support standoffs (Z = FLOOR_T .. PCB_Z0 = 8.0) + through-holes + counterbores
    for name, bx, by in BOSSES:
        b.circle_extrude(f"BotBoss_{name}", bx, by, BOSS_OD, FLOOR_T, PCB_Z0 - FLOOR_T,
                         operation="join", targets=["BottomShell_v2"])
        b.circle_extrude(f"BotHole_{name}", bx, by, M2_CLEAR_D, -0.5, PCB_Z0 + 1.0,
                         operation="cut", targets=["BottomShell_v2"])
        b.circle_extrude(f"BotCB_{name}", bx, by, M2_CB_D, -0.2, M2_CB_DEPTH + 0.2,
                         operation="cut", targets=["BottomShell_v2"])

    # 6. Lower lip relief notches for ports near SPLIT_Z (so BottomShell lip doesn't block switches/ports)
    #    Left wall: SS12D00 switch (Y=+36.5) & 3.5mm jack (Y=-50.5)
    b.rect_extrude("LipCutSw", -W/2 - 0.5, SW_Y_CTR - 5.0, -INNER_W/2 + 0.5, SW_Y_CTR + 5.0,
                   SPLIT_Z - 0.2, LIP_H + 0.6, operation="cut", targets=["BottomShell_v2"])
    b.rect_extrude("LipCutJack", -W/2 - 0.5, DAC_JACK_Y - 5.0, -INNER_W/2 + 0.5, DAC_JACK_Y + 5.0,
                   SPLIT_Z - 0.2, LIP_H + 0.6, operation="cut", targets=["BottomShell_v2"])
    #    Right wall: ESP32 USB-C (Y=+37.0)
    b.rect_extrude("LipCutEsp", INNER_W/2 - 0.5, ESP_Y_CTR - 5.5, W/2 + 0.5, ESP_Y_CTR + 5.5,
                   SPLIT_Z - 0.2, LIP_H + 0.6, operation="cut", targets=["BottomShell_v2"])
    #    Bottom wall: TP4056 USB-C (X=+9.9)
    b.rect_extrude("LipCutTp", TP_X_CTR - 5.5, -L/2 - 0.5, TP_X_CTR + 5.5, -INNER_L/2 + 0.5,
                   SPLIT_Z - 0.2, LIP_H + 0.6, operation="cut", targets=["BottomShell_v2"])

    b.set_color("BottomShell_v2", "#262b33")


def build_top_shell(b: Builder):
    # 1. Outer block Z = SPLIT_Z (9.6) .. H (18.0)
    b.rounded_rect_extrude("TopOuter", -W/2, -L/2, W/2, L/2, CORNER_R, SPLIT_Z, H - SPLIT_Z,
                           operation="new", body_name="TopShell_v2")
    # 2. Hollow interior cavity Z = SPLIT_Z - 0.2 .. H - ROOF_T (16.4)
    b.rounded_rect_extrude("TopCavity", -INNER_W/2, -INNER_L/2, INNER_W/2, INNER_L/2, INNER_R,
                           SPLIT_Z - 0.2, (H - ROOF_T) - (SPLIT_Z - 0.2),
                           operation="cut", targets=["TopShell_v2"])
    # 3. Matching lip step recess along Z = SPLIT_Z .. SPLIT_Z + LIP_H + 0.25
    lip_rec = LIP_W - LIP_GAP
    b.rounded_rect_extrude("TopLipRecess", -W/2 + lip_rec, -L/2 + lip_rec, W/2 - lip_rec, L/2 - lip_rec,
                           CORNER_R - lip_rec, SPLIT_Z - 0.2, LIP_H + 0.45,
                           operation="cut", targets=["TopShell_v2"])

    # 4. 5x M2 upper clamping bosses (extend down to PCB_Z1 + 0.1 = 9.7 to clamp Carrier PCB!)
    for name, bx, by in BOSSES:
        b.circle_extrude(f"TopBoss_{name}", bx, by, BOSS_OD, PCB_Z1 + 0.1, (H - ROOF_T) - (PCB_Z1 + 0.1) + 0.3,
                         operation="join", targets=["TopShell_v2"])
        b.circle_extrude(f"TopPilot_{name}", bx, by, M2_PILOT_D, PCB_Z1 - 0.2, (H - ROOF_T) - PCB_Z1 - 0.6,
                         operation="cut", targets=["TopShell_v2"])

    # 5. INMP441 acoustic collar (hangs from roof Z=16.4 down to Z=14.0 -> 4.4mm clear above PCB!)
    b.circle_extrude("MicCollarOut", MIC_X, MIC_Y, 16.4, 14.0, (H - ROOF_T) - 14.0 + 0.3,
                     operation="join", targets=["TopShell_v2"])
    b.circle_extrude("MicCollarIn", MIC_X, MIC_Y, 14.6, 13.8, (H - ROOF_T) - 13.8,
                     operation="cut", targets=["TopShell_v2"])
    # Wire exit notch on bottom side (-Y) of collar
    b.rect_extrude("MicWireNotch", MIC_X - 4.0, MIC_Y - 9.0, MIC_X + 4.0, MIC_Y - 6.0,
                   13.8, 2.2, operation="cut", targets=["TopShell_v2"])
    # 7-hole acoustic grille on front face
    b.circle_extrude("MicGrilleC", MIC_X, MIC_Y, 1.5, H - ROOF_T - 0.3, ROOF_T + 0.8,
                     operation="cut", targets=["TopShell_v2"])
    for k in range(6):
        ang = math.radians(k * 60.0)
        b.circle_extrude(f"MicGrille_{k}", MIC_X + 3.0 * math.cos(ang), MIC_Y + 3.0 * math.sin(ang), 1.3,
                         H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v2"])

    # 6. 3x Button Holes
    b.circle_extrude("HolePTT", BTN_PTT[0], BTN_PTT[1], PTT_CAP_D + 2 * CAP_CLEAR,
                     H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v2"])
    b.circle_extrude("HolePin", BTN_PIN[0], BTN_PIN[1], SEC_CAP_D + 2 * CAP_CLEAR,
                     H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v2"])
    b.circle_extrude("HoleCancel", BTN_CANCEL[0], BTN_CANCEL[1], SEC_CAP_D + 2 * CAP_CLEAR,
                     H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v2"])

    # 7. RGB LED Diffuser Bar Slot (above ESP32-S3 RGB LED)
    b.rounded_rect_extrude("LedSlot", LED_X - 7.2, LED_Y - 1.3, LED_X + 7.2, LED_Y + 1.3, 1.1,
                           H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v2"])

    # 8. TP4056 Charge LED Pinholes on TopShell roof (Red charging / Blue full)
    b.circle_extrude("ChgLed1", TP_X_CTR - 3.2, -46.5, 1.5, H - ROOF_T - 0.3, ROOF_T + 0.8,
                     operation="cut", targets=["TopShell_v2"])
    b.circle_extrude("ChgLed2", TP_X_CTR - 3.2, -43.5, 1.5, H - ROOF_T - 0.3, ROOF_T + 0.8,
                     operation="cut", targets=["TopShell_v2"])

    # 9. Side & Bottom Port Cutouts
    #    a) ESP32-S3 USB-C on RIGHT (+X) wall
    b.slot_cut_yz("CutEspUSBC", W/2 + 0.5, ESP_Y_CTR, ESP_USBC_Z, 10.2, 4.6, WALL + 2.0,
                  targets=["TopShell_v2"], direction="negative")
    #    b) SS12D00 Slide Power Switch on LEFT (-X) wall
    b.slot_cut_yz("CutSlideSw", -W/2 - 0.5, SW_Y_CTR, SW_Z_CTR, 9.2, 3.8, WALL + 2.0,
                  targets=["TopShell_v2"], direction="positive")
    #    c) GY-PCM5102 3.5mm Audio Jack on LEFT (-X) wall + plug collar recess
    b.circle_extrude("CutJackHole", -W/2 - 0.5, DAC_JACK_Y, 7.6, DAC_JACK_Z, WALL + 2.5,
                     operation="cut", targets=["TopShell_v2"], axis=[1, 0, 0])
    b.circle_extrude("CutJackRecess", -W/2 - 0.5, DAC_JACK_Y, 9.2, DAC_JACK_Z, 1.1,
                     operation="cut", targets=["TopShell_v2"], axis=[1, 0, 0])
    #    d) TP4056 USB-C Charging Port on BOTTOM (-Y) wall
    b.slot_cut_xz("CutTpUSBC", -L/2 - 0.5, TP_X_CTR, TP_USBC_Z, 10.4, 4.6, WALL + 2.0,
                  targets=["TopShell_v2"], direction="positive")

    b.set_color("TopShell_v2", "#313844")


def build_button_cap(b: Builder, name: str, cx: float, cy: float, cap_d: float, color: str):
    flange_d = cap_d + 2 * (CAP_CLEAR + CAP_FLANGE_EXTRA)
    b.circle_extrude(f"{name}_Flange", cx, cy, flange_d, CAP_BASE_Z, CAP_FLANGE_H,
                     operation="new", body_name=name)
    b.circle_extrude(f"{name}_Stem", cx, cy, cap_d, CAP_BASE_Z + CAP_FLANGE_H - 0.2,
                     CAP_TOP_Z - (CAP_BASE_Z + CAP_FLANGE_H - 0.2),
                     operation="join", targets=[name])
    b.set_color(name, color)


def build_led_diffuser(b: Builder):
    # Flange sits inside roof at Z = 15.2..16.4, bar protrudes flush to Z = 18.0
    b.rounded_rect_extrude("LedFlange", LED_X - 8.2, LED_Y - 2.3, LED_X + 8.2, LED_Y + 2.3, 1.5,
                           15.2, (H - ROOF_T) - 15.2, operation="new", body_name="LedDiffuser_v2")
    b.rounded_rect_extrude("LedBar", LED_X - 7.0, LED_Y - 1.1, LED_X + 7.0, LED_Y + 1.1, 0.9,
                           H - ROOF_T - 0.2, ROOF_T + 0.2, operation="join", targets=["LedDiffuser_v2"])
    b.set_color("LedDiffuser_v2", "#e2e8f0")


def build_printable_parts(b: Builder):
    build_bottom_shell(b)
    build_top_shell(b)
    build_button_cap(b, "BtnPTT_v2",    BTN_PTT[0],    BTN_PTT[1],    PTT_CAP_D, "#f97316")
    build_button_cap(b, "BtnPin_v2",    BTN_PIN[0],    BTN_PIN[1],    SEC_CAP_D, "#3b82f6")
    build_button_cap(b, "BtnCancel_v2", BTN_CANCEL[0], BTN_CANCEL[1], SEC_CAP_D, "#94a3b8")
    build_led_diffuser(b)


def add_internal_mockups(b: Builder):
    # Carrier PCB (Makera Z1 1.6mm green FR1/FR4)
    b.rounded_rect_extrude("MockPCB", -PCB_W/2, -PCB_L/2, PCB_W/2, PCB_L/2, 3.2, PCB_Z0, PCB_T,
                           operation="new", body_name="CarrierPCB_v2")
    b.set_color("CarrierPCB_v2", "#16a34a")
    # LiPo PH 603048 underneath PCB
    b.rounded_rect_extrude("MockLiPo", -15.0, -21.5, +15.0, +25.5, 1.5, FLOOR_T + 0.2, 6.0,
                           operation="new", body_name="Mock_LiPo_603048")
    b.set_color("Mock_LiPo_603048", "#eab308")
    # ESP32-S3 Super Mini on TOP of PCB
    b.rect_extrude("MockESP32", 4.6 - 11.25, 37.0 - 9.0, 4.6 + 11.25, 37.0 + 9.0, PCB_Z1, 4.4,
                   operation="new", body_name="Mock_ESP32S3")
    b.set_color("Mock_ESP32S3", "#059669")
    # GY-PCM5102 on TOP of PCB (bottom-left)
    b.rect_extrude("MockDAC", -18.2, -55.5, -1.2, -23.5, PCB_Z1, 5.8,
                   operation="new", body_name="Mock_PCM5102")
    b.set_color("Mock_PCM5102", "#7c3aed")
    # TP4056 on TOP of PCB (bottom-right)
    b.rect_extrude("MockTP", +1.3, -55.5, +18.5, -29.5, PCB_Z1, 4.2,
                   operation="new", body_name="Mock_TP4056")
    b.set_color("Mock_TP4056", "#2563eb")


def run_cmd(args: list[str]):
    print("$", " ".join(args))
    res = subprocess.run(args, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr, file=sys.stderr)
        raise SystemExit(res.returncode)
    if res.stdout.strip():
        print(res.stdout.strip())


def main():
    EXPORTS.mkdir(parents=True, exist_ok=True)
    STL_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS.mkdir(parents=True, exist_ok=True)

    # 1. Build 6 printable parts + STEP export
    b = Builder()
    build_printable_parts(b)
    sc_json = ROOT / "agvoice_remote_v2.json"
    sc_path = ROOT / "agvoice_remote_v2.sc"
    step_path = EXPORTS / "agvoice_remote_v2.step"
    sc_json.write_text(json.dumps({"commands": b.cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", str(sc_json), "--save", str(sc_path), "--out", str(step_path), "--quality", "fine"])

    # Export print-ready 3MF (all bodies laid flat on print faces!) + individual STLs
    parts = ["BottomShell_v2", "TopShell_v2", "BtnPTT_v2", "BtnPin_v2", "BtnCancel_v2", "LedDiffuser_v2"]
    export_cmds = [
        {
            "command": "file.export",
            "params": {
                "path": str(EXPORTS / "agvoice_remote_v2_print_plate.3mf"),
                "lay_on_print_faces": True,
                "quality": "fine",
                "overwrite": True,
            },
        }
    ]
    for part in parts:
        export_cmds.append({
            "command": "file.export",
            "params": {
                "path": str(STL_DIR / f"{part}.stl"),
                "bodies": [part],
                "lay_on_print_faces": True,
                "quality": "fine",
                "overwrite": True,
            },
        })
    exp_json = ROOT / "_export_v2.json"
    exp_json.write_text(json.dumps({"commands": export_cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", "--in", str(sc_path), str(exp_json)])
    exp_json.unlink(missing_ok=True)

    # 2. Build assembly with Carrier PCB + LiPo + Modules mockups
    b_asm = Builder()
    build_printable_parts(b_asm)
    add_internal_mockups(b_asm)
    asm_json = ROOT / "agvoice_remote_v2_assembly.json"
    asm_sc = ROOT / "agvoice_remote_v2_assembly.sc"
    asm_json.write_text(json.dumps({"commands": b_asm.cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", str(asm_json), "--save", str(asm_sc)])

    # 3. Render verification views
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "01_v2_hero_iso.png"),
        "--width", "1200", "--height", "900",
        "--view", "iso", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "02_v2_xray_pcb.png"),
        "--width", "1200", "--height", "900",
        "--view", "iso", "--no-grid", "--no-axes", "--quality", "fine",
        "--body", "TopShell_v2:opacity=0.22",
        "--body", "BottomShell_v2:opacity=0.45",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "03_v2_section_x0.png"),
        "--width", "1200", "--height", "700",
        "--section", "x=0",
        "--view", "right", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    print(f"\nSLIM CASE v2 DONE: {W:.1f} x {L:.1f} x {H:.1f} mm (6 parts, zero SwitchPlate!)")


if __name__ == "__main__":
    main()
