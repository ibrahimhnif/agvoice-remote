#!/usr/bin/env python3
"""
AGVoice Remote — Parametric 3D-Printed Handheld Case Generator (SolidCraft)

Hardware targets:
  - ESP32-S3 Super Mini (33 GPIO, USB-C): 22.5 x 18.0 x 6.0 mm
  - GY-PCM5102 I2S Stereo DAC (3.5mm jack): 32.0 x 17.0 x 6.5 mm
  - INMP441 I2S MEMS Microphone (round): Ø14.0 x 2.2 mm
  - TP4056 USB-C LiPo Charger: 26.0 x 17.2 x 4.5 mm
  - 3.7V LiPo Pouch Battery bay: up to 49 x 33 x 8.5 mm (e.g. 603048 / 803040 / 503035)
  - SS-12D00G3 Mini Slide Power Switch: 8.7 x 4.0 x 3.8 mm
  - 3x 6x6mm Tactile Push Buttons (H=5.0mm) with 3D-printed captured caps
  - 5x M2x10mm self-tapping / machine screws

Coordinate system:
  - Origin (0, 0, 0) at bottom center of the remote
  - X: Left (-22.5) to Right (+22.5), total W = 45.0 mm
  - Y: Bottom/Ports (-67.0) to Top/Mic (+67.0), total L = 134.0 mm
  - Z: Back/Bottom (0.0) to Front/Top (21.5), split seam at Z = 13.0 mm
"""

import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPORTS = ROOT / "exports"
STL_DIR = EXPORTS / "stl"
RENDERS = ROOT / "renders"

# ---------------------------------------------------------------------------
# Master Dimensions (mm)
# ---------------------------------------------------------------------------
W = 45.0
L = 137.0
H = 21.5
WALL = 2.2
FLOOR_T = 2.0
ROOF_T = 2.0
CORNER_R = 5.5
CHAMFER_EXT = 1.5
SPLIT_Z = 13.0
LIP_H = 1.4
LIP_W = 0.95
LIP_GAP = 0.2

INNER_W = W - 2 * WALL        # 40.6 (X: -20.3 .. +20.3)
INNER_L = L - 2 * WALL        # 132.6 (Y: -66.3 .. +66.3)
INNER_R = CORNER_R - WALL     # 3.3

# Screw boss positions (5x M2)
BOSSES = [
    ("BotCtr", 0.0, -62.0),
    ("MidL", -17.3, -25.5),
    ("MidR", +17.3, -25.5),
    ("TopL", -16.5, +59.0),
    ("TopR", +16.5, +59.0),
]
BOSS_OD = 4.8
M2_CLEAR_D = 2.3     # Through-hole in bottom shell
M2_CB_D = 4.4        # Counterbore for M2 head
M2_CB_DEPTH = 1.8
M2_PILOT_D = 1.75    # Self-tapping pilot in top shell

# Button layout (on SwitchPlate above Battery Bay)
BTN_PTT = (0.0, +13.5)       # Big Push-to-Talk / Toggle
BTN_PIN = (-10.0, -6.5)      # Pin / Live Chat
BTN_CANCEL = (+10.0, -6.5)   # Cancel / Mode

PTT_CAP_D = 18.0
SEC_CAP_D = 11.0
CAP_CLEAR = 0.4              # Radial clearance in top shell hole
CAP_FLANGE_EXTRA = 1.4       # Flange wider than hole radius
CAP_BASE_Z = 17.0            # Rests on top of 6x6x5.0mm switch plunger
CAP_FLANGE_H = 1.6           # Flange Z = 17.0 .. 18.6 (0.9mm below 19.5 roof)
CAP_TOP_Z = H + 1.6          # 23.1mm (protrudes 1.6mm above front face)

# Module placements
DAC_X = -11.3                # GY-PCM5102 purple PCB (17.0 x 32.0mm, 3.5mm jack on long -X side!)
DAC_Y0 = -62.2               # PCB bottom edge (flush behind BotCtr boss at -62.0)
DAC_Y1 = -30.2               # PCB top edge (6-pin I2S header facing +Y toward ESP32)
DAC_Z_RAIL = 1.4             # Raised rail height above floor (PCB bottom = 3.4, top = 5.0)
DAC_JACK_Y = -57.2           # 3.5mm jack centerline (~5.0mm from bottom PCB edge, aligned w/ LROUT pin)
DAC_JACK_Z = 7.5             # 3.5mm jack centerline (2.5mm above PCB top)

TP_X = +11.3                 # TP4056 USB-C (17.5 x 26.4mm)
TP_Y0 = -62.7                # PCB bottom edge (USB-C protrudes toward -Y)
TP_Y1 = -36.3                # PCB top edge (26.4mm long)
TP_Z_RAIL = 1.4              # PCB bottom = 3.4
TP_USBC_Z = 6.6              # USB-C centerline

BATT_W = 33.0                # LiPo bay width (X: -16.5 .. +16.5)
BATT_Y0 = -22.3
BATT_Y1 = +29.7              # 52.0mm long (generous fit for PH 603048 + BMS + wire exit!)

ESP_Y_CTR = +41.0            # ESP32-S3 Super Mini (22.5 along X, 18.0 along Y)
ESP_X0 = -3.0                # Antenna end (open plastic to the left!)
ESP_X1 = +20.2               # USB-C end flush to inner right wall (+20.3)
ESP_Y0 = ESP_Y_CTR - 9.3     # +31.7 (18.6mm pocket)
ESP_Y1 = ESP_Y_CTR + 9.3     # +50.3
ESP_Z_RAIL = 2.0             # PCB bottom = 4.0, top = 5.6
ESP_USBC_Z = 7.2             # USB-C centerline on right wall

SW_Y_CTR = +41.0             # SS-12D00 Slide Power Switch on left wall
SW_Z_CTR = 7.4

LED_Y_CTR = +41.0            # RGB Status Light Bar above ESP32-S3
LED_BAR_W = 16.0
LED_BAR_H = 2.6

MIC_X = 0.0                  # INMP441 round mic (Ø14.0mm)
MIC_Y = +58.5
MIC_POCKET_D = 14.6


