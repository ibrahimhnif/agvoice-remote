#!/usr/bin/env python3
"""
AGVoice Remote v3 — Full Custom 2-Layer PCB (Routed with ProOctilinearRouter!)
==============================================================================
Board Size : 38.0 x 98.0 mm (R = 3.2 mm corners) — 16 mm SHORTER than v2.1!
Layers     : 2-Layer (F.Cu Top + B.Cu Bottom), 0 wire jumpers, minimal vias!
Router     : makera_slicer.autorouter.route_2layer_pcb (Heading-Aware A* + 45° Smoother)
Alignment  : 2x 3.175 mm Makera Z1 alignment dowel holes symmetric at Y = 0.0 mm
"""

from __future__ import annotations

import html
import math
import shutil
import subprocess
import sys
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

from shapely.geometry import LineString, Point, Polygon, box

# Make reusable makera_slicer.autorouter importable from either venv or sibling repo
SLICER_SRC = Path("/Users/hanif/.t3/projects/makera-pcb-slicer/src")
if SLICER_SRC.exists() and str(SLICER_SRC) not in sys.path:
    sys.path.insert(0, str(SLICER_SRC))

from makera_slicer.autorouter import RouterConfig, RouterPad, RouterTrack, route_2layer_pcb  # noqa: E402

ROOT = Path(__file__).resolve().parent
GERBER_DIR = ROOT / "gerbers"
GERBER_DIR.mkdir(parents=True, exist_ok=True)

PCB_W = 38.0
PCB_L = 98.0
PCB_R = 3.2

SIG_W = 0.44
PWR_W = 0.62
VIA_DRILL = 0.90
VIA_OD = 1.90

ALIGN_HOLES = [
    ("ALIGN_L", -23.5, 0.0, 3.175),
    ("ALIGN_R", +23.5, 0.0, 3.175),
]

MOUNT_HOLES = [
    ("MH_TL", -15.6, +45.4, 2.2),
    ("MH_TR", +15.6, +45.4, 2.2),
    ("MH_ML", -15.6, +12.5, 2.2),
    ("MH_MR", +15.6, -13.5, 2.2),
    ("MH_BC", -15.6, -45.4, 2.2),
]


@dataclass
class Pad:
    ref: str
    num: str
    net: str
    x: float
    y: float
    w: float
    h: float
    shape: str
    drill: float
    layer: str
    label: str = ""
    is_via: bool = False
    is_fine_pitch: bool = False


@dataclass
class Track:
    net: str
    layer: str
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


def add_pad(ref: str, num: str, net: str, x: float, y: float, w: float, h: float,
            shape: str = "oval", drill: float = 1.0, layer: str = "B.Cu",
            label: str = "", is_via: bool = False, is_fine_pitch: bool = False) -> Pad:
    """Default TH component pads to B.Cu ONLY (bottom-solderable on non-PTH DIY CNC 2-layer PCBs!).
    Only open-space Vias use layer='BOTH' so you NEVER have to solder under ESP32/DAC/buttons!
    """
    p = Pad(ref, num, net, round(x, 3), round(y, 3), round(w, 3), round(h, 3),
            shape, drill, layer, label or num, is_via, is_fine_pitch)
    pads.append(p)
    pad_map[(ref, num)] = p
    return p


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
        add_pad(ref, str(i), net, cx - 2.75, py, 1.55, 0.70, shape="rect", drill=0.0, layer="F.Cu", label=lbl, is_fine_pitch=True)
    for i, ((net, lbl), py) in enumerate(zip(right_nets, ys)):
        pnum = 8 - i
        add_pad(ref, str(pnum), net, cx + 2.75, py, 1.55, 0.70, shape="rect", drill=0.0, layer="F.Cu", label=lbl, is_fine_pitch=True)


