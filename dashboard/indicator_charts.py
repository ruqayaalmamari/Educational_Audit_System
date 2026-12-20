"""حسابات هندسية لرسوم صفحة المؤشرات (SVG بلا مكتبات خارجية)."""

import math

# ترتيب ثابت لألوان الفئات (لا يُعاد تدويره)
PALETTE = ["#0f7f86", "#2563eb", "#d97706", "#991b1b", "#15803d", "#64748b"]

DONUT_R = 40
DONUT_C = 2 * math.pi * DONUT_R
RING_R = 42
RING_C = 2 * math.pi * RING_R


def donut(items, max_slices=5, colors=None, sort=True):
    """items: [(الاسم، القيمة، اللون اختياري)] → شرائح بقيم dasharray/offset."""
    items = [(i[0], i[1], i[2] if len(i) > 2 else None) for i in items if i[1]]
    if sort:
        items.sort(key=lambda x: -x[1])
    if len(items) > max_slices:
        rest = sum(v for _n, v, _c in items[max_slices - 1:])
        items = items[: max_slices - 1] + [("أخرى", rest, "#94a3b8")]
    total = sum(v for _n, v, _c in items)
    slices, cum = [], 0.0
    gap = 1.6 if len(items) > 1 else 0
    for idx, (name, value, color) in enumerate(items):
        length = value / total * DONUT_C if total else 0
        slices.append({
            "label": name,
            "value": value,
            "share": round(value / total * 100) if total else 0,
            "color": color or (colors or PALETTE)[idx % len(colors or PALETTE)],
            "dash": f"{max(length - gap, 0.01):.2f} {DONUT_C:.2f}",
            "offset": f"{-cum:.2f}",
        })
        cum += length
    return {"slices": slices, "total": total, "circ": f"{DONUT_C:.2f}"}


def ring(percent):
    percent = max(0, min(100, percent or 0))
    return {"pct": percent, "dash": f"{percent / 100 * RING_C:.2f} {RING_C:.2f}", "circ": f"{RING_C:.2f}"}


def _nice_peak(peak):
    if peak <= 0:
        return 4
    if peak <= 10:
        return peak + (peak % 2)
    step = 10 ** (len(str(int(peak))) - 1)
    for mult in (1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10):
        top = mult * step
        if top >= peak:
            return int(top)
    return int(peak)


def area_chart(points, width=720, height=230):
    """points: [{label, full, value, is_today}] → مسار خط ومساحة ونقاط ومحاور."""
    left, right, top, bottom = 40, 16, 18, 30
    n = len(points)
    peak = _nice_peak(max([p["value"] for p in points] or [0]))
    inner_w, inner_h = width - left - right, height - top - bottom
    base = top + inner_h
    coords = []
    for i, p in enumerate(points):
        x = left + (i * inner_w / (n - 1) if n > 1 else inner_w / 2)
        y = top + (1 - p["value"] / peak) * inner_h
        coords.append((x, y, p))
    line = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y, _p) in enumerate(coords))
    area = (line + f" L{coords[-1][0]:.1f},{base:.1f} L{coords[0][0]:.1f},{base:.1f} Z") if coords else ""
    grid = []
    for frac in (0, 0.5, 1):
        value = peak * frac
        y = top + (1 - frac) * inner_h
        grid.append({"y": f"{y:.1f}", "label": int(value) if float(value).is_integer() else round(value, 1)})
    dots = [
        {"x": f"{x:.1f}", "y": f"{y:.1f}", "value": p["value"], "label": p["label"], "full": p["full"],
         "today": p.get("is_today"), "show_label": i % 2 == (n - 1) % 2}
        for i, (x, y, p) in enumerate(coords)
    ]
    return {
        "w": width, "h": height, "line": line, "area": area, "grid": grid, "dots": dots,
        "left": left, "right": width - right, "base": f"{base:.1f}", "label_y": f"{base + 20:.1f}",
    }


def sparkline(values, width=130, height=38):
    if not values:
        return ""
    peak = max(values) or 1
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        x = 2 + (i * (width - 4) / (n - 1) if n > 1 else 0)
        y = 3 + (1 - v / peak) * (height - 6)
        pts.append(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}")
    line = " ".join(pts)
    return {"line": line, "area": line + f" L{width - 2},{height} L2,{height} Z", "w": width, "h": height}


def heat_level(value, peak):
    """مستوى تدرج (1-5) لخلايا الحرارة."""
    if not peak or not value:
        return 0
    return max(1, min(5, math.ceil(value / peak * 5)))


