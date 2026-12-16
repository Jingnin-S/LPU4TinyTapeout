#!/usr/bin/env python3
"""MIT. Generate the LPU4tt software stack and Tiny-LPU microarchitecture diagram.

Outputs in docs/diagrams/:
  - lpu4tt_architecture.png        (2x high-DPI anti-aliased raster preview, supersampled at 4x)
  - lpu4tt_architecture.svg        (scalable live-text vector SVG with cross-platform centering)
  - lpu4tt_architecture.excalidraw (editable Excalidraw v2 scene, fontFamily=5)
  - lpu4tt_architecture.json       (artifact metadata & geometry check summary)
"""
from collections import Counter
from pathlib import Path
import html
import json
import math
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/diagrams"
W, H = 1760, 1366
OUT_SCALE = 2
RENDER_SCALE = 4  # 4x supersampling -> Lanczos 2x output for crisp anti-aliased geometry

# Cohesive, colorblind-distinguishable engineering palette
INK = "#0f172a"
BODY = "#334155"
MUTED = "#475569"
SLATE = "#64748b"
BLUE = "#1d4ed8"
BLUE_FILL = "#eff6ff"
BLUE_BORDER = "#93c5fd"
BLUE_DIVIDER = "#bfdbfe"
TEAL = "#0f766e"
TEAL_FILL = "#ecfdf5"
TEAL_BORDER = "#5eead4"
TEAL_DIVIDER = "#99f6e4"
GREEN = "#15803d"
GREEN_FILL = "#f0fdf4"
AMBER = "#c2410c"
AMBER_FILL = "#fff7ed"
PANEL_FILL = "#f1f5f9"
PANEL_BORDER = "#cbd5e1"
SUBPANEL_FILL = "#f8fafc"
WHITE = "#ffffff"

SVG_FONT_STACK = (
    "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, "
    "'Helvetica Neue', Arial, 'Noto Sans CJK SC', sans-serif"
)