# ===========================================================================
# 1. CLEAN SYMMETRICAL COMPONENT PLACEMENT (180°-OPTIMIZED MIC & COMPACT SMD)
# ===========================================================================
MIC_CX, MIC_CY = -1.2, +41.4
modules.append(ModuleBox("U5", "INMP441 Mic", MIC_CX - 6.8, MIC_CY - 6.4, MIC_CX + 6.8, MIC_CY + 6.4, "#0284c7", "TOP"))
add_pad("U5", "SD",  "MIC_SD",  MIC_CX - 5.08, MIC_CY + 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="B.Cu", label="SD")
add_pad("U5", "GND", "GND",     MIC_CX - 5.08, MIC_CY,        1.65, 1.90, shape="oval", drill=1.0, layer="B.Cu", label="GND")
add_pad("U5", "VDD", "3V3",     MIC_CX - 5.08, MIC_CY - 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="B.Cu", label="3V3")
add_pad("U5", "LR",  "GND",     MIC_CX + 5.08, MIC_CY + 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="B.Cu", label="L/R")
add_pad("U5", "WS",  "MIC_WS",  MIC_CX + 5.08, MIC_CY,        1.65, 1.90, shape="oval", drill=1.0, layer="B.Cu", label="WS")
add_pad("U5", "SCK", "MIC_SCK", MIC_CX + 5.08, MIC_CY - 2.54, 1.65, 1.90, shape="oval", drill=1.0, layer="B.Cu", label="SCK")

add_1206("R_B2",  "100K", +10.2, +42.4, "GND",    "BATT_ADC", vertical=False, lbl1="G",  lbl2="ADC")
add_1206("R_B1",  "100K", +10.2, +38.4, "SYS_5V", "BATT_ADC", vertical=False, lbl1="5V", lbl2="ADC")
add_1206("C_SYS", "10uF", -12.6, +38.4, "GND",    "SYS_5V",   vertical=False, color="#d69e2e", lbl1="-", lbl2="+")

ESP_CX, ESP_CY = +3.8, +23.8
ESP_TOP_Y = ESP_CY + 7.62
ESP_BOT_Y = ESP_CY - 7.62
esp_top_pins = [
    ("GPIO7", "NC_7"), ("GPIO6", "MIC_SD"), ("GPIO5", "MIC_WS"), ("GPIO4", "MIC_SCK"),
    ("GPIO3", "NC_3"), ("GPIO2", "AMP_SD"), ("GPIO1", "BATT_ADC"), ("RX", "NC_RX"), ("TX", "NC_TX"),
]
esp_bot_pins = [
    ("GPIO8", "DAC_LCK"), ("GPIO9", "DAC_DIN"), ("GPIO10", "DAC_BCK"), ("GPIO11", "BTN_PIN"),
    ("GPIO12", "BTN_PTT"), ("GPIO13", "BTN_CANCEL"), ("3V3", "3V3"), ("GND", "GND"), ("5V", "SYS_5V"),
]
modules.append(ModuleBox("U1", "ESP32-S3 Super Mini (USB-C ->)",
                         ESP_CX - 11.2, ESP_CY - 8.9, ESP_CX + 11.2, ESP_CY + 8.9, "#1d6f42", "TOP"))
for i, (pname, net) in enumerate(esp_top_pins):
    add_pad("U1", pname, net, ESP_CX + (i - 4) * 2.54, ESP_TOP_Y, 1.65, 2.15, shape="oval", drill=1.0, layer="B.Cu", label=pname)
for i, (pname, net) in enumerate(esp_bot_pins):
    add_pad("U1", pname, net, ESP_CX + (i - 4) * 2.54, ESP_BOT_Y, 1.65, 2.15, shape="oval", drill=1.0, layer="B.Cu", label=pname)

SW_X, SW_Y = -15.4, +23.8
modules.append(ModuleBox("SW_PWR", "SS12D00", SW_X - 1.8, SW_Y - 4.2, SW_X + 1.8, SW_Y + 4.2, "#805ad5", "TOP"))
add_pad("SW_PWR", "1", "SYS_5V",  SW_X, SW_Y + 2.54, 2.0, 1.65, shape="oval", drill=1.0, layer="B.Cu", label="ON")
add_pad("SW_PWR", "2", "SYS_RAW", SW_X, SW_Y,        2.0, 1.65, shape="oval", drill=1.0, layer="B.Cu", label="COM")
add_pad("SW_PWR", "3", "NC_SW",   SW_X, SW_Y - 2.54, 2.0, 1.65, shape="oval", drill=1.0, layer="B.Cu", label="OFF")

