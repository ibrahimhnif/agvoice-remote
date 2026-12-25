#!/usr/bin/env python3
"""
AGVoice Remote v3 — Full Custom 2-Layer PCB (Makera Z1 CNC-Millable + EasyWare/Tokopedia BOM)
==============================================================================================
Board Size : 38.0 x 98.0 mm (R = 3.2 mm corners) — 16 mm SHORTER than v2.1!
Layers     : 2-Layer (F.Cu Top + B.Cu Bottom), 0 wire jumpers, minimal vias (0.9mm drill)
Alignment  : 2x 3.175 mm Makera Z1 alignment dowel holes symmetric at X = +-23.5 mm, Y = 0.0 mm

Custom Onboard SMD Subsystems (ALL >= 0.95mm pitch — 100% Makera Z1 0.2mm 30deg V-bit safe!):
  1. Onboard TP4056 (SOP-8, 1.27mm) LiPo Charger (580mA via 2.0K Rprog) + CHRG/FULL 1206 LEDs
  2. True Power-Path Load Sharing (AO3401 P-MOSFET SOT-23 + SS14 SMA + 10K pull-down)
     -> 100% safe to use while charging via USB-C!
  3. Dual Audio Output: GY-PCM5102 (3.5mm stereo jack) + Onboard NS8002/8002A (SOP-8) 3W Mono
     Bridge Speaker Amp with GPIO2 software mute/shutdown -> internal 8 Ohm 1W mini speaker!
  4. Direct-PCB INMP441 6-Pin Mic Mount (L/R tied to GND on PCB -> ZERO loose mic wires!)
  5. Battery ADC Voltage Divider (100K/100K -> GPIO1) + 3x Tactile Buttons + SS12D00 Power Switch
"""

from __future__ import annotations

import heapq
import html
import math
import subprocess
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box

ROOT = Path(__file__).resolve().parent
GERBER_DIR = ROOT / "gerbers"
GERBER_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Board Geometry (38.0 x 98.0 mm, origin at center X in [-19, +19], Y in [-49, +49])
# ---------------------------------------------------------------------------
PCB_W = 38.0
PCB_L = 98.0
PCB_R = 3.2

SIG_W = 0.42       # Signal trace width (Makera Z1 robust & SOP-8/SOT-23 clean)
PWR_W = 0.56       # Power trace width (SYS_5V / VBUS / VBAT / GND)
VIA_DRILL = 0.90   # Easy copper rivet (0.9mm) or resistor-leg wire via!
VIA_OD = 1.90      # Generous 0.50mm annular ring for hand soldering

# Symmetric alignment dowel holes outside board edge for dead-accurate X-flip on Makera Z1!
ALIGN_HOLES = [
    ("ALIGN_L", -23.5, 0.0, 3.175),
    ("ALIGN_R", +23.5, 0.0, 3.175),
]

MOUNT_HOLES = [
    ("MH_TL", -15.6, +45.4, 2.2),
    ("MH_TR", +15.6, +45.4, 2.2),
    ("MH_ML", -15.6, +12.0, 2.2),
    ("MH_MR", +15.6, -13.5, 2.2),
    ("MH_BC", -15.6, -45.4, 2.2),
]

POWER_NETS = {"GND", "SYS_5V", "SYS_RAW", "VBUS", "VBAT", "3V3", "SPK_P", "SPK_N"}


@dataclass
class Pad:
    ref: str
    num: str
    net: str
    x: float
    y: float
    w: float
    h: float
    shape: str         # "circle", "rect", "oval"
    drill: float       # 0.0 for SMD, >0 for TH/via
    layer: str         # "F.Cu", "B.Cu", or "BOTH"
    label: str = ""
    is_via: bool = False


@dataclass
class Track:
    net: str
    layer: str         # "F.Cu" or "B.Cu"
    pts: List[Tuple[float, float]]
    width: float = SIG_W


@dataclass
class ModuleBox:
    ref: str
    title: str
    x0: float
    y0: float
    x1: float
    y1: float
    color: str
    side: str = "TOP"


pads: List[Pad] = []
pad_map: Dict[Tuple[str, str], Pad] = {}
tracks: List[Track] = []
modules: List[ModuleBox] = []
via_counter = 0


def add_pad(ref: str, num: str, net: str, x: float, y: float, w: float, h: float,
            shape: str = "oval", drill: float = 1.0, layer: str = "BOTH",
            label: str = "", is_via: bool = False) -> Pad:
    p = Pad(ref, num, net, round(x, 3), round(y, 3), round(w, 3), round(h, 3),
            shape, drill, layer, label or num, is_via)
    pads.append(p)
    pad_map[(ref, num)] = p
    return p


def add_via(net: str, x: float, y: float) -> Pad:
    global via_counter
    via_counter += 1
    return add_pad("VIA", str(via_counter), net, x, y, VIA_OD, VIA_OD,
                   shape="circle", drill=VIA_DRILL, layer="BOTH", label=f"V{via_counter}", is_via=True)


def add_track(net: str, layer: str, pts: List[Tuple[float, float]], width: float = SIG_W) -> None:
    if len(pts) < 2:
        return
    # Simplify collinear consecutive points
    simp: List[Tuple[float, float]] = [(round(pts[0][0], 3), round(pts[0][1], 3))]
    for x, y in pts[1:]:
        rx, ry = round(x, 3), round(y, 3)
        if rx == simp[-1][0] and ry == simp[-1][1]:
            continue
        if len(simp) >= 2:
            x0, y0 = simp[-2]
            x1, y1 = simp[-1]
            if abs((x1 - x0) * (ry - y1) - (y1 - y0) * (rx - x1)) < 1e-4:
                simp[-1] = (rx, ry)
                continue
        simp.append((rx, ry))
    if len(simp) >= 2:
        tracks.append(Track(net, layer, simp, width))


def add_1206(ref: str, title: str, cx: float, cy: float, net1: str, net2: str,
             vertical: bool = False, color: str = "#b7791f", lbl1: str = "1", lbl2: str = "2") -> None:
    if vertical:
        modules.append(ModuleBox(ref, title, cx - 1.1, cy - 2.3, cx + 1.1, cy + 2.3, color, "TOP"))
        add_pad(ref, "1", net1, cx, cy + 1.65, 1.65, 1.40, shape="rect", drill=0.0, layer="F.Cu", label=lbl1)
        add_pad(ref, "2", net2, cx, cy - 1.65, 1.65, 1.40, shape="rect", drill=0.0, layer="F.Cu", label=lbl2)
    else:
        modules.append(ModuleBox(ref, title, cx - 2.3, cy - 1.1, cx + 2.3, cy + 1.1, color, "TOP"))
        add_pad(ref, "1", net1, cx - 1.65, cy, 1.40, 1.65, shape="rect", drill=0.0, layer="F.Cu", label=lbl1)
        add_pad(ref, "2", net2, cx + 1.65, cy, 1.40, 1.65, shape="rect", drill=0.0, layer="F.Cu", label=lbl2)


def add_sop8(ref: str, title: str, cx: float, cy: float,
             left_nets: List[Tuple[str, str]], right_nets: List[Tuple[str, str]],
             color: str = "#2b6cb0") -> None:
    modules.append(ModuleBox(ref, title, cx - 2.2, cy - 2.6, cx + 2.2, cy + 2.6, color, "TOP"))
    ys = [cy + 1.905, cy + 0.635, cy - 0.635, cy - 1.905]
    for i, ((net, lbl), py) in enumerate(zip(left_nets, ys), 1):
        add_pad(ref, str(i), net, cx - 2.75, py, 1.55, 0.70, shape="rect", drill=0.0, layer="F.Cu", label=lbl)
    for i, ((net, lbl), py) in enumerate(zip(right_nets, ys)):
        pnum = 8 - i
        add_pad(ref, str(pnum), net, cx + 2.75, py, 1.55, 0.70, shape="rect", drill=0.0, layer="F.Cu", label=lbl)