def _resolve_fonts():
    """Find a crisp sans-serif regular/bold font pair across macOS and Linux."""
    candidates = [
        ("/System/Library/Fonts/HelveticaNeue.ttc", 0, "/System/Library/Fonts/HelveticaNeue.ttc", 1),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", 0, "/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
        ("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc", "Noto Sans CJK SC",
         "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc", "Noto Sans CJK SC"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0,
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ]
    for reg_path, reg_sel, bold_path, bold_sel in candidates:
        if not (Path(reg_path).exists() and Path(bold_path).exists()):
            continue
        if isinstance(reg_sel, str):
            idx = next(
                i for i in range(10)
                if ImageFont.truetype(reg_path, 20, index=i).getname()[0] == reg_sel
            )
            return (reg_path, idx), (bold_path, idx)
        return (reg_path, reg_sel), (bold_path, bold_sel)
    raise FileNotFoundError("No supported TrueType/OpenType sans-serif font found.")


REG_SPEC, BOLD_SPEC = _resolve_fonts()
_FONT_CACHE = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _FONT_CACHE:
        path, idx = BOLD_SPEC if bold else REG_SPEC
        _FONT_CACHE[key] = ImageFont.truetype(path, size, index=idx)
    return _FONT_CACHE[key]


elements = []
ops = []
text_bboxes = []  # (x0, y0, x1, y1, label) for overlap auditing


def _order_key(n):
    digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    if n < 62:
        return "a" + digits[n]
    if n < 62 + 62 * 62:
        m = n - 62
        return "b" + digits[m // 62] + digits[m % 62]
    m = n - 62 - 62 * 62
    return "c" + digits[m // (62 * 62)] + digits[(m // 62) % 62] + digits[m % 62]


def element(kind, x, y, w, h, color=INK, fill="transparent", style="solid", group=None, stroke_width=2):
    n = len(elements)
    ex_style = "solid" if style == "solid" else ("dashed" if style == "dashed" else "dotted")
    e = dict(
        id=f"tinylpu_{n:03d}",
        type=kind,
        x=round(x, 2),
        y=round(y, 2),
        width=round(w, 2),
        height=round(h, 2),
        angle=0,
        strokeColor=color,
        backgroundColor=fill,
        fillStyle="solid",
        strokeWidth=stroke_width,
        strokeStyle=ex_style,
        roughness=0,
        opacity=100,
        groupIds=[group] if group else [],
        frameId=None,
        index=_order_key(n),
        roundness=None,
        seed=10400 + n,
        version=1,
        versionNonce=10600 + n,
        isDeleted=False,
        boundElements=None,
        updated=0,
        link=None,
        locked=False,
    )
    elements.append(e)
    return e


def rect(x, y, w, h, fill, stroke=BLUE, style="solid", group=None, radius=14, stroke_width=2):
    e = element("rectangle", x, y, w, h, stroke, fill, style, group, stroke_width=stroke_width)
    e["roundness"] = {"type": 3} if radius else None
    ops.append(("rect", x, y, w, h, fill, stroke, style, radius, stroke_width))
    return e


def divider_line(x0, y, x1, color=PANEL_BORDER, width=1, group=None):
    e = element("line", x0, y, x1 - x0, 0, color, style="solid", group=group, stroke_width=width)
    e.update(
        points=[[0, 0], [round(x1 - x0, 2), 0]],
        lastCommittedPoint=None,
        startBinding=None,
        endBinding=None,
        startArrowhead=None,
        endArrowhead=None,
    )
    ops.append(("line", [(x0, y), (x1, y)], color, "solid", width))


def text(x, y, value, size=20, color=INK, center=None, bold=False, group=None, check_overlap=True):
    f = font(size, bold)
    width = f.getlength(value)
    draw_x = (center - width / 2.0) if center is not None else float(x)
    height = size * 1.25
    e = element("text", draw_x, y, width, height, color, group=group)
    e.update(
        text=value,
        originalText=value,
        fontSize=size,
        fontFamily=5,
        textAlign="center" if center is not None else "left",
        verticalAlign="top",
        containerId=None,
        autoResize=True,
        lineHeight=1.25,
    )
    ops.append(("text", draw_x, y, value, size, color, bold, center))
    assert 0 <= draw_x and draw_x + width <= W + 1, f"Text out of X bounds: {value!r} ({draw_x}, {width})"
    assert 0 <= y and y + height <= H + 1, f"Text out of Y bounds: {value!r} ({y}, {height})"
    if check_overlap:
        pad = 1.5
        box_now = (draw_x + pad, y + pad, draw_x + width - pad, y + size * 1.05 - pad, value)
        for bx0, by0, bx1, by1, prev in text_bboxes:
            if not (box_now[2] <= bx0 or box_now[0] >= bx1 or box_now[3] <= by0 or box_now[1] >= by1):
                raise AssertionError(f"Text overlap between {value!r} and {prev!r}")
        text_bboxes.append(box_now)
    return width


def pill_label(cx, cy, value, size=15, color=INK, fill=WHITE, stroke=PANEL_BORDER, bold=False, pad_x=16):
    """Draw a compact pill backing centered on an edge so labels stay crisp and unambiguous."""
    f = font(size, bold)
    tw = f.getlength(value)
    pw = tw + pad_x
    ph = size + 11
    px = cx - pw / 2.0
    py = cy - ph / 2.0
    group = f"pill_{len(elements)}"
    rect(px, py, pw, ph, fill, stroke, radius=8, stroke_width=1, group=group)
    text(px, py + 4.5, value, size=size, color=color, center=cx, bold=bold, group=group)


def card(
    x,
    y,
    w,
    h,
    title,
    lines,
    fill=WHITE,
    stroke=BLUE,
    divider=None,
    style="solid",
    title_size=21,
    body_size=17,
    line_step=27,
    radius=14,
    align="center",
):
    group = f"group_{len(elements)}"
    rect(x, y, w, h, fill, stroke, style=style, group=group, radius=radius, stroke_width=2)
    assert font(title_size, True).getlength(title) <= w - 24, f"Card title too wide: {title!r} > {w}"

    if divider:
        hh = title_size + 22
        text(x, y + 11, title, size=title_size, color=stroke, center=x + w / 2.0, bold=True, group=group)
        divider_line(x + 16, y + hh, x + w - 16, color=divider, width=1, group=group)
        body_area_top = y + hh + 6
        body_area_h = h - hh - 10
        total_body_h = len(lines) * line_step - (line_step - body_size)
        top = body_area_top + max((body_area_h - total_body_h) / 2.0, 2)
    else:
        total_h = (title_size + 10) + len(lines) * line_step
        top_title = y + (h - total_h) / 2.0
        text(x, top_title, title, size=title_size, color=stroke, center=x + w / 2.0, bold=True, group=group)
        top = top_title + title_size + 12

    for i, line in enumerate(lines):
        lw = font(body_size, False).getlength(line)
        assert lw <= w - 26, f"Card line too wide in {title!r}: {line!r} ({lw:.1f} > {w - 26})"
        if align == "center":
            text(x, top + i * line_step, line, size=body_size, color=BODY, center=x + w / 2.0, group=group)
        else:
            text(x + 22, top + i * line_step, line, size=body_size, color=BODY, group=group)
    return group


def arrow(points, color=BLUE, style="solid", both=False, width=3, head_len=12, head_half=5.5):
    x0, y0 = points[0]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    e = element("arrow", x0, y0, max(xs) - min(xs), max(ys) - min(ys), color, style=style, stroke_width=width)
    e.update(
        points=[[round(px - x0, 2), round(py - y0, 2)] for px, py in points],
        lastCommittedPoint=None,
        startBinding=None,
        endBinding=None,
        startArrowhead="arrow" if both else None,
        endArrowhead="arrow",
        elbowed=len(points) > 2,
    )
    ops.append(("arrow", points, color, style, both, width, head_len, head_half))


# ==============================================================================
# 1. Background containers (drawn first so arrows and cards layer cleanly above)
# ==============================================================================
# Legend box in top-right header
rect(1224, 22, 488, 86, SUBPANEL_FILL, PANEL_BORDER, radius=12, stroke_width=1)

# Tier 1: Host Software & Compiler Stack
rect(48, 124, 1664, 180, PANEL_FILL, PANEL_BORDER, radius=18, stroke_width=2)

# Tier 2: Tiny Tapeout Pin Wrapper
rect(48, 348, 1664, 118, TEAL_FILL, TEAL, radius=18, stroke_width=2)

# Tier 3: Tiny-LPU Digital Core
rect(48, 526, 1664, 598, BLUE_FILL, BLUE_BORDER, radius=18, stroke_width=2)

# MAC Pipeline sub-container inside Tier 3 (shares y=618..890 with upper row)
rect(1348, 618, 316, 272, SUBPANEL_FILL, SLATE, radius=14, stroke_width=2)

# ==============================================================================
# 2. Title, subtitle & top-right visual legend
# ==============================================================================
text(52, 26, "LPU4tt: Software Stack and Tiny-LPU Microarchitecture", size=34, color=INK, bold=True)
text(
    54,
    74,
    "ISA v0.1   |   Signed W4A4 dual-nibble MAC -> INT32 accumulation (raw32 / SAT16)   |   Single-clock RTL",
    size=20,
    color=MUTED,
)

# Legend swatches (2x2 grid inside x=1224..1712, y=22..108)
arrow([(1242, 46), (1284, 46)], color=BLUE, style="solid", width=3, head_len=9, head_half=4.5)
text(1294, 36, "Base 1-lane datapath", size=16, color=BODY)

arrow([(1474, 46), (1516, 46)], color=AMBER, style="dashed", width=3, head_len=9, head_half=4.5)
text(1526, 36, "2-lane ext. (Lane 1)", size=16, color=AMBER)

arrow([(1242, 82), (1284, 82)], color=TEAL, style="solid", width=3, head_len=9, head_half=4.5)
text(1294, 72, "TT GPIO pin / byte I/O", size=16, color=TEAL)

arrow([(1474, 82), (1516, 82)], color=SLATE, style="dotted", width=2, head_len=9, head_half=4.5)
text(1526, 72, "FSM dispatch / check", size=16, color=SLATE)

# ==============================================================================
# 3. Tier 1: Host Software & Compiler Stack (x=48..1712, y=124..304)
# ==============================================================================
text(72, 136, "HOST SOFTWARE & COMPILER STACK", size=18, color=BODY, bold=True)
text(1152, 137, "Graph control, scales, nonlinear ops & KV state remain on host", size=16, color=MUTED)

card(
    72, 170, 340, 116,
    "SGLang / PyTorch",
    ["torch.export & ReplicatedLinear", "Linear operator graphs & tensors"],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, body_size=18,
)
arrow([(412, 228), (464, 228)], color=BLUE)

card(
    464, 170, 380, 116,
    "Compiler (tinylpu_compiler)",
    ["Relax lowering; M/K tile search", "Bank4 vs packed layout & schedule"],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, body_size=18,
)
arrow([(844, 228), (896, 228)], color=BLUE)

card(
    896, 170, 360, 116,
    "ISA v0.1 Command Stream",
    ["4B LOAD / STORE / END; 8B MVM", "In-order stream + literal bytes"],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, body_size=18,
)
arrow([(1256, 228), (1308, 228)], color=BLUE)

card(
    1308, 170, 380, 116,
    "Host Runtime (DeviceRuntime)",
    ["Quantize/pack INT4; decode results", "Bias, dequant, nonlinear & host ops"],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, body_size=18,
)

# Host Runtime <-> TT GPIO bridge
arrow([(1498, 286), (1498, 348)], color=TEAL, both=True, width=3)
pill_label(1310, 317, "Commands, LOAD literals & STORE bytes", size=15, color=TEAL, stroke=TEAL_BORDER)

# ==============================================================================
# 4. Tier 2: Tiny Tapeout Pin Wrapper (x=48..1712, y=348..466)
# ==============================================================================
text(
    72, 358,
    "TINY TAPEOUT PIN WRAPPER (tt_um_tinylpu_v1)  —  8-bit Ready/Valid Byte Stream",
    size=18, color=TEAL, bold=True,
)
text(1284, 359, "uio_oe = 0x7c when enabled; sync reset", size=16, color=TEAL)

# Three aligned pin-group pills inside Tier 2
rect(72, 392, 528, 56, WHITE, TEAL, radius=10, stroke_width=2, group="tt_pins_data")
text(72, 410, "Data Buses:  ui_in[7:0] RX byte   |   uo_out[7:0] TX byte", size=18, color=INK, center=336, bold=True, group="tt_pins_data")

rect(624, 392, 520, 56, WHITE, TEAL, radius=10, stroke_width=2, group="tt_pins_hs")
text(624, 410, "Handshake:  uio[3:0] valid / ready   |   uio[7] start", size=18, color=INK, center=884, bold=True, group="tt_pins_hs")

rect(1168, 392, 520, 56, WHITE, TEAL, radius=10, stroke_width=2, group="tt_pins_clk")
text(1168, 410, "Status & Clock:  uio[6:4] err/done/busy   |   clk, rst_n, ena", size=18, color=INK, center=1428, bold=True, group="tt_pins_clk")

# ==============================================================================
# 5. Tier 3: Tiny-LPU Digital Core (x=48..1712, y=526..1124)
# ==============================================================================
text(
    476, 536,
    "TINY-LPU DIGITAL CORE  (tinylpu_device, single synchronous clock, no instruction RAM)",
    size=21, color=INK, bold=True,
)

# Inter-tier TX up arrow (x=104) & RX down arrow (x=278) with inline pills directly on each shaft
arrow([(140, 1030), (104, 1030), (104, 466)], color=TEAL, width=3)
pill_label(104, 497, "TX & status", size=15, color=TEAL, stroke=TEAL_BORDER, pad_x=14)

arrow([(278, 466), (278, 618)], color=BLUE, width=3)
pill_label(278, 497, "RX & LOAD", size=15, color=BLUE, stroke=BLUE_BORDER, pad_x=16)

# Dotted FSM control path across upper headroom with inline centered pill
arrow([(364, 618), (364, 588), (1142, 588), (1142, 618)], color=SLATE, style="dotted", width=2)
pill_label(753, 588, "FSM dispatch & valid check", size=15, color=SLATE, stroke=PANEL_BORDER)

# --- Upper Row (all 4 modules share exact top y=618 and bottom y=890) ---------

# (a) RX / Header Check / FSM (x=140..416)
card(
    140, 618, 276, 272,
    "RX / Header Check / FSM",
    [
        "Frame 4B / 8B ISA headers",
        "13b range, align & alias checks",
        "INIT / SEED / CORE / WB loop",
        "Sync reset, enable & sticky fault",
    ],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, title_size=20, body_size=17, line_step=34,
)

# RX -> Scratchpad LOAD arrow
arrow([(416, 754), (476, 754)], color=BLUE, width=3)
text(416, 722, "LOAD", size=16, color=BLUE, center=446, bold=True)
text(416, 762, "1B/clk", size=15, color=MUTED, center=446)

# (b) 4-Bank Byte-Interleaved Scratchpad + Valid (x=476..940, w=464)
rect(476, 618, 464, 272, WHITE, BLUE, radius=14, stroke_width=2, group="scratchpad")
text(476, 629, "4-Bank Scratchpad + Valid", size=20, color=BLUE, center=708, bold=True, group="scratchpad")
divider_line(492, 660, 924, color=BLUE_DIVIDER, width=1, group="scratchpad")

for b, bx in enumerate((498, 606, 714, 822)):
    bg = f"bank_{b}"
    rect(bx, 676, 96, 84, "#dbeafe", BLUE, radius=10, stroke_width=2, group=bg)
    text(bx, 686, f"Bank {b}", size=18, color=BLUE, center=bx + 48, bold=True, group=bg)
    text(bx, 712, f"addr%4 = {b}", size=14, color=BODY, center=bx + 48, group=bg)
    text(bx, 733, "1R + 1W + V", size=14, color=INK, center=bx + 48, bold=True, group=bg)

text(476, 776, "1 valid bit/byte (uninitialized read -> sticky fault)", size=17, color=BODY, center=708, group="scratchpad")
text(476, 808, "Sync read: 4x 8b/clk (1-cycle latency, rd_en[3:0])", size=17, color=BODY, center=708, group="scratchpad")
text(476, 840, "Parallel write: wr_en[3:0] (1B LOAD; up to 4B WB)", size=17, color=INK, center=708, bold=True, group="scratchpad")

# Scratchpad -> Gather read bus
arrow([(940, 754), (1000, 754)], color=BLUE, width=3)
text(940, 722, "4x 8b", size=16, color=BLUE, center=970, bold=True)
text(940, 762, "read+V", size=15, color=MUTED, center=970)

# (c) Gather / Arbiter & Seed (x=1000..1284, w=284)
card(
    1000, 618, 284, 272,
    "Gather / Arbiter & Seed",
    [
        "Priority: A > W0 > W1",
        "Broadcast shared A byte",
        "2-slot packet overlap buffer",
        "ACCUM seed: 4-bank 32b read",
    ],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, title_size=20, body_size=17, line_step=34,
)

# Straight horizontal operand feeds into Lane 0 and Lane 1
arrow([(1284, 706), (1364, 706)], color=BLUE, width=3)
text(1284, 679, "A, W0", size=16, color=BLUE, center=1316, bold=True)

arrow([(1284, 821), (1364, 821)], color=AMBER, style="dashed", width=3)
text(1284, 794, "A, W1", size=16, color=AMBER, center=1316, bold=True)

# (d) Dual-Nibble MAC Pipeline (x=1348..1664, y=618..890)
text(1348, 628, "Dual-Nibble MAC Pipeline", size=20, color=INK, center=1506, bold=True)

card(
    1364, 659, 284, 96,
    "Lane 0 (base)",
    [
        "2x (INT4 x INT4) -> 9b + -> ACC32",
        "Low & high nibbles (2 K-elems/clk)",
    ],
    fill=GREEN_FILL, stroke=GREEN, title_size=19, body_size=16, line_step=24, radius=10,
)

card(
    1364, 772, 284, 98,
    "Lane 1 (2-lane extension)",
    [
        "2x (INT4 x INT4) -> 9b + -> ACC32",
        "Shared A byte; row+1 weight W1",
    ],
    fill=AMBER_FILL, stroke=AMBER, style="dashed", title_size=19, body_size=16, line_step=24, radius=10,
)

# --- Routing Corridor (y=890..958) & MAC -> Writeback feeds -------------------

# Scratchpad -> Read-Ahead STORE / TX
arrow([(526, 890), (526, 924), (278, 924), (278, 958)], color=TEAL, width=3)
pill_label(402, 924, "STORE read-ahead (2 + N clks)", size=15, color=TEAL, stroke=TEAL_BORDER)

# Parallel Writeback -> Scratchpad
arrow([(1412, 958), (1412, 924), (884, 924), (884, 890)], color=BLUE, width=3)
pill_label(1148, 924, "Parallel writeback: wr_en[3:0] (1 lane/clk)", size=15, color=BLUE, stroke=BLUE_BORDER)

# Lane 1 -> Parallel Writeback (straight vertical dashed with L1 ACC32 tag)
arrow([(1538, 870), (1538, 958)], color=AMBER, style="dashed", width=3)
text(1454, 912, "L1 ACC32", size=15, color=AMBER, bold=True)

# Lane 0 -> Parallel Writeback (dedicated right channel with L0 ACC32 tag)
arrow([(1648, 707), (1688, 707), (1688, 1030), (1664, 1030)], color=BLUE, width=3)
text(1606, 912, "L0 ACC32", size=15, color=BLUE, bold=True)

# --- Lower Row (all 3 modules share exact top y=958 and bottom y=1102) --------

card(
    140, 958, 276, 144,
    "Read-Ahead STORE / TX",
    [
        "Prefetch next bank ahead of TX",
        "Hold uo_out & valid on stall",
    ],
    fill=WHITE, stroke=TEAL, divider=TEAL_DIVIDER, title_size=20, body_size=17, line_step=28,
)

card(
    476, 958, 808, 144,
    "Datapath & Cycle Contract (Current Cycle-Optimized RTL)",
    [
        "MVM core: ceil(K/2) byte rounds + 3 drain clocks (conflict-free II=1 -> 2 K-elements/lane/clk)",
        "Bank parallelism: ACCUM seed in 1 + lanes clocks; writeback in 1 clk/lane (-35% mean clocks)",
        "Numeric contract: signed W4A4 -> wrap32 feedback ACC32; raw32 partial sums; final SAT16",
    ],
    fill=SUBPANEL_FILL, stroke=SLATE, divider=PANEL_BORDER, title_size=19, body_size=17, line_step=27, align="left",
)

card(
    1348, 958, 316, 144,
    "Parallel Writeback",
    [
        "raw32 (4 banks) or SAT16 (2 banks)",
        "1 clock / active lane",
    ],
    fill=WHITE, stroke=BLUE, divider=BLUE_DIVIDER, title_size=20, body_size=17, line_step=28,
)

# ==============================================================================
# 6. Tier 4: Profiles & Qualification Evidence (x=48..1712, y=1146..1260)
# ==============================================================================
card(
    48, 1146, 816, 114,
    "Public Default & SKY130A Macro Baseline  (64B = 4 x 16B, Lane 0)",
    [
        "v0.2.1 RTL: 4x2 SKY130A macro qualified @ 100 MHz internal STA, 9-corner slacks, DRC/LVS & precheck",
        "Current RTL: cycle-optimized datapath verified in pin-accurate RTL/cocotb; physical flow pending",
    ],
    fill=GREEN_FILL, stroke=GREEN, title_size=20, body_size=16, line_step=25, radius=15,
)

card(
    896, 1146, 816, 114,
    "Parameterized RTL & Exploration Profiles  (128B / 192B / 256B)",
    [
        "128B (4 x 32B) & 256B (4 x 64B) x 1-2 lanes: 420 records / 581,742 cycles matched to C++ model",
        "192B (4 x 48B) longer-K candidate; optional INT8 ISA & FP16/BF16 numerical reference baselines",
    ],
    fill=AMBER_FILL, stroke=AMBER, title_size=20, body_size=16, line_step=25, radius=15,
)

# ==============================================================================
# 7. Footer: Scope & Clock Boundary (y=1282..1346)
# ==============================================================================
text(
    52, 1282,
    "Scope: CPU SGLang ReplicatedLinear executes against the cycle-accurate C++ device model; physical GPIO host driver and silicon bring-up remain future work.",
    size=18, color=MUTED,
)
text(
    52, 1314,
    "Clocking: 100 MHz is internal macro STA (v0.2.1); nominal Tiny Tapeout external input pad rating is ~66 MHz. One external clock; no PLL or CDC.",
    size=18, color=MUTED,
)


# ==============================================================================
# 8. Render 4x supersampled PNG -> 2x Lanczos PNG, live-text SVG & Excalidraw
# ==============================================================================
def _draw_styled_polyline(draw, points, fill, width, style, scale):
    if style == "solid":
        draw.line(points, fill=fill, width=width, joint="curve")
        return
    seg_len, gap_len = (10 * scale, 7 * scale) if style == "dashed" else (3 * scale, 5 * scale)
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if not length:
            continue
        step = int(seg_len + gap_len)
        for t in range(0, math.ceil(length), step):
            t1 = min(t + seg_len, length)
            p0 = (a[0] + dx * t / length, a[1] + dy * t / length)
            p1 = (a[0] + dx * t1 / length, a[1] + dy * t1 / length)
            draw.line([p0, p1], fill=fill, width=width)


def _svg_dash_attr(style):
    if style == "dashed":
        return ' stroke-dasharray="10 7"'
    if style == "dotted":
        return ' stroke-dasharray="3 5"'
    return ""


OUT.mkdir(parents=True, exist_ok=True)
im_hi = Image.new("RGB", (W * RENDER_SCALE, H * RENDER_SCALE), WHITE)
draw = ImageDraw.Draw(im_hi)
svg = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
    f'  <rect width="100%" height="100%" fill="{WHITE}"/>',
]

for op in ops:
    kind = op[0]
    if kind == "rect":
        _, x, y, w, h, fill, stroke, style, radius, sw = op
        xy = (
            x * RENDER_SCALE,
            y * RENDER_SCALE,
            (x + w) * RENDER_SCALE,
            (y + h) * RENDER_SCALE,
        )
        if style == "solid":
            draw.rounded_rectangle(
                xy,
                radius=radius * RENDER_SCALE,
                fill=fill,
                outline=stroke,
                width=sw * RENDER_SCALE,
            )
        else:
            draw.rounded_rectangle(xy, radius=radius * RENDER_SCALE, fill=fill, outline=None)
            x0, y0, x1, y1 = xy
            _draw_styled_polyline(
                draw,
                [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)],
                stroke,
                sw * RENDER_SCALE,
                style,
                RENDER_SCALE,
            )
        dash_attr = _svg_dash_attr(style)
        svg.append(
            f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash_attr}/>'
        )
    elif kind == "line":
        _, pts, color, style, sw = op
        scaled_pts = [(px * RENDER_SCALE, py * RENDER_SCALE) for px, py in pts]
        _draw_styled_polyline(draw, scaled_pts, color, sw * RENDER_SCALE, style, RENDER_SCALE)
        (x0, y0), (x1, y1) = pts
        svg.append(
            f'  <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" '
            f'stroke="{color}" stroke-width="{sw}"/>'
        )
    elif kind == "text":
        _, draw_x, y, value, size, color, bold, center = op
        draw.text(
            (draw_x * RENDER_SCALE, y * RENDER_SCALE),
            value,
            font=font(size * RENDER_SCALE, bold),
            fill=color,
            anchor="lt",
        )
        weight = "700" if bold else "400"
        baseline_y = y + size * 0.96
        if center is not None:
            svg.append(
                f'  <text x="{center:.2f}" y="{baseline_y:.2f}" text-anchor="middle" '
                f'font-family="{SVG_FONT_STACK}" font-size="{size}" font-weight="{weight}" '
                f'fill="{color}">{html.escape(value)}</text>'
            )
        else:
            svg.append(
                f'  <text x="{draw_x:.2f}" y="{baseline_y:.2f}" '
                f'font-family="{SVG_FONT_STACK}" font-size="{size}" font-weight="{weight}" '
                f'fill="{color}">{html.escape(value)}</text>'
            )
    else:
        _, points, color, style, both, width, head_len, head_half = op
        draw_pts = list(points)
        if len(draw_pts) >= 2:
            a, b = draw_pts[-2], draw_pts[-1]
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            draw_pts[-1] = (b[0] - 3.0 * math.cos(ang), b[1] - 3.0 * math.sin(ang))
        if both and len(draw_pts) >= 2:
            a, b = draw_pts[1], draw_pts[0]
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            draw_pts[0] = (b[0] - 3.0 * math.cos(ang), b[1] - 3.0 * math.sin(ang))

        scaled_pts = [(px * RENDER_SCALE, py * RENDER_SCALE) for px, py in draw_pts]
        _draw_styled_polyline(draw, scaled_pts, color, width * RENDER_SCALE, style, RENDER_SCALE)

        path_str = " ".join(f"{px:.2f},{py:.2f}" for px, py in draw_pts)
        dash_attr = _svg_dash_attr(style)
        svg.append(
            f'  <polyline points="{path_str}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"{dash_attr}/>'
        )
        ends = [(points[-2], points[-1])]
        if both:
            ends.append((points[1], points[0]))
        for a, b in ends:
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            tri = [
                b,
                (
                    b[0] - head_len * math.cos(ang) + head_half * math.sin(ang),
                    b[1] - head_len * math.sin(ang) - head_half * math.cos(ang),
                ),
                (
                    b[0] - head_len * math.cos(ang) - head_half * math.sin(ang),
                    b[1] - head_len * math.sin(ang) + head_half * math.cos(ang),
                ),
            ]
            draw.polygon([(px * RENDER_SCALE, py * RENDER_SCALE) for px, py in tri], fill=color)
            tri_str = " ".join(f"{px:.2f},{py:.2f}" for px, py in tri)
            svg.append(f'  <polygon points="{tri_str}" fill="{color}"/>')

