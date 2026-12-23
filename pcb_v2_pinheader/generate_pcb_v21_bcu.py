#!/usr/bin/env python3
"""
AGVoice Remote v2.1 — 1-Layer Bottom-Copper (B.Cu) Pin-Header Friendly Carrier PCB
Designed specifically for Makera Z1 + Makera PCB Fabrication Pack (100x150mm single-sided blank)

WHY v2.1 (B.Cu Bottom-Copper) IS 10x EASIER TO SOLDER THAN v2 (F.Cu):
  - TOP side (component side) = 100% BARE FIBERGLASS (zero copper -> zero short risk under modules!).
    Plug ESP32-S3, GY-PCM5102, TP4056 (with standard 2.54mm male pin headers!), SS12D00 switch,
    3x 6x6x5mm through-hole tactile buttons, and 5x wire jumpers straight in from the TOP!
  - BOTTOM side (B.Cu) = ALL COPPER TRACES & PADS.
    Flip the board over -> every header pin & switch leg pokes cleanly out of a copper pad ->
    touch iron for 1 second per pin just like a factory through-hole PCB!
  - D1 (SS14 SMD diode) + optional R1/R2 (10K) solder flat on B.Cu in the upper zone (Y > +25 mm,
    completely OUTSIDE the LiPo 603048 battery bay, with 6+ mm empty clearance underneath!).
  - Makera Z1 workflow is 100% IDENTICAL to v2:
    All Gerbers & Excellon drill files are PRE-MIRRORED ("MILL_UP" view) so you import them into
    Makera Studio directly as Top/Copper + Top/Drill + Shared/Outline (no bottom-flip wizard needed!).

Board size: 38.0 x 114.0 mm (R3.2 corners) — fits 2 PCBs on one 100x150 mm Makera blank.
Firmware compatibility: 100% identical to AGVoice Remote Firmware v1.1.
"""

from __future__ import annotations