D1_X, D1_Y = -14.8, +4.4
modules.append(ModuleBox("D1", "SS14", D1_X - 1.4, D1_Y - 2.8, D1_X + 1.4, D1_Y + 2.8, "#c53030", "TOP"))
add_pad("D1", "K", "SYS_RAW", D1_X, D1_Y + 2.1, 1.85, 1.75, shape="rect", drill=0.0, layer="F.Cu", label="K")
add_pad("D1", "A", "VBUS",    D1_X, D1_Y - 2.1, 1.85, 1.75, shape="rect", drill=0.0, layer="F.Cu", label="A")

Q1_X, Q1_Y = -9.4, +4.4
modules.append(ModuleBox("Q1", "AO3401", Q1_X - 1.5, Q1_Y - 1.8, Q1_X + 1.5, Q1_Y + 1.8, "#e53e3e", "TOP"))
add_pad("Q1", "1", "VBUS",    Q1_X - 1.25, Q1_Y - 0.95, 1.15, 0.62, shape="rect", drill=0.0, layer="F.Cu", label="G", is_fine_pitch=True)
add_pad("Q1", "2", "SYS_RAW", Q1_X - 1.25, Q1_Y + 0.95, 1.15, 0.62, shape="rect", drill=0.0, layer="F.Cu", label="S", is_fine_pitch=True)
add_pad("Q1", "3", "VBAT",    Q1_X + 1.25, Q1_Y,        1.15, 0.85, shape="rect", drill=0.0, layer="F.Cu", label="D", is_fine_pitch=True)

add_1206("R_G", "10K", -12.6, -2.0, "VBUS", "GND", vertical=False, lbl1="G", lbl2="0V")


def add_tactile(ref: str, title: str, cx: float, cy: float, sig_net: str, color: str) -> None:
    modules.append(ModuleBox(ref, title, cx - 3.0, cy - 3.0, cx + 3.0, cy + 3.0, color, "TOP"))
    add_pad(ref, "1", sig_net, cx - 3.25, cy + 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="B.Cu", label="S")
    add_pad(ref, "2", sig_net, cx + 3.25, cy + 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="B.Cu", label="S")
    add_pad(ref, "3", "GND",   cx - 3.25, cy - 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="B.Cu", label="G")
    add_pad(ref, "4", "GND",   cx + 3.25, cy - 2.25, 1.70, 1.70, shape="circle", drill=1.0, layer="B.Cu", label="G")


add_tactile("BTN1", "PTT",  +3.2, +4.4, "BTN_PTT",    "#dd6b20")
add_tactile("BTN2", "PIN",  -3.2, -7.8, "BTN_PIN",    "#3182ce")
add_tactile("BTN3", "CNCL", +9.8, -7.8, "BTN_CANCEL", "#718096")

DAC_Y = -18.5
dac_pins = [
    ("1", "SYS_5V", "VIN"), ("2", "GND", "GND"), ("3", "DAC_LCK", "LCK"),
    ("4", "DAC_DIN", "DIN"), ("5", "DAC_BCK", "BCK"), ("6", "GND", "SCK"),
]
modules.append(ModuleBox("U2", "GY-PCM5102 (<- 3.5mm)", -17.4, -41.5, -1.6, DAC_Y + 2.0, "#6b46c1", "TOP"))
for i, (num, net, lbl) in enumerate(dac_pins):
    add_pad("U2", num, net, -15.4 + i * 2.54, DAC_Y, 1.65, 2.15, shape="oval", drill=1.0, layer="B.Cu", label=lbl)

add_pad("J_DAC", "L", "DAC_L", -0.4, -25.4, 1.70, 1.70, shape="circle", drill=1.0, layer="B.Cu", label="L")
add_pad("J_DAC", "G", "GND",   -0.4, -28.4, 1.70, 1.70, shape="circle", drill=1.0, layer="B.Cu", label="G")

