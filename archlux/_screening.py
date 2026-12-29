"""Shared receipts and drawing conventions for early design screens."""

from __future__ import annotations

import math
from html import escape

from ._craft import audit

NOTICE = ("Early design screening only. Obtain endorsement from a Professional Engineer (PE), "
          "Principal Submitting Person (PSP) and Bomba as applicable. A pass grants no approval.")


def screen(gate, spec, evaluate):
    report = audit(gate, spec, evaluate)
    if report["status"] == "CLASH":
        report["status"] = "HOLD"
    report["notice"] = NOTICE
    return report


def measured(report):
    if report["status"] == "INVALID_SPEC":
        raise ValueError("Valid measurements are required for this drawing or register")
    return report


def decimal(value):
    """Use the same three-decimal presentation rule as the offline tables."""
    if value is None:
        return "N/A"
    ticks = math.floor(abs(value)*1000+.5)
    return ("-" if ticks and value < 0 else "")+f"{ticks/1000:.3f}".rstrip("0").rstrip(".")


INK, RULE, TEAL, RUST, BLUE = "#153633", "#b9cbc6", "#126456", "#9b2e16", "#235d89"


class Drawing:
    """Responsive vector review sheet with a visible, self-contained status."""

    def __init__(self, report, title, height):
        self.height = height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" '
            f'viewBox="0 0 1000 {height}" role="img" font-family="Arial, sans-serif">',
            f'<title>{report["gate"]} · {escape(title)} · {report["status"]}</title>',
            f'<desc>{NOTICE}</desc>', '<rect width="100%" height="100%" fill="white"/>',
        ]
        self.text(24, 34, report["gate"]+" / "+title, size=21)
        self.text(976, 34, report["status"], TEAL if report["passed"] else RUST, "end", 20)
        self.line(24, 52, 976, 52, INK)

    def text(self, x, y, value, color=INK, anchor="start", size=15):
        self.parts.append(f'<text x="{decimal(x)}" y="{decimal(y)}" font-size="{size}" fill="{color}" '
                          f'text-anchor="{anchor}">{escape(str(value))}</text>')

    def line(self, a, b, c, d, color=RULE, width=1, extra=""):
        self.parts.append(f'<path d="M{decimal(a)} {decimal(b)} L{decimal(c)} {decimal(d)}" '
                          f'stroke="{color}" stroke-width="{width}" {extra}/>')

    def box(self, x, y, width, height, fill, stroke=INK, extra=""):
        self.parts.append(f'<rect x="{decimal(x)}" y="{decimal(y)}" width="{decimal(width)}" '
                          f'height="{decimal(height)}" fill="{fill}" stroke="{stroke}" {extra}/>')

    def finish(self):
        self.line(24, self.height-60, 976, self.height-60)
        self.text(24, self.height-35, "Early design screening only. A pass grants no approval.", RUST)
        self.text(24, self.height-13, "Obtain endorsement from a Professional Engineer (PE), Principal Submitting Person (PSP) and Bomba as applicable.")
        return "\n".join([*self.parts, "</svg>"])+"\n"