# ===========================================================================
# 1. COMPONENT PLACEMENT (100% Collision-Free, Clean Makera Z1 Spacing!)
# ===========================================================================

# --- U5: INMP441 Direct-PCB 6-Pin Circular Mic (Ø14mm, 10.16mm col spacing, 2.54mm pitch) ---
MIC_CX, MIC_CY = 0.0, +41.4
modules.append(ModuleBox("U5", "INMP441 Mic", MIC_CX - 6.8, MIC_CY - 6.4, MIC_CX + 6.8, MIC_CY + 6.4, "#0284c7", "TOP"))
add_pad("U5", "SCK", "MIC_SCK", MIC_CX - 5.08, MIC_CY + 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="BOTH", label="SCK")
add_pad("U5", "WS",  "MIC_WS",  MIC_CX - 5.08, MIC_CY,        1.65, 1.90, shape="oval", drill=1.0, layer="BOTH", label="WS")
add_pad("U5", "LR",  "GND",     MIC_CX - 5.08, MIC_CY - 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="BOTH", label="L/R")
add_pad("U5", "VDD", "3V3",     MIC_CX + 5.08, MIC_CY + 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="BOTH", label="3V3")
add_pad("U5", "GND", "GND",     MIC_CX + 5.08, MIC_CY,        1.65, 1.90, shape="oval", drill=1.0, layer="BOTH", label="GND")
add_pad("U5", "SD",  "MIC_SD",  MIC_CX + 5.08, MIC_CY - 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="BOTH", label="SD")

# --- Battery ADC Divider (100K/100K) upper-left & System Decoupling C_SYS upper-right ---
add_1206("R_B1",  "100K", -12.6, +37.0, "SYS_5V", "BATT_ADC", vertical=False, lbl1="5V",  lbl2="ADC")
add_1206("R_B2",  "100K", -12.6, +40.8, "GND",    "BATT_ADC", vertical=False, lbl1="G",   lbl2="ADC")
add_1206("C_SYS", "10uF", +12.6, +38.8, "GND",    "SYS_5V",   vertical=False, color="#d69e2e", lbl1="-", lbl2="+")

# --- U1: ESP32-S3 Super Mini (2x9 Pin Header, USB-C facing RIGHT +X) ---
ESP_CX, ESP_CY = +3.8, +23.8
ESP_TOP_Y = ESP_CY + 7.62   # +31.42
ESP_BOT_Y = ESP_CY - 7.62   # +16.18
esp_top_pins = [
    ("GPIO7",  "NC_7"),
    ("GPIO6",  "MIC_SD"),
    ("GPIO5",  "MIC_WS"),
    ("GPIO4",  "MIC_SCK"),
    ("GPIO3",  "NC_3"),
    ("GPIO2",  "AMP_SD"),
    ("GPIO1",  "BATT_ADC"),
    ("RX",     "NC_RX"),
    ("TX",     "NC_TX"),
]
esp_bot_pins = [
    ("GPIO8",  "DAC_LCK"),
    ("GPIO9",  "DAC_DIN"),
    ("GPIO10", "DAC_BCK"),
    ("GPIO11", "BTN_PIN"),
    ("GPIO12", "BTN_PTT"),
    ("GPIO13", "BTN_CANCEL"),
    ("3V3",    "3V3"),
    ("GND",    "GND"),
    ("5V",     "SYS_5V"),
]
modules.append(ModuleBox("U1", "ESP32-S3 Super Mini (USB-C ->)",
                         ESP_CX - 11.2, ESP_CY - 8.9, ESP_CX + 11.2, ESP_CY + 8.9, "#1d6f42", "TOP"))
for i, (pname, net) in enumerate(esp_top_pins):
    px = ESP_CX + (i - 4) * 2.54
    add_pad("U1", pname, net, px, ESP_TOP_Y, 1.65, 2.15, shape="oval", drill=1.0, layer="BOTH", label=pname)
for i, (pname, net) in enumerate(esp_bot_pins):
    px = ESP_CX + (i - 4) * 2.54
    add_pad("U1", pname, net, px, ESP_BOT_Y, 1.65, 2.15, shape="oval", drill=1.0, layer="BOTH", label=pname)

# --- SW_PWR: SS12D00 Slide Power Switch (LEFT wall, X = -15.4, Y = +23.8) ---
SW_X, SW_Y = -15.4, +23.8
modules.append(ModuleBox("SW_PWR", "SS12D00", SW_X - 1.8, SW_Y - 4.2, SW_X + 1.8, SW_Y + 4.2, "#805ad5", "TOP"))
add_pad("SW_PWR", "1", "SYS_5V",  SW_X, SW_Y + 2.54, 2.0, 1.65, shape="oval", drill=1.0, layer="BOTH", label="ON")
add_pad("SW_PWR", "2", "SYS_RAW", SW_X, SW_Y,        2.0, 1.65, shape="oval", drill=1.0, layer="BOTH", label="COM")
add_pad("SW_PWR", "3", "NC_SW",   SW_X, SW_Y - 2.54, 2.0, 1.65, shape="oval", drill=1.0, layer="BOTH", label="OFF")

# --- True Power-Path Load Sharing (D1 SS14 + Q1 AO3401 SOT-23 + R_G 10K) ---
D1_X, D1_Y = -14.8, +4.2
modules.append(ModuleBox("D1", "SS14", D1_X - 1.4, D1_Y - 2.8, D1_X + 1.4, D1_Y + 2.8, "#c53030", "TOP"))
add_pad("D1", "K", "SYS_RAW", D1_X, D1_Y + 2.1, 1.85, 1.75, shape="rect", drill=0.0, layer="F.Cu", label="K")
add_pad("D1", "A", "VBUS",    D1_X, D1_Y - 2.1, 1.85, 1.75, shape="rect", drill=0.0, layer="F.Cu", label="A")

Q1_X, Q1_Y = -9.6, +4.2
modules.append(ModuleBox("Q1", "AO3401", Q1_X - 1.5, Q1_Y - 1.8, Q1_X + 1.5, Q1_Y + 1.8, "#e53e3e", "TOP"))
add_pad("Q1", "1", "VBUS",    Q1_X - 1.25, Q1_Y - 0.95, 1.15, 0.62, shape="rect", drill=0.0, layer="F.Cu", label="G")
add_pad("Q1", "2", "SYS_RAW", Q1_X - 1.25, Q1_Y + 0.95, 1.15, 0.62, shape="rect", drill=0.0, layer="F.Cu", label="S")
add_pad("Q1", "3", "VBAT",    Q1_X + 1.25, Q1_Y,        1.15, 0.85, shape="rect", drill=0.0, layer="F.Cu", label="D")

add_1206("R_G", "10K", -13.0, -2.5, "VBUS", "GND", vertical=False, lbl1="G", lbl2="0V")

# --- 3x 6x6x5mm Tactile Push Buttons (PTT, PIN, CANCEL) ---
def add_tactile(ref: str, title: str, cx: float, cy: float, sig_net: str, color: str) -> None:
    modules.append(ModuleBox(ref, title, cx - 3.0, cy - 3.0, cx + 3.0, cy + 3.0, color, "TOP"))
    add_pad(ref, "1", sig_net, cx - 3.25, cy + 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="BOTH", label="S")
    add_pad(ref, "2", sig_net, cx + 3.25, cy + 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="BOTH", label="S")
    add_pad(ref, "3", "GND",   cx - 3.25, cy - 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="BOTH", label="G")
    add_pad(ref, "4", "GND",   cx + 3.25, cy - 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="BOTH", label="G")