class Builder:
    def __init__(self):
        self.cmds = []
        self._sk_idx = 0

    def add(self, command: str, **params):
        self.cmds.append({"command": command, "params": params})

    def param(self, name: str, expr: str, unit: str | None = None):
        p = {"name": name, "expression": expr}
        if unit is not None:
            p["unit"] = unit
        self.add("parameters.add", **p)

    def sk_name(self, prefix: str) -> str:
        self._sk_idx += 1
        return f"{prefix}_{self._sk_idx}"

    def rounded_rect_extrude(
        self,
        name: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        radius: float,
        z0: float,
        distance: float,
        operation: str = "new",
        body_name: str | None = None,
        targets: list[str] | None = None,
        plane: str = "XY",
    ):
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane=plane, offset=z0, name=sk)
        self.add(
            "sketch.rectangle.rounded",
            p0=[round(x0, 4), round(y0, 4)],
            p1=[round(x1, 4), round(y1, 4)],
            radius=round(radius, 4),
        )
        self.add("sketch.finish")
        p = {
            "sketch": sk,
            "distance": round(distance, 4),
            "operation": operation,
            "name": name,
        }
        if body_name:
            p["body_name"] = body_name
        if targets:
            p["targets"] = targets
        self.add("solid.extrude", **p)

    def ring_extrude(
        self,
        name: str,
        outer_x0: float,
        outer_y0: float,
        outer_x1: float,
        outer_y1: float,
        outer_r: float,
        inner_x0: float,
        inner_y0: float,
        inner_x1: float,
        inner_y1: float,
        inner_r: float,
        z0: float,
        distance: float,
        operation: str = "join",
        targets: list[str] | None = None,
        body_name: str | None = None,
    ):
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane="XY", offset=z0, name=sk)
        self.add(
            "sketch.rectangle.rounded",
            p0=[round(outer_x0, 4), round(outer_y0, 4)],
            p1=[round(outer_x1, 4), round(outer_y1, 4)],
            radius=round(outer_r, 4),
        )
        self.add(
            "sketch.rectangle.rounded",
            p0=[round(inner_x0, 4), round(inner_y0, 4)],
            p1=[round(inner_x1, 4), round(inner_y1, 4)],
            radius=round(inner_r, 4),
        )
        self.add("sketch.finish")
        # Pick a point inside the ring (between outer_x1 and inner_x1, y=0)
        mid_x = round((outer_x1 + inner_x1) / 2.0, 4)
        p = {
            "sketch": sk,
            "profiles": [{"point": [mid_x, 0.0]}],
            "distance": round(distance, 4),
            "operation": operation,
            "name": name,
        }
        if targets:
            p["targets"] = targets
        if body_name:
            p["body_name"] = body_name
        self.add("solid.extrude", **p)

    def circle_ring_extrude(
        self,
        name: str,
        cx: float,
        cy: float,
        outer_d: float,
        inner_d: float,
        z0: float,
        distance: float,
        operation: str = "join",
        targets: list[str] | None = None,
        body_name: str | None = None,
    ):
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane="XY", offset=z0, name=sk)
        self.add("sketch.circle.center", center=[cx, cy], radius=round(outer_d / 2.0, 4))
        self.add("sketch.circle.center", center=[cx, cy], radius=round(inner_d / 2.0, 4))
        self.add("sketch.finish")
        mid_r = (outer_d + inner_d) / 4.0
        p = {
            "sketch": sk,
            "profiles": [{"point": [round(cx + mid_r, 4), round(cy, 4)]}],
            "distance": round(distance, 4),
            "operation": operation,
            "name": name,
        }
        if targets:
            p["targets"] = targets
        if body_name:
            p["body_name"] = body_name
        self.add("solid.extrude", **p)

    def box(
        self,
        name: str,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        operation: str = "join",
        targets: list[str] | None = None,
        body_name: str | None = None,
    ):
        p = {
            "corner": [round(x0, 4), round(y0, 4), round(z0, 4)],
            "length": round(x1 - x0, 4),
            "width": round(y1 - y0, 4),
            "height": round(z1 - z0, 4),
            "operation": operation,
            "name": name,
        }
        if targets:
            p["targets"] = targets
        if body_name:
            p["body_name"] = body_name
        self.add("solid.box", **p)

    def cyl(
        self,
        name: str,
        cx: float,
        cy: float,
        cz: float,
        diameter: float,
        height: float,
        axis: list[float] | str = "Z",
        operation: str = "join",
        targets: list[str] | None = None,
        body_name: str | None = None,
    ):
        p = {
            "base": [round(cx, 4), round(cy, 4), round(cz, 4)],
            "diameter": round(diameter, 4),
            "height": round(height, 4),
            "operation": operation,
            "name": name,
        }
        if axis != "Z":
            p["axis"] = axis
        if targets:
            p["targets"] = targets
        if body_name:
            p["body_name"] = body_name
        self.add("solid.cylinder", **p)

    def slot_cut_xz(
        self,
        name: str,
        y_plane: float,
        cx: float,
        cz: float,
        slot_w: float,
        slot_h: float,
        depth: float,
        targets: list[str],
        direction: str = "positive",
    ):
        """Horizontal pill slot on XZ plane (sketch x = +X, sketch y = -Z, normal = +Y)."""
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane="XZ", offset=round(y_plane, 4), name=sk)
        r = round(min(slot_w, slot_h) / 2.0 - 0.05, 4)
        self.add(
            "sketch.rectangle.rounded",
            p0=[round(cx - slot_w / 2.0, 4), round(-cz - slot_h / 2.0, 4)],
            p1=[round(cx + slot_w / 2.0, 4), round(-cz + slot_h / 2.0, 4)],
            radius=r,
        )
        self.add("sketch.finish")
        self.add(
            "solid.extrude",
            sketch=sk,
            distance=round(depth, 4),
            direction=direction,
            operation="cut",
            targets=targets,
            name=name,
        )

    def slot_cut_yz(
        self,
        name: str,
        x_plane: float,
        cy: float,
        cz: float,
        slot_w: float,
        slot_h: float,
        depth: float,
        targets: list[str],
        direction: str = "negative",
    ):
        """Horizontal pill slot on YZ plane (sketch x = +Y, sketch y = +Z, normal = +X)."""
        sk = self.sk_name(f"Sk_{name}")
        self.add("sketch.create", plane="YZ", offset=round(x_plane, 4), name=sk)
        r = round(min(slot_w, slot_h) / 2.0 - 0.05, 4)
        self.add(
            "sketch.rectangle.rounded",
            p0=[round(cy - slot_w / 2.0, 4), round(cz - slot_h / 2.0, 4)],
            p1=[round(cy + slot_w / 2.0, 4), round(cz + slot_h / 2.0, 4)],
            radius=r,
        )
        self.add("sketch.finish")
        self.add(
            "solid.extrude",
            sketch=sk,
            distance=round(depth, 4),
            direction=direction,
            operation="cut",
            targets=targets,
            name=name,
        )


