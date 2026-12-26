"""Residential design screening against selected Malaysian model by-laws and trade targets.

Use the gazetted state text and project specifications for approval. The ArchLux
profile assigns the first habitable room to living space, so the first bedroom
takes the second-room area. Project criteria have their own references to avoid
attributing a fabrication tolerance or a product choice to legislation.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from archlux.plan_schema import ArchitecturalPlan

MODEL = "UBBL 1984"
TRADE = "ArchLux tropical detail"
SCOPE = (
    "Residential design screening only. Confirm state amendments and local approvals. "
    "The 255 mm stair profile predates the 275 mm model amendment of 2021."
)
_BED = {"bedroom", "master_bedroom", "first_bedroom", "other_bedroom"}
_HAB = _BED | {"living", "living_room", "study", "dining", "habitable"}
_KITCHEN = {"kitchen", "wet_kitchen", "dry_kitchen"}
_BATH = {"bath", "bathroom", "wc", "toilet"}
_STORE = {"store", "storeroom", "store_room"}
_STAIRS = {"stairs", "staircase", "stair"}
_GROUPS = {
    "room": "rooms",
    "stair": "stairs",
    "balustrade": "balustrades",
    "joinery": "joinery",
    "glazing": "glazing",
    "ac": "ac_units",
    "window": "windows",
}


def _word(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")


def _number(value):
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError("Expected a finite measurement")
    return float(value)


def _flag(row, *keys, default=False):
    for key in keys:
        if key in row:
            value = row[key]
            if value is True or value == 1:
                return True
            if value is False or value == 0:
                return False
            raise ValueError(f"{key} must be a boolean")
    return default


def _get(row, *keys, default=None):
    return next((row[k] for k in keys if k in row), default)


def _mm(row, key, *alternate, default=None):
    mm = _get(row, f"{key}_mm", *alternate)
    if mm is not None:
        return _number(mm)
    if f"{key}_m" in row:
        return _number(row[f"{key}_m"]) * 1000
    return default


def _scene_spec(scene):
    """Read tagged room volumes and trade elements. Dimensions are measured in metres."""
    if "archlux_malaysia" in scene:
        raw = scene["archlux_malaysia"]
        return json.loads(raw) if isinstance(raw, str) else raw.to_dict()
    spec = {}
    for obj in scene.objects:
        kind = _word(obj.get("archlux_type", "room" if "room_type" in obj else ""))
        if kind not in _GROUPS:
            continue
        row = {k: (v.to_list() if hasattr(v, "to_list") else v) for k, v in obj.items() if k != "_RNA_UI"}
        row.setdefault("id", obj.name)
        if obj.type == "MESH":
            w, d, h = (round(1000 * float(x), 3) for x in obj.dimensions)
            if kind == "room":
                row.setdefault("width_mm", w)
                row.setdefault("depth_mm", d)
                row.setdefault("ceiling_height_mm", h)
            if kind in {"window", "joinery"}:
                row.setdefault("width_mm", max(w, d))
            if kind in {"window", "balustrade"}:
                row.setdefault("height_mm", h)
        spec.setdefault(_GROUPS[kind], []).append(row)
    return spec


def _room_geometry(room):
    """Use the narrower clear span, handling reversed SI endpoints without rounding area."""
    bounds = None
    if all(k in room for k in ("x0", "y0", "x1", "y1")):
        x0, x1 = sorted((_number(room["x0"]), _number(room["x1"])))
        y0, y1 = sorted((_number(room["y0"]), _number(room["y1"])))
        bounds = (x0, y0, x1, y1)
        spans = [(x1 - x0) * 1000, (y1 - y0) * 1000]
    else:
        spans = [
            _mm(room, "width", "min_width_mm", "clear_width_mm"),
            _mm(room, "depth", "length_mm", default=_mm(room, "length")),
        ]
    if any(v is not None and v <= 0 for v in spans):
        raise ValueError("Room spans must be positive")
    width = min((v for v in spans if v is not None), default=None)
    if None not in spans:
        area = spans[0] * spans[1] / 1e6
    else:
        area = _get(room, "area_m2", "floor_area_m2")
        if area is not None:
            area = _number(area)
    if area is not None and area <= 0:
        raise ValueError("Floor area must be positive")
    return area, width, bounds


def _window_areas(room, windows, bounds):
    """Clip each plan window to its room wall, apportioning a shared opening by span."""
    area = operable = 0.0
    openings = []
    for window in [*windows, *room.get("windows", [])]:
        if "room_id" in window and window["room_id"] != room.get("id"):
            continue
        if "x0" in window:
            if bounds is None:
                continue
            x0, y0, x1, y1 = bounds
            ax, ay, bx, by = (_number(window[k]) for k in ("x0", "y0", "x1", "y1"))
            if abs(ax - bx) < 1e-8 and min(abs(ax - x0), abs(ax - x1)) < 1e-8:
                wall = ("x", round(ax, 7))
                span, a, b, start, end = abs(ay - by), min(ay, by), max(ay, by), y0, y1
            elif abs(ay - by) < 1e-8 and min(abs(ay - y0), abs(ay - y1)) < 1e-8:
                wall = ("y", round(ay, 7))
                span, a, b, start, end = abs(ax - bx), min(ax, bx), max(ax, bx), x0, x1
            else:
                continue
            a, b = max(a, start), min(b, end)
            if b <= a:
                continue
            portion = (b - a) / span
            sill = _number(window.get("sill_z_m", 0))
            head = _number(window.get("head_z_m", sill + _mm(window, "height", default=0) / 1000))
            if head <= sill:
                raise ValueError("Window head must be above its sill")
            for other, x, y, low, high in openings:
                if wall == other and min(b, y) > max(a, x) and min(head, high) > max(sill, low):
                    raise ValueError("Overlapping windows would double-count the same clear opening")
            openings.append((wall, a, b, sill, head))
        else:
            if "room_id" not in window and window not in room.get("windows", []):
                raise ValueError("Detached windows require a room_id")
            span = _mm(window, "width", default=0) / 1000
            portion = 1.0
        height = (
            _mm(window, "height", default=0) / 1000
            if "head_z_m" not in window
            else _number(window["head_z_m"]) - _number(window.get("sill_z_m", 0))
        )
        glazed = _number(window.get("area_m2", span * height))
        opened = _number(window.get("operable_area_m2", _number(window.get("cracked_open_m", 0)) * height))
        if _word(window.get("window_type")) == "fixed":
            opened = 0
        if glazed < 0 or opened < 0:
            raise ValueError("Opening areas cannot be negative")
        area += glazed * portion
        operable += min(glazed, opened) * portion
    return area, operable


class _Audit:
    def __init__(self):
        self.checks = []
        self.target = "spec"

    def check(self, rule, observed, operator, threshold, unit, clause, *, warn=False):
        if observed is None:
            ok = False
        elif operator == "==":
            ok = observed == threshold
        else:
            value = _number(observed)
            ok = math.isclose(value, threshold, rel_tol=0, abs_tol=1e-9)
            ok = ok or (value >= threshold if operator == ">=" else value <= threshold)
        verdict = "PASS" if ok else ("WARN" if warn else "FAIL")
        self.checks.append(
            {
                "target": self.target,
                "rule": rule,
                "verdict": verdict,
                "observed": observed,
                "operator": operator,
                "threshold": threshold,
                "unit": unit,
                "clause": clause,
            }
        )

    def room(self, room, spec, first_bedroom):
        kind = _word(_get(room, "room_type", "type", default="habitable"))
        area, width, bounds = _room_geometry(room)
        if kind in _HAB | _KITCHEN:
            if kind in _KITCHEN:
                min_area, min_width, clause = 4.5, 1500, f"{MODEL} 42(3)"
            else:
                if kind in _BED:
                    first = _flag(room, "is_first_bedroom", "first_bedroom", default=first_bedroom)
                    min_area = 9.3 if first else 6.5
                else:
                    min_area = 11 if kind in {"living", "living_room"} else 6.5
                min_width, clause = 2000, f"{MODEL} 42(1)"
            self.check("floor_area", area, ">=", min_area, "m²", clause)
            self.check("clear_width", width, ">=", min_width, "mm", clause if kind in _KITCHEN else f"{MODEL} 42(2)")

        ceiling = _mm(room, "ceiling_height", "ceiling_mm", "clear_height_mm", "headroom_mm")
        if ceiling is None and ("ceiling_h" in room or "ceiling_h" in spec):
            ceiling = 1000 * _number(room.get("ceiling_h", spec.get("ceiling_h")))
        if kind in _STAIRS:
            self.check("stair_headroom", ceiling, ">=", 2000, "mm", f"{MODEL} 110(2)")
        elif kind in _BATH | _STORE | {"corridor", "pantry"}:
            self.check("service_headroom", ceiling, ">=", 2200, "mm", f"{TRADE} H1 (cf. UBBL 44, 110)")
        elif kind in _HAB | _KITCHEN:
            clause = f"{MODEL} 44(1)(a)" if kind in _BED | {"living", "living_room"} else f"{TRADE} H2 (cf. UBBL 44)"
            self.check("habitable_headroom", ceiling, ">=", 2500, "mm", clause)
            if ceiling is not None and ceiling >= 2500:
                self.check("preferred_headroom", ceiling, ">=", 2600, "mm", f"{TRADE} H3", warn=True)
        elif kind not in {"balcony", "void", "loft"}:
            raise ValueError(f"Unknown room type {kind}")
        if kind in {"balcony", "void", "loft"}:
            guard = room.get("balustrade")
            if guard is not None:
                self.balustrade(guard)
            elif not any(r.get("room_id") == room.get("id") for r in spec.get("balustrades", [])):
                self.check("edge_guard", False, "==", True, "", f"{TRADE} S1 (cf. UBBL 116)")
        if kind not in _HAB | _KITCHEN | _BATH | _STORE:
            return

        glazed, opened = _window_areas(room, spec.get("windows", []), bounds)
        glazed = _number(_get(room, "window_area_m2", "glazing_area_m2", default=glazed))
        opened = _number(_get(room, "operable_area_m2", "openable_area_m2", "ventilation_area_m2", default=opened))
        if glazed < 0 or opened < 0 or opened > glazed:
            raise ValueError("Operable area must be within the glazed area")
        if kind in _BATH | _STORE and not opened:
            ach = _get(room, "mechanical_ach", "exhaust_ach", "mechanical_exhaust_ach", "ducted_exhaust_ach")
            ducted = _flag(room, "ducted_exhaust", "exhaust_ducted", "ducted", default="ducted_exhaust_ach" in room)
            ref = f"{TRADE} V1 (cf. UBBL 41 and Third Schedule 9–10)"
            self.check("ducted_exhaust", ducted, "==", True, "", ref)
            self.check("mechanical_ventilation", ach, ">=", 10, "ACH", ref)
            return
        if area is None:
            raise ValueError("Natural light and ventilation require a floor area")
        minimum = _number(room.get("min_ventilation_pct", spec.get("min_ventilation_pct", 5)))
        if not 5 <= minimum <= 10:
            raise ValueError("min_ventilation_pct must be between 5 and 10")
        clause = f"{MODEL} 39(1)" if kind not in _BATH else f"{TRADE} V2"
        if kind in _BATH:
            self.check("bath_opening", opened, ">=", 0.2, "m²", f"{MODEL} 39(4)")
        self.check("daylight", 100 * glazed / area, ">=", 10, "%", clause)
        self.check(
            "natural_ventilation",
            100 * opened / area,
            ">=",
            minimum,
            "%",
            clause if minimum == 5 else f"{TRADE} V3 (cf. UBBL 39(1))",
        )

    def stair(self, row):
        rises = _get(row, "risers_mm", "riser_heights_mm")
        if rises is not None:
            rises = [_number(r) for r in rises]
            if not rises or min(rises) <= 0:
                raise ValueError("Each stair rise must be positive")
            rise, variance = max(rises), max(rises) - min(rises)
        else:
            rise, variance = _mm(row, "riser", "rise_mm"), _mm(row, "riser_variance", default=0)
            if (rise is not None and rise <= 0) or variance < 0:
                raise ValueError("Invalid stair geometry")
        self.check("riser", rise, "<=", 180, "mm", f"{MODEL} 106(1)")
        self.check("going", _mm(row, "going", "tread_mm"), ">=", 255, "mm", "UBBL 106(1), original 1984 profile")
        self.check("riser_variance", variance, "<=", 3, "mm", f"{TRADE} S2 (cf. UBBL 106(1))")
        self.check("stair_headroom", _mm(row, "headroom"), ">=", 2000, "mm", f"{MODEL} 110(2)")

    def balustrade(self, row):
        self.check("guard_height", _mm(row, "height"), ">=", 1000, "mm", f"{MODEL} 116 / {TRADE} S1")
        gap = _mm(row, "clear_gap", "bar_gap_mm", "gap_mm")
        self.check("sphere_test", gap, "<=", 100, "mm", f"{TRADE} S3")
        if gap is not None and gap < 0:
            raise ValueError("A clear opening cannot be negative")
        climb = _flag(row, "climbable_horizontal_rails", "horizontal_rails", "climbable")
        self.check("ladder_rails", climb, "==", False, "", f"{TRADE} S4")

    def joinery(self, row, rooms):
        room = rooms.get(row.get("room_id"), {})
        zone = _word(_get(row, "zone", "room_type", "kitchen_type", default=room.get("room_type", "")))
        material = _word(_get(row, "material", "material_tag", "substrate", default=""))
        substrate = _word(row.get("substrate", material))
        finish = _word(_get(row, "finish", "cladding", default=material))
        category = _word(row.get("category", row.get("type", "")))
        if any("hpl" in name or "high_pressure_laminate" in name for name in (finish, material)) or _flag(row, "hpl"):
            radius = _mm(row, "radius", "bend_radius_mm")
            if (radius is not None or _flag(row, "curved")) and not _flag(row, "post_formed"):
                plinth = _flag(row, "recessed_plinth", "is_recessed_plinth") or category == "recessed_plinth"
                self.check("hpl_cold_bend", radius, ">=", 55 if plinth else 65, "mm", f"{TRADE} J1")
            width = _mm(row, "panel_width", default=_mm(row, "width"))
            split = _flag(row, "has_seam", "has_split_joint", "has_shadow_joint", "seamed")
            if width is not None and width <= 0:
                raise ValueError("Panel width must be positive")
            if width is not None and not split:
                self.check("hpl_sheet_width", width, "<=", 1220, "mm", f"{TRADE} J2")
            elif split:
                self.check("hpl_split_joint", split, "==", True, "", f"{TRADE} J2")

        heavy = zone == "heavy_wet_kitchen" or _flag(row, "heavy_wet", "heavy_wet_kitchen")
        wet = heavy or zone in {"wet_kitchen", "sink", "stove", "splash", "wet", "sink_splash", "stove_splash"}
        wet = (
            wet
            or "splash" in zone
            or _flag(row, "splash_zone", "is_splash_zone")
            or category in {"sink", "stove", "sink_base"}
        )
        if zone == "kitchen" and (_flag(room, "is_wet_zone") or _flag(row, "needs_water")):
            wet = True
        wet_safe = substrate.startswith(
            ("aluminum_honeycomb", "aluminium_honeycomb", "ss304", "ss_304", "stainless_steel_304", "tiled_concrete")
        )
        dry_safe = "hmr" in substrate or (
            "enf" in substrate and ("plywood" in substrate or "multi_layer" in substrate)
        )
        if heavy:
            self.check("heavy_wet_base", wet_safe, "==", True, "", f"{TRADE} J3")
        elif wet:
            vulnerable = (
                "particleboard" in substrate
                or "particle_board" in substrate
                or ("mdf" in substrate and "hmr" not in substrate)
            )
            self.check("wet_substrate", bool(substrate) and not vulnerable, "==", True, "", f"{TRADE} J4")
        elif zone in {"dry_kitchen", "dry", "dry_joinery"}:
            self.check("dry_substrate", dry_safe or wet_safe, "==", True, "", f"{TRADE} J5")

    def glazing(self, row):
        location = _word(_get(row, "location", "zone", "exposure"))
        outside = bool({"balcony", "exterior", "facade", "exposed"} & set(location.split("_")))
        if not _flag(row, "exposed_exterior", "exterior", "is_exterior", default=outside):
            self.check("exterior_exposure", False, "==", False, "", f"{TRADE} G1")
            return
        profile = _word(row.get("profile", ""))
        track = _word(row.get("threshold", row.get("track", "")))
        exterior = _flag(row, "heavy_duty", default="heavy_duty" in profile) and not any(
            k in profile for k in ("slim", "indoor", "partition", "lightweight")
        )
        rated = _flag(row, "weather_rated", default="weather_rated" in profile)
        aluminium = "alumin" in profile or _word(row.get("material", "")) in {"aluminium", "aluminum"}
        self.check("exterior_frame", exterior and rated and aluminium, "==", True, "", f"{TRADE} G1")
        self.check(
            "multipoint_lock",
            _flag(row, "multi_point_lock", "multipoint_lock", "multi_point_locks"),
            "==",
            True,
            "",
            f"{TRADE} G2",
        )
        stepped = _flag(row, "stepped_track", default="stepped" in track)
        weeps = _flag(row, "weep_drainage", "weep_drain", default="weep" in track)
        flush = _flag(row, "trackless", "flush_trackless") or "flush" in track or "trackless" in track
        self.check("stepped_weep_track", stepped and weeps and not flush, "==", True, "", f"{TRADE} G3")
        if "safety_glass" in row:
            self.check(
                "safety_glass", _flag(row, "safety_glass"), "==", True, "", "MS 1498:2017, declared safety glass"
            )

    def ac(self, row):
        kind = _word(_get(row, "type", "unit_type", "ac_type"))
        if "cassette" in kind:
            clear = _mm(row, "plenum", "plenum_depth_mm", "clear_plenum_mm")
            soffits = [_number(row[k]) for k in ("soffit_mm", "beam_soffit_mm", "slab_soffit_mm") if k in row]
            if soffits and "ceiling_mm" in row:
                measured = min(soffits) - _number(row["ceiling_mm"])
                clear = measured if clear is None else min(measured, clear)
            self.check("cassette_plenum", clear, ">=", 280, "mm", f"{TRADE} M1")
        elif "split" in kind or "wall" in kind:
            manhole = _flag(row, "access_manhole", "manhole_above", "ceiling_access_manhole")
            self.check("split_manhole", manhole, "==", False, "", f"{TRADE} M2")
        else:
            raise ValueError(f"Unknown AC unit type {kind}")
        self.check("beam_cut", _flag(row, "beam_cut", "cuts_beam", "beam_cutting"), "==", False, "", f"{TRADE} M3")
        run = _mm(row, "condensate_run", "pipe_run_mm", "run_mm", default=_mm(row, "pipe_run"))
        fall = _mm(row, "condensate_fall", "pipe_fall_mm", "fall_mm")
        if run is not None or fall is not None:
            if run is None or run <= 0:
                raise ValueError("Condensate run must be positive")
            self.check("condensate_fall", fall, ">=", run / 100, "mm", f"{TRADE} M4 (gravity drain 1:100)")
        elif "condensate_slope" in row:
            self.check("condensate_slope", row["condensate_slope"], ">=", 0.01, "m/m", f"{TRADE} M4")
        elif not _flag(row, "pumped_drain"):
            self.check("gravity_drain_evidence", None, ">=", 0.01, "m/m", f"{TRADE} M4")
        gap = _mm(row, "pelmet_clearance", "curtain_clearance_mm", "pelmet_mm")
        if gap is not None or _flag(row, "beside_pelmet"):
            self.check("pelmet_min", gap, ">=", 180, "mm", f"{TRADE} M5")
            self.check("pelmet_max", gap, "<=", 220, "mm", f"{TRADE} M5")

    def evaluate(self, spec):
        rooms = spec.get("rooms", [])
        index = {r["id"]: r for r in rooms if "id" in r}
        if len(index) != sum("id" in r for r in rooms):
            raise ValueError("Room identifiers must be unique")
        beds = [r for r in rooms if _word(_get(r, "room_type", "type")) in _BED]
        primary = next(
            (
                r
                for r in beds
                if _word(_get(r, "room_type", "type")) in {"first_bedroom", "master_bedroom"}
                or _flag(r, "is_first_bedroom", "first_bedroom")
            ),
            beds[0] if beds else None,
        )
        furniture = [
            r for r in spec.get("furniture", []) if r.get("is_custom_joinery") or r.get("category") == "kitchen_base"
        ]
        glazing = [*spec.get("glazing", [])]
        for window in [*spec.get("windows", []), *(w for room in rooms for w in room.get("windows", []))]:
            if any(k in window for k in ("profile", "exposed_exterior", "location", "exterior", "is_exterior")):
                glazing.append(window)
        groups = {
            "rooms": (
                rooms,
                lambda r: self.room(r, spec, r is primary and _word(_get(r, "room_type", "type")) != "other_bedroom"),
            ),
            "stairs": (spec.get("stairs", []), self.stair),
            "balustrades": (spec.get("balustrades", []), self.balustrade),
            "joinery": ([*spec.get("joinery", []), *furniture], lambda r: self.joinery(r, index)),
            "glazing": (glazing, self.glazing),
            "ac_units": (spec.get("ac_units", []), self.ac),
        }
        for kind, (items, evaluate) in groups.items():
            for i, row in enumerate(items):
                self.target = str(row.get("id", row.get("name", f"{kind}[{i}]")))
                try:
                    evaluate(row)
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
                    self.invalid(str(exc))
        if not self.checks:
            self.invalid("No applicable room or trade measurements supplied")

    def invalid(self, detail):
        self.check("input", detail, "==", "valid measured specification", "", "ArchLux input schema")


def audit_malaysia_standards(spec: ArchitecturalPlan | Mapping[str, Any] | Any) -> dict[str, Any]:
    """Screen a plan, JSON mapping or file, or tagged Blender scene. Return JSON-safe measurements."""
    audit = _Audit()
    try:
        if isinstance(spec, (str, Path)):
            spec = json.loads(Path(spec).read_text(encoding="utf-8"))
        elif isinstance(spec, ArchitecturalPlan):
            spec = spec.to_dict()
        elif hasattr(spec, "objects"):
            spec = _scene_spec(spec)
        if not isinstance(spec, Mapping):
            raise TypeError("Expected a specification object")
        audit.evaluate(spec)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        audit.invalid(str(exc))
    counts = {v: sum(row["verdict"] == v for row in audit.checks) for v in ("PASS", "WARN", "FAIL")}
    verdict = "FAIL" if counts["FAIL"] else "WARN" if counts["WARN"] else "PASS"
    return {"verdict": verdict, "passed": verdict != "FAIL", "scope": SCOPE, "counts": counts, "checks": audit.checks}