add_tactile("BTN1", "PTT",  +3.2, +4.2, "BTN_PTT",    "#dd6b20")
add_tactile("BTN2", "PIN",  -3.2, -7.8, "BTN_PIN",    "#3182ce")
add_tactile("BTN3", "CNCL", +9.8, -7.8, "BTN_CANCEL", "#718096")

# --- U2: GY-PCM5102 Stereo I2S DAC (Lower-Left, 3.5mm jack facing LEFT -X) ---
DAC_Y = -18.5
dac_pins = [
    ("1", "SYS_5V",  "VIN"),
    ("2", "GND",     "GND"),
    ("3", "DAC_LCK", "LCK"),
    ("4", "DAC_DIN", "DIN"),
    ("5", "DAC_BCK", "BCK"),
    ("6", "GND",     "SCK"),
]
modules.append(ModuleBox("U2", "GY-PCM5102 (<- 3.5mm)", -17.4, -41.5, -1.6, DAC_Y + 2.0, "#6b46c1", "TOP"))
for i, (num, net, lbl) in enumerate(dac_pins):
    px = -15.4 + i * 2.54  # -15.40 .. -2.70
    add_pad("U2", num, net, px, DAC_Y, 1.65, 2.15, shape="oval", drill=1.0, layer="BOTH", label=lbl)

# J_DAC: 2-pin pad taking L audio & GND from GY-PCM5102 L/G pads -> NS8002 Speaker Amp!
add_pad("J_DAC", "L", "DAC_L", -0.4, -26.5, 1.70, 1.70, shape="circle", drill=1.0, layer="BOTH", label="L")
add_pad("J_DAC", "G", "GND",   -0.4, -29.2, 1.70, 1.70, shape="circle", drill=1.0, layer="BOTH", label="G")

# --- U4: Custom Onboard NS8002 / 8002A (SOP-8) 3W Mono Bridge Speaker Amp ---
add_sop8(
    "U4", "NS8002", +9.5, -21.8,
    left_nets=[("AMP_SD", "SD"), ("AMP_BYP", "BYP"), ("AMP_BYP", "+IN"), ("AMP_IN", "-IN")],
    right_nets=[("SPK_P", "VO2"), ("GND", "GND"), ("SYS_5V", "VDD"), ("SPK_N", "VO1")],
    color="#805ad5",
)
# Thermal/GND via right under NS8002 belly connecting Pin 7 (GND) straight to B.Cu!
v_amp_gnd = add_pad("VIA", "AMPG", "GND", +9.5, -21.8, 1.60, 1.60, shape="circle", drill=0.80, layer="BOTH", label="VA", is_via=True)
add_track("GND", "F.Cu", [(+12.25, -21.165), (+10.3, -21.165), (+9.5, -21.8)], width=SIG_W)
add_1206("R_SD",  "10K",   +4.2, -16.2, "GND",    "AMP_SD",  vertical=False, lbl1="G",  lbl2="SD")
add_1206("C_BYP", "1uF",   +2.8, -21.2, "GND",    "AMP_BYP", vertical=False, color="#d69e2e", lbl1="-", lbl2="B")
add_1206("C_IN",  "0.1uF", +2.8, -25.4, "DAC_L",  "AMP_AC",  vertical=False, color="#d69e2e", lbl1="L", lbl2="C")
add_1206("R_IN",  "20K",   +5.2, -29.2, "AMP_AC", "AMP_IN",  vertical=False, lbl1="C",  lbl2="-I")
add_1206("R_F",   "20K",  +10.8, -29.2, "AMP_IN", "SPK_N",   vertical=False, lbl1="-I", lbl2="O1")
add_1206("C_AMP", "10uF", +16.2, -20.8, "SYS_5V", "GND",     vertical=True,  color="#d69e2e", lbl1="+", lbl2="-")

# J_SPK: 2-pin 2.54mm header for internal 8 Ohm 1W mini speaker (BTL: VO2 & VO1)
add_pad("J_SPK", "1", "SPK_P", +16.2, -26.8, 1.80, 1.80, shape="circle", drill=1.0, layer="BOTH", label="SPK+")
add_pad("J_SPK", "2", "SPK_N", +16.2, -29.5, 1.80, 1.80, shape="circle", drill=1.0, layer="BOTH", label="SPK-")

# --- U3: Custom Onboard TP4056 (SOP-8) LiPo Charger (580mA via 2.0K Rprog) ---
add_sop8(
    "U3", "TP4056", +9.2, -39.2,
    left_nets=[("GND", "TMP"), ("CHG_PROG", "PRG"), ("GND", "GND"), ("VBUS", "VCC")],
    right_nets=[("VBUS", "CE"), ("CHG_LED", "CHG"), ("FULL_LED", "STD"), ("VBAT", "BAT")],
    color="#d97706",
)
# Textbook TP4056 datasheet thermal GND via directly under IC belly connecting Pin 1 (TEMP) & Pin 3 (GND) to B.Cu!
v_tp_gnd = add_pad("VIA", "TPG", "GND", +9.2, -39.2, 1.60, 1.60, shape="circle", drill=0.80, layer="BOTH", label="VG", is_via=True)
add_track("GND", "F.Cu", [(+6.45, -37.295), (+8.4, -37.295), (+9.2, -39.2)], width=SIG_W)
add_track("GND", "F.Cu", [(+6.45, -39.835), (+9.2, -39.835), (+9.2, -39.2)], width=SIG_W)
# Clean direct fanout U3.8 (CE=VBUS) -> R_L1.1 (VBUS) so LED tracks never trap U3.8!
add_track("VBUS", "F.Cu", [(+11.95, -37.295), (+11.95, -35.6), (+9.55, -35.6), (+9.55, -33.2)], width=SIG_W)
add_1206("R_PROG",   "2.0K",  +2.4, -38.3, "GND",      "CHG_PROG", vertical=False, lbl1="G", lbl2="P")
add_1206("C_VBUS",   "10uF",  +2.4, -42.0, "GND",      "VBUS",     vertical=False, color="#d69e2e", lbl1="-", lbl2="+")
add_1206("C_VBAT",   "10uF",  +8.8, -43.6, "GND",      "VBAT",     vertical=False, color="#d69e2e", lbl1="-", lbl2="+")
add_1206("R_L2",     "1K",    +4.8, -33.2, "L2_MID",   "VBUS",     vertical=False, lbl1="G", lbl2="V")
add_1206("R_L1",     "1K",   +11.2, -33.2, "VBUS",     "L1_MID",   vertical=False, lbl1="V", lbl2="R")
add_1206("LED_CHRG", "RED",  +15.6, -36.0, "L1_MID",  "CHG_LED",  vertical=True,  color="#e53e3e", lbl1="+", lbl2="-")
add_1206("LED_FULL", "GRN",  +15.6, -41.2, "FULL_LED","L2_MID",   vertical=True,  color="#38a169", lbl1="-", lbl2="+")

# J_USBC (bottom edge 2.54mm breakout: VBUS & GND) & J_BAT (LiPo 603048 +/-)
add_pad("J_USBC", "1", "VBUS", +3.6, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="BOTH", label="VBUS")
add_pad("J_USBC", "2", "GND",  +6.4, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="BOTH", label="GND")
add_pad("J_BAT",  "1", "VBAT", +12.0, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="BOTH", label="BAT+")
add_pad("J_BAT",  "2", "GND",  +14.8, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="BOTH", label="BAT-")


