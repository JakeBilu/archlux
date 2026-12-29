"""Common measurement receipts and millimetre drawing primitives for site review."""

from __future__ import annotations

from html import escape

from ._craft import audit
from ._screening import INK, RUST, TEAL, decimal

NOTICE = ("Site screening only. Verify measured conditions, applicable standards and installation "
          "with the responsible professionals before issue.")


def review(key, spec, evaluate):
    receipt = audit(key, spec, evaluate)
    if receipt["status"] == "CLASH":
        receipt["status"] = "HOLD"
    elif receipt["passed"] and receipt["warnings"]:
        receipt["status"] = "WARN"
    receipt["notice"] = NOTICE
    return receipt


def status(checks, warn=False):
    if any(not c["passed"] for c in checks):
        return "HOLD"
    return "WARN" if warn else "PASS"


class Sheet:
    """A viewBox unit equals one millimetre on a full-size export."""

    def __init__(self, report, title, width, height, *, full_size=True):
        w, h = decimal(width), decimal(height)
        unit = "mm" if full_size else ""
        self.title = f'{report["gate"]} / {title} / {report["status"]}'
        self.color = TEAL if report["status"] == "PASS" else RUST
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}{unit}" height="{h}{unit}" '
            f'viewBox="0 0 {w} {h}" role="img" font-family="Arial, sans-serif">',
            f'<title>{escape(self.title)}</title>', f'<desc>{NOTICE}</desc>',
            '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        ]

    def text(self, x, y, value, size=15, color=INK, anchor="start", extra=""):
        self.parts.append(f'<text x="{decimal(x)}" y="{decimal(y)}" font-size="{size}" fill="{color}" '
                          f'text-anchor="{anchor}" {extra}>{escape(str(value))}</text>')

    def box(self, x, y, width, height, fill, stroke=INK, weight=1, extra=""):
        self.parts.append(f'<rect x="{decimal(x)}" y="{decimal(y)}" width="{decimal(width)}" '
                          f'height="{decimal(height)}" fill="{fill}" stroke="{stroke}" stroke-width="{weight}" {extra}/>')

    def line(self, x, y, u, v, stroke=INK, weight=1, extra=""):
        self.parts.append(f'<path d="M{decimal(x)} {decimal(y)} L{decimal(u)} {decimal(v)}" '
                          f'stroke="{stroke}" stroke-width="{weight}" {extra}/>')

    def circle(self, x, y, radius, fill, stroke, weight=1, extra=""):
        self.parts.append(f'<circle cx="{decimal(x)}" cy="{decimal(y)}" r="{decimal(radius)}" '
                          f'fill="{fill}" stroke="{stroke}" stroke-width="{weight}" {extra}/>')

    def finish(self):
        return "\n".join([*self.parts, "</svg>"])+"\n"