add_sop8(
    "U4", "NS8002", +9.4, -21.8,
    left_nets=[("AMP_SD", "SD"), ("AMP_BYP", "BYP"), ("AMP_BYP", "+IN"), ("AMP_IN", "-IN")],
    right_nets=[("SPK_P", "VO2"), ("GND", "GND"), ("SYS_5V", "VDD"), ("SPK_N", "VO1")],
    color="#805ad5",
)

add_1206("R_SD",  "10K",   +3.6, -16.8, "GND",    "AMP_SD",  vertical=False, lbl1="G",  lbl2="SD")
add_1206("C_BYP", "1uF",   +3.0, -21.8, "GND",    "AMP_BYP", vertical=False, color="#d69e2e", lbl1="-", lbl2="B")
add_1206("C_IN",  "0.1uF", +3.0, -25.4, "DAC_L",  "AMP_AC",  vertical=False, color="#d69e2e", lbl1="L", lbl2="C")
add_1206("R_IN",  "20K",   +5.4, -29.0, "AMP_AC", "AMP_IN",  vertical=False, lbl1="C",  lbl2="-I")
add_1206("R_F",   "20K",  +10.8, -29.0, "AMP_IN", "SPK_N",   vertical=False, lbl1="-I", lbl2="O1")
add_1206("C_AMP", "10uF", +15.8, -21.2, "SYS_5V", "GND",     vertical=True,  color="#d69e2e", lbl1="+", lbl2="-")

add_pad("J_SPK", "1", "SPK_P", +15.8, -26.4, 1.80, 1.80, shape="circle", drill=1.0, layer="B.Cu", label="SPK+")
add_pad("J_SPK", "2", "SPK_N", +15.8, -29.0, 1.80, 1.80, shape="circle", drill=1.0, layer="B.Cu", label="SPK-")

add_sop8(
    "U3", "TP4056", +9.2, -39.2,
    left_nets=[("GND", "TMP"), ("CHG_PROG", "PRG"), ("GND", "GND"), ("VBUS", "VCC")],
    right_nets=[("VBUS", "CE"), ("CHG_LED", "CHG"), ("FULL_LED", "STD"), ("VBAT", "BAT")],
    color="#d97706",
)

add_1206("R_PROG",   "2.0K",  +2.4, -38.3, "GND",      "CHG_PROG", vertical=False, lbl1="G", lbl2="P")
add_1206("C_VBUS",   "10uF",  +2.4, -41.8, "GND",      "VBUS",     vertical=False, color="#d69e2e", lbl1="-", lbl2="+")
add_1206("C_VBAT",   "10uF",  +8.8, -43.6, "GND",      "VBAT",     vertical=False, color="#d69e2e", lbl1="-", lbl2="+")
add_1206("R_L2",     "1K",    +4.8, -33.2, "L2_MID",   "VBUS",     vertical=False, lbl1="G", lbl2="V")
add_1206("R_L1",     "1K",   +11.2, -33.2, "VBUS",     "L1_MID",   vertical=False, lbl1="V", lbl2="R")
add_1206("LED_CHRG", "RED",  +15.6, -36.0, "L1_MID",   "CHG_LED",  vertical=True,  color="#e53e3e", lbl1="+", lbl2="-")
add_1206("LED_FULL", "GRN",  +15.6, -41.4, "FULL_LED", "L2_MID",   vertical=True,  color="#38a169", lbl1="-", lbl2="+")

add_pad("J_USBC", "1", "VBUS", +3.6, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="B.Cu", label="VBUS")
add_pad("J_USBC", "2", "GND",  +6.4, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="B.Cu", label="GND")
add_pad("J_BAT",  "1", "VBAT", +12.0, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="B.Cu", label="BAT+")
add_pad("J_BAT",  "2", "GND",  +14.8, -45.8, 1.95, 2.15, shape="oval", drill=1.0, layer="B.Cu", label="BAT-")