# ---------------------------------------------------------------
# نمط «لوحة المبيعات»: عدّادات بإبرة، دائرة كاملة، قمع، أعمدة ملونة
# ---------------------------------------------------------------
GREEN, YELLOW, RED = "#8cc63f", "#f6c445", "#f2705f"


def level_color(value, peak):
    if not peak:
        return RED
    ratio = value / peak
    return GREEN if ratio >= 0.66 else (YELLOW if ratio >= 0.33 else RED)


def _pt(cx, cy, r, ang):
    return cx + r * math.cos(ang), cy - r * math.sin(ang)


def gauge(percent, good=70, warn=40):
    """عدّاد نصف دائري بإبرة (0 يسارًا ← 100 يمينًا)."""
    p = max(0, min(100, percent or 0))
    cx, cy, r = 70, 72, 52
    a = math.pi * (1 - p / 100)
    x0, y0 = _pt(cx, cy, r, math.pi)
    x1, y1 = _pt(cx, cy, r, 0)
    xv, yv = _pt(cx, cy, r, a)
    nx, ny = _pt(cx, cy, r - 14, a)
    color = GREEN if p >= good else (YELLOW if p >= warn else RED)
    return {
        "pct": p, "color": color,
        "track": f"M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {x1:.1f},{y1:.1f}",
        "value": f"M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {xv:.2f},{yv:.2f}" if p else "",
        "nx": f"{nx:.1f}", "ny": f"{ny:.1f}", "cx": cx, "cy": cy,
    }


def pie(items, colors=None):
    """دائرة كاملة بشرائح وتسميات خارجية بخطوط إشارة."""
    items = [i for i in items if i[1]]
    total = sum(i[1] for i in items)
    cx, cy, r = 150, 105, 78
    out, start = [], math.pi / 2
    for idx, item in enumerate(items):
        name, value = item[0], item[1]
        color = item[2] if len(item) > 2 else (colors or PALETTE)[idx % len(colors or PALETTE)]
        frac = value / total
        end = start - frac * 2 * math.pi
        x0, y0 = _pt(cx, cy, r, start)
        x1, y1 = _pt(cx, cy, r, end)
        large = 1 if frac > 0.5 else 0
        if frac >= 0.9999:
            path = f"M{cx - r},{cy} a{r},{r} 0 1 0 {2 * r},0 a{r},{r} 0 1 0 {-2 * r},0"
        else:
            path = f"M{cx},{cy} L{x0:.1f},{y0:.1f} A{r},{r} 0 {large} 1 {x1:.1f},{y1:.1f} Z"
        mid = (start + end) / 2
        ex, ey = _pt(cx, cy, r + 4, mid)
        lx, ly = _pt(cx, cy, r + 18, mid)
        right = math.cos(mid) >= 0
        tx = lx + (6 if right else -6)
        out.append({
            "label": name, "value": value, "share": round(frac * 100), "color": color, "path": path,
            "ex": f"{ex:.1f}", "ey": f"{ey:.1f}", "lx": f"{lx:.1f}", "ly": f"{ly:.1f}",
            "tx": f"{tx:.1f}", "anchor": "start" if right else "end",
        })
        start = end
    return {"slices": out, "total": total}


def funnel(stages):
    """stages: [(الاسم، القيمة، اللون)] → شرائح قمع ثلاثي الأبعاد."""
    n = len(stages)
    width, top_w, bottom_w = 260, 236, 92
    h, gap, ry = 78, 12, 12
    widths = [top_w - (top_w - bottom_w) * i / n for i in range(n + 1)]
    out, y = [], ry + 2
    for i, (name, value, color) in enumerate(stages):
        w0, w1 = widths[i], widths[i + 1] + 8
        cx = width / 2
        body = (f"M{cx - w0 / 2:.1f},{y:.1f} L{cx - w1 / 2:.1f},{y + h:.1f} "
                f"A{w1 / 2:.1f},{ry * w1 / w0:.1f} 0 0 0 {cx + w1 / 2:.1f},{y + h:.1f} "
                f"L{cx + w0 / 2:.1f},{y:.1f} Z")
        out.append({
            "label": name, "value": value, "color": color, "body": body,
            "cx": f"{cx:.1f}", "cy": f"{y:.1f}", "rx": f"{w0 / 2:.1f}", "ry": ry,
            "ty": f"{y + h / 2 + 4:.1f}", "vy": f"{y + h / 2 + 22:.1f}", "i": i,
        })
        y += h + gap
    return {"stages": out, "w": width, "h": f"{y + ry:.0f}"}


def colored_bars(rows):
    peak = max([r["value"] for r in rows] or [0])
    return [dict(r, color=level_color(r["value"], peak), height=r["width"]) for r in rows]
