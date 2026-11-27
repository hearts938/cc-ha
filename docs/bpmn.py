"""Мини-рендерер диаграмм BPMN 2.0 в SVG (дорожки, события, задачи, шлюзы)."""

from PIL import ImageFont
from xml.sax.saxutils import escape

FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
FS = 13
_f = ImageFont.truetype(FONT, FS)
LANE_HDR = 50
TASK_W, TASK_H = 132, 66
EV_R = 15
GW = 24


def tw(s, size=FS):
    return ImageFont.truetype(FONT, size).getlength(s)


def wrap(text, width, size=FS):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            t = (cur + " " + w).strip()
            if tw(t, size) <= width or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


class Diagram:
    def __init__(self, lanes, width, pool=None):
        self.lanes = lanes  # [(name, height)]
        self.width = width
        self.pool = pool
        self.nodes = {}
        self.edges = []
        self.notes = []
        y = 10
        self.lane_y = {}
        for name, h in lanes:
            self.lane_y[name] = (y, h)
            y += h
        self.height = y + 10

    def cy(self, lane, dy=0):
        y, h = self.lane_y[lane]
        return y + h / 2 + dy

    def add(self, nid, kind, lane, x, text="", marker=None, dy=0,
            tpos=None):
        self.nodes[nid] = dict(kind=kind, x=x, y=self.cy(lane, dy),
                               text=text, marker=marker, tpos=tpos)

    def edge(self, a, b, label="", route="auto", dashed=False, lpos=None,
             via=None):
        self.edges.append(dict(a=a, b=b, label=label, route=route,
                               dashed=dashed, lpos=lpos, via=via))

    # геометрия узлов
    def half(self, n):
        if n["kind"] == "task":
            return TASK_W / 2, TASK_H / 2
        if n["kind"] == "gw":
            return GW, GW
        return EV_R, EV_R

    def port(self, n, side):
        hw, hh = self.half(n)
        x, y = n["x"], n["y"]
        return {"l": (x - hw, y), "r": (x + hw, y), "t": (x, y - hh),
                "b": (x, y + hh)}[side]

    def route(self, e):
        a, b = self.nodes[e["a"]], self.nodes[e["b"]]
        r = e["route"]
        if e["via"]:
            p0 = self.port(a, e["via"][0])
            p1 = self.port(b, e["via"][1])
            pts = [p0]
            for v in e["via"][2:]:
                last = pts[-1]
                if v[0] == "x":
                    pts.append((v[1], last[1]))
                else:
                    pts.append((last[0], v[1]))
            last = pts[-1]
            if e["via"][1] in ("l", "r"):
                pts.append((last[0], p1[1]))
            else:
                pts.append((p1[0], last[1]))
            pts.append(p1)
            return pts
        if abs(a["y"] - b["y"]) < 1:
            if b["x"] > a["x"]:
                return [self.port(a, "r"), self.port(b, "l")]
            return [self.port(a, "l"), self.port(b, "r")]
        down = b["y"] > a["y"]
        if r == "auto":
            r = "vh" if abs(b["x"] - a["x"]) > 1 else "v"
        if r == "v":
            return [self.port(a, "b" if down else "t"),
                    self.port(b, "t" if down else "b")]
        if r == "vh":  # вниз/вверх из узла, затем горизонтально в цель
            p0 = self.port(a, "b" if down else "t")
            p1 = self.port(b, "l" if b["x"] > a["x"] else "r")
            return [p0, (p0[0], p1[1]), p1]
        if r == "hv":  # горизонтально, затем вертикально в цель
            p0 = self.port(a, "r" if b["x"] > a["x"] else "l")
            p1 = self.port(b, "t" if down else "b")
            return [p0, (p1[0], p0[1]), p1]
        raise ValueError(r)

    def svg(self):
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" '
             f'height="{self.height}" font-family="Liberation Sans" '
             f'font-size="{FS}">',
             '<defs><marker id="ar" viewBox="0 0 10 10" refX="10" refY="5" '
             'markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
             '<path d="M0,0 L10,5 L0,10 z" fill="#000"/></marker>'
             '<marker id="ao" viewBox="0 0 10 10" refX="10" refY="5" '
             'markerWidth="9" markerHeight="9" orient="auto">'
             '<path d="M0,0 L10,5 L0,10 z" fill="#fff" stroke="#000"/>'
             '</marker><marker id="cs" viewBox="0 0 10 10" refX="5" refY="5"'
             ' markerWidth="7" markerHeight="7"><circle cx="5" cy="5" r="4" '
             'fill="#fff" stroke="#000"/></marker></defs>',
             f'<rect x="0" y="0" width="{self.width}" height="{self.height}"'
             ' fill="#fff"/>']
        top = 10
        bot = self.height - 10
        x0 = 6
        if self.pool:
            o.append(f'<rect x="{x0}" y="{top}" width="{self.width - 12}" '
                     f'height="{bot - top}" fill="none" stroke="#000" '
                     'stroke-width="1.4"/>')
            o.append(f'<line x1="{x0 + 26}" y1="{top}" x2="{x0 + 26}" '
                     f'y2="{bot}" stroke="#000"/>')
            cx, cy = x0 + 13, (top + bot) / 2
            o.append(f'<text x="{cx}" y="{cy}" text-anchor="middle" '
                     f'dominant-baseline="middle" font-weight="bold" '
                     f'transform="rotate(-90 {cx} {cy})">'
                     f'{escape(self.pool)}</text>')
            x0 += 26
        for name, (y, h) in self.lane_y.items():
            o.append(f'<rect x="{x0}" y="{y}" width="{self.width - 6 - x0}"'
                     f' height="{h}" fill="none" stroke="#000"/>')
            o.append(f'<line x1="{x0 + LANE_HDR}" y1="{y}" '
                     f'x2="{x0 + LANE_HDR}" y2="{y + h}" stroke="#000"/>')
            cx, cy = x0 + LANE_HDR / 2, y + h / 2
            lines = wrap(name, h - 12, FS)
            for i, line in enumerate(lines):
                dx = (i - (len(lines) - 1) / 2) * (FS + 2)
                o.append(f'<text x="{cx + dx}" y="{cy}" text-anchor="middle"'
                         f' dominant-baseline="middle" '
                         f'transform="rotate(-90 {cx + dx} {cy})">'
                         f'{escape(line)}</text>')
        for e in self.edges:
            pts = self.route(e)
            d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            if e["dashed"]:
                o.append(f'<polyline points="{d}" fill="none" stroke="#000" '
                         'stroke-dasharray="6,4" marker-start="url(#cs)" '
                         'marker-end="url(#ao)"/>')
            else:
                o.append(f'<polyline points="{d}" fill="none" stroke="#000" '
                         'stroke-width="1.2" marker-end="url(#ar)"/>')
            if e["label"]:
                (x1, y1), (x2, y2) = pts[0], pts[1]
                if e["lpos"]:
                    lx, ly = e["lpos"]
                elif abs(y1 - y2) < 1:
                    lx, ly = x1 + 6, y1 - 6
                else:
                    lx, ly = x1 + 5, y1 + (14 if y2 > y1 else -6)
                o.append(f'<text x="{lx}" y="{ly}" font-size="12">'
                         f'{escape(e["label"])}</text>')
        for nid, n in self.nodes.items():
            o.extend(self._node(n))
        o.append("</svg>")
        return "\n".join(o)

    def _node(self, n):
        x, y, k = n["x"], n["y"], n["kind"]
        o = []
        if k == "task":
            o.append(f'<rect x="{x - TASK_W / 2}" y="{y - TASK_H / 2}" '
                     f'width="{TASK_W}" height="{TASK_H}" rx="9" '
                     'fill="#fff" stroke="#000" stroke-width="1.3"/>')
            if n["marker"]:
                o.append(self._marker(n["marker"], x - TASK_W / 2 + 4,
                                      y - TASK_H / 2 + 4))
            lines = wrap(n["text"], TASK_W - 14, 12)
            sh = 6 if n["marker"] else 0
            for i, line in enumerate(lines):
                ly = y + (i - (len(lines) - 1) / 2) * 14 + 4 + sh
                o.append(f'<text x="{x}" y="{ly}" text-anchor="middle" '
                         f'font-size="12">{escape(line)}</text>')
        elif k in ("start", "end", "timer", "msgstart"):
            sw = 3.2 if k == "end" else 1.3
            o.append(f'<circle cx="{x}" cy="{y}" r="{EV_R}" fill="#fff" '
                     f'stroke="#000" stroke-width="{sw}"/>')
            if k == "timer":
                o.append(f'<circle cx="{x}" cy="{y}" r="{EV_R - 4}" '
                         'fill="none" stroke="#000"/>'
                         f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y - 7}" '
                         f'stroke="#000"/><line x1="{x}" y1="{y}" '
                         f'x2="{x + 5}" y2="{y}" stroke="#000"/>')
            if k == "msgstart":
                o.append(f'<rect x="{x - 8}" y="{y - 5}" width="16" '
                         'height="11" fill="none" stroke="#000"/>'
                         f'<polyline points="{x - 8},{y - 5} {x},{y + 1} '
                         f'{x + 8},{y - 5}" fill="none" stroke="#000"/>')
            lines = wrap(n["text"], 120, 12)
            for i, line in enumerate(lines):
                ty = y + EV_R + 14 + i * 14
                if n["tpos"] == "above":
                    ty = y - EV_R - 6 - (len(lines) - 1 - i) * 14
                elif n["tpos"] == "right":
                    ty = y + 4 + (i - (len(lines) - 1) / 2) * 14
                    o.append(f'<text x="{x + EV_R + 6}" y="{ty}" '
                             f'font-size="12">{escape(line)}</text>')
                    continue
                o.append(f'<text x="{x}" y="{ty}" '
                         f'text-anchor="middle" font-size="12">'
                         f'{escape(line)}</text>')
        elif k == "gw":
            o.append(f'<polygon points="{x},{y - GW} {x + GW},{y} {x},'
                     f'{y + GW} {x - GW},{y}" fill="#fff" stroke="#000" '
                     'stroke-width="1.3"/>')
            o.append(f'<path d="M{x - 8},{y - 8} L{x + 8},{y + 8} M{x + 8},'
                     f'{y - 8} L{x - 8},{y + 8}" stroke="#000" '
                     'stroke-width="2.5"/>')
            lines = wrap(n["text"], 120, 12)
            for i, line in enumerate(lines):
                p = n["tpos"] or "above"
                if p == "above":
                    tx, ty, an = x, y - GW - 6 - (len(lines) - 1 - i) * 14, "middle"
                elif p == "below":
                    tx, ty, an = x, y + GW + 16 + i * 14, "middle"
                elif p == "right":
                    tx, an = x + GW + 4, "start"
                    ty = y + 4 + (i - (len(lines) - 1) / 2) * 14 + 20
                else:  # left
                    tx, an = x - GW - 6, "end"
                    ty = y + 4 + (i - (len(lines) - 1) / 2) * 14 - 22
                o.append(f'<text x="{tx}" y="{ty}" text-anchor="{an}" '
                         f'font-size="12">{escape(line)}</text>')
        return o

    def _marker(self, m, x, y):
        if m == "user":
            return (f'<circle cx="{x + 7}" cy="{y + 5}" r="3.5" fill="none" '
                    f'stroke="#000"/><path d="M{x + 1},{y + 16} Q{x + 7},'
                    f'{y + 7} {x + 13},{y + 16} z" fill="none" '
                    'stroke="#000"/>')
        if m == "service":
            return (f'<circle cx="{x + 7}" cy="{y + 8}" r="6" fill="none" '
                    f'stroke="#000" stroke-dasharray="2.5,1.6" '
                    f'stroke-width="2.5"/><circle cx="{x + 7}" cy="{y + 8}" '
                    'r="2.5" fill="none" stroke="#000"/>')
        if m == "manual":
            return (f'<path d="M{x},{y + 6} h10 a2,2 0 0 1 0,3 h-4 h6 '
                    f'a2,2 0 0 1 0,3 h-6 h5 a2,2 0 0 1 0,3 h-11 z" '
                    'fill="none" stroke="#000"/>')
        if m == "send":
            return (f'<rect x="{x}" y="{y + 2}" width="15" height="10" '
                    f'fill="#000"/><polyline points="{x},{y + 2} {x + 7.5},'
                    f'{y + 8} {x + 15},{y + 2}" fill="none" stroke="#fff"/>')
        return ""


def legend(d, y, items):
    pass