import html
import math
import os
from dataclasses import dataclass
from typing import Dict, List, Tuple

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
GERBER_DIR = os.path.join(OUT_DIR, "gerbers")
os.makedirs(GERBER_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Board geometry (mm, centered at (0, 0) in TOP COMPONENT VIEW)
# ---------------------------------------------------------------------------
PCB_W = 38.0
PCB_L = 114.0
PCB_R = 3.2

# Battery zone (underneath PCB on bottom half, separated by 0.8mm PLA shield in Case v2.1)
BATT_KEEPOUT = (-15.8, -21.5, +15.8, +25.0)

# CNC design rules (Makera Z1, 30 deg 0.2 mm V-bit @ 0.10 mm depth)
SIG_W = 0.70
PWR_W = 1.25
MIN_CLR = 0.38
EDGE_MIN_CLR = 0.70

# 5x M2 mounting holes (identical to v2, top component view coordinates)
MOUNT_HOLES: List[Tuple[str, float, float, float]] = [
    ("MH_TL", -16.0, +53.5, 2.2),
    ("MH_TR", +14.8, +53.2, 2.2),
    ("MH_ML", -16.0, +45.5, 2.2),
    ("MH_MR", +15.6, -23.0, 2.2),
    ("MH_BC",   0.0, -53.8, 2.2),
]


@dataclass
class Pad:
    ref: str
    num: str
    net: str
    x: float          # Top component view X (mm)
    y: float          # Top component view Y (mm)
    w: float
    h: float
    shape: str = "oval"  # "oval", "rect", "circle"
    drill: float = 1.0   # 0.0 for SMD on B.Cu
    label: str = ""


@dataclass
class Track:
    net: str
    pts: List[Tuple[float, float]]
    width: float = SIG_W


@dataclass
class Jumper:
    ref: str
    net: str
    x1: float
    y1: float
    x2: float
    y2: float
    note: str


@dataclass
class ModuleBox:
    ref: str
    title: str
    x0: float
    y0: float
    x1: float
    y1: float
    color: str
    side: str = "TOP"  # "TOP" (bare fiberglass side) or "BOT" (B.Cu SMD)


pads: List[Pad] = []
tracks: List[Track] = []
jumpers: List[Jumper] = []
modules: List[ModuleBox] = []
pad_map: Dict[Tuple[str, str], Pad] = {}


def add_pad(ref: str, num: str, net: str, x: float, y: float,
            w: float, h: float, shape: str = "oval", drill: float = 1.0, label: str = "") -> Pad:
    p = Pad(ref, num, net, round(x, 3), round(y, 3), w, h, shape, drill, label or num)
    pads.append(p)
    pad_map[(ref, num)] = p
    return p


def add_track(net: str, pts: List[Tuple[float, float]], width: float = SIG_W) -> None:
    tracks.append(Track(net, [(round(x, 3), round(y, 3)) for x, y in pts], width))


def P(ref: str, num: str) -> Tuple[float, float]:
    p = pad_map[(ref, num)]
    return (p.x, p.y)


# ===========================================================================
# 1. COMPONENT PLACEMENT (TOP COMPONENT VIEW: X right = +X, Y up = +Y)
# ===========================================================================
# 1. U1: ESP32-S3 Super Mini on standard 2.54mm male pin headers (USB-C facing RIGHT +X)
ESP_CX, ESP_CY = 4.6, 37.0
ESP_TOP_Y = ESP_CY + 7.62   # +44.62
ESP_BOT_Y = ESP_CY - 7.62   # +29.38
esp_top_pins = [
    ("GPIO7",  "DAC_BCK"),
    ("GPIO6",  "MIC_SD"),
    ("GPIO5",  "MIC_WS"),
    ("GPIO4",  "MIC_SCK"),
    ("GPIO3",  "NC_3"),
    ("GPIO2",  "NC_2"),
    ("GPIO1",  "BATT_ADC"),
    ("RX",     "NC_RX"),
    ("TX",     "NC_TX"),
]
esp_bot_pins = [
    ("GPIO8",  "DAC_LCK"),
    ("GPIO9",  "DAC_DIN"),
    ("GPIO10", "BTN_PTT"),
    ("GPIO11", "BTN_PIN"),
    ("GPIO12", "BTN_CANCEL"),
    ("GPIO13", "NC_13"),
    ("3V3",    "3V3"),
    ("GND",    "GND"),
    ("5V",     "5V"),
]
modules.append(ModuleBox("U1", "ESP32-S3 Super Mini (Pin Header, USB-C ->)",
                         ESP_CX - 11.25, ESP_CY - 9.0, ESP_CX + 11.25, ESP_CY + 9.0, "#1d6f42", "TOP"))
for i, (pin_name, net) in enumerate(esp_top_pins):
    px = ESP_CX + (i - 4) * 2.54  # -5.56 .. +14.76
    add_pad("U1", pin_name, net, px, ESP_TOP_Y, 1.70, 2.50, shape="oval", drill=1.0, label=pin_name)
for i, (pin_name, net) in enumerate(esp_bot_pins):
    px = ESP_CX + (i - 4) * 2.54
    add_pad("U1", pin_name, net, px, ESP_BOT_Y, 1.70, 2.50, shape="oval", drill=1.0, label=pin_name)

# 2. J_MIC: INMP441 5-Pin Header (aligned directly above GPIO6/5/4)
MIC_Y = 52.8
mic_pins = [
    ("1", "GND",     "GND"),
    ("2", "MIC_SD",  "SD"),
    ("3", "MIC_WS",  "WS"),
    ("4", "MIC_SCK", "SCK"),
    ("5", "3V3",     "3V3"),
]
modules.append(ModuleBox("J_MIC", "INMP441 5P", -7.0, MIC_Y - 1.8, 6.2, MIC_Y + 1.8, "#2b6cb0", "TOP"))
for i, (num, net, lbl) in enumerate(mic_pins):
    px = -5.56 + i * 2.54  # -5.56(GND), -3.02(SD), -0.48(WS), +2.06(SCK), +4.60(3V3)
    add_pad("J_MIC", num, net, px, MIC_Y, 1.75, 2.50, shape="oval", drill=1.0, label=lbl)

# 3. SW_PWR: SS12D00 Slide Power Switch (through-hole from TOP, left edge)
SW_X, SW_Y = -15.4, 36.5
modules.append(ModuleBox("SW_PWR", "SS12D00", SW_X - 1.8, SW_Y - 4.3, SW_X + 1.8, SW_Y + 4.3, "#805ad5", "TOP"))
add_pad("SW_PWR", "1", "VBAT_SW", SW_X, SW_Y + 2.54, 2.1, 1.75, shape="oval", drill=1.0, label="ON")
add_pad("SW_PWR", "2", "OUT_P",   SW_X, SW_Y,        2.1, 1.75, shape="oval", drill=1.0, label="COM")
add_pad("SW_PWR", "3", "NC_SW",   SW_X, SW_Y - 2.54, 2.1, 1.75, shape="oval", drill=1.0, label="OFF")

# 4. D1: SS14 Schottky Diode (SMA DO-214AC SMD on B.Cu bottom copper, upper-left OUTSIDE battery zone!)
D1_X, D1_Y = -11.4, 36.6
modules.append(ModuleBox("D1", "SS14 (BOT SMD)", D1_X - 1.5, D1_Y - 3.0, D1_X + 1.5, D1_Y + 3.0, "#c53030", "BOT"))
add_pad("D1", "A", "VBAT_SW", D1_X, D1_Y + 2.2, 2.1, 2.0, shape="rect", drill=0.0, label="A")
add_pad("D1", "K", "5V",      D1_X, D1_Y - 2.2, 2.1, 2.0, shape="rect", drill=0.0, label="K")

# 5. R1 & R2: Optional 10K/10K Battery Divider (SMD on B.Cu bottom copper, upper-left OUTSIDE battery zone)
R1_X, R1_Y = -11.2, 46.2
modules.append(ModuleBox("R1", "10K (BOT)", R1_X - 2.5, R1_Y - 1.1, R1_X + 2.5, R1_Y + 1.1, "#b7791f", "BOT"))
add_pad("R1", "1", "VBAT_SW",  R1_X - 1.8, R1_Y, 1.8, 2.0, shape="rect", drill=0.0, label="R1.1")
add_pad("R1", "2", "BATT_ADC", R1_X + 1.8, R1_Y, 1.8, 2.0, shape="rect", drill=0.0, label="R1.2")

R2_X, R2_Y = -11.2, 50.5
modules.append(ModuleBox("R2", "10K (BOT)", R2_X - 2.5, R2_Y - 1.1, R2_X + 2.5, R2_Y + 1.1, "#b7791f", "BOT"))
add_pad("R2", "1", "GND",      R2_X - 1.8, R2_Y, 1.8, 2.0, shape="rect", drill=0.0, label="R2.1")
add_pad("R2", "2", "BATT_ADC", R2_X + 1.8, R2_Y, 1.8, 2.0, shape="rect", drill=0.0, label="R2.2")

# 6. C1: Optional 10uF Decoupling Cap (1206 SMD on B.Cu, low 1.0mm profile)
C1_X, C1_Y = 12.6, 13.5
modules.append(ModuleBox("C1", "10uF (BOT)", C1_X - 2.5, C1_Y - 1.1, C1_X + 2.5, C1_Y + 1.1, "#d69e2e", "BOT"))
add_pad("C1", "2", "GND", C1_X - 1.8, C1_Y, 1.8, 2.2, shape="rect", drill=0.0, label="-")
add_pad("C1", "1", "5V",  C1_X + 1.8, C1_Y, 1.8, 2.2, shape="rect", drill=0.0, label="+")

# 7. 3x THROUGH-HOLE Tactile Switches (standard 6x6x5mm, 6.5 x 4.5 mm pin grid -> snap in from TOP!)
def add_tactile_th(ref: str, title: str, net: str, cx: float, cy: float, color: str) -> None:
    modules.append(ModuleBox(ref, title, cx - 3.3, cy - 3.3, cx + 3.3, cy + 3.3, color, "TOP"))
    # Standard 6x6x5mm through-hole tactile switch: legs at dx = +/- 3.25 mm (6.5mm), dy = +/- 2.25 mm (4.5mm)
    # Pins 1 & 2 (top row) are internally bridged; Pins 3 & 4 (bottom row) are internally bridged.
    add_pad(ref, "1", net,   cx - 3.25, cy + 2.25, 2.2, 2.2, shape="oval", drill=1.0, label="S")
    add_pad(ref, "2", net,   cx + 3.25, cy + 2.25, 2.2, 2.2, shape="oval", drill=1.0, label="S")
    add_pad(ref, "3", "GND", cx - 3.25, cy - 2.25, 2.2, 2.2, shape="oval", drill=1.0, label="G")
    add_pad(ref, "4", "GND", cx + 3.25, cy - 2.25, 2.2, 2.2, shape="oval", drill=1.0, label="G")

add_tactile_th("BTN1", "PTT (Orange)", "BTN_PTT",     0.5,  11.5, "#dd6b20")
add_tactile_th("BTN2", "PIN (Blue)",   "BTN_PIN",    -4.0,  -6.5, "#3182ce")
add_tactile_th("BTN3", "CNCL (Gray)",  "BTN_CANCEL", +9.2,  -6.5, "#718096")

# 8. U2: GY-PCM5102 Aliot Purple DAC on standard 2.54mm male pin headers (3.5mm jack facing LEFT -X)
DAC_Y_HDR = -25.0
dac_pins = [
    ("VIN", "5V"),
    ("GND", "GND"),
    ("LCK", "DAC_LCK"),
    ("DIN", "DAC_DIN"),
    ("BCK", "DAC_BCK"),
    ("SCK", "GND"),
]
modules.append(ModuleBox("U2", "GY-PCM5102 (Pin Header, <- 3.5mm)", -18.2, -55.5, -1.2, -23.5, "#6b46c1", "TOP"))
for i, (pin_name, net) in enumerate(dac_pins):
    px = -16.05 + i * 2.54
    add_pad("U2", pin_name, net, px, DAC_Y_HDR, 1.70, 2.50, shape="oval", drill=1.0, label=pin_name)
# Auto-unmute bridge XSMT <-> A3V3 (2 header pins poked from top -> soldered on bottom!)
add_pad("U2", "XSMT", "DAC_XSMT", -2.3, -31.5,  1.95, 1.95, shape="oval", drill=1.0, label="XSMT")
add_pad("U2", "A3V3", "DAC_XSMT", -2.3, -36.58, 1.95, 1.95, shape="oval", drill=1.0, label="A3V3")

# 9. U3: TP4056 Type-C Charger on 4 header pins / solid wire pins (USB-C facing BOTTOM -Y)
TP_Y_HDR = -31.0
tp_pads = [
    ("OUT+", "OUT_P",  4.0),
    ("B+",   "BATT_P", 7.8),
    ("B-",   "BATT_N", 12.0),
    ("OUT-", "GND",   15.8),
]
modules.append(ModuleBox("U3", "TP4056 USB-C (v)", 1.3, -55.5, 18.5, -29.5, "#2c5282", "TOP"))
for pin_name, net, px in tp_pads:
    add_pad("U3", pin_name, net, px, TP_Y_HDR, 2.35, 2.65, shape="oval", drill=1.0, label=pin_name)

# J_BAT: Through-hole 1.0mm strain-relief LiPo wire holes (poke battery +/- wires in & solder on B.Cu!)
add_pad("J_BAT", "+", "BATT_P",  7.8, -25.2, 2.6, 2.6, shape="oval", drill=1.0, label="BAT+")
add_pad("J_BAT", "-", "BATT_N", 12.0, -25.2, 2.6, 2.6, shape="oval", drill=1.0, label="BAT-")

# 10. 5x THROUGH-HOLE TOP-SIDE WIRE JUMPERS!
# Since the TOP side has ZERO copper, you can use simple bare/clipped resistor legs or AWG28 wire
# poked in from TOP and soldered on BOTTOM — 100% short-proof!
add_pad("J1", "1", "5V",        -9.9,  31.6, 1.85, 1.95, shape="oval", drill=1.0, label="J1.1")
add_pad("J1", "2", "5V",        -5.0,  33.4, 1.85, 1.95, shape="oval", drill=1.0, label="J1.2")
jumpers.append(Jumper("J1", "5V", -9.9, 31.6, -5.0, 33.4, "Top wire jumper: 5V (poke from top BEFORE U1)"))

add_pad("J2", "1", "BATT_ADC",  -9.9,  41.8, 1.85, 1.95, shape="oval", drill=1.0, label="J2.1")
add_pad("J2", "2", "BATT_ADC",  -5.0,  41.8, 1.85, 1.95, shape="oval", drill=1.0, label="J2.2")
jumpers.append(Jumper("J2", "BATT_ADC", -9.9, 41.8, -5.0, 41.8, "Top wire jumper: BATT_ADC (optional if using R1/R2)"))

add_pad("J3", "1", "3V3",        9.68, 24.5, 1.95, 2.05, shape="oval", drill=1.0, label="J3.1")
add_pad("J3", "2", "3V3",       16.15, 24.5, 1.55, 2.10, shape="oval", drill=1.0, label="J3.2")
jumpers.append(Jumper("J3", "3V3", 9.68, 24.5, 16.15, 24.5, "Top wire jumper: 3V3 hops to right rail"))

add_pad("J4", "1", "OUT_P",    -17.45, -16.8, 1.55, 2.20, shape="oval", drill=1.0, label="J4.1")
add_pad("J4", "2", "OUT_P",      0.50, -16.8, 1.95, 2.20, shape="oval", drill=1.0, label="J4.2")
jumpers.append(Jumper("J4", "OUT_P", -17.45, -16.8, 0.50, -16.8, "Top wire jumper: OUT+ from TP4056 to left rail"))

add_pad("J5", "1", "DAC_BCK",  -14.20, -20.6, 1.50, 1.95, shape="oval", drill=1.0, label="J5.1")
add_pad("J5", "2", "DAC_BCK",   -5.89, -20.6, 1.75, 1.95, shape="oval", drill=1.0, label="J5.2")
jumpers.append(Jumper("J5", "DAC_BCK", -14.20, -20.6, -5.89, -20.6, "Top wire jumper: DAC_BCK to U2.BCK"))


# ===========================================================================
# 2. SINGLE-LAYER B.Cu TRACE ROUTING (exact top-view coords; mirrored on export)
# ===========================================================================
# 1. INMP441 Mic I2S0
add_track("MIC_SD",  [P("U1", "GPIO6"), P("J_MIC", "2")], width=SIG_W)
add_track("MIC_WS",  [P("U1", "GPIO5"), P("J_MIC", "3")], width=SIG_W)
add_track("MIC_SCK", [P("U1", "GPIO4"), P("J_MIC", "4")], width=SIG_W)

# 2. Battery B+/B- & DAC XSMT unmute
add_track("BATT_P",   [P("U3", "B+"),   P("J_BAT", "+")], width=PWR_W)
add_track("BATT_N",   [P("U3", "B-"),   P("J_BAT", "-")], width=PWR_W)
add_track("DAC_XSMT", [P("U2", "XSMT"), P("U2", "A3V3")], width=SIG_W)

# 3. VBAT_SW (SW_PWR.1 -> D1.A & R1.1)
add_track("VBAT_SW", [P("SW_PWR", "1"), (-13.2, 39.04), P("D1", "A")], width=1.0)
add_track("VBAT_SW", [P("SW_PWR", "1"), (-13.0, 42.5), P("R1", "1")], width=SIG_W)

# 4. BATT_ADC (R2.2 -> R1.2 -> J2.1; J2.2 -> U1.GPIO1)
add_track("BATT_ADC", [P("R2", "2"), P("R1", "2"), (-9.4, 43.5), P("J2", "1")], width=SIG_W)
add_track("BATT_ADC", [P("J2", "2"), (9.68, 41.8), P("U1", "GPIO1")], width=SIG_W)

# 5. OUT_P (U3.OUT+ -> J4.2; J4.1 -> left rail -> SW_PWR.2)
add_track("OUT_P", [P("U3", "OUT+"), (4.0, -21.0), (0.5, -18.5), P("J4", "2")], width=1.0)
add_track("OUT_P", [P("J4", "1"), (-17.45, 36.5), P("SW_PWR", "2")], width=0.80)

# 6. 5V Rail
add_track("5V", [P("D1", "K"), P("J1", "1")], width=1.0)
add_track("5V", [P("J1", "2"), (14.76, 33.4), P("U1", "5V")], width=1.0)
add_track("5V", [P("U1", "5V"), (14.40, 26.8), (14.40, 18.0), P("C1", "1")], width=0.80)
add_track("5V", [P("D1", "K"), (-13.8, 31.2), (-15.85, 29.5), (-15.85, -22.8), P("U2", "VIN")], width=0.70)

# 7. DAC I2S1 Signals
add_track("DAC_BCK", [
    P("U1", "GPIO7"), (-7.4, 44.62), (-7.4, 29.0), (-14.20, 29.0), P("J5", "1")
], width=0.60)
add_track("DAC_BCK", [P("J5", "2"), P("U2", "BCK")], width=0.60)

add_track("DAC_LCK", [
    P("U1", "GPIO8"), (-5.56, 26.5), (-12.7, 26.5), (-12.7, -22.2), (-10.97, -23.5), P("U2", "LCK")
], width=0.60)

add_track("DAC_DIN", [
    P("U1", "GPIO9"), (-3.02, 24.8), (-11.3, 24.8), (-11.3, -19.8), (-8.43, -22.5), P("U2", "DIN")
], width=0.60)

# 8. 3x Through-Hole Tactile Button Signals
add_track("BTN_PTT", [P("U1", "GPIO10"), (-0.48, 21.0), (-2.75, 18.0), P("BTN1", "1")], width=SIG_W)
add_track("BTN_PTT", [P("BTN1", "1"), P("BTN1", "2")], width=SIG_W)

add_track("BTN_PIN", [
    P("U1", "GPIO11"), (2.06, 22.0), (6.5, 19.0), (6.5, 2.8), (-0.75, -0.5), P("BTN2", "2")
], width=SIG_W)
add_track("BTN_PIN", [P("BTN2", "1"), P("BTN2", "2")], width=SIG_W)

add_track("BTN_CANCEL", [
    P("U1", "GPIO12"), (4.60, 23.2), (8.2, 20.2), (8.2, 1.5), (5.95, -1.0), P("BTN3", "1")
], width=SIG_W)
add_track("BTN_CANCEL", [P("BTN3", "1"), P("BTN3", "2")], width=SIG_W)

# 9. 3V3 Rail
add_track("3V3", [P("U1", "3V3"), P("J3", "1")], width=SIG_W)
add_track("3V3", [P("J3", "2"), (16.40, 26.8), (16.40, 49.0), (4.60, 49.0), P("J_MIC", "5")], width=0.55)

# 10. GND Backbone (chamfered inside R3.2 corner, zero 180° backtracks!)
add_track("GND", [
    P("R2", "1"), (-13.0, 55.6), (-5.56, 55.6), P("J_MIC", "1")
], width=0.75)
add_track("GND", [
    (-5.56, 55.6), (15.50, 55.6), (17.80, 53.30), (17.80, -8.75), (17.80, -31.0), P("U3", "OUT-")
], width=0.65)

add_track("GND", [
    P("U1", "GND"), (12.22, 20.5), (10.8, 18.0), P("C1", "2")
], width=0.90)
add_track("GND", [
    P("C1", "2"), (10.8, 7.0), (15.4, 3.0), (15.4, -8.75), P("BTN3", "4")
], width=0.90)
add_track("GND", [
    (15.4, -8.75), (17.80, -8.75)
], width=0.75)

add_track("GND", [P("BTN1", "3"), P("BTN1", "4")], width=0.85)
add_track("GND", [
    P("BTN1", "3"), (-2.75, 4.2), (-9.6, 4.2), (-9.6, -8.75), P("BTN2", "3"), P("BTN2", "4"),
    (1.5, -8.75), P("BTN3", "3"), P("BTN3", "4")
], width=0.80)
add_track("GND", [
    P("BTN2", "4"), (-0.75, -13.0), (-3.35, -14.8), P("U2", "SCK"),
    (-3.35, -27.8), (-13.51, -27.8), P("U2", "GND")
], width=0.85)


# ===========================================================================
# 3. STRICT MATHEMATICAL DRC (Clearance + Rounded Outline + Backtrack + Nets)
# ===========================================================================
def seg_to_seg_dist(a1, a2, b1, b2) -> float:
    def cross(u, v): return u[0]*v[1] - u[1]*v[0]
    def sub(u, v): return (u[0]-v[0], u[1]-v[1])
    def dot(u, v): return u[0]*v[0] + u[1]*v[1]

    def pt_seg_dist(p, s1, s2):
        v = sub(s2, s1)
        l2 = dot(v, v)
        if l2 < 1e-12:
            return math.hypot(p[0]-s1[0], p[1]-s1[1])
        t = max(0.0, min(1.0, dot(sub(p, s1), v) / l2))
        return math.hypot(p[0]-(s1[0]+t*v[0]), p[1]-(s1[1]+t*v[1]))

    d1, d2 = sub(a2, a1), sub(b2, b1)
    denom = cross(d1, d2)
    if abs(denom) > 1e-12:
        t = cross(sub(b1, a1), d2) / denom
        u = cross(sub(b1, a1), d1) / denom
        if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
            return 0.0
    return min(pt_seg_dist(a1, b1, b2), pt_seg_dist(a2, b1, b2),
               pt_seg_dist(b1, a1, a2), pt_seg_dist(b2, a1, a2))


def pad_to_seg_clearance(pad: Pad, p1, p2, seg_w: float) -> float:
    hw, hh = pad.w / 2.0, pad.h / 2.0
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    steps = max(2, int(math.ceil(math.hypot(dx, dy) / 0.2)))
    min_d = 1e9
    for k in range(steps + 1):
        t = k / steps
        px, py = p1[0] + t * dx, p1[1] + t * dy
        rx = max(0.0, abs(px - pad.x) - hw)
        ry = max(0.0, abs(py - pad.y) - hh)
        min_d = min(min_d, math.hypot(rx, ry) - seg_w / 2.0)
    return min_d


def pad_to_pad_clearance(a: Pad, b: Pad) -> float:
    rx = max(0.0, abs(a.x - b.x) - (a.w + b.w) / 2.0)
    ry = max(0.0, abs(a.y - b.y) - (a.h + b.h) / 2.0)
    return math.hypot(rx, ry)


def dist_to_rounded_edge(px: float, py: float) -> float:
    hx, hy = PCB_W / 2.0, PCB_L / 2.0
    ax, ay = abs(px), abs(py)
    ix, iy = hx - PCB_R, hy - PCB_R
    if ax > ix and ay > iy:
        return PCB_R - math.hypot(ax - ix, ay - iy)
    return min(hx - ax, hy - ay)


def run_drc() -> Tuple[List[str], float]:
    errors: List[str] = []
    min_edge_clr = 999.0

    # 1. Pad-to-pad clearance
    for i in range(len(pads)):
        for j in range(i + 1, len(pads)):
            a, b = pads[i], pads[j]
            if a.net == b.net:
                continue
            clr = pad_to_pad_clearance(a, b)
            if clr < MIN_CLR:
                errors.append(f"PAD-PAD {clr:.2f}mm: {a.ref}.{a.num}({a.net}) vs {b.ref}.{b.num}({b.net})")

    # 2. Expand segments
    segs = []
    for t in tracks:
        for k in range(len(t.pts) - 1):
            segs.append((t.net, t.width, t.pts[k], t.pts[k + 1]))

    # 3. Track-to-track clearance
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            n1, w1, a1, a2 = segs[i]
            n2, w2, b1, b2 = segs[j]
            if n1 == n2:
                continue
            d = seg_to_seg_dist(a1, a2, b1, b2) - (w1 + w2) / 2.0
            if d < MIN_CLR:
                errors.append(f"TRK-TRK {d:.2f}mm: {n1} {a1}->{a2} vs {n2} {b1}->{b2}")

    # 4. Pad-to-track clearance
    for p in pads:
        for net, w, a1, a2 in segs:
            if p.net == net:
                continue
            clr = pad_to_seg_clearance(p, a1, a2, w)
            if clr < MIN_CLR:
                errors.append(f"PAD-TRK {clr:.2f}mm: {p.ref}.{p.num}({p.net}) vs {net} {a1}->{a2}")

    # 5. Mounting holes clearance
    for mname, mx, my, md in MOUNT_HOLES:
        mr = md / 2.0
        for p in pads:
            rx = max(0.0, abs(mx - p.x) - p.w / 2.0)
            ry = max(0.0, abs(my - p.y) - p.h / 2.0)
            clr = math.hypot(rx, ry) - mr
            if clr < 0.45:
                errors.append(f"MH-PAD {clr:.2f}mm: {mname} vs {p.ref}.{p.num}")
        for net, w, a1, a2 in segs:
            d = seg_to_seg_dist((mx, my), (mx, my), a1, a2) - mr - w / 2.0
            if d < 0.45:
                errors.append(f"MH-TRK {d:.2f}mm: {mname} vs {net} {a1}->{a2}")

    # 6. Rounded-outline clearance + 180-deg backtrack check (Makera Studio CAM safety!)
    for p in pads:
        hw, hh = p.w / 2.0, p.h / 2.0
        for sx in (-hw, hw):
            for sy in (-hh, hh):
                clr = dist_to_rounded_edge(p.x + sx, p.y + sy)
                min_edge_clr = min(min_edge_clr, clr)
                if clr < EDGE_MIN_CLR:
                    errors.append(f"PAD NEAR OUTLINE ({clr:.2f}mm): {p.ref}.{p.num} at ({p.x}, {p.y})")
                    break
            else:
                continue
            break

    for t in tracks:
        for k in range(len(t.pts) - 1):
            a1, a2 = t.pts[k], t.pts[k + 1]
            steps = max(2, int(math.ceil(math.hypot(a2[0]-a1[0], a2[1]-a1[1]) / 0.5)))
            for s in range(steps + 1):
                u = s / steps
                px = a1[0] + u * (a2[0] - a1[0])
                py = a1[1] + u * (a2[1] - a1[1])
                clr = dist_to_rounded_edge(px, py) - t.width / 2.0
                min_edge_clr = min(min_edge_clr, clr)
                if clr < EDGE_MIN_CLR:
                    errors.append(f"TRK NEAR OUTLINE ({clr:.2f}mm): {t.net} at ({px:.2f}, {py:.2f})")
                    break
        for k in range(len(t.pts) - 2):
            v1 = (t.pts[k+1][0] - t.pts[k][0], t.pts[k+1][1] - t.pts[k][1])
            v2 = (t.pts[k+2][0] - t.pts[k+1][0], t.pts[k+2][1] - t.pts[k+1][1])
            l1, l2 = math.hypot(*v1), math.hypot(*v2)
            if l1 > 1e-4 and l2 > 1e-4 and (v1[0]*v2[0] + v1[1]*v2[1]) / (l1*l2) < -0.95:
                errors.append(f"TRK 180-BACKTRACK: {t.net} {t.pts[k]}->{t.pts[k+1]}->{t.pts[k+2]}")

    # 7. Net connectivity check (Union-Find)
    nets: Dict[str, List[Pad]] = {}
    for p in pads:
        if not p.net.startswith("NC_"):
            nets.setdefault(p.net, []).append(p)

    for net, npads in nets.items():
        if len(npads) <= 1:
            continue
        nodes: List[Tuple[float, float]] = [(p.x, p.y) for p in npads]
        edges: List[Tuple[int, int]] = []
        for j in jumpers:
            if j.net == net:
                i1 = next(i for i, p in enumerate(npads) if p.ref == j.ref and p.num == "1")
                i2 = next(i for i, p in enumerate(npads) if p.ref == j.ref and p.num == "2")
                edges.append((i1, i2))
        for t in tracks:
            if t.net != net:
                continue
            start_idx = len(nodes)
            for pt in t.pts:
                nodes.append(pt)
            for k in range(len(t.pts) - 1):
                edges.append((start_idx + k, start_idx + k + 1))

        parent = list(range(len(nodes)))
        def find(a: int) -> int:
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for a, b in edges:
            union(a, b)
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                if math.hypot(nodes[i][0] - nodes[j][0], nodes[i][1] - nodes[j][1]) <= 0.15:
                    union(i, j)
        roots = {find(i) for i in range(len(npads))}
        if len(roots) > 1:
            errors.append(f"DISCONNECTED NET '{net}': {len(roots)} islands")

    return errors, min_edge_clr


# ===========================================================================
# 4. PRE-MIRRORED CNC-READY GERBER + EXCELLON EXPORTERS (MILL COPPER SIDE UP!)
# ===========================================================================
# Key: x_mill = (PCB_W / 2.0) - x_top  -> mirrors horizontally so when you mill
# copper side UP on Makera Z1 and flip the board over, ALL top components &
# pinouts align 100% natively with ZERO mirroring needed in Makera Studio!
def to_mill(x: float, y: float) -> Tuple[float, float]:
    return (PCB_W / 2.0 - x, y + PCB_L / 2.0)


def gcoord(val_mm: float) -> int:
    return int(round(val_mm * 1_000_000))


def rounded_rect_points(w: float, h: float, r: float, segs_per_corner: int = 12) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    corners = [
        (w - r, h - r, 0.0, math.pi / 2),
        (r,     h - r, math.pi / 2, math.pi),
        (r,     r,     math.pi, 3 * math.pi / 2),
        (w - r, r,     3 * math.pi / 2, 2 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(segs_per_corner + 1):
            a = a0 + (a1 - a0) * i / segs_per_corner
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append(pts[0])
    return pts


def write_edge_cuts_gerber(path: str) -> None:
    pts = rounded_rect_points(PCB_W, PCB_L, PCB_R)
    lines = [
        "G04 AGVoice Remote v2.1 B.Cu Pin-Header — Board Outline (38.0 x 114.0 mm, R3.2)*",
        "G04 PRE-MIRRORED FOR DIRECT TOP-UP MILLING IN MAKERA STUDIO*",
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
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def write_copper_gerber(path: str) -> None:
    apertures: Dict[Tuple, int] = {}
    ap_defs: List[str] = []
    next_d = 10

    def get_ap(spec: Tuple) -> int:
        nonlocal next_d
        if spec not in apertures:
            d = next_d
            next_d += 1
            apertures[spec] = d
            kind = spec[0]
            if kind == "C":
                ap_defs.append(f"%ADD{d}C,{spec[1]:.4f}*%")
            elif kind == "R":
                ap_defs.append(f"%ADD{d}R,{spec[1]:.4f}X{spec[2]:.4f}*%")
            elif kind == "O":
                ap_defs.append(f"%ADD{d}O,{spec[1]:.4f}X{spec[2]:.4f}*%")
        return apertures[spec]

    body: List[str] = []
    # Flash all pads (mirrored X!)
    for p in pads:
        if p.shape == "circle":
            d = get_ap(("C", round(p.w, 3)))
        elif p.shape == "rect":
            d = get_ap(("R", round(p.w, 3), round(p.h, 3)))
        else:
            d = get_ap(("O", round(p.w, 3), round(p.h, 3)))
        gx, gy = to_mill(p.x, p.y)
        body.append(f"D{d}*")
        body.append(f"X{gcoord(gx)}Y{gcoord(gy)}D03*")

    # Draw all tracks (mirrored X!)
    for t in tracks:
        d = get_ap(("C", round(t.width, 3)))
        body.append(f"D{d}*")
        gx0, gy0 = to_mill(t.pts[0][0], t.pts[0][1])
        body.append(f"X{gcoord(gx0)}Y{gcoord(gy0)}D02*")
        for x, y in t.pts[1:]:
            gx, gy = to_mill(x, y)
            body.append(f"X{gcoord(gx)}Y{gcoord(gy)}D01*")

    header = [
        "G04 AGVoice Remote v2.1 — 1-Layer Bottom Copper (B.Cu, PRE-MIRRORED MILL-UP FOR MAKERA STUDIO)*",
        "G04 Import directly as Top/Copper in Makera Studio -> mill copper UP -> flip board to insert pin headers from bare TOP side!*",
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%LPD*%",
    ]
    with open(path, "w") as f:
        f.write("\n".join(header + ap_defs + body + ["M02*"]) + "\n")


def write_excellon_drill(path: str) -> None:
    tools: Dict[float, List[Tuple[float, float]]] = {}
    for p in pads:
        if p.drill > 0:
            gx, gy = to_mill(p.x, p.y)
            tools.setdefault(round(p.drill, 2), []).append((gx, gy))
    for _, mx, my, md in MOUNT_HOLES:
        gx, gy = to_mill(mx, my)
        tools.setdefault(round(md, 2), []).append((gx, gy))

    sorted_diams = sorted(tools.keys())
    lines = [
        "M48",
        "; AGVoice Remote v2.1 B.Cu Pin-Header — Excellon Drill File (Metric, mm, PRE-MIRRORED MILL-UP)",
        "FMAT,2",
        "METRIC,TZ",
    ]
    for idx, diam in enumerate(sorted_diams, 1):
        lines.append(f"T{idx}C{diam:.3f}")
    lines += ["%", "G90", "G05"]
    for idx, diam in enumerate(sorted_diams, 1):
        lines.append(f"T{idx}")
        for x, y in tools[diam]:
            lines.append(f"X{x:.3f}Y{y:.3f}")
    lines += ["T0", "M30"]
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


# ===========================================================================
# 5. DUAL-VIEW VISUAL ASSEMBLY & SOLDERING DIAGRAM SVG (TOP + BOTTOM MILL VIEW)
# ===========================================================================
NET_COLORS = {
    "GND": "#48bb78",
    "5V": "#f56565",
    "VBAT_SW": "#ed8936",
    "OUT_P": "#ecc94b",
    "3V3": "#ed64a6",
    "BATT_P": "#fc8181",
    "BATT_N": "#a0aec0",
    "BATT_ADC": "#f6ad55",
    "MIC_SD": "#63b3ed",
    "MIC_WS": "#4fd1c5",
    "MIC_SCK": "#90cdf4",
    "DAC_BCK": "#b794f4",
    "DAC_LCK": "#d6bcfa",
    "DAC_DIN": "#9f7aea",
    "DAC_XSMT": "#fbd38d",
    "BTN_PTT": "#f6ad55",
    "BTN_PIN": "#63b3ed",
    "BTN_CANCEL": "#cbd5e0",
}


def write_dual_preview_svg(path: str) -> None:
    scale = 7.2
    margin_x = 42
    margin_y = 95
    bw = PCB_W * scale
    bh = PCB_L * scale
    gap = 72
    legend_w = 480
    svg_w = int(margin_x * 2 + bw * 2 + gap + legend_w)
    svg_h = int(margin_y + bh + 60)

    def sx_top(x: float) -> float:
        return margin_x + (x + PCB_W / 2.0) * scale

    def sx_bot(x: float) -> float:
        return margin_x + bw + gap + (PCB_W / 2.0 - x) * scale

    def sy(y: float) -> float:
        return margin_y + (PCB_L / 2.0 - y) * scale

    def esc(s: str) -> str:
        return html.escape(s, quote=True)

    out: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w}" height="{svg_h}" viewBox="0 0 {svg_w} {svg_h}">',
        f'<rect width="100%" height="100%" fill="#0f172a"/>',
        f'<text x="{svg_w/2:.1f}" y="34" fill="#f8fafc" font-family="Menlo,monospace" font-size="18" font-weight="bold" text-anchor="middle">'
        f'{esc("AGVoice Remote v2.1 — 1-Layer B.Cu Pin-Header Edition (38x114mm · Makera Z1)")}</text>',
        f'<text x="{margin_x + bw/2:.1f}" y="72" fill="#38bdf8" font-family="Menlo,monospace" font-size="11.5" font-weight="bold" text-anchor="middle">'
        f'{esc("1. TOP SIDE (POLOS FR4 — Tancep Modul)")}</text>',
        f'<text x="{margin_x + bw + gap + bw/2:.1f}" y="72" fill="#f59e0b" font-family="Menlo,monospace" font-size="11.5" font-weight="bold" text-anchor="middle">'
        f'{esc("2. BOTTOM SIDE (B.Cu — Makera Z1 & Solder)")}</text>',
    ]

    # --- PANEL 1: TOP COMPONENT SIDE (Bare fiberglass, components & jumpers!) ---
    out.append(f'<rect x="{margin_x:.1f}" y="{margin_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
               f'rx="{PCB_R*scale:.1f}" ry="{PCB_R*scale:.1f}" fill="#1e293b" stroke="#38bdf8" stroke-width="2.5"/>')

    # Faint ghost traces (underneath on B.Cu)
    for t in tracks:
        pts_str = " ".join(f"{sx_top(x):.1f},{sy(y):.1f}" for x, y in t.pts)
        out.append(f'<polyline points="{pts_str}" fill="none" stroke="#475569" stroke-opacity="0.35" '
                   f'stroke-width="{t.width*scale:.1f}" stroke-linecap="round" stroke-linejoin="round"/>')

    # Module outlines on TOP side
    for m in modules:
        if m.side != "TOP":
            continue
        x0, y0 = sx_top(m.x0), sy(m.y1)
        w, h = (m.x1 - m.x0) * scale, (m.y1 - m.y0) * scale
        out.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" rx="4" '
                   f'fill="{m.color}" fill-opacity="0.22" stroke="{m.color}" stroke-width="1.6"/>')
        out.append(f'<text x="{x0+w/2:.1f}" y="{y0+h/2+4:.1f}" fill="#f1f5f9" font-family="Menlo,monospace" '
                   f'font-size="9.5" font-weight="bold" text-anchor="middle">{esc(m.title)}</text>')

    # Top-side wire jumpers (prominent bright white/yellow dashed bars!)
    for j in jumpers:
        out.append(f'<line x1="{sx_top(j.x1):.1f}" y1="{sy(j.y1):.1f}" x2="{sx_top(j.x2):.1f}" y2="{sy(j.y2):.1f}" '
                   f'stroke="#fde047" stroke-width="3.2" stroke-linecap="round"/>')
        mx, my = (sx_top(j.x1)+sx_top(j.x2))/2, (sy(j.y1)+sy(j.y2))/2
        out.append(f'<text x="{mx:.1f}" y="{my-6:.1f}" fill="#fef08a" font-family="Menlo,monospace" '
                   f'font-size="9" font-weight="bold" text-anchor="middle">{esc(j.ref)} ({esc(j.net)})</text>')

    # Through-hole pins on TOP side
    for p in pads:
        if p.drill <= 0:
            continue
        cx, cy = sx_top(p.x), sy(p.y)
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{0.8*scale:.1f}" fill="#334155" stroke="#94a3b8" stroke-width="1"/>')
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{p.drill*0.45*scale:.1f}" fill="#0f172a"/>')
        out.append(f'<text x="{cx:.1f}" y="{cy+2.5:.1f}" fill="#e2e8f0" font-family="Menlo,monospace" '
                   f'font-size="6.8" font-weight="bold" text-anchor="middle">{esc(p.label)}</text>')

    for name, mx, my, md in MOUNT_HOLES:
        cx, cy = sx_top(mx), sy(my)
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{md*scale/2:.1f}" fill="#0f172a" stroke="#f87171" stroke-width="1.5"/>')
        out.append(f'<text x="{cx:.1f}" y="{cy+md*scale/2+10:.1f}" fill="#fca5a5" font-family="Menlo,monospace" font-size="7.5" text-anchor="middle">{esc(name)}</text>')

    # --- PANEL 2: BOTTOM COPPER SIDE (B.Cu — Exact Makera Z1 CNC View!) ---
    bx_left = margin_x + bw + gap
    out.append(f'<rect x="{bx_left:.1f}" y="{margin_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
               f'rx="{PCB_R*scale:.1f}" ry="{PCB_R*scale:.1f}" fill="#0c2d1f" stroke="#f59e0b" stroke-width="2.5"/>')

    # Battery bay dashed outline (behind PLA shield)
    bx0, by0, bx1, by1 = BATT_KEEPOUT
    out.append(f'<rect x="{sx_bot(bx1):.1f}" y="{sy(by1):.1f}" width="{(bx1-bx0)*scale:.1f}" height="{(by1-by0)*scale:.1f}" '
               f'fill="none" stroke="#facc15" stroke-width="1.3" stroke-dasharray="6,4"/>')
    out.append(f'<text x="{(sx_bot(bx0)+sx_bot(bx1))/2:.1f}" y="{sy(22.0):.1f}" fill="#fde047" font-family="Menlo,monospace" '
               f'font-size="8.5" text-anchor="middle">{esc("PLA SHIELD + LiPo 603048 BELOW")}</text>')

    # SMD boxes on B.Cu (D1 SS14, R1, R2, C1)
    for m in modules:
        if m.side != "BOT":
            continue
        x0, y0 = sx_bot(m.x1), sy(m.y1)
        w, h = (m.x1 - m.x0) * scale, (m.y1 - m.y0) * scale
        out.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3" '
                   f'fill="{m.color}" fill-opacity="0.28" stroke="{m.color}" stroke-width="1.6"/>')
        out.append(f'<text x="{x0+w/2:.1f}" y="{y0+h/2+3:.1f}" fill="#fff" font-family="Menlo,monospace" '
                   f'font-size="8" font-weight="bold" text-anchor="middle">{esc(m.ref)}</text>')

    # Copper traces on B.Cu
    for t in tracks:
        col = NET_COLORS.get(t.net, "#e2e8f0")
        pts_str = " ".join(f"{sx_bot(x):.1f},{sy(y):.1f}" for x, y in t.pts)
        out.append(f'<polyline points="{pts_str}" fill="none" stroke="{col}" stroke-width="{t.width*scale:.1f}" '
                   f'stroke-linecap="round" stroke-linejoin="round"/>')

    # Copper pads on B.Cu
    for p in pads:
        cx, cy = sx_bot(p.x), sy(p.y)
        pw, ph = p.w * scale, p.h * scale
        rx = min(pw, ph) / 2.0 if p.shape == "oval" else 2.0
        out.append(f'<rect x="{cx-pw/2:.1f}" y="{cy-ph/2:.1f}" width="{pw:.1f}" height="{ph:.1f}" '
                   f'rx="{rx:.1f}" ry="{rx:.1f}" fill="#d97706" stroke="#fef08a" stroke-width="1.0"/>')
        if p.drill > 0:
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{p.drill*scale/2:.1f}" fill="#0f172a"/>')
        out.append(f'<text x="{cx:.1f}" y="{cy+2.5:.1f}" fill="#fff" font-family="Menlo,monospace" '
                   f'font-size="6.8" font-weight="bold" text-anchor="middle">{esc(p.label)}</text>')

    for name, mx, my, md in MOUNT_HOLES:
        cx, cy = sx_bot(mx), sy(my)
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{md*scale/2:.1f}" fill="#0f172a" stroke="#f87171" stroke-width="1.5"/>')

    # --- RIGHT LEGEND & BUILD ORDER ---
    lx = margin_x + bw * 2 + gap + 28
    out.append(f'<rect x="{lx-14:.1f}" y="{margin_y:.1f}" width="{legend_w-16:.1f}" height="{bh:.1f}" '
               f'rx="12" fill="#1e293b" stroke="#334155" stroke-width="1.5"/>')

    info = [
        ("v2.1 PIN-HEADER EDITION (B.Cu)", "#38bdf8", 13.5, True),
        ("Size: 38.0 x 114.0 mm (1-Layer B.Cu)", "#cbd5e1", 10.5, False),
        ("Pre-mirrored for direct Makera Studio Top-Up!", "#fde047", 10.5, False),
        ("", "#fff", 8, False),
        ("MAKERA Z1 PROVEN SETTINGS", "#4ade80", 12, True),
        ("• Import: Outline(Shared) + Copper(Top) + Drill(Top)", "#e2e8f0", 10, False),
        ("• Copper: 2D Contour -> OUTSIDE (not Pocket!)", "#e2e8f0", 10, False),
        ("• V-bit: 30 deg 0.2mm | End Depth: 0.10 mm", "#e2e8f0", 10, False),
        ("• Auto-Leveling: 10 x 4 grid (~1 cm spacing)", "#e2e8f0", 10, False),
        ("• Drill & Outline: 1.0mm Corn | Depth: 1.8 mm", "#e2e8f0", 10, False),
        ("", "#fff", 8, False),
        ("WHY 10x EASIER TO SOLDER", "#f59e0b", 12, True),
        ("• TOP = bare FR4 (0 short risk, NO Kapton needed!)", "#e2e8f0", 10, False),
        ("• Plug ESP32 / DAC / TP4056 via 2.54mm pin headers", "#e2e8f0", 10, False),
        ("• Snap 3x 6x6x5mm tactile switches straight in!", "#e2e8f0", 10, False),
        ("• Poke 5x wire jumpers J1-J5 from bare TOP side", "#e2e8f0", 10, False),
        ("• Flip board -> solder ALL pins on BOTTOM B.Cu!", "#e2e8f0", 10, False),
        ("• Snip pins flush -> Case v2.1 has 0.8mm PLA", "#e2e8f0", 10, False),
        ("  shield protecting LiPo 603048 underneath!", "#e2e8f0", 10, False),
        ("", "#fff", 8, False),
        ("SOLDERING ORDER (8 MIN BUILD)", "#38bdf8", 12, True),
        ("1. Solder D1 (SS14) on B.Cu (line K faces DOWN!)", "#fca5a5", 10, True),
        ("   + optional R1/R2 (10K) & C1 (10uF) on B.Cu", "#cbd5e1", 9.8, False),
        ("2. Poke 5x wire jumpers J1-J5 from TOP -> solder BOT", "#e2e8f0", 10, False),
        ("3. Snap 3x tactile switches & SS12D00 -> solder BOT", "#e2e8f0", 10, False),
        ("4. Insert pin headers for U1, U2, U3, J_MIC ->", "#e2e8f0", 10, False),
        ("   solder bottom, drop modules on top, solder top!", "#e2e8f0", 10, False),
        ("5. Snip all bottom pin tips flush with flush cutter", "#e2e8f0", 10, False),
        ("6. Poke LiPo +/- wires into BAT+/BAT- -> solder BOT", "#e2e8f0", 10, False),
        ("7. Connect 5 short wires J_MIC -> INMP441 in lid", "#e2e8f0", 10, False),
        ("", "#fff", 8, False),
        ("AUTO-BRIDGED ON PCB (ZERO EXTRA WIRES)", "#a78bfa", 11.5, True),
        ("• GY-PCM5102 SCK -> GND routed on B.Cu", "#e2e8f0", 10, False),
        ("• GY-PCM5102 XSMT <-> A3V3 routed (use 2 pins!)", "#e2e8f0", 10, False),
    ]
    yy = margin_y + 26
    for text, col, fsz, bold in info:
        if text:
            w_attr = ' font-weight="bold"' if bold else ""
            out.append(f'<text x="{lx:.1f}" y="{yy:.1f}" fill="{col}" font-family="Menlo,monospace" '
                       f'font-size="{fsz}"{w_attr}>{esc(text)}</text>')
        yy += fsz + 8.5

    out.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    errs, min_edge = run_drc()
    th_count = sum(1 for p in pads if p.drill > 0)
    smd_count = sum(1 for p in pads if p.drill == 0)
    print(f"AGVoice Remote v2.1 B.Cu Pin-Header PCB: {PCB_W} x {PCB_L} mm | {th_count} TH pads | {smd_count} BOT-SMD pads | {len(tracks)} tracks | {len(jumpers)} TH jumpers")
    if errs:
        print(f"DRC FAILED ({len(errs)} errors):")
        for e in errs:
            print("  [ERR]", e)
        raise SystemExit(1)
    else:
        print(f"DRC PASSED: 0 shorts, 0 disconnected nets, 0 backtracks, min outline clr = {min_edge:.3f} mm (min trace clr >= {MIN_CLR} mm)!")

    f_edge = os.path.join(GERBER_DIR, "agvoice_v21_pinheader-Edge_Cuts.gbr")
    f_cu   = os.path.join(GERBER_DIR, "agvoice_v21_pinheader-B_Cu_MILL_UP.gbr")
    f_drl  = os.path.join(GERBER_DIR, "agvoice_v21_pinheader-PTH_MILL_UP.drl")
    f_svg  = os.path.join(OUT_DIR, "preview_pcb_v21_pinheader.svg")

    write_edge_cuts_gerber(f_edge)
    write_copper_gerber(f_cu)
    write_excellon_drill(f_drl)
    write_dual_preview_svg(f_svg)

    print("Exported:")
    for fn in (f_edge, f_cu, f_drl, f_svg):
        print("  -", fn)