# ===========================================================================
# 2. OBSTACLE-AWARE 2-LAYER A* AUTOROUTER (ZERO CROSSINGS, MINIMAL VIAS!)
# ===========================================================================
def rounded_rect_points(w: float, h: float, r: float, segs: int = 12) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    hw, hh = w / 2.0, h / 2.0
    corners = [
        (hw - r,  hh - r, 0.0,             math.pi / 2),
        (-hw + r, hh - r, math.pi / 2,     math.pi),
        (-hw + r, -hh + r, math.pi,        3 * math.pi / 2),
        (hw - r,  -hh + r, 3 * math.pi / 2, 2 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(segs + 1):
            a = a0 + (a1 - a0) * i / segs
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append(pts[0])
    return pts


def pad_polygon(p: Pad):
    if p.shape == "circle":
        return Point(p.x, p.y).buffer(p.w / 2.0, quad_segs=12)
    if p.shape == "rect":
        return box(p.x - p.w / 2.0, p.y - p.h / 2.0, p.x + p.w / 2.0, p.y + p.h / 2.0)
    if p.h >= p.w:
        r = p.w / 2.0
        dy = (p.h - p.w) / 2.0
        return LineString([(p.x, p.y - dy), (p.x, p.y + dy)]).buffer(r, quad_segs=10)
    r = p.h / 2.0
    dx = (p.w - p.h) / 2.0
    return LineString([(p.x - dx, p.y), (p.x + dx, p.y)]).buffer(r, quad_segs=10)


def autoroute_2layer() -> None:
    """Deterministic 2-layer A* grid router on 0.25mm grid with strict Makera Z1 clearances."""
    STEP = 0.25
    X0, Y0 = -PCB_W / 2.0, -PCB_L / 2.0
    NX = int(round(PCB_W / STEP)) + 1
    NY = int(round(PCB_L / STEP)) + 1

    def to_ij(x: float, y: float) -> Tuple[int, int]:
        return (
            max(0, min(NX - 1, int(round((x - X0) / STEP)))),
            max(0, min(NY - 1, int(round((y - Y0) / STEP)))),
        )

    def to_xy(i: int, j: int) -> Tuple[float, float]:
        return (round(X0 + i * STEP, 3), round(Y0 + j * STEP, 3))

    # Build static board-outline & mounting-hole keepout mask
    outline_poly = Polygon(rounded_rect_points(PCB_W, PCB_L, PCB_R))
    safe_inner = outline_poly.buffer(-(0.78 + PWR_W / 2.0))
    via_inner = outline_poly.buffer(-(0.78 + VIA_OD / 2.0))

    board_ok = np.zeros((NX, NY), dtype=bool)
    via_ok = np.zeros((NX, NY), dtype=bool)
    mh_geoms = [Point(mx, my).buffer(md / 2.0 + 0.55 + PWR_W / 2.0) for _, mx, my, md in MOUNT_HOLES]
    mh_via_geoms = [Point(mx, my).buffer(md / 2.0 + 0.55 + VIA_OD / 2.0) for _, mx, my, md in MOUNT_HOLES]
    for i in range(NX):
        x = X0 + i * STEP
        for j in range(NY):
            y = Y0 + j * STEP
            pt = Point(x, y)
            if safe_inner.contains(pt) and not any(g.contains(pt) for g in mh_geoms):
                board_ok[i, j] = True
            if via_inner.contains(pt) and not any(g.contains(pt) for g in mh_via_geoms):
                via_ok[i, j] = True

    # Track occupied copper per layer: store net index (0 = empty, >0 = net_id)
    net_names = sorted({p.net for p in pads if not p.net.startswith("NC_")})
    net_to_id = {n: idx + 1 for idx, n in enumerate(net_names)}
    # Assign unique IDs for NC pads so routes never touch NC pads either!
    nc_next = len(net_names) + 10
    pad_net_ids: Dict[int, int] = {}
    for pi, p in enumerate(pads):
        if p.net.startswith("NC_"):
            pad_net_ids[pi] = nc_next
            nc_next += 1
        else:
            pad_net_ids[pi] = net_to_id[p.net]

    # Rasterize pad copper ownership on layers 0 (F.Cu) and 1 (B.Cu)
    # Using exact geometry + clearance halo!
    CLR = 0.30  # Guarantees >= 0.27mm exact Shapely DRC on both F.Cu & B.Cu!
    pad_geoms = [pad_polygon(p) for p in pads]

    # Store per-layer list of (net_id, shapely_geom) for fast local clearance marking
    occ_grid = np.zeros((2, NX, NY), dtype=np.int32)      # exact copper
    # Track cells owned by each net (for multi-terminal Steiner-like joining!)
    net_cells: Dict[int, Set[Tuple[int, int, int]]] = defaultdict(set)

    def mark_geom(layer_idx: int, net_id: int, geom, half_w: float = 0.0, record_seed: bool = False) -> None:
        bx0, by0, bx1, by1 = geom.bounds
        i0, j0 = to_ij(bx0 - half_w - 0.1, by0 - half_w - 0.1)
        i1, j1 = to_ij(bx1 + half_w + 0.1, by1 + half_w + 0.1)
        exp_g = geom.buffer(half_w) if half_w > 0 else geom
        for i in range(i0, i1 + 1):
            x = X0 + i * STEP
            for j in range(j0, j1 + 1):
                y = Y0 + j * STEP
                if exp_g.contains(Point(x, y)):
                    if occ_grid[layer_idx, i, j] == 0:
                        occ_grid[layer_idx, i, j] = net_id
                    if record_seed:
                        net_cells[net_id].add((layer_idx, i, j))

    # Keep exact rasterized blocking arrays updated per net dynamically via pre-computed dilated masks!
    # Even simpler & exact: maintain occ_copper[2, NX, NY] with exact copper net_id,
    # and when routing net N with half-width hw, compute allowed[2, NX, NY] using fast NumPy dilation!
    for pi, p in enumerate(pads):
        nid = pad_net_ids[pi]
        g = pad_geoms[pi]
        hw_pad = 0.06 if p.ref in ("U3", "U4", "Q1") else (0.12 if p.is_via else 0.07)
        if p.layer in ("F.Cu", "BOTH"):
            mark_geom(0, nid, g, half_w=hw_pad, record_seed=(not p.net.startswith("NC_")))
        if p.layer in ("B.Cu", "BOTH"):
            mark_geom(1, nid, g, half_w=hw_pad, record_seed=(not p.net.startswith("NC_")))

    # Also rasterize any pre-placed tracks (such as TP4056 belly GND bridge)
    for t in tracks:
        if t.net in net_to_id:
            li = 0 if t.layer == "F.Cu" else 1
            mark_geom(li, net_to_id[t.net], LineString(t.pts), half_w=t.width / 2.0)

    # Precompute circular structuring elements for fast exact grid dilation
    def disk_offsets(radius_mm: float) -> List[Tuple[int, int]]:
        r = int(math.ceil(radius_mm / STEP))
        offs = []
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if math.hypot(di * STEP, dj * STEP) <= radius_mm + 1e-6:
                    offs.append((di, dj))
        return offs

    def dilate_mask(mask: np.ndarray, offs: List[Tuple[int, int]]) -> np.ndarray:
        out = np.zeros_like(mask, dtype=bool)
        h, w = mask.shape
        for di, dj in offs:
            src_i0 = max(0, -di); src_i1 = min(h, h - di)
            src_j0 = max(0, -dj); src_j1 = min(w, w - dj)
            dst_i0 = max(0, di);  dst_i1 = min(h, h + di)
            dst_j0 = max(0, dj);  dst_j1 = min(w, w + dj)
            out[dst_i0:dst_i1, dst_j0:dst_j1] |= mask[src_i0:src_i1, src_j0:src_j1]
        return out

    # Pre-exclude U3.1 & U3.3 from autorouter (already connected to v_tp_gnd via belly tracks!)
    by_net_pads: Dict[str, List[Pad]] = defaultdict(list)
    for p in pads:
        if p.net.startswith("NC_"):
            continue
        if (p.ref == "U3" and p.num in ("1", "3", "8")) or (p.ref == "U4" and p.num == "7"):
            continue
        by_net_pads[p.net].append(p)

    def net_priority(n: str) -> Tuple[int, float]:
        plist = by_net_pads[n]
        if n == "GND":
            return (3, 999.0)
        if n in ("SYS_5V", "VBUS", "VBAT", "3V3"):
            return (2, len(plist))
        # Short span local nets first!
        xs = [p.x for p in plist]; ys = [p.y for p in plist]
        span = (max(xs) - min(xs)) + (max(ys) - min(ys))
        return (1 if span > 15 else 0, span)

    ordered_nets = sorted([n for n, pl in by_net_pads.items() if len(pl) >= 2], key=net_priority)
    DIRS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
            (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]

    via_offs_cache = disk_offsets(VIA_OD / 2.0 + CLR + 0.12)

    for net in ordered_nets:
        nid = net_to_id[net]
        width = PWR_W if net in POWER_NETS else SIG_W
        tr_offs = disk_offsets(width / 2.0 + CLR)
        plist = by_net_pads[net]

        # Grow a true 2-layer Steiner-style connected tree for this net!
        connected_pads = [plist[0]]
        remaining_pads = list(plist[1:])
        comp_mask = np.zeros((2, NX, NY), dtype=bool)
        # Seed comp_mask with plist[0]'s pad cells
        p0_i, p0_j = to_ij(plist[0].x, plist[0].y)
        for sl in ([0, 1] if plist[0].layer == "BOTH" else ([0] if plist[0].layer == "F.Cu" else [1])):
            comp_mask[sl, p0_i, p0_j] = True

        while remaining_pads:
            # Pick the remaining pad closest to any already-connected pad
            best_d = 1e18
            p_src = remaining_pads[0]
            p_near = connected_pads[0]
            for b in remaining_pads:
                for a in connected_pads:
                    d = math.hypot(a.x - b.x, a.y - b.y)
                    if d < best_d:
                        best_d = d
                        p_src = b
                        p_near = a
            remaining_pads.remove(p_src)

            fine_pin = (p_src.ref in ("U3", "U4", "Q1")) or (p_near.ref in ("U3", "U4", "Q1"))
            edge_w = SIG_W if fine_pin else width
            edge_offs = disk_offsets(edge_w / 2.0 + CLR)

            other0 = (occ_grid[0] != 0) & (occ_grid[0] != nid)
            other1 = (occ_grid[1] != 0) & (occ_grid[1] != nid)
            blk0 = dilate_mask(other0, edge_offs)
            blk1 = dilate_mask(other1, edge_offs)
            allow = np.stack([board_ok & ~blk0, board_ok & ~blk1], axis=0)

            allow[0] |= (occ_grid[0] == nid)
            allow[1] |= (occ_grid[1] == nid)
            for ep in [p_src] + connected_pads:
                if ep.ref in ("U3", "U4", "Q1"):
                    ei, ej = to_ij(ep.x, ep.y)
                    for di in (-4, -3, -2, -1, 0, 1, 2, 3, 4):
                        ni = ei + di
                        if 0 <= ni < NX and occ_grid[0, ni, ej] in (0, nid):
                            allow[0, ni, ej] = True

            vblk0 = dilate_mask(other0, via_offs_cache)
            vblk1 = dilate_mask(other1, via_offs_cache)
            can_via = via_ok & ~vblk0 & ~vblk1

            free_th = np.zeros((NX, NY), dtype=bool)
            for p in plist:
                if p.layer == "BOTH":
                    pi, pj = to_ij(p.x, p.y)
                    free_th[pi, pj] = True

            si, sj = to_ij(p_src.x, p_src.y)
            ti, tj = to_ij(p_near.x, p_near.y)
            src_layers = [0, 1] if p_src.layer == "BOTH" else ([0] if p_src.layer == "F.Cu" else [1])
            for sl in src_layers:
                allow[sl, si, sj] = True
            allow |= comp_mask

            VIA_PENALTY = 38.0
            WRONG_DIR_PENALTY = 0.12
            pq: List[Tuple[float, float, int, int, int]] = []
            best_g: Dict[Tuple[int, int, int], float] = {}
            parent: Dict[Tuple[int, int, int], Tuple[int, int, int]] = {}

            for sl in src_layers:
                st = (sl, si, sj)
                best_g[st] = 0.0
                h0 = math.hypot(ti - si, tj - sj) * 0.5
                heapq.heappush(pq, (h0, 0.0, sl, si, sj))

            found: Optional[Tuple[int, int, int]] = None
            while pq:
                _, gval, l, ci, cj = heapq.heappop(pq)
                cur = (l, ci, cj)
                if gval > best_g.get(cur, 1e18) + 1e-6:
                    continue
                if comp_mask[l, ci, cj]:
                    found = cur
                    break

                for di, dj, step_c in DIRS:
                    ni, nj = ci + di, cj + dj
                    if 0 <= ni < NX and 0 <= nj < NY and allow[l, ni, nj]:
                        if di != 0 and dj != 0 and not (allow[l, ci + di, cj] and allow[l, ci, cj + dj]):
                            continue
                        reuse_disc = 0.72 if occ_grid[l, ni, nj] == nid else 1.0
                        dir_pen = WRONG_DIR_PENALTY if ((l == 0 and di == 0) or (l == 1 and dj == 0)) else 0.0
                        ng = gval + (step_c + dir_pen) * reuse_disc
                        nxt = (l, ni, nj)
                        if ng < best_g.get(nxt, 1e18):
                            best_g[nxt] = ng
                            parent[nxt] = cur
                            h = math.hypot(ti - ni, tj - nj) * 0.5
                            heapq.heappush(pq, (ng + h, ng, l, ni, nj))

                ol = 1 - l
                if allow[ol, ci, cj] and (free_th[ci, cj] or can_via[ci, cj]):
                    v_cost = 0.1 if free_th[ci, cj] else VIA_PENALTY
                    ng = gval + v_cost
                    nxt = (ol, ci, cj)
                    if ng < best_g.get(nxt, 1e18):
                        best_g[nxt] = ng
                        parent[nxt] = cur
                        h = math.hypot(ti - ci, tj - cj) * 0.5
                        heapq.heappush(pq, (ng + h, ng, ol, ci, cj))

            if found is None:
                print(f"DEBUG fail {net}: src={p_src.ref}.{p_src.num}({si},{sj}) allow_src={allow[:,si,sj]} | near={p_near.ref}.{p_near.num}({ti},{tj}) comp_count={comp_mask.sum()}")
                raise RuntimeError(f"Autorouter could not route net {net}: {p_src.ref}.{p_src.num} -> {p_near.ref}.{p_near.num}")

            rev_path: List[Tuple[int, int, int]] = []
            c = found
            while c in parent:
                rev_path.append(c)
                c = parent[c]
            rev_path.append(c)
            rev_path.reverse()

            seg_layer = rev_path[0][0]
            seg_pts: List[Tuple[float, float]] = [(p_src.x, p_src.y)]
            for idx_p in range(1, len(rev_path)):
                pl, pi, pj = rev_path[idx_p]
                comp_mask[pl, pi, pj] = True
                if pl != seg_layer:
                    vx, vy = to_xy(pi, pj)
                    seg_pts.append((vx, vy))
                    lname = "F.Cu" if seg_layer == 0 else "B.Cu"
                    add_track(net, lname, seg_pts, width=edge_w)
                    if len(seg_pts) >= 2:
                        mark_geom(seg_layer, nid, LineString(seg_pts), half_w=edge_w / 2.0 + 0.05)
                    if not free_th[pi, pj]:
                        vp = add_via(net, vx, vy)
                        vg = pad_polygon(vp)
                        mark_geom(0, nid, vg, half_w=0.14)
                        mark_geom(1, nid, vg, half_w=0.14)
                        comp_mask[0, pi, pj] = True
                        comp_mask[1, pi, pj] = True
                    seg_layer = pl
                    seg_pts = [(vx, vy)]
                else:
                    seg_pts.append(to_xy(pi, pj))

            # Snap final endpoint accurately if it ended on a connected pad center
            end_l, end_i, end_j = rev_path[-1]
            for cp in connected_pads:
                ci2, cj2 = to_ij(cp.x, cp.y)
                if ci2 == end_i and cj2 == end_j:
                    seg_pts[-1] = (cp.x, cp.y)
                    break

            lname = "F.Cu" if seg_layer == 0 else "B.Cu"
            add_track(net, lname, seg_pts, width=edge_w)
            if len(seg_pts) >= 2:
                mark_geom(seg_layer, nid, LineString(seg_pts), half_w=edge_w / 2.0 + 0.05)

            connected_pads.append(p_src)
            for sl in src_layers:
                comp_mask[sl, si, sj] = True


# ===========================================================================
# 3. STRICT 2-LAYER AUTOMATED DRC + FULL CONNECTIVITY VERIFIER
# ===========================================================================
def run_drc() -> Tuple[List[str], Dict[str, float]]:
    errors: List[str] = []
    outline = Polygon(rounded_rect_points(PCB_W, PCB_L, PCB_R))
    outline_ring = outline.exterior
    min_clr = {"F.Cu": 999.0, "B.Cu": 999.0, "outline": 999.0}

    for layer in ("F.Cu", "B.Cu"):
        items: List[Tuple[str, str, object]] = []
        for p in pads:
            if p.layer in (layer, "BOTH"):
                g = pad_polygon(p)
                items.append((p.net, f"PAD {p.ref}.{p.num}({p.net})", g))
                oc = g.distance(outline_ring) if outline.contains(g) else -g.distance(outline_ring)
                min_clr["outline"] = min(min_clr["outline"], oc)
                if oc < 0.65:
                    errors.append(f"[{layer}] Outline clr {oc:.3f}mm < 0.65mm: PAD {p.ref}.{p.num}")

        for idx, t in enumerate(tracks):
            if t.layer != layer:
                continue
            g = LineString(t.pts).buffer(t.width / 2.0, cap_style="round", join_style="round", quad_segs=8)
            items.append((t.net, f"TRK#{idx}({t.net})", g))
            oc = g.distance(outline_ring) if outline.contains(g) else -g.distance(outline_ring)
            min_clr["outline"] = min(min_clr["outline"], oc)
            if oc < 0.65:
                errors.append(f"[{layer}] Outline clr {oc:.3f}mm < 0.65mm: TRK#{idx}({t.net})")

        n = len(items)
        for i in range(n):
            ni, di, gi = items[i]
            bi = gi.bounds
            for j in range(i + 1, n):
                nj, dj, gj = items[j]
                if ni == nj:
                    continue
                bj = gj.bounds
                if bi[2] + 0.35 < bj[0] or bj[2] + 0.35 < bi[0] or bi[3] + 0.35 < bj[1] or bj[3] + 0.35 < bi[1]:
                    continue
                d = gi.distance(gj)
                min_clr[layer] = min(min_clr[layer], d)
                if d < 0.27:
                    errors.append(f"[{layer}] CLEARANCE {d:.3f}mm < 0.27mm: {di} <-> {dj}")

        for mh_name, mx, my, md in MOUNT_HOLES:
            mg = Point(mx, my).buffer(md / 2.0, quad_segs=10)
            for _, di, gi in items:
                d = gi.distance(mg)
                if d < 0.45:
                    errors.append(f"[{layer}] Mount hole {mh_name} clr {d:.3f}mm < 0.45mm: {di}")

    # Full electrical net connectivity check
    by_net_nodes: Dict[str, List[Tuple[str, str, object]]] = defaultdict(list)
    for p in pads:
        if p.net.startswith("NC_"):
            continue
        by_net_nodes[p.net].append((p.layer, f"{p.ref}.{p.num}", pad_polygon(p).buffer(0.02)))
    for idx, t in enumerate(tracks):
        g = LineString(t.pts).buffer(t.width / 2.0 + 0.02, cap_style="round", join_style="round")
        by_net_nodes[t.net].append((t.layer, f"TRK#{idx}", g))

    for net, nodes in by_net_nodes.items():
        if len(nodes) <= 1:
            continue
        adj: Dict[int, List[int]] = defaultdict(list)
        for i in range(len(nodes)):
            li, _, gi = nodes[i]
            for j in range(i + 1, len(nodes)):
                lj, _, gj = nodes[j]
                if (li == lj or li == "BOTH" or lj == "BOTH") and gi.intersects(gj):
                    adj[i].append(j)
                    adj[j].append(i)
        vis: Set[int] = {0}
        q = deque([0])
        while q:
            u = q.popleft()
            for v in adj[u]:
                if v not in vis:
                    vis.add(v)
                    q.append(v)
        if len(vis) != len(nodes):
            unreached = [nodes[k][1] for k in range(len(nodes)) if k not in vis]
            errors.append(f"[NET {net}] DISCONNECTED! Unreached: {unreached}")

    return errors, min_clr


# ===========================================================================
# 4. RS-274X GERBER & EXCELLON EXPORTERS
# ===========================================================================
def gcoord(v_mm: float) -> int:
    return int(round(v_mm * 1_000_000))


def to_board_xy(x: float, y: float, mirror_x: bool = False) -> Tuple[float, float]:
    gx = (PCB_W / 2.0 - x) if mirror_x else (x + PCB_W / 2.0)
    gy = y + PCB_L / 2.0
    return (gx, gy)


def write_edge_cuts(path: Path) -> None:
    pts = [to_board_xy(x, y, False) for x, y in rounded_rect_points(PCB_W, PCB_L, PCB_R)]
    lines = [
        f"G04 AGVoice Remote v3 2-Layer — Board Outline ({PCB_W:.1f} x {PCB_L:.1f} mm, R{PCB_R})*",
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%LPD*%",
        "%ADD10C,0.1000*%",
        "D10*",
        f"X{gcoord(pts[0][0])}Y{gcoord(pts[0][1])}D02*",
    ]
    for x, y in pts[1:]:
        lines.append(f"X{gcoord(x)}Y{gcoord(y)}D01*")
    lines.append("M02*")
    path.write_text("\n".join(lines) + "\n")


def write_copper_layer(path: Path, layer: str, mirror_x: bool = False, solder_mask: bool = False) -> None:
    apertures: Dict[Tuple, int] = {}
    ap_defs: List[str] = []
    next_d = 10

    def get_ap(spec: Tuple) -> int:
        nonlocal next_d
        if spec not in apertures:
            d = next_d
            next_d += 1
            apertures[spec] = d
            if spec[0] == "C":
                ap_defs.append(f"%ADD{d}C,{spec[1]:.4f}*%")
            elif spec[0] == "R":
                ap_defs.append(f"%ADD{d}R,{spec[1]:.4f}X{spec[2]:.4f}*%")
            else:
                ap_defs.append(f"%ADD{d}O,{spec[1]:.4f}X{spec[2]:.4f}*%")
        return apertures[spec]

    body: List[str] = []
    exp = 0.12 if solder_mask else 0.0
    for p in pads:
        if p.layer not in (layer, "BOTH"):
            continue
        if p.shape == "circle":
            d = get_ap(("C", round(p.w + exp, 3)))
        elif p.shape == "rect":
            d = get_ap(("R", round(p.w + exp, 3), round(p.h + exp, 3)))
        else:
            d = get_ap(("O", round(p.w + exp, 3), round(p.h + exp, 3)))
        gx, gy = to_board_xy(p.x, p.y, mirror_x=mirror_x)
        body.append(f"D{d}*")
        body.append(f"X{gcoord(gx)}Y{gcoord(gy)}D03*")

    if not solder_mask:
        for t in tracks:
            if t.layer != layer:
                continue
            d = get_ap(("C", round(t.width, 3)))
            body.append(f"D{d}*")
            gx0, gy0 = to_board_xy(t.pts[0][0], t.pts[0][1], mirror_x=mirror_x)
            body.append(f"X{gcoord(gx0)}Y{gcoord(gy0)}D02*")
            for x, y in t.pts[1:]:
                gx, gy = to_board_xy(x, y, mirror_x=mirror_x)
                body.append(f"X{gcoord(gx)}Y{gcoord(gy)}D01*")

    kind = "SOLDER MASK" if solder_mask else ("COPPER (MIRRORED MILL-UP)" if mirror_x else "COPPER")
    header = [
        f"G04 AGVoice Remote v3 2-Layer — {layer} {kind}*",
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%LPD*%",
    ]
    path.write_text("\n".join(header + ap_defs + body + ["M02*"]) + "\n")


def write_excellon(path: Path, include_align: bool = False) -> None:
    tools: Dict[float, List[Tuple[float, float]]] = {}
    for p in pads:
        if p.drill > 0:
            gx, gy = to_board_xy(p.x, p.y, False)
            tools.setdefault(round(p.drill, 3), []).append((gx, gy))
    for _, mx, my, md in MOUNT_HOLES:
        gx, gy = to_board_xy(mx, my, False)
        tools.setdefault(round(md, 3), []).append((gx, gy))
    if include_align:
        for _, ax, ay, ad in ALIGN_HOLES:
            gx, gy = to_board_xy(ax, ay, False)
            tools.setdefault(round(ad, 3), []).append((gx, gy))

    sorted_d = sorted(tools.keys())
    lines = ["M48", "; AGVoice Remote v3 2-Layer Excellon Drill (mm)", "FMAT,2", "METRIC,TZ"]
    for i, d in enumerate(sorted_d, 1):
        lines.append(f"T{i}C{d:.3f}")
    lines += ["%", "G90", "G05"]
    for i, d in enumerate(sorted_d, 1):
        lines.append(f"T{i}")
        for x, y in tools[d]:
            lines.append(f"X{x:.3f}Y{y:.3f}")
    lines += ["T0", "M30"]
    path.write_text("\n".join(lines) + "\n")


# ===========================================================================
# 5. HIGH-RES 2-LAYER VISUAL BUILD & ASSEMBLY DIAGRAM
# ===========================================================================
NET_COLORS = {
    "GND": "#48bb78",
    "SYS_5V": "#f56565",
    "SYS_RAW": "#fb923c",
    "VBUS": "#facc15",
    "VBAT": "#fb7185",
    "3V3": "#f472b6",
    "BATT_ADC": "#f6ad55",
    "MIC_SD": "#38bdf8",
    "MIC_WS": "#2dd4bf",
    "MIC_SCK": "#60a5fa",
    "DAC_LCK": "#c084fc",
    "DAC_DIN": "#a855f7",
    "DAC_BCK": "#818cf8",
    "DAC_L": "#e879f9",
    "AMP_SD": "#fde047",
    "AMP_BYP": "#a3e635",
    "AMP_AC": "#f0abfc",
    "AMP_IN": "#f43f5e",
    "SPK_P": "#fb923c",
    "SPK_N": "#f97316",
    "BTN_PTT": "#fb923c",
    "BTN_PIN": "#60a5fa",
    "BTN_CANCEL": "#cbd5e1",
    "CHG_PROG": "#fdba74",
    "CHG_LED": "#ef4444",
    "FULL_LED": "#22c55e",
    "L1_MID": "#fca5a5",
    "L2_MID": "#86efac",
}


def write_preview_svg(path: Path, min_clr: Dict[str, float]) -> None:
    scale = 7.6
    mx = 48
    my = 96
    bw = PCB_W * scale
    bh = PCB_L * scale
    gap = 56
    legend_w = 520
    svg_w = int(mx * 2 + bw * 2 + gap + legend_w)
    svg_h = int(my + bh + 60)

    def sx_top(x: float) -> float:
        return mx + (x + PCB_W / 2.0) * scale

    def sx_bot(x: float) -> float:
        return mx + bw + gap + (PCB_W / 2.0 - x) * scale

    def sy(y: float) -> float:
        return my + (PCB_L / 2.0 - y) * scale

    def esc(s: str) -> str:
        return html.escape(s, quote=True)

    total_vias = sum(1 for p in pads if p.is_via)
    out: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w}" height="{svg_h}" viewBox="0 0 {svg_w} {svg_h}">',
        '<rect width="100%" height="100%" fill="#0f172a"/>',
        f'<text x="{svg_w/2:.1f}" y="34" fill="#f8fafc" font-family="Menlo,monospace" font-size="18" font-weight="bold" text-anchor="middle">'
        f'{esc(f"AGVoice Remote v3 — Custom 2-Layer PCB ({PCB_W:.0f}x{PCB_L:.0f}mm · 0 Jumpers · {total_vias} Vias · Makera Z1)")}</text>',
        f'<text x="{mx + bw/2:.1f}" y="72" fill="#38bdf8" font-family="Menlo,monospace" font-size="12" font-weight="bold" text-anchor="middle">'
        f'1. TOP SIDE (F.Cu — SMD + Modules)</text>',
        f'<text x="{mx + bw + gap + bw/2:.1f}" y="72" fill="#f59e0b" font-family="Menlo,monospace" font-size="12" font-weight="bold" text-anchor="middle">'
        f'2. BOTTOM SIDE (B.Cu — Mirrored Mill-Up)</text>',
    ]

    def draw_board_panel(sxf, layer: str, show_mods: bool) -> None:
        pts = rounded_rect_points(PCB_W, PCB_L, PCB_R)
        d = "M " + " L ".join(f"{sxf(x):.1f},{sy(y):.1f}" for x, y in pts) + " Z"
        out.append(f'<path d="{d}" fill="#143227" stroke="#38bdf8" stroke-width="2"/>')

        if show_mods:
            for m in modules:
                x0, x1 = sorted([sxf(m.x0), sxf(m.x1)])
                y0, y1 = sorted([sy(m.y0), sy(m.y1)])
                out.append(
                    f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1-x0:.1f}" height="{y1-y0:.1f}" '
                    f'rx="3" fill="{m.color}" fill-opacity="0.20" stroke="{m.color}" stroke-width="1.2"/>'
                )
                out.append(
                    f'<text x="{(x0+x1)/2:.1f}" y="{(y0+y1)/2+3:.1f}" fill="#e2e8f0" font-family="Menlo,monospace" '
                    f'font-size="8" font-weight="bold" text-anchor="middle">{esc(m.ref)}</text>'
                )

        for t in tracks:
            if t.layer != layer:
                continue
            col = NET_COLORS.get(t.net, "#cbd5e1")
            ptstr = " ".join(f"{sxf(x):.1f},{sy(y):.1f}" for x, y in t.pts)
            out.append(
                f'<polyline points="{ptstr}" fill="none" stroke="{col}" stroke-width="{t.width*scale:.2f}" '
                f'stroke-linecap="round" stroke-linejoin="round"/>'
            )

        for p in pads:
            if p.layer not in (layer, "BOTH"):
                continue
            cx, cy = sxf(p.x), sy(p.y)
            col = "#facc15" if p.is_via else "#e6a23c"
            if p.shape == "circle":
                out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{p.w/2*scale:.2f}" fill="{col}" stroke="#0f172a" stroke-width="0.6"/>')
            else:
                rx = 2.0 if p.shape == "oval" else 0.8
                out.append(
                    f'<rect x="{cx - p.w/2*scale:.1f}" y="{cy - p.h/2*scale:.1f}" '
                    f'width="{p.w*scale:.1f}" height="{p.h*scale:.1f}" rx="{rx}" '
                    f'fill="{col}" stroke="#0f172a" stroke-width="0.6"/>'
                )
            if p.drill > 0:
                out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{p.drill/2*scale:.2f}" fill="#0f172a"/>')
            if p.label and not p.is_via:
                out.append(
                    f'<text x="{cx:.1f}" y="{cy+2.5:.1f}" fill="#f8fafc" font-family="Menlo,monospace" '
                    f'font-size="6.0" text-anchor="middle">{esc(p.label)}</text>'
                )

        for _, hx, hy, hd in MOUNT_HOLES:
            out.append(
                f'<circle cx="{sxf(hx):.1f}" cy="{sy(hy):.1f}" r="{hd/2*scale:.1f}" '
                f'fill="#0f172a" stroke="#f87171" stroke-width="1.4"/>'
            )

    draw_board_panel(sx_top, "F.Cu", show_mods=True)
    draw_board_panel(sx_bot, "B.Cu", show_mods=False)

    lx = mx + bw * 2 + gap + 22
    out.append(f'<rect x="{lx}" y="{my}" width="{legend_w - 28}" height="{bh}" rx="10" fill="#1e293b" stroke="#334155"/>')
    notes = [
        ("v3 2-LAYER CUSTOM PCB SUMMARY", "#38bdf8", 12, True),
        (f"Size: {PCB_W:.1f} x {PCB_L:.1f} mm (16mm shorter than v2.1!)", "#f8fafc", 10, False),
        (f"Jumpers: 0  |  Vias: {total_vias} (0.8-0.9mm rivet/wire)", "#4ade80", 10, True),
        (f"DRC Min Clr: F.Cu {min_clr['F.Cu']:.2f}mm | B.Cu {min_clr['B.Cu']:.2f}mm", "#4ade80", 10, False),
        (f"Outline Clr: {min_clr['outline']:.2f}mm | 0 Shorts | 100% Net OK", "#4ade80", 10, False),
        ("", "#94a3b8", 6, False),
        ("ONBOARD CUSTOM SUBSYSTEMS (TOKOPEDIA/EASYWARE)", "#f59e0b", 10.5, True),
        ("- U3: TP4056 (SOP-8) Charger (580mA via 2.0K)", "#e2e8f0", 9.5, False),
        ("- D1 (SS14) + Q1 (AO3401) + R_G (10K):", "#e2e8f0", 9.5, False),
        ("  TRUE Power-Path Load Sharing (safe w/ USB!)", "#fde047", 9.5, False),
        ("- U4: NS8002 / 8002A (SOP-8) 3W Speaker Amp", "#e2e8f0", 9.5, False),
        ("  + GPIO2 SD mute -> J_SPK (8 Ohm 1W speaker)", "#e2e8f0", 9.5, False),
        ("- U2: GY-PCM5102 (3.5mm stereo earphone jack)", "#e2e8f0", 9.5, False),
        ("- U5: INMP441 Direct-PCB (L/R->GND, 0 wires!)", "#e2e8f0", 9.5, False),
        ("- R_B1/R_B2 (100K/100K) -> GPIO1 Battery ADC", "#e2e8f0", 9.5, False),
        ("", "#94a3b8", 6, False),
        ("MAKERA Z1 2-LAYER FLIP WORKFLOW", "#38bdf8", 11, True),
        ("1. Mill F.Cu + Drill + 2x 3.175mm Align Holes", "#cbd5e1", 9.5, False),
        ("2. Drop 2x 3.175mm Makera alignment dowel pins", "#cbd5e1", 9.5, False),
        ("3. Flip board Top<->Bottom onto the pins!", "#cbd5e1", 9.5, False),
        ("4. Mill B.Cu_MILL_UP + Outline Cutout (tabs!)", "#cbd5e1", 9.5, False),
        ("5. Optional: T90 screen UV Solder Mask!", "#cbd5e1", 9.5, False),
        (f"6. Solder {total_vias}x vias (copper rivet/wire)", "#cbd5e1", 9.5, False),
        ("", "#94a3b8", 6, False),
        ("FIRMWARE PINOUT (v2.1 / v3 COMPATIBLE!)", "#a78bfa", 11, True),
        ("MIC : SCK=4, WS=5, SD=6  |  BATT_ADC = 1", "#e2e8f0", 9.5, False),
        ("DAC : LCK=8, DIN=9, BCK=10 | AMP_SD = 2", "#e2e8f0", 9.5, False),
        ("BTN : PIN=11, PTT=12, CANCEL=13", "#e2e8f0", 9.5, False),
    ]
    yy = my + 28
    for text, col, fsz, bold in notes:
        if not text:
            yy += 10
            continue
        fw = "bold" if bold else "normal"
        out.append(
            f'<text x="{lx + 16}" y="{yy}" fill="{col}" font-family="Menlo,monospace" '
            f'font-size="{fsz}" font-weight="{fw}">{esc(text)}</text>'
        )
        yy += int(fsz * 2.15)

    out.append("</svg>")
    path.write_text("\n".join(out) + "\n")