# ===========================================================================
# 2. GEOMETRY & STRICT 2-LAYER DRC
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

        # Opposite-layer drill hole check (ensure F.Cu tracks never get cut by B.Cu-only TH drills!)
        for p in pads:
            if p.drill > 0 and p.layer not in (layer, "BOTH"):
                dg = Point(p.x, p.y).buffer(p.drill / 2.0, quad_segs=10)
                for _, di, gi in items:
                    d = gi.distance(dg)
                    if d < 0.25:
                        errors.append(f"[{layer}] Drill hole {p.ref}.{p.num} clr {d:.3f}mm < 0.25mm: {di}")

    # Strict DIY CNC 2-Layer Via Courtyard Check: NO via allowed under ANY component body!
    for p in pads:
        if not p.is_via:
            continue
        vg = pad_polygon(p)
        for m in modules:
            mg = box(m.x0, m.y0, m.x1, m.y1)
            if vg.intersects(mg):
                errors.append(f"[VIA COURTYARD] Via {p.ref}.{p.num}({p.net}) at ({p.x},{p.y}) overlaps component {m.ref} ({m.title})!")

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
# 3. RS-274X GERBER & EXCELLON EXPORTERS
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
        "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%", "%ADD10C,0.1000*%", "D10*",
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
            d = next_d; next_d += 1; apertures[spec] = d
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
    header = [f"G04 AGVoice Remote v3 2-Layer — {layer} {kind}*", "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%"]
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


NET_COLORS = {
    "GND": "#48bb78", "SYS_5V": "#f56565", "SYS_RAW": "#fb923c", "VBUS": "#facc15",
    "VBAT": "#fb7185", "3V3": "#f472b6", "BATT_ADC": "#f6ad55",
    "MIC_SD": "#38bdf8", "MIC_WS": "#2dd4bf", "MIC_SCK": "#60a5fa",
    "DAC_LCK": "#c084fc", "DAC_DIN": "#a855f7", "DAC_BCK": "#818cf8", "DAC_L": "#e879f9",
    "AMP_SD": "#fde047", "AMP_BYP": "#a3e635", "AMP_AC": "#f0abfc", "AMP_IN": "#f43f5e",
    "SPK_P": "#fb923c", "SPK_N": "#f97316",
    "BTN_PTT": "#fb923c", "BTN_PIN": "#60a5fa", "BTN_CANCEL": "#cbd5e1",
    "CHG_PROG": "#fdba74", "CHG_LED": "#ef4444", "FULL_LED": "#22c55e",
    "L1_MID": "#fca5a5", "L2_MID": "#86efac",
}