def build_printable_parts(b: Builder):
    """Build all 7 printable bodies of AGVoice Remote."""
    # Register key design parameters for visibility in SolidCraft UI
    b.param("case_w", f"{W} mm")
    b.param("case_l", f"{L} mm")
    b.param("case_h", f"{H} mm")
    b.param("wall", f"{WALL} mm")
    b.param("split_z", f"{SPLIT_Z} mm")
    b.param("corner_r", f"{CORNER_R} mm")

    # =========================================================================
    # 1. BOTTOM SHELL (Z = 0.0 .. 13.0, plus alignment lip to 14.4)
    # =========================================================================
    b.rounded_rect_extrude(
        "BottomOuter",
        -W / 2, -L / 2, W / 2, L / 2, CORNER_R,
        z0=0.0, distance=SPLIT_Z,
        operation="new", body_name="BottomShell",
    )
    # 45° bottom outer chamfer for support-free FDM print & hand comfort
    b.add(
        "solid.chamfer",
        body="BottomShell",
        edges=[[0.0, -L / 2, 0.0]],
        distance=CHAMFER_EXT,
        tangent_chain=True,
        name="BottomOuterChamfer",
    )
    # Hollow interior cavity (Z = FLOOR_T .. SPLIT_Z + 1)
    b.rounded_rect_extrude(
        "BottomCavity",
        -INNER_W / 2, -INNER_L / 2, INNER_W / 2, INNER_L / 2, INNER_R,
        z0=FLOOR_T, distance=SPLIT_Z - FLOOR_T + 1.0,
        operation="cut", targets=["BottomShell"],
    )
    # 360° perimeter alignment tongue rising above SPLIT_Z (inner half of wall)
    lip_out_x = INNER_W / 2 + LIP_W
    lip_out_y = INNER_L / 2 + LIP_W
    lip_out_r = INNER_R + LIP_W
    b.ring_extrude(
        "BottomAlignLip",
        -lip_out_x, -lip_out_y, lip_out_x, lip_out_y, lip_out_r,
        -INNER_W / 2, -INNER_L / 2, INNER_W / 2, INNER_L / 2, INNER_R,
        z0=SPLIT_Z, distance=LIP_H,
        operation="join", targets=["BottomShell"],
    )

    # --- 5x M2 Screw Bosses in BottomShell (ring extrusion + counterbored clearance) ---
    for tag, bx, by in BOSSES:
        b.circle_ring_extrude(
            f"BotBoss_{tag}",
            bx, by, BOSS_OD, M2_CLEAR_D,
            z0=FLOOR_T, distance=SPLIT_Z - FLOOR_T - 0.15,
            operation="join", targets=["BottomShell"],
        )
        # Through clearance hole in floor
        b.cyl(
            f"BotScrewThru_{tag}",
            bx, by, -0.5, M2_CLEAR_D, FLOOR_T + 1.0,
            operation="cut", targets=["BottomShell"],
        )
        # Counterbore recess on outer back face (Z = 0 .. M2_CB_DEPTH)
        b.cyl(
            f"BotScrewCB_{tag}",
            bx, by, -0.1, M2_CB_D, M2_CB_DEPTH + 0.1,
            operation="cut", targets=["BottomShell"],
        )

    # --- Zone A: GY-PCM5102 DAC Cradle (Left Bottom, 3.5mm jack out Left -X wall!) ---
    # 2 longitudinal support rails (keeps bottom solder pads off floor)
    b.box("DacRailL", -19.6, DAC_Y0, FLOOR_T, -17.8, DAC_Y1, FLOOR_T + DAC_Z_RAIL, targets=["BottomShell"])
    b.box("DacRailR", -4.8, DAC_Y0, FLOOR_T, -3.0, DAC_Y1, FLOOR_T + DAC_Z_RAIL, targets=["BottomShell"])
    # Corner stop tabs behind GY-PCM5102 (wide open middle for all 6 I2S wire pads SCK..VIN!)
    b.box("DacBackstopL", -20.1, DAC_Y1, FLOOR_T, -17.5, DAC_Y1 + 1.5, FLOOR_T + 5.5, targets=["BottomShell"])
    b.box("DacBackstopR", -5.2, DAC_Y1, FLOOR_T, -2.5, DAC_Y1 + 1.5, FLOOR_T + 5.5, targets=["BottomShell"])
    # Small bottom end-stop locating tab at DAC_Y0 so PCB stays aligned on Y_jack = -57.2
    b.box("DacFrontStop", -16.5, DAC_Y0 - 1.4, FLOOR_T, -6.5, DAC_Y0, FLOOR_T + 4.5, targets=["BottomShell"])
    # Center divider wall separating GY-PCM5102 and TP4056 — extends to -59.2 to absorb sideways 3.5mm plug-in force!
    b.box("ZoneADivider", -2.3, -59.2, FLOOR_T, +2.3, DAC_Y1 + 1.5, FLOOR_T + 6.5, targets=["BottomShell"])

    # --- Zone A: TP4056 USB-C Charger Cradle (Right Bottom) ---
    b.box("TpRailL", +3.0, TP_Y0, FLOOR_T, +4.8, TP_Y1, FLOOR_T + TP_Z_RAIL, targets=["BottomShell"])
    b.box("TpRailR", +17.8, TP_Y0, FLOOR_T, +19.6, TP_Y1, FLOOR_T + TP_Z_RAIL, targets=["BottomShell"])
    # Force-absorbing backstop behind TP4056 (split for B+/B-/OUT wires)
    b.box("TpBackstopL", +2.5, TP_Y1, FLOOR_T, +7.5, TP_Y1 + 1.5, FLOOR_T + 5.5, targets=["BottomShell"])
    b.box("TpBackstopR", +15.0, TP_Y1, FLOOR_T, +20.1, TP_Y1 + 1.5, FLOOR_T + 5.5, targets=["BottomShell"])

    # --- Zone B: LiPo Battery Bay (52.0 x 33.0 x 8.8mm for PH 603048 + BMS) & Switch Plate Ledges ---
    # Bottom retention rib has a 10mm open wire-exit gap on the right (+X) toward TP4056 B+/B-!
    b.box("BattStopBot", -14.0, BATT_Y0 - 1.4, FLOOR_T, +4.5, BATT_Y0, FLOOR_T + 5.5, targets=["BottomShell"])
    b.box("BattStopTop", -12.0, BATT_Y1, FLOOR_T, +12.0, BATT_Y1 + 1.4, FLOOR_T + 5.5, targets=["BottomShell"])
    # Continuous left & right side walls / SwitchPlate support ledges (top at Z = 10.8)
    # Also form side containment for the 33mm wide battery + vertical step ledge for SwitchPlate!
    b.box("PlateLedgeL", -INNER_W / 2, BATT_Y0, FLOOR_T, -16.8, BATT_Y1, 10.8, targets=["BottomShell"])
    b.box("PlateLedgeR", +16.8, BATT_Y0, FLOOR_T, +INNER_W / 2, BATT_Y1, 10.8, targets=["BottomShell"])
    # Cut wire routing channels along the bottom of both ledges (Z = 2.0 .. 6.2, recessed 2.2mm)
    b.box("WireChanL", -INNER_W / 2 + 0.2, BATT_Y0 - 0.5, FLOOR_T, -17.6, BATT_Y1 + 0.5, 6.2, operation="cut", targets=["BottomShell"])
    b.box("WireChanR", +17.6, BATT_Y0 - 0.5, FLOOR_T, +INNER_W / 2 - 0.2, BATT_Y1 + 0.5, 6.2, operation="cut", targets=["BottomShell"])

    # --- Zone C: ESP32-S3 Super Mini Cradle (Upper Right, USB-C out Right Wall) ---
    # 2 rails along X under ESP32-S3 edges (leaves underside pads & solder joints clear)
    b.box("EspRailBot", ESP_X0, ESP_Y0 + 0.4, FLOOR_T, ESP_X1, ESP_Y0 + 2.4, FLOOR_T + ESP_Z_RAIL, targets=["BottomShell"])
    b.box("EspRailTop", ESP_X0, ESP_Y1 - 2.4, FLOOR_T, ESP_X1, ESP_Y1 - 0.4, FLOOR_T + ESP_Z_RAIL, targets=["BottomShell"])
    # Side guide ribs (low walls keeping ESP32-S3 aligned along Y)
    b.box("EspGuideBot", ESP_X0, ESP_Y0 - 1.2, FLOOR_T, ESP_X1, ESP_Y0, FLOOR_T + 5.8, targets=["BottomShell"])
    b.box("EspGuideTop", ESP_X0, ESP_Y1, FLOOR_T, ESP_X1, ESP_Y1 + 1.2, FLOOR_T + 5.8, targets=["BottomShell"])
    # Backstop behind antenna end (small end tabs so antenna stays clear)
    b.box("EspStopA", ESP_X0 - 1.4, ESP_Y0 - 1.2, FLOOR_T, ESP_X0, ESP_Y0 + 3.0, FLOOR_T + 5.8, targets=["BottomShell"])
    b.box("EspStopB", ESP_X0 - 1.4, ESP_Y1 - 3.0, FLOOR_T, ESP_X0, ESP_Y1 + 1.2, FLOOR_T + 5.8, targets=["BottomShell"])

    # --- Zone C: SS-12D00G3 Slide Power Switch Pocket (Upper Left Wall) ---
    # Shelf + upper/lower retaining walls for 8.7 x 4.0 x 3.8 mm switch body
    sw_body_y = 9.0
    sw_depth = 4.4
    b.box("SwShelf", -INNER_W / 2, SW_Y_CTR - sw_body_y / 2 - 1.4, FLOOR_T, -INNER_W / 2 + sw_depth + 1.4, SW_Y_CTR + sw_body_y / 2 + 1.4, SW_Z_CTR - 2.0, targets=["BottomShell"])
    b.box("SwWallBot", -INNER_W / 2, SW_Y_CTR - sw_body_y / 2 - 1.4, SW_Z_CTR - 2.0, -INNER_W / 2 + sw_depth + 1.4, SW_Y_CTR - sw_body_y / 2, SW_Z_CTR + 2.4, targets=["BottomShell"])
    b.box("SwWallTop", -INNER_W / 2, SW_Y_CTR + sw_body_y / 2, SW_Z_CTR - 2.0, -INNER_W / 2 + sw_depth + 1.4, SW_Y_CTR + sw_body_y / 2 + 1.4, SW_Z_CTR + 2.4, targets=["BottomShell"])
    b.box("SwBackstop", -INNER_W / 2 + sw_depth, SW_Y_CTR - sw_body_y / 2 - 1.4, SW_Z_CTR - 2.0, -INNER_W / 2 + sw_depth + 1.4, SW_Y_CTR + sw_body_y / 2 + 1.4, SW_Z_CTR + 2.4, targets=["BottomShell"])
    # Cut pin exit slot at bottom of switch backstop
    b.box("SwPinSlot", -INNER_W / 2 + sw_depth - 0.5, SW_Y_CTR - 3.5, SW_Z_CTR - 1.2, -INNER_W / 2 + sw_depth + 2.0, SW_Y_CTR + 3.5, SW_Z_CTR + 1.2, operation="cut", targets=["BottomShell"])

    # --- Zone C: Gentle Mic Support Pedestal (rises below TopShell INMP441 cradle) ---
    b.circle_ring_extrude(
        "MicSupportPedestal",
        MIC_X, MIC_Y, 10.0, 6.0,
        z0=FLOOR_T, distance=10.5,  # Top at Z = 12.5mm (3.5mm below INMP441 back for wires/foam pad)
        operation="join", targets=["BottomShell"],
    )

    # --- External Port Cutouts on BottomShell (all cleanly below Z = 13.0!) ---
    # 1. Left wall (-X, lower-left): GY-PCM5102 3.5mm Audio Jack (Ø7.8mm through + Ø11.2mm outer recess)
    b.cyl(
        "CutAudioJack",
        -W / 2 - 1.0, DAC_JACK_Y, DAC_JACK_Z, 7.8, WALL + 3.0,
        axis=[1, 0, 0], operation="cut", targets=["BottomShell"],
    )
    b.cyl(
        "CutAudioJackRecess",
        -W / 2 - 0.2, DAC_JACK_Y, DAC_JACK_Z, 11.2, 1.1,
        axis=[1, 0, 0], operation="cut", targets=["BottomShell"],
    )
    # 2. Bottom wall (-Y): TP4056 USB-C Charge Port (10.2x4.6mm through + 13.2x7.4mm recess)
    b.slot_cut_xz(
        "CutTpUsbC", -L / 2 - 0.5, TP_X, TP_USBC_Z,
        slot_w=10.2, slot_h=4.6, depth=WALL + 2.0,
        targets=["BottomShell"], direction="positive",
    )
    b.slot_cut_xz(
        "CutTpUsbCRecess", -L / 2 - 0.2, TP_X, TP_USBC_Z,
        slot_w=13.2, slot_h=7.4, depth=1.0,
        targets=["BottomShell"], direction="positive",
    )
    # 3. Right wall (+X): ESP32-S3 USB-C Flash/Debug Port
    b.slot_cut_yz(
        "CutEspUsbC", +W / 2 + 0.5, ESP_Y_CTR, ESP_USBC_Z,
        slot_w=10.4, slot_h=4.8, depth=WALL + 2.0,
        targets=["BottomShell"], direction="negative",
    )
    b.slot_cut_yz(
        "CutEspUsbCRecess", +W / 2 + 0.2, ESP_Y_CTR, ESP_USBC_Z,
        slot_w=13.2, slot_h=7.4, depth=1.0,
        targets=["BottomShell"], direction="negative",
    )
    # 4. Left wall (-X): Slide Power Switch actuator slot + finger recess
    b.slot_cut_yz(
        "CutPowerSwitch", -W / 2 - 0.5, SW_Y_CTR, SW_Z_CTR,
        slot_w=7.6, slot_h=3.6, depth=WALL + 2.0,
        targets=["BottomShell"], direction="positive",
    )
    b.slot_cut_yz(
        "CutPowerSwitchRecess", -W / 2 - 0.2, SW_Y_CTR, SW_Z_CTR,
        slot_w=11.0, slot_h=6.0, depth=0.9,
        targets=["BottomShell"], direction="positive",
    )

    # =========================================================================
    # 2. TOP SHELL (Z = 13.0 .. 21.5, prints upside-down on Z = 21.5 face!)
    # =========================================================================
    b.rounded_rect_extrude(
        "TopOuter",
        -W / 2, -L / 2, W / 2, L / 2, CORNER_R,
        z0=SPLIT_Z, distance=H - SPLIT_Z,
        operation="new", body_name="TopShell",
    )
    # 45° top outer chamfer (on Z = H front perimeter)
    b.add(
        "solid.chamfer",
        body="TopShell",
        edges=[[0.0, -L / 2, H]],
        distance=CHAMFER_EXT,
        tangent_chain=True,
        name="TopOuterChamfer",
    )
    # Hollow interior cavity (Z = SPLIT_Z - 0.5 .. H - ROOF_T)
    b.rounded_rect_extrude(
        "TopCavity",
        -INNER_W / 2, -INNER_L / 2, INNER_W / 2, INNER_L / 2, INNER_R,
        z0=SPLIT_Z - 0.5, distance=(H - ROOF_T) - SPLIT_Z + 0.5,
        operation="cut", targets=["TopShell"],
    )
    # Matching perimeter alignment step groove for BottomShell's tongue
    rec_x = INNER_W / 2 + LIP_W + LIP_GAP
    rec_y = INNER_L / 2 + LIP_W + LIP_GAP
    rec_r = INNER_R + LIP_W + LIP_GAP
    b.rounded_rect_extrude(
        "TopAlignGroove",
        -rec_x, -rec_y, rec_x, rec_y, rec_r,
        z0=SPLIT_Z - 0.5, distance=LIP_H + 0.7,
        operation="cut", targets=["TopShell"],
    )

    # --- 5x M2 Self-Tapping Bosses hanging from TopShell roof (Z = 13.15 .. 19.5) ---
    for tag, bx, by in BOSSES:
        b.circle_ring_extrude(
            f"TopBoss_{tag}",
            bx, by, BOSS_OD, M2_PILOT_D,
            z0=SPLIT_Z + 0.15, distance=(H - ROOF_T) - (SPLIT_Z + 0.15),
            operation="join", targets=["TopShell"],
        )

    # --- 4x Hold-Down Ribs pressing SwitchPlate cleanly onto BottomShell ledges ---
    # Placed at Y = -10.5 and +18.0 so they clamp solid plate edges (clear of corner wire notches)
    for tag, rx, ry in [
        ("HoldBL", -18.5, -10.5),
        ("HoldBR", +18.5, -10.5),
        ("HoldTL", -18.5, +18.0),
        ("HoldTR", +18.5, +18.0),
    ]:
        b.box(
            f"Top{tag}",
            rx - 1.2, ry - 2.0, 12.7,
            rx + 1.2, ry + 2.0, H - ROOF_T,
            operation="join", targets=["TopShell"],
        )

    # --- Hold-Down Tabs for GY-PCM5102 & TP4056 so they never rattle vertically ---
    b.box("DacHoldDown", DAC_X - 3.5, -46.5, 10.6, DAC_X + 3.5, -43.5, H - ROOF_T, targets=["TopShell"])
    b.box("TpHoldDown", TP_X - 3.5, -49.5, 9.0, TP_X + 3.5, -46.5, H - ROOF_T, targets=["TopShell"])

    # --- INMP441 Mic Cradle (inside TopShell roof, facing front acoustic grille!) ---
    b.circle_ring_extrude(
        "MicCollar",
        MIC_X, MIC_Y, MIC_POCKET_D + 3.0, MIC_POCKET_D,
        z0=(H - ROOF_T) - 3.2, distance=3.2,
        operation="join", targets=["TopShell"],
    )
    # Wire exit notch on bottom (-Y) side of mic collar toward ESP32-S3
    b.box(
        "MicWireNotch",
        MIC_X - 3.8, MIC_Y - MIC_POCKET_D / 2 - 2.0, (H - ROOF_T) - 3.5,
        MIC_X + 3.8, MIC_Y - MIC_POCKET_D / 2 + 1.0, (H - ROOF_T) - 0.4,
        operation="cut", targets=["TopShell"],
    )
    # Concentric 7-hole acoustic mic grille through TopShell roof
    b.cyl("MicHoleCenter", MIC_X, MIC_Y, H - ROOF_T - 0.5, 2.2, ROOF_T + 1.0, operation="cut", targets=["TopShell"])
    for i in range(6):
        ang = math.radians(i * 60.0)
        hx = MIC_X + 4.0 * math.cos(ang)
        hy = MIC_Y + 4.0 * math.sin(ang)
        b.cyl(f"MicHole_{i}", hx, hy, H - ROOF_T - 0.5, 1.6, ROOF_T + 1.0, operation="cut", targets=["TopShell"])

    # --- RGB Status Light Bar Window + Internal Light-Shroud over ESP32-S3 ---
    b.rounded_rect_extrude(
        "CutLedSlot",
        -LED_BAR_W / 2, LED_Y_CTR - LED_BAR_H / 2,
        +LED_BAR_W / 2, LED_Y_CTR + LED_BAR_H / 2,
        LED_BAR_H / 2 - 0.05,
        z0=H - ROOF_T - 0.5, distance=ROOF_T + 1.0,
        operation="cut", targets=["TopShell"],
    )
    # Subtle stepped inner seat for the drop-in translucent LED diffuser bar
    b.rounded_rect_extrude(
        "CutLedSeat",
        -LED_BAR_W / 2 - 1.2, LED_Y_CTR - LED_BAR_H / 2 - 1.0,
        +LED_BAR_W / 2 + 1.2, LED_Y_CTR + LED_BAR_H / 2 + 1.0,
        1.6,
        z0=H - ROOF_T - 0.1, distance=1.0,
        operation="cut", targets=["TopShell"],
    )

    # --- 3x Front Button Holes in TopShell ---
    for tag, (bx, by), cap_d in [
        ("Ptt", BTN_PTT, PTT_CAP_D),
        ("Pin", BTN_PIN, SEC_CAP_D),
        ("Cancel", BTN_CANCEL, SEC_CAP_D),
    ]:
        hole_d = cap_d + 2 * CAP_CLEAR
        b.cyl(
            f"CutBtn_{tag}",
            bx, by, H - ROOF_T - 0.5, hole_d, ROOF_T + 1.0,
            operation="cut", targets=["TopShell"],
        )

    # --- Subtle Front Tactile Accent Grooves + TP4056 Charging LED Pinholes ---
    # 3 subtle horizontal grip ribs on the lower palm area (Y = -33, -38, -43)
    for idx, gy in enumerate([-33.0, -38.0, -43.0]):
        b.rounded_rect_extrude(
            f"GripGroove_{idx}",
            -11.0, gy - 0.7, +11.0, gy + 0.7, 0.65,
            z0=H - 0.45, distance=0.8,
            operation="cut", targets=["TopShell"],
        )
    # 2x 1.8mm charging status LED pinholes aligned directly over TP4056 top-mounted SMD LEDs
    b.cyl("TpLedRedTop", +4.9, -53.0, H - ROOF_T - 0.5, 1.8, ROOF_T + 1.0, operation="cut", targets=["TopShell"])
    b.cyl("TpLedBlueTop", +4.9, -49.5, H - ROOF_T - 0.5, 1.8, ROOF_T + 1.0, operation="cut", targets=["TopShell"])

    # =========================================================================
    # 3. SWITCH CARRIER PLATE (Z = 10.8 .. 12.6, shields LiPo & holds 3x 6x6mm switches!)
    # =========================================================================
    sp_w = INNER_W - 0.8      # 39.8 mm (0.4mm clearance each side)
    sp_y0 = BATT_Y0 + 0.4     # -20.4
    sp_y1 = BATT_Y1 - 0.4     # +27.8
    sp_z0 = 10.8
    sp_t = 1.8                # Top surface at Z = 12.6

    b.rounded_rect_extrude(
        "SwitchPlateBase",
        -sp_w / 2, sp_y0, +sp_w / 2, sp_y1, 2.0,
        z0=sp_z0, distance=sp_t,
        operation="new", body_name="SwitchPlate",
    )
    # 4 corner wire pass-through cutouts on SwitchPlate
    for tag, wx0, wy0, wx1, wy1 in [
        ("NW", -sp_w / 2 - 0.5, sp_y1 - 6.0, -sp_w / 2 + 4.5, sp_y1 + 0.5),
        ("NE", +sp_w / 2 - 4.5, sp_y1 - 6.0, +sp_w / 2 + 0.5, sp_y1 + 0.5),
        ("SW", -sp_w / 2 - 0.5, sp_y0 - 0.5, -sp_w / 2 + 4.5, sp_y0 + 5.5),
        ("SE", +sp_w / 2 - 4.5, sp_y0 - 0.5, +sp_w / 2 + 0.5, sp_y0 + 5.5),
    ]:
        b.box(f"PlateNotch_{tag}", wx0, wy0, sp_z0 - 0.5, wx1, wy1, sp_z0 + sp_t + 0.5, operation="cut", targets=["SwitchPlate"])

    # 3x Raised 6x6mm Tactile Switch Cradles (pocket 6.4 x 6.4mm, open-top U-slots for drop-in assembly!)
    for tag, (bx, by) in [("Ptt", BTN_PTT), ("Pin", BTN_PIN), ("Cancel", BTN_CANCEL)]:
        # Outer rim around 6x6mm switch (9.2 x 9.2mm)
        b.box(
            f"SwRim_{tag}",
            bx - 4.6, by - 4.6, sp_z0 + sp_t,
            bx + 4.6, by + 4.6, 14.2,
            operation="join", targets=["SwitchPlate"],
        )
        # Inner 6.4 x 6.4mm pocket down to Z = 12.0 (leaves 1.2mm solid floor over LiPo!)
        b.box(
            f"SwPocket_{tag}",
            bx - 3.2, by - 3.2, 12.0,
            bx + 3.2, by + 3.2, 14.8,
            operation="cut", targets=["SwitchPlate"],
        )
        # Open-top U-slots on ±X walls (cuts all the way through Z = 14.8 so bent legs drop straight in!)
        b.box(
            f"SwLegs_{tag}",
            bx - 5.0, by - 2.8, 12.0,
            bx + 5.0, by + 2.8, 14.8,
            operation="cut", targets=["SwitchPlate"],
        )

    # =========================================================================
    # 4. CAPTURED 3D-PRINTED BUTTON CAPS (3 separate bodies, flange-down print!)
    # =========================================================================
    for body_name, (bx, by), cap_d, concave in [
        ("BtnPTT", BTN_PTT, PTT_CAP_D, True),
        ("BtnPin", BTN_PIN, SEC_CAP_D, False),
        ("BtnCancel", BTN_CANCEL, SEC_CAP_D, False),
    ]:
        flange_d = cap_d + 2 * (CAP_CLEAR + CAP_FLANGE_EXTRA)
        # Captured bottom flange (Z = 17.0 .. 18.6)
        b.cyl(
            f"{body_name}_Flange",
            bx, by, CAP_BASE_Z, flange_d, CAP_FLANGE_H,
            operation="new", body_name=body_name,
        )
        # Button barrel rising through TopShell roof (Z = 18.6 .. CAP_TOP_Z)
        b.cyl(
            f"{body_name}_Stem",
            bx, by, CAP_BASE_Z + CAP_FLANGE_H, cap_d, CAP_TOP_Z - (CAP_BASE_Z + CAP_FLANGE_H),
            operation="join", targets=[body_name],
        )
        # Chamfer top rim of button cap for smooth thumb feel
        b.add(
            "solid.chamfer",
            body=body_name,
            edges=[[round(bx + cap_d / 2.0, 4), round(by, 4), round(CAP_TOP_Z, 4)]],
            distance=0.7 if concave else 0.5,
            tangent_chain=True,
            name=f"{body_name}_TopChamfer",
        )
        # Small underside centering socket (Ø3.8mm x 0.4mm) so cap sits centered on 6x6mm plunger
        b.cyl(
            f"{body_name}_PlungerDimple",
            bx, by, CAP_BASE_Z - 0.1, 3.9, 0.5,
            operation="cut", targets=[body_name],
        )
        if concave:
            # Subtle tactile center ring recess on Big PTT cap (1.0mm deep, Ø10mm) + center pip
            b.cyl(
                "BtnPTT_Dish",
                bx, by, CAP_TOP_Z - 0.55, 11.5, 0.8,
                operation="cut", targets=[body_name],
            )
            b.cyl(
                "BtnPTT_Pip",
                bx, by, CAP_TOP_Z - 0.55, 2.2, 0.55,
                operation="join", targets=[body_name],
            )

    # =========================================================================
    # 5. TRANSLUCENT LED DIFFUSER BAR (snaps into TopShell LED slot)
    # =========================================================================
    diff_clear = 0.15
    # Inner retention flange sitting in CutLedSeat (Z = 19.5 .. 20.3)
    b.rounded_rect_extrude(
        "LedDiffFlange",
        -LED_BAR_W / 2 - 1.0, LED_Y_CTR - LED_BAR_H / 2 - 0.8,
        +LED_BAR_W / 2 + 1.0, LED_Y_CTR + LED_BAR_H / 2 + 0.8,
        1.4,
        z0=H - ROOF_T + 0.05, distance=0.8,
        operation="new", body_name="LedDiffuser",
    )
    # Flush outer lens strip (Z = 20.3 .. 21.45)
    b.rounded_rect_extrude(
        "LedDiffLens",
        -LED_BAR_W / 2 + diff_clear, LED_Y_CTR - LED_BAR_H / 2 + diff_clear,
        +LED_BAR_W / 2 - diff_clear, LED_Y_CTR + LED_BAR_H / 2 - diff_clear,
        (LED_BAR_H - 2 * diff_clear) / 2 - 0.05,
        z0=H - ROOF_T + 0.85, distance=ROOF_T - 0.9,
        operation="join", targets=["LedDiffuser"],
    )

    # =========================================================================
    # PRINT FACES (so 3MF export lays every body flat for zero-support printing!)
    # =========================================================================
    b.add("body.print_face", body="BottomShell", point=[0.0, 0.0, 0.0])
    b.add("body.print_face", body="TopShell", point=[0.0, -30.0, H])
    b.add("body.print_face", body="SwitchPlate", point=[0.0, 0.0, sp_z0])
    b.add("body.print_face", body="BtnPTT", point=[BTN_PTT[0] + 6.0, BTN_PTT[1], CAP_BASE_Z])
    b.add("body.print_face", body="BtnPin", point=[BTN_PIN[0] + 4.0, BTN_PIN[1], CAP_BASE_Z])
    b.add("body.print_face", body="BtnCancel", point=[BTN_CANCEL[0] + 4.0, BTN_CANCEL[1], CAP_BASE_Z])
    b.add("body.print_face", body="LedDiffuser", point=[0.0, LED_Y_CTR, H - ROOF_T + 0.05])

    # =========================================================================
    # APPEARANCES (clean industrial design palette for SolidCraft & renders!)
    # =========================================================================
    b.add("appearance.assign", bodies=["BottomShell"], color="#252932", pbr={"metallic": 0.0, "roughness": 0.55, "dielectric_ior": 1.5})
    b.add("appearance.assign", bodies=["TopShell"], color="#2F3542", pbr={"metallic": 0.0, "roughness": 0.5, "dielectric_ior": 1.5})
    b.add("appearance.assign", bodies=["SwitchPlate"], color="#4B5563", pbr={"metallic": 0.0, "roughness": 0.6, "dielectric_ior": 1.5})
    b.add("appearance.assign", bodies=["BtnPTT"], color="#FF5A36", pbr={"metallic": 0.0, "roughness": 0.4, "dielectric_ior": 1.5})
    b.add("appearance.assign", bodies=["BtnPin"], color="#3B82F6", pbr={"metallic": 0.0, "roughness": 0.45, "dielectric_ior": 1.5})
    b.add("appearance.assign", bodies=["BtnCancel"], color="#9CA3AF", pbr={"metallic": 0.0, "roughness": 0.45, "dielectric_ior": 1.5})
    b.add("appearance.assign", bodies=["LedDiffuser"], color="#E5F4FF", pbr={"metallic": 0.0, "roughness": 0.2, "dielectric_ior": 1.49})