def main() -> None:
    print("Autorouting 2-layer PCB on 0.25mm obstacle-aware grid...")
    autoroute_2layer()
    print(f"Running strict 2-layer DRC & connectivity check ({len(pads)} pads, {via_counter} vias, {len(tracks)} tracks)...")
    errors, min_clr = run_drc()
    print(f"  Min clearances: F.Cu={min_clr['F.Cu']:.3f}mm | B.Cu={min_clr['B.Cu']:.3f}mm | Outline={min_clr['outline']:.3f}mm")
    if errors:
        print(f"  DRC FAILED ({len(errors)} issues):")
        for e in errors[:40]:
            print("   !", e)
        raise SystemExit(1)
    print("  DRC PASSED: 0 clearance errors, 0 shorts, 100% nets connected!")

    write_edge_cuts(GERBER_DIR / "agvoice_v3_2layer-Edge_Cuts.gbr")
    write_copper_layer(GERBER_DIR / "agvoice_v3_2layer-F_Cu.gbr", "F.Cu", mirror_x=False)
    write_copper_layer(GERBER_DIR / "agvoice_v3_2layer-B_Cu.gbr", "B.Cu", mirror_x=False)
    write_copper_layer(GERBER_DIR / "agvoice_v3_2layer-B_Cu_MILL_UP.gbr", "B.Cu", mirror_x=True)
    write_copper_layer(GERBER_DIR / "agvoice_v3_2layer-F_Mask.gbr", "F.Cu", mirror_x=False, solder_mask=True)
    write_copper_layer(GERBER_DIR / "agvoice_v3_2layer-B_Mask.gbr", "B.Cu", mirror_x=False, solder_mask=True)
    write_excellon(GERBER_DIR / "agvoice_v3_2layer-PTH.drl", include_align=False)
    write_excellon(GERBER_DIR / "agvoice_v3_2layer-PTH_ALIGN.drl", include_align=True)

    svg_p = ROOT / "preview_pcb_v3_2layer.svg"
    png_p = ROOT / "preview_pcb_v3_2layer.png"
    write_preview_svg(svg_p, min_clr)
    # Render crisp PNG using macOS QuickLook (qlmanage) or rsvg-convert
    import shutil
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-w", "2200", str(svg_p), "-o", str(png_p)], check=False)
    elif shutil.which("qlmanage"):
        subprocess.run(["qlmanage", "-t", "-s", "2200", "-o", str(ROOT), str(svg_p)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        ql_out = ROOT / f"{svg_p.name}.png"
        if ql_out.exists():
            ql_out.replace(png_p)
    print(f"Generated Gerbers in {GERBER_DIR} and preview {png_p}")


if __name__ == "__main__":
    main()