def write_preview_svg(path: Path, min_clr: Dict[str, float]) -> None:
    scale = 7.6
    mx = 48
    my = 96
    bw = PCB_W * scale
    bh = PCB_L * scale
    gap = 56
    legend_w = 500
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
        f'{esc(f"AGVoice Remote v3 — Pro Octilinear Autorouted 2-Layer PCB ({PCB_W:.0f}x{PCB_L:.0f}mm · 0 Jumpers · {total_vias} Vias)")}</text>',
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
                    f'rx="3" fill="{m.color}" fill-opacity="0.18" stroke="{m.color}" stroke-width="1.2"/>'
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
        ("v3 2-LAYER PCB (PRO OCTILINEAR ROUTER)", "#38bdf8", 11.5, True),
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
        ("- U5: INMP441 Direct-PCB (180° aligned, 0 wires!)", "#e2e8f0", 9.5, False),
        ("- R_B1/R_B2 (100K/100K) -> GPIO1 Battery ADC", "#e2e8f0", 9.5, False),
        ("", "#94a3b8", 6, False),
        ("MAKERA Z1 2-LAYER FLIP WORKFLOW", "#38bdf8", 11, True),
        ("1. Mill Side 1: F.Cu + 65 Drills + 2x 3.175mm", "#cbd5e1", 9.5, False),
        ("2. Drop 2x 3.175mm alignment pins in spoilboard", "#cbd5e1", 9.5, False),
        ("3. Flip board TOP<->BOTTOM onto the 2 pins!", "#fde047", 9.5, True),
        ("4. Mill Side 2: B.Cu_MILL_UP + Outline (tabs!)", "#cbd5e1", 9.5, False),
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
    outline_poly = Polygon(rounded_rect_points(PCB_W, PCB_L, PCB_R))
    # Flat F.Cu escape stubs through SOP-8 bellies to OPEN SPACE outside IC bodies (0 vias under ICs!)
    # - U3 (TP4056) Pin 1 & 3 (GND) escape straight DOWN out of U3 belly directly to C_VBAT.1 (GND) at (+7.15, -43.6)!
    # - U4 (NS8002) Pin 7 (GND) escapes straight UP out of U4 belly to open space (+9.4, -17.2) -> routed cleanly!
    # - U3.8 (CE=VBUS) escapes straight UP to R_L1.1 (VBUS) at (+9.55, -33.2)!
    pre_tracks = [
        RouterTrack("GND", "F.Cu", [(+6.45, -37.295), (+9.2, -37.295), (+9.2, -41.6), (+7.15, -43.6)], SIG_W),
        RouterTrack("GND", "F.Cu", [(+6.45, -39.835), (+9.2, -39.835)], SIG_W),
        RouterTrack("GND", "F.Cu", [(+12.15, -21.165), (+9.4, -21.165), (+9.4, -17.2)], SIG_W),
        RouterTrack("VBUS", "F.Cu", [(+11.95, -37.295), (+11.95, -35.6), (+9.55, -35.6), (+9.55, -33.2)], SIG_W),
    ]
    # Note: U4.7 now has a virtual pad anchor at (+9.4, -17.2) in open space? Better: connect U4.7 all the way across top to R_SD.1 (GND) or keep open-space via!
    # Check straight open-space GND via at (+9.4, -16.8) (between BTN3 bottom -10.8 and U4 top -19.2 — 100% OPEN SPACE!)
    add_pad("VIA", "AMPG", "GND", +9.4, -16.2, VIA_OD, VIA_OD, shape="circle", drill=VIA_DRILL, layer="BOTH", label="VA", is_via=True)
    pre_tracks[2] = RouterTrack("GND", "F.Cu", [(+12.15, -21.165), (+9.4, -21.165), (+9.4, -16.2)], SIG_W)
    skip_keys = {("U3", "1"), ("U3", "3"), ("U3", "8"), ("U4", "7")}

    r_pads = [
        RouterPad(p.ref, p.num, p.net, p.x, p.y, p.w, p.h, p.shape, p.drill, p.layer, p.is_via, p.is_fine_pitch)
        for p in pads
    ]
    mh_list = [(mx, my, md) for _, mx, my, md in MOUNT_HOLES]
    # Keep ALL vias strictly outside EVERY component body courtyard (100% accessible for DIY soldering!)
    via_keepouts = [box(m.x0, m.y0, m.x1, m.y1) for m in modules]

    print("Running ProOctilinearRouter (Heading-Aware 2-Layer A* + Via Courtyard Keepouts + 45° Smoother)...")
    routed, new_vias = route_2layer_pcb(
        outline_poly=outline_poly,
        pads=r_pads,
        mount_holes=mh_list,
        pre_tracks=pre_tracks,
        skip_pad_keys=skip_keys,
        via_keepouts=via_keepouts,
        cfg=RouterConfig(
            grid_step_mm=0.25,
            signal_width_mm=SIG_W,
            power_width_mm=PWR_W,
            min_clearance_mm=0.30,
            via_od_mm=VIA_OD,
            via_drill_mm=VIA_DRILL,
            via_penalty=140.0,
        ),
    )

    for idx, v in enumerate(new_vias, 1):
        add_pad("VIA", str(idx), v.net, v.x, v.y, v.od, v.od, shape="circle", drill=v.drill, layer="BOTH", label=f"V{idx}", is_via=True)
    for t in list(pre_tracks) + routed:
        tracks.append(Track(t.net, t.layer, t.pts, t.width))

    total_vias = sum(1 for p in pads if p.is_via)
    print(f"Running strict 2-layer DRC & connectivity check ({len(pads)} pads, {total_vias} vias, {len(tracks)} tracks)...")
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