def add_electronics_mockups(b: Builder):
    """Add accurate dimensional mockups of all internal components for fit verification."""
    # 1. ESP32-S3 Super Mini (22.5 x 18.0 x 1.6mm PCB + USB-C)
    b.box("Mock_ESP32_PCB", ESP_X1 - 22.5, ESP_Y_CTR - 9.0, FLOOR_T + ESP_Z_RAIL, ESP_X1, ESP_Y_CTR + 9.0, FLOOR_T + ESP_Z_RAIL + 1.6, operation="new", body_name="HW_ESP32_S3")
    b.box("Mock_ESP32_USBC", ESP_X1 - 7.5, ESP_Y_CTR - 4.5, FLOOR_T + ESP_Z_RAIL + 1.6, ESP_X1 + 1.2, ESP_Y_CTR + 4.5, FLOOR_T + ESP_Z_RAIL + 4.8, operation="join", targets=["HW_ESP32_S3"])
    b.add("appearance.assign", bodies=["HW_ESP32_S3"], color="#111827")

    # 2. GY-PCM5102 Stereo DAC (17.0 x 32.0 x 1.6mm purple PCB + sideways 3.5mm jack pointing -X!)
    b.box("Mock_DAC_PCB", DAC_X - 8.5, DAC_Y0, FLOOR_T + DAC_Z_RAIL, DAC_X + 8.5, DAC_Y0 + 32.0, FLOOR_T + DAC_Z_RAIL + 1.6, operation="new", body_name="HW_GY_PCM5102")
    b.box("Mock_DAC_JackBody", DAC_X - 8.5, DAC_JACK_Y - 3.0, FLOOR_T + DAC_Z_RAIL + 1.6, DAC_X + 3.5, DAC_JACK_Y + 3.0, FLOOR_T + DAC_Z_RAIL + 6.6, operation="join", targets=["HW_GY_PCM5102"])
    b.cyl("Mock_DAC_JackBarrel", DAC_X - 10.7, DAC_JACK_Y, DAC_JACK_Z, 6.0, 2.5, axis=[1, 0, 0], operation="join", targets=["HW_GY_PCM5102"])
    b.add("appearance.assign", bodies=["HW_GY_PCM5102"], color="#7C3AED")

    # 3. TP4056 USB-C Charger (17.2 x 26.0 x 1.6mm blue PCB + USB-C)
    b.box("Mock_TP_PCB", TP_X - 8.6, TP_Y0, FLOOR_T + TP_Z_RAIL, TP_X + 8.6, TP_Y0 + 26.0, FLOOR_T + TP_Z_RAIL + 1.6, operation="new", body_name="HW_TP4056")
    b.box("Mock_TP_USBC", TP_X - 4.5, TP_Y0 - 1.5, FLOOR_T + TP_Z_RAIL + 1.6, TP_X + 4.5, TP_Y0 + 6.0, FLOOR_T + TP_Z_RAIL + 4.8, operation="join", targets=["HW_TP4056"])
    b.add("appearance.assign", bodies=["HW_TP4056"], color="#2563EB")

    # 4. LiPo Battery PH 603048 (30 x 48 x 6mm pouch centered in 52mm bay — 2mm spare at each end!)
    b.box("Mock_LiPo", -15.0, BATT_Y0 + 2.0, FLOOR_T + 0.2, +15.0, BATT_Y0 + 50.0, FLOOR_T + 6.2, operation="new", body_name="HW_LiPo_603048")
    b.add("appearance.assign", bodies=["HW_LiPo_603048"], color="#D1D5DB", pbr={"metallic": 0.6, "roughness": 0.35, "dielectric_ior": 1.5})

    # 5. INMP441 MEMS Mic (Ø14.0 x 2.2mm round PCB inside TopShell cradle)
    b.cyl("Mock_INMP441", MIC_X, MIC_Y, (H - ROOF_T) - 2.4, 14.0, 2.2, operation="new", body_name="HW_INMP441")
    b.add("appearance.assign", bodies=["HW_INMP441"], color="#059669")

    # 6. SS-12D00G3 Slide Power Switch
    b.box("Mock_SlideSw", -INNER_W / 2 + 0.2, SW_Y_CTR - 4.3, SW_Z_CTR - 1.9, -INNER_W / 2 + 4.2, SW_Y_CTR + 4.3, SW_Z_CTR + 1.9, operation="new", body_name="HW_SlideSwitch")
    b.box("Mock_SlideSwKnob", -W / 2 - 1.2, SW_Y_CTR - 1.2, SW_Z_CTR - 1.2, -INNER_W / 2 + 0.2, SW_Y_CTR + 1.2, SW_Z_CTR + 1.2, operation="join", targets=["HW_SlideSwitch"])
    b.add("appearance.assign", bodies=["HW_SlideSwitch"], color="#F59E0B")

    # 7. 3x 6x6x5.0mm Tactile Switches on SwitchPlate
    for idx, (tag, (bx, by)) in enumerate([("Ptt", BTN_PTT), ("Pin", BTN_PIN), ("Cancel", BTN_CANCEL)]):
        name = f"HW_Tact_{tag}"
        b.box(f"Mock_TactBody_{tag}", bx - 3.0, by - 3.0, 12.0, bx + 3.0, by + 3.0, 15.5, operation="new", body_name=name)
        b.cyl(f"Mock_TactPlunger_{tag}", bx, by, 15.5, 3.5, 1.5, operation="join", targets=[name])
        b.add("appearance.assign", bodies=[name], color="#374151")


