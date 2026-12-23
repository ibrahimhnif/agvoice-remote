#!/usr/bin/env python3
"""
AGVoice Remote v2.1 — Pin-Header Edition 3D-Printed Case Generator (SolidCraft)
===============================================================================
Designed specifically for the v2.1 1-Layer Bottom-Copper (B.Cu) Pin-Header Carrier PCB
(38.0 x 114.0 x 1.6 mm), allowing ESP32-S3, GY-PCM5102, and TP4056 to mount using
standard 2.54 mm male pin headers (zero castellated soldering, zero Kapton under modules!).

Includes a drop-in 0.8 mm solid PLA Battery Shield (BattShield_v21) separating the
PH 603048 LiPo battery from trimmed B.Cu solder joints underneath the PCB (zero supports!).

Dimensions: 43.2 x 119.2 x 23.2 mm (18 mm shorter & 2 mm narrower than v1!)
Parts (8 printable parts, zero supports):
  1. BottomShell_v21  — LiPo bay + 5x M2 standoffs + PCB ledges
  2. BattShield_v21   — Drop-in 0.8 mm solid PLA shield over LiPo (prints flat in 2 min!)
  3. TopShell_v21     — Pin-header height headroom + side slider slot + port cutouts + INMP441 collar
  4. PowerSlider_v21  — Custom L-shaped side-actuated slider cap (2.4x2.4mm socket onto vertical SS12D00, pokes out LEFT wall!)
  5. BtnPTT_v21       — Orange PTT cap with self-centering Ø4.0x0.9mm tactile plunger socket!
  6. BtnPin_v21       — Blue PIN cap with self-centering Ø4.0x0.9mm tactile plunger socket!
  7. BtnCancel_v21    — Gray Cancel cap with self-centering Ø4.0x0.9mm tactile plunger socket!
  8. LedDiffuser_v21  — RGB light bar diffuser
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
# Master Dimensions (100% locked to pcb_v2_pinheader/generate_pcb_v21_bcu.py!)
# ---------------------------------------------------------------------------
PCB_W = 38.0
PCB_L = 114.0
PCB_T = 1.6
PCB_CLEAR = 0.40

W = PCB_W + 2 * PCB_CLEAR + 2 * 2.2   # 43.2 mm (X: -21.6 .. +21.6)
L = PCB_L + 2 * PCB_CLEAR + 2 * 2.2   # 119.2 mm (Y: -59.6 .. +59.6)
H = 23.2                              # Total height (Z: 0.0 .. 23.2) for standard 2.54mm pin headers!
WALL = 2.2
FLOOR_T = 1.6
ROOF_T = 1.6
CORNER_R = 5.4

INNER_W = W - 2 * WALL                # 38.8 mm (X: -19.4 .. +19.4)
INNER_L = L - 2 * WALL                # 114.8 mm (Y: -57.4 .. +57.4)
INNER_R = CORNER_R - WALL             # 3.2 mm

# Z-Stack (0.0 .. 23.2 mm)
BATT_BAY_TOP = 7.9                    # 6.3 mm clear above 1.6mm floor for PH 603048 (6.0mm thick)
SHIELD_T = 0.8                        # 0.8 mm drop-in PLA shield (Z = 7.9 .. 8.7)
SOLDER_GAP = 1.4                      # 1.4 mm clear gap for flush-trimmed B.Cu pins (Z = 8.7 .. 10.1)
PCB_Z0 = BATT_BAY_TOP + SHIELD_T + SOLDER_GAP  # 10.1 mm (bottom B.Cu surface)
PCB_Z1 = PCB_Z0 + PCB_T               # 11.7 mm (top bare FR4 surface = split seam!)
SPLIT_Z = PCB_Z1                      # 11.7 mm
HEADER_H = 2.54                       # Standard 2.54 mm male pin header black plastic height!

LIP_H = 1.2
LIP_W = 0.90
LIP_GAP = 0.20

# Exact M2 mounting holes matching pcb_v2_pinheader/generate_pcb_v21_bcu.py!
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

# Exact button centers matching pcb_v2_pinheader/generate_pcb_v21_bcu.py!
BTN_PTT    = (+0.5, +11.5)
BTN_PIN    = (-4.0,  -6.5)
BTN_CANCEL = (+9.2,  -6.5)

PTT_CAP_D = 17.5
SEC_CAP_D = 10.2
CAP_CLEAR = 0.22                      # Tight anti-wobble FDM radial clearance (0.44mm diametral -> smooth, zero ojleg!)
CAP_FLANGE_EXTRA = 0.98               # Secondary flange OD = 10.2 + 2*(0.22+0.98) = 12.6mm (0.6mm gap between Pin & Cancel!)
SW_PLUNGER_TOP_Z = PCB_Z1 + 5.0       # 16.7 mm (top of 6x6x5.0mm tactile switch plunger)
CAP_SOCKET_DEPTH = 0.90               # Half-depth self-centering pocket over 1.5mm plunger (0.6mm clear above 15.2mm body!)
CAP_SOCKET_D = 3.75                   # Precision slip-fit pocket for Ø3.5mm tactile switch plunger (0.125mm/side -> zero wobble!)
CAP_BASE_Z = SW_PLUNGER_TOP_Z - CAP_SOCKET_DEPTH  # 15.8 mm (bottom rim of button cap)
BTN_COLLAR_H = 1.20                   # 1.2mm internal guide collar under roof -> 2.8mm total cylindrical guide length (anti-tilt!)
CAP_FLANGE_TOP = H - ROOF_T - BTN_COLLAR_H - 0.20  # 20.2 mm (0.20mm crisp vertical stop under 20.4mm guide collar -> zero Z-rattle!)
CAP_TOP_Z = H + 1.5                   # 24.7 mm (+1.5 mm protrusion)

# Port & feature positions (relative to PCB_Z1 = 11.7 mm + HEADER_H = 2.54 mm for pin-header modules!)
ESP_Y_CTR = +37.0
ESP_USBC_Z = PCB_Z1 + HEADER_H + 3.2  # 17.44 mm on RIGHT (+X) wall (1.6 PCB + 1.6 USB-C center)
SW_X_CTR = -15.4                      # Vertical SS12D00 (straight legs, zero bending!) on PCB
SW_Y_CTR = +36.5
SW_KNOB_TOP_Z = PCB_Z1 + 3.5 + 3.5    # 18.7 mm (3.5mm body + 3.5mm vertical slider stem)
DAC_JACK_Y = -50.5
DAC_JACK_Z = PCB_Z1 + HEADER_H + 4.1  # 18.34 mm on LEFT (-X) wall (1.6 PCB + 2.5 jack center)
TP_X_CTR = +9.9
TP_USBC_Z = PCB_Z1 + HEADER_H + 3.2   # 17.44 mm on BOTTOM (-Y) wall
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
    # 1. Outer block Z = 0 .. SPLIT_Z (11.7 mm)
    b.rounded_rect_extrude("BotOuter", -W/2, -L/2, W/2, L/2, CORNER_R, 0.0, SPLIT_Z,
                           operation="new", body_name="BottomShell_v21")
    # 2. Alignment lip Z = SPLIT_Z .. SPLIT_Z + LIP_H
    b.rounded_rect_extrude("BotLipOut", -W/2 + LIP_W, -L/2 + LIP_W, W/2 - LIP_W, L/2 - LIP_W,
                           CORNER_R - LIP_W, SPLIT_Z, LIP_H,
                           operation="join", targets=["BottomShell_v21"])
    # 3. Hollow interior cavity Z = FLOOR_T (1.6) .. SPLIT_Z + LIP_H + 0.5
    b.rounded_rect_extrude("BotCavity", -INNER_W/2, -INNER_L/2, INNER_W/2, INNER_L/2, INNER_R,
                           FLOOR_T, SPLIT_Z + LIP_H - FLOOR_T + 0.5,
                           operation="cut", targets=["BottomShell_v21"])

    # 4. Internal PCB support ledges (Z = FLOOR_T .. PCB_Z0 = 10.1) along outer perimeter
    b.rect_extrude("LedgeL", -INNER_W/2, -52.0, -17.3, +42.0, FLOOR_T, PCB_Z0 - FLOOR_T,
                   operation="join", targets=["BottomShell_v21"])
    b.rect_extrude("LedgeR", +17.3, -52.0, +INNER_W/2, +48.0, FLOOR_T, PCB_Z0 - FLOOR_T,
                   operation="join", targets=["BottomShell_v21"])

    # 5. Battery bay retention walls (height up to BATT_BAY_TOP = 7.9 mm so drop-in BattShield_v21 rests cleanly on top!)
    #    Bottom wall has a wire-exit gap on the right (+X: +5..+15) for LiPo wires to route up to J_BAT!
    b.rect_extrude("BattWallBotL", -17.3, -23.4, +4.5, -22.0, FLOOR_T, BATT_BAY_TOP - FLOOR_T,
                   operation="join", targets=["BottomShell_v21"])
    b.rect_extrude("BattWallTop",  -17.3, +26.0, +17.3, +27.4, FLOOR_T, BATT_BAY_TOP - FLOOR_T,
                   operation="join", targets=["BottomShell_v21"])
    #    Side shield-support shelves (X: ±15.6 .. ±17.3, Z = FLOOR_T .. BATT_BAY_TOP = 7.9)
    b.rect_extrude("ShieldSeatL", -17.3, -22.0, -15.6, +26.0, FLOOR_T, BATT_BAY_TOP - FLOOR_T,
                   operation="join", targets=["BottomShell_v21"])
    b.rect_extrude("ShieldSeatR", +15.6, -22.0, +17.3, +26.0, FLOOR_T, BATT_BAY_TOP - FLOOR_T,
                   operation="join", targets=["BottomShell_v21"])

    # 6. 5x M2 PCB support standoffs (Z = FLOOR_T .. PCB_Z0 = 10.1) + through-holes + counterbores
    for name, bx, by in BOSSES:
        b.circle_extrude(f"BotBoss_{name}", bx, by, BOSS_OD, FLOOR_T, PCB_Z0 - FLOOR_T,
                         operation="join", targets=["BottomShell_v21"])
        b.circle_extrude(f"BotHole_{name}", bx, by, M2_CLEAR_D, -0.5, PCB_Z0 + 1.0,
                         operation="cut", targets=["BottomShell_v21"])
        b.circle_extrude(f"BotCB_{name}", bx, by, M2_CB_D, -0.2, M2_CB_DEPTH + 0.2,
                         operation="cut", targets=["BottomShell_v21"])

    # 7. Left wall is now 100% solid (SS12D00 mounts straight vertical with top PowerSlider_v21!)
    b.set_color("BottomShell_v21", "#262b33")


def build_battery_shield(b: Builder):
    """Drop-in 0.8 mm solid PLA barrier between LiPo 603048 and trimmed B.Cu solder joints!"""
    # Rests on ShieldSeatL/R + BattWallBotL/Top at Z = 7.9 .. 8.7 mm (1.4 mm clear under PCB_Z0 = 10.1!)
    b.rounded_rect_extrude("BattShieldPlate", -17.0, -23.0, +17.0, +27.0, 1.5,
                           BATT_BAY_TOP, SHIELD_T, operation="new", body_name="BattShield_v21")
    # Wire exit slot at bottom-right (+5.5 .. +14.5, Y = -23.5 .. -19.5) for LiPo red/black leads -> J_BAT!
    b.rect_extrude("BattShieldWireSlot", +5.5, -23.5, +14.5, -19.5,
                   BATT_BAY_TOP - 0.2, SHIELD_T + 0.4, operation="cut", targets=["BattShield_v21"])
    b.set_color("BattShield_v21", "#475569")


def build_top_shell(b: Builder):
    # 1. Outer block Z = SPLIT_Z (11.7) .. H (23.2)
    b.rounded_rect_extrude("TopOuter", -W/2, -L/2, W/2, L/2, CORNER_R, SPLIT_Z, H - SPLIT_Z,
                           operation="new", body_name="TopShell_v21")
    # 2. Hollow interior cavity Z = SPLIT_Z - 0.2 .. H - ROOF_T (21.6)
    b.rounded_rect_extrude("TopCavity", -INNER_W/2, -INNER_L/2, INNER_W/2, INNER_L/2, INNER_R,
                           SPLIT_Z - 0.2, (H - ROOF_T) - (SPLIT_Z - 0.2),
                           operation="cut", targets=["TopShell_v21"])
    # 3. Matching lip step recess along Z = SPLIT_Z .. SPLIT_Z + LIP_H + 0.25
    lip_rec = LIP_W - LIP_GAP
    b.rounded_rect_extrude("TopLipRecess", -W/2 + lip_rec, -L/2 + lip_rec, W/2 - lip_rec, L/2 - lip_rec,
                           CORNER_R - lip_rec, SPLIT_Z - 0.2, LIP_H + 0.45,
                           operation="cut", targets=["TopShell_v21"])

    # 4. 5x M2 upper clamping bosses (extend down to PCB_Z1 + 0.1 = 11.8 to clamp Carrier PCB!)
    for name, bx, by in BOSSES:
        b.circle_extrude(f"TopBoss_{name}", bx, by, BOSS_OD, PCB_Z1 + 0.1, (H - ROOF_T) - (PCB_Z1 + 0.1) + 0.3,
                         operation="join", targets=["TopShell_v21"])
        b.circle_extrude(f"TopPilot_{name}", bx, by, M2_PILOT_D, PCB_Z1 - 0.2, (H - ROOF_T) - PCB_Z1 - 0.6,
                         operation="cut", targets=["TopShell_v21"])

    # 5. INMP441 acoustic collar (hangs from roof Z=21.6 down to Z=19.0 -> clears ESP32 on pin headers!)
    b.circle_extrude("MicCollarOut", MIC_X, MIC_Y, 16.4, 19.0, (H - ROOF_T) - 19.0 + 0.3,
                     operation="join", targets=["TopShell_v21"])
    b.circle_extrude("MicCollarIn", MIC_X, MIC_Y, 14.6, 18.8, (H - ROOF_T) - 18.8,
                     operation="cut", targets=["TopShell_v21"])
    b.rect_extrude("MicWireNotch", MIC_X - 4.0, MIC_Y - 9.0, MIC_X + 4.0, MIC_Y - 6.0,
                   18.8, 2.2, operation="cut", targets=["TopShell_v21"])
    b.circle_extrude("MicGrilleC", MIC_X, MIC_Y, 1.5, H - ROOF_T - 0.3, ROOF_T + 0.8,
                     operation="cut", targets=["TopShell_v21"])
    for k in range(6):
        ang = math.radians(k * 60.0)
        b.circle_extrude(f"MicGrille_{k}", MIC_X + 3.0 * math.cos(ang), MIC_Y + 3.0 * math.sin(ang), 1.3,
                         H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v21"])

    # 6. 3x Button Holes WITH 1.2 mm internal anti-tilt guide collars (2.8 mm total stem guidance -> ZERO wobble!)
    for bname, (bx, by), cap_d in [("PTT", BTN_PTT, PTT_CAP_D), ("Pin", BTN_PIN, SEC_CAP_D), ("Cancel", BTN_CANCEL, SEC_CAP_D)]:
        hole_d = cap_d + 2 * CAP_CLEAR
        collar_od = hole_d + 2.0
        b.circle_extrude(f"Collar_{bname}", bx, by, collar_od,
                         H - ROOF_T - BTN_COLLAR_H, BTN_COLLAR_H + 0.3,
                         operation="join", targets=["TopShell_v21"])
        b.circle_extrude(f"Hole{bname}", bx, by, hole_d,
                         H - ROOF_T - BTN_COLLAR_H - 0.3, ROOF_T + BTN_COLLAR_H + 0.8,
                         operation="cut", targets=["TopShell_v21"])

    # 6b. Precision backstop guide rail behind PowerSlider_v21 (prevents inward rocking/wobble when pushed!)
    #     Sits at X = -12.85 .. -11.45, Y = 30.5 .. 42.5, Z = 16.0 .. 21.6 mm (6+ mm clear of ESP32!)
    b.rect_extrude("PwrSliderBackstop", -12.85, 30.5, -11.45, 42.5,
                   16.0, (H - ROOF_T) - 16.0 + 0.3, operation="join", targets=["TopShell_v21"])

    # 7. RGB LED Diffuser Bar Slot
    b.rounded_rect_extrude("LedSlot", LED_X - 7.2, LED_Y - 1.3, LED_X + 7.2, LED_Y + 1.3, 1.1,
                           H - ROOF_T - 0.3, ROOF_T + 0.8, operation="cut", targets=["TopShell_v21"])

    # 8. TP4056 Charge LED Pinholes on TopShell roof
    b.circle_extrude("ChgLed1", TP_X_CTR - 3.2, -46.5, 1.5, H - ROOF_T - 0.3, ROOF_T + 0.8,
                     operation="cut", targets=["TopShell_v21"])
    b.circle_extrude("ChgLed2", TP_X_CTR - 3.2, -43.5, 1.5, H - ROOF_T - 0.3, ROOF_T + 0.8,
                     operation="cut", targets=["TopShell_v21"])

    # 9. Side & Bottom Port Cutouts (exact Z for 2.54mm male pin headers!)
    #    a) ESP32-S3 USB-C on RIGHT (+X) wall
    b.slot_cut_yz("CutEspUSBC", W/2 + 0.5, ESP_Y_CTR, ESP_USBC_Z, 10.4, 4.8, WALL + 2.0,
                  targets=["TopShell_v21"], direction="negative")
    #    b) LEFT (-X) Side Wall Power Slider Slot for vertical SS12D00 + L-shaped PowerSlider_v21!
    #       Slot Y: 36.5 ± 4.2 (8.4 mm long -> exact ±1.7mm throw around 5.0mm tab), Z: 17.8 ± 2.0 (4.0 mm tall -> 0.20mm gap top/bot!)
    b.slot_cut_yz("CutSlideSw", -W/2 - 0.5, SW_Y_CTR, 17.8, 8.4, 4.0, WALL + 2.0,
                  targets=["TopShell_v21"], direction="positive")
    #    c) GY-PCM5102 3.5mm Audio Jack on LEFT (-X) wall + plug collar recess
    b.circle_extrude("CutJackHole", -W/2 - 0.5, DAC_JACK_Y, 7.6, DAC_JACK_Z, WALL + 2.5,
                     operation="cut", targets=["TopShell_v21"], axis=[1, 0, 0])
    b.circle_extrude("CutJackRecess", -W/2 - 0.5, DAC_JACK_Y, 8.8, DAC_JACK_Z, 1.0,
                     operation="cut", targets=["TopShell_v21"], axis=[1, 0, 0])
    #    d) TP4056 USB-C Charging Port on BOTTOM (-Y) wall
    b.slot_cut_xz("CutTpUSBC", -L/2 - 0.5, TP_X_CTR, TP_USBC_Z, 10.4, 4.8, WALL + 2.0,
                  targets=["TopShell_v21"], direction="positive")

    b.set_color("TopShell_v21", "#313844")


def build_power_slider(b: Builder):
    """Precision 4-side-guided L-shaped side-actuated slider cap: ZERO wobble / ojleg!
    Slips onto vertical SS12D00 knob (2.25x2.25mm socket), guided by left wall, backstop rib, and ceiling."""
    # 1. Inner socket & 4-side-guided carriage (X: -19.25 .. -13.00 -> 0.15mm gap to left wall & backstop rib!,
    #    Y: 36.5 ± 4.8, Z: 16.0 .. 21.4 mm -> 0.20mm under 21.6mm ceiling = zero vertical tilt!)
    b.rounded_rect_extrude("PwrSliderInner",
                           -19.25, SW_Y_CTR - 4.8, -13.00, SW_Y_CTR + 4.8, 0.9,
                           16.0, 21.4 - 16.0, operation="new", body_name="PowerSlider_v21")
    # 2. Side thumb tab poking +1.2mm past outer LEFT wall X=-21.6 (X: -22.8 .. -18.8, Y: 36.5 ± 2.5, Z: 16.0 .. 19.6)
    #    Flush bottom at Z=16.0mm -> 100% support-free flat print! 0.20mm Z-clearance inside 4.0mm slot!
    b.rounded_rect_extrude("PwrSliderTab",
                           -W/2 - 1.2, SW_Y_CTR - 2.5, -18.8, SW_Y_CTR + 2.5, 1.1,
                           16.0, 19.6 - 16.0, operation="join", targets=["PowerSlider_v21"])
    # 3. Precision self-centering socket pocket (2.25 x 2.25 mm, Z: 15.8 .. 19.0 mm -> 0.125mm/side fit on 2.0x2.0mm knob!)
    b.rect_extrude("PwrSliderSocket",
                   SW_X_CTR - 1.125, SW_Y_CTR - 1.125, SW_X_CTR + 1.125, SW_Y_CTR + 1.125,
                   15.8, 19.0 - 15.8, operation="cut", targets=["PowerSlider_v21"])
    b.set_color("PowerSlider_v21", "#ef4444")


def build_button_cap(b: Builder, name: str, cx: float, cy: float, cap_d: float, color: str):
    """Support-free tactile button cap with half-depth (0.9mm) Ø4.0mm self-centering socket over Ø3.5mm switch plunger!"""
    flange_d = cap_d + 2 * (CAP_CLEAR + CAP_FLANGE_EXTRA)
    b.circle_extrude(f"{name}_Base", cx, cy, flange_d, CAP_BASE_Z, CAP_FLANGE_TOP - CAP_BASE_Z,
                     operation="new", body_name=name)
    b.circle_extrude(f"{name}_Stem", cx, cy, cap_d, CAP_FLANGE_TOP - 0.2,
                     CAP_TOP_Z - (CAP_FLANGE_TOP - 0.2),
                     operation="join", targets=[name])
    # Centered Ø4.0 mm x 0.9 mm deep blind socket at bottom (sits onto Ø3.5x1.5mm tactile switch plunger -> never slips!)
    b.circle_extrude(f"{name}_PlungerSocket", cx, cy, CAP_SOCKET_D,
                     CAP_BASE_Z - 0.1, CAP_SOCKET_DEPTH + 0.1,
                     operation="cut", targets=[name])
    b.set_color(name, color)


def build_led_diffuser(b: Builder):
    b.rounded_rect_extrude("LedFlange", LED_X - 8.2, LED_Y - 2.3, LED_X + 8.2, LED_Y + 2.3, 1.5,
                           H - ROOF_T - 1.2, 1.2, operation="new", body_name="LedDiffuser_v21")
    b.rounded_rect_extrude("LedBar", LED_X - 7.0, LED_Y - 1.1, LED_X + 7.0, LED_Y + 1.1, 0.9,
                           H - ROOF_T - 0.2, ROOF_T + 0.2, operation="join", targets=["LedDiffuser_v21"])
    b.set_color("LedDiffuser_v21", "#e2e8f0")


def build_printable_parts(b: Builder):
    build_bottom_shell(b)
    build_battery_shield(b)
    build_top_shell(b)
    build_power_slider(b)
    build_button_cap(b, "BtnPTT_v21",    BTN_PTT[0],    BTN_PTT[1],    PTT_CAP_D, "#f97316")
    build_button_cap(b, "BtnPin_v21",    BTN_PIN[0],    BTN_PIN[1],    SEC_CAP_D, "#3b82f6")
    build_button_cap(b, "BtnCancel_v21", BTN_CANCEL[0], BTN_CANCEL[1], SEC_CAP_D, "#94a3b8")
    build_led_diffuser(b)


def add_internal_mockups(b: Builder):
    # Carrier PCB v2.1 (B.Cu bottom copper)
    b.rounded_rect_extrude("MockPCB", -PCB_W/2, -PCB_L/2, PCB_W/2, PCB_L/2, 3.2, PCB_Z0, PCB_T,
                           operation="new", body_name="CarrierPCB_v21")
    b.set_color("CarrierPCB_v21", "#16a34a")
    # LiPo PH 603048 underneath BattShield_v21
    b.rounded_rect_extrude("MockLiPo", -15.0, -21.5, +15.0, +25.5, 1.5, FLOOR_T + 0.15, 6.0,
                           operation="new", body_name="Mock_LiPo_603048")
    b.set_color("Mock_LiPo_603048", "#eab308")
    # Vertical SS12D00 body + knob
    b.rect_extrude("MockSwBody", SW_X_CTR - 1.75, SW_Y_CTR - 4.25, SW_X_CTR + 1.75, SW_Y_CTR + 4.25,
                   PCB_Z1, 3.5, operation="new", body_name="Mock_SS12D00")
    b.rect_extrude("MockSwKnob", SW_X_CTR - 1.0, SW_Y_CTR - 1.0, SW_X_CTR + 1.0, SW_Y_CTR + 1.0,
                   PCB_Z1 + 3.5, 3.5, operation="join", targets=["Mock_SS12D00"])
    b.set_color("Mock_SS12D00", "#cbd5e1")
    # 3x 6x6x5mm Tactile switches (body 3.5mm + Ø3.5x1.5mm plunger -> nests cleanly inside cap sockets!)
    for idx, (bx, by) in enumerate([BTN_PTT, BTN_PIN, BTN_CANCEL], 1):
        b.rect_extrude(f"MockBtnBody_{idx}", bx - 3.0, by - 3.0, bx + 3.0, by + 3.0,
                       PCB_Z1, 3.5, operation="new", body_name=f"Mock_Tactile_{idx}")
        b.circle_extrude(f"MockBtnPlung_{idx}", bx, by, 3.5,
                         PCB_Z1 + 3.5, 1.5, operation="join", targets=[f"Mock_Tactile_{idx}"])
        b.set_color(f"Mock_Tactile_{idx}", "#1e293b")
    # ESP32-S3 Super Mini ON 2.54mm male pin headers
    b.rect_extrude("MockESP32", 4.6 - 11.25, 37.0 - 9.0, 4.6 + 11.25, 37.0 + 9.0,
                   PCB_Z1 + HEADER_H, 4.8, operation="new", body_name="Mock_ESP32S3")
    b.set_color("Mock_ESP32S3", "#059669")
    # GY-PCM5102 ON 2.54mm male pin headers (total 6.6mm above header)
    b.rect_extrude("MockDAC", -17.75, -55.5, -0.75, -23.5,
                   PCB_Z1 + HEADER_H, 6.6, operation="new", body_name="Mock_PCM5102")
    b.set_color("Mock_PCM5102", "#7c3aed")
    # TP4056 ON 2.54mm male pin headers
    b.rect_extrude("MockTP", +1.3, -55.5, +18.5, -29.5,
                   PCB_Z1 + HEADER_H, 4.8, operation="new", body_name="Mock_TP4056")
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

    # 1. Build 7 printable parts + STEP export
    b = Builder()
    build_printable_parts(b)
    sc_json = ROOT / "agvoice_remote_v21.json"
    sc_path = ROOT / "agvoice_remote_v21.sc"
    step_path = EXPORTS / "agvoice_remote_v21.step"
    sc_json.write_text(json.dumps({"commands": b.cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", str(sc_json), "--save", str(sc_path), "--out", str(step_path), "--quality", "fine"])

    # Export print-ready 3MF (all 8 parts laid flat on print faces!) + individual STLs
    parts = [
        "BottomShell_v21", "BattShield_v21", "TopShell_v21", "PowerSlider_v21",
        "BtnPTT_v21", "BtnPin_v21", "BtnCancel_v21", "LedDiffuser_v21",
    ]
    export_cmds = [
        {
            "command": "file.export",
            "params": {
                "path": str(EXPORTS / "agvoice_remote_v21_print_plate.3mf"),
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
    exp_json = ROOT / "_export_v21.json"
    exp_json.write_text(json.dumps({"commands": export_cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", "--in", str(sc_path), str(exp_json)])
    exp_json.unlink(missing_ok=True)

    # 2. Build assembly with Carrier PCB + LiPo + Pin-Header Modules mockups
    b_asm = Builder()
    build_printable_parts(b_asm)
    add_internal_mockups(b_asm)
    asm_json = ROOT / "agvoice_remote_v21_assembly.json"
    asm_sc = ROOT / "agvoice_remote_v21_assembly.sc"
    asm_json.write_text(json.dumps({"commands": b_asm.cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", str(asm_json), "--save", str(asm_sc)])

    # 3. Render verification views
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "01_v21_hero_iso.png"),
        "--width", "1200", "--height", "900",
        "--view", "iso", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "02_v21_xray_pinheaders.png"),
        "--width", "1200", "--height", "900",
        "--view", "iso", "--no-grid", "--no-axes", "--quality", "fine",
        "--body", "TopShell_v21:opacity=0.22",
        "--body", "BottomShell_v21:opacity=0.45",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "03_v21_section_x0.png"),
        "--width", "1200", "--height", "700",
        "--section", "x=0.5",
        "--view", "right", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "04_v21_section_slider.png"),
        "--width", "1200", "--height", "700",
        "--section", "y=36.5",
        "--view", "back", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "05_v21_left_side.png"),
        "--width", "1200", "--height", "900",
        "--view", "left", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    print(f"\nPIN-HEADER CASE v2.1 DONE: {W:.1f} x {L:.1f} x {H:.1f} mm (8 support-free parts + PowerSlider + self-centering button sockets!)")


if __name__ == "__main__":
    main()