svg.append("</svg>")

im_out = im_hi.resize((W * OUT_SCALE, H * OUT_SCALE), resample=Image.Resampling.LANCZOS)
base = OUT / "lpu4tt_architecture"
im_out.save(base.with_suffix(".png"), optimize=True)
base.with_suffix(".svg").write_text("\n".join(svg) + "\n", encoding="utf-8")

excalidraw_doc = dict(
    type="excalidraw",
    version=2,
    source="https://excalidraw.com",
    elements=elements,
    appState={"viewBackgroundColor": WHITE, "gridSize": None},
    files={},
)
base.with_suffix(".excalidraw").write_text(
    json.dumps(excalidraw_doc, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)

assert len({e["id"] for e in elements}) == len(elements)
assert len({e["index"] for e in elements}) == len(elements)
assert all(e["fontFamily"] == 5 for e in elements if e["type"] == "text")

summary = dict(
    canvas=[W, H],
    png=[W * OUT_SCALE, H * OUT_SCALE],
    elements=dict(Counter(e["type"] for e in elements)),
    all_text_font_family=5,
    scope="Software stack, TT pin contract, and cycle-optimized Tiny-LPU microarchitecture (solid 1-lane base + dashed 2-lane extension)",
    files=[p.name for p in (base.with_suffix(".png"), base.with_suffix(".svg"), base.with_suffix(".excalidraw"))],
)
base.with_suffix(".json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary), flush=True)