def run_cmd(args: list[str]):
    print(">>", " ".join(args))
    res = subprocess.run(args, capture_output=True, text=True)
    if res.stdout:
        print(res.stdout.strip())
    if res.returncode != 0:
        if res.stderr:
            print(res.stderr.strip(), file=sys.stderr)
        raise SystemExit(res.returncode)
    return res.stdout


def main():
    EXPORTS.mkdir(parents=True, exist_ok=True)
    STL_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS.mkdir(parents=True, exist_ok=True)

    # 1. Build printable-only design
    b_print = Builder()
    build_printable_parts(b_print)
    print_json = ROOT / "agvoice_remote.json"
    print_json.write_text(json.dumps({"commands": b_print.cmds}, indent=2))
    print(f"Wrote {print_json} ({len(b_print.cmds)} commands)")

    # Run SolidCraft CLI: validate, save .sc, export STEP
    sc_path = ROOT / "agvoice_remote.sc"
    step_path = EXPORTS / "agvoice_remote.step"
    run_cmd([
        "solidcraft-cli", "run", str(print_json),
        "--save", str(sc_path),
        "--out", str(step_path),
        "--quality", "fine",
    ])

    # Export print-ready 3MF (all bodies laid flat on print faces!) + individual STLs
    export_script = ROOT / "_export_plate.json"
    export_cmds = [
        {
            "command": "file.export",
            "params": {
                "path": str(EXPORTS / "agvoice_remote_print_plate.3mf"),
                "lay_on_print_faces": True,
                "quality": "fine",
                "overwrite": True,
            },
        }
    ]
    printable_bodies = ["BottomShell", "TopShell", "SwitchPlate", "BtnPTT", "BtnPin", "BtnCancel", "LedDiffuser"]
    for body in printable_bodies:
        export_cmds.append({
            "command": "file.export",
            "params": {
                "path": str(STL_DIR / f"{body}.stl"),
                "bodies": [body],
                "lay_on_print_faces": True,
                "quality": "fine",
                "overwrite": True,
            },
        })
    export_script.write_text(json.dumps({"commands": export_cmds}, indent=2))
    run_cmd(["solidcraft-cli", "run", "--in", str(sc_path), str(export_script)])
    export_script.unlink(missing_ok=True)

    # 2. Build assembly design with internal electronics mockups for verification
    b_asm = Builder()
    build_printable_parts(b_asm)
    add_electronics_mockups(b_asm)
    asm_json = ROOT / "agvoice_remote_assembly.json"
    asm_sc = ROOT / "agvoice_remote_assembly.sc"
    asm_json.write_text(json.dumps({"commands": b_asm.cmds}, indent=2))
    run_cmd([
        "solidcraft-cli", "run", str(asm_json),
        "--save", str(asm_sc),
    ])

    # 3. Render crisp verification snapshots
    # Hero ISO front view
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "01_hero_iso.png"),
        "--width", "1200", "--height", "900",
        "--view", "iso", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    # Top (front face) view
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "02_front_face.png"),
        "--width", "900", "--height", "1200",
        "--view", "top", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    # Bottom ports view (3.5mm jack + USB-C)
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "03_bottom_ports.png"),
        "--width", "1000", "--height", "700",
        "--view", "front", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    # X-ray assembly view (TopShell & SwitchPlate translucent showing all electronics!)
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "04_xray_assembly.png"),
        "--width", "1200", "--height", "900",
        "--view", "iso", "--no-grid", "--no-axes", "--quality", "fine",
        "--body", "TopShell:opacity=0.22",
        "--body", "SwitchPlate:opacity=0.35",
        "--body", "BottomShell:opacity=0.55",
    ])
    # Longitudinal center cross-section (X = 0) showing Z-stack (LiPo, SwitchPlate, PTT, Mic)
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "05_section_center.png"),
        "--width", "1200", "--height", "800",
        "--section", "x=0",
        "--view", "right", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    # Inside BottomShell with electronics seated (TopShell hidden via opacity=0)
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(asm_sc),
        "--out", str(RENDERS / "06_internal_layout.png"),
        "--width", "900", "--height", "1200",
        "--view", "top", "--no-grid", "--no-axes", "--quality", "fine",
        "--body", "TopShell:opacity=0.0",
        "--body", "BtnPTT:opacity=0.0",
        "--body", "BtnPin:opacity=0.0",
        "--body", "BtnCancel:opacity=0.0",
        "--body", "LedDiffuser:opacity=0.0",
        "--body", "SwitchPlate:opacity=0.25",
    ])

    # Back face view (5x M2 counterbored screws + TP4056 charging LED pinholes)
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "07_back_face.png"),
        "--width", "900", "--height", "1200",
        "--view", "bottom", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    # Left & Right side profiles (Power switch on left, ESP32-S3 USB-C on right)
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "08_side_left.png"),
        "--width", "1200", "--height", "550",
        "--view", "left", "--no-grid", "--no-axes", "--quality", "fine",
    ])
    run_cmd([
        "solidcraft-cli", "snapshot", "--in", str(sc_path),
        "--out", str(RENDERS / "09_side_right.png"),
        "--width", "1200", "--height", "550",
        "--view", "right", "--no-grid", "--no-axes", "--quality", "fine",
    ])

    print("\nALL DONE! Outputs in:", ROOT)


if __name__ == "__main__":
    main()
