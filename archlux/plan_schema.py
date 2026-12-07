"""
ArchLux Canonical Architectural Plan Schema (`archlux.plan_schema`)
===================================================================

Single-Source-of-Truth (SSOT) pure-Python architectural plan representation
shared seamlessly across:
  * ``archlux.mep_router``  (5-layer 3D MEP routing + G16 construction rules)
  * ``archlux.cad_bq``      (5-layer DXF export, bilingual SVG plan, BQ + G17)
  * ``archlux.vr_exporter`` (offline single-file baked-GI VR/WebGL HTML)
  * ``archlux.prompt_compiler`` (2-stage photography & style preset compiler)

Coordinate convention: right-handed SI meters (`+X` East, `+Y` North, `+Z` Up),
matching Blender 5.2+ world coordinates 1:1. Zero client data; includes two
open-source showcase sample plans (Milanese Quiet-Luxury Suite & Roman
Travertine Living Loft).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class RoomSpec:
    """Axis-aligned or rectangular room zone in meters."""

    id: str
    name: str
    label_zh: str
    room_type: str  # "bedroom", "living", "kitchen", "bathroom", "corridor", "study", "balcony"
    x0: float
    y0: float
    x1: float
    y1: float
    ceiling_h: float = 3.05
    floor_finish: str = "oak_plank"
    is_wet_zone: bool = False
    has_cove_led: bool = True

    @property
    def width(self) -> float:
        return abs(self.x1 - self.x0)

    @property
    def depth(self) -> float:
        return abs(self.y1 - self.y0)

    @property
    def area_m2(self) -> float:
        return round(self.width * self.depth, 3)

    @property
    def center(self) -> tuple[float, float]:
        return (0.5 * (self.x0 + self.x1), 0.5 * (self.y0 + self.y1))

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        return (
            min(self.x0, self.x1) - margin <= x <= max(self.x0, self.x1) + margin
            and min(self.y0, self.y1) - margin <= y <= max(self.y0, self.y1) + margin
        )


@dataclass
class WallSpec:
    """Architectural wall segment with centerline endpoints and thickness."""

    id: str
    x0: float
    y0: float
    x1: float
    y1: float
    thickness_m: float = 0.15
    height_m: float = 3.05
    is_exterior: bool = False
    is_structural: bool = False
    finish_material: str = "limewash_plaster"

    @property
    def length_m(self) -> float:
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)


@dataclass
class DoorSpec:
    """Architectural door opening with hinge anchor and swing geometry."""

    id: str
    room_from: str
    room_to: str
    x0: float
    y0: float
    x1: float
    y1: float
    height_m: float = 2.20
    hinge_at: str = "start"  # "start" -> (x0, y0), "end" -> (x1, y1)
    swing_side: int = 1      # +1 = left normal of (p0->p1), -1 = right normal
    door_type: str = "single"  # "single", "double", "sliding", "opening"
    swing_angle_deg: float = 90.0

    @property
    def width_m(self) -> float:
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)

    @property
    def hinge_point(self) -> tuple[float, float]:
        return (self.x0, self.y0) if self.hinge_at == "start" else (self.x1, self.y1)

    @property
    def latch_point(self) -> tuple[float, float]:
        return (self.x1, self.y1) if self.hinge_at == "start" else (self.x0, self.y0)

    @property
    def tangent_unit(self) -> tuple[float, float]:
        L = max(self.width_m, 1e-6)
        return ((self.x1 - self.x0) / L, (self.y1 - self.y0) / L)

    @property
    def swing_normal(self) -> tuple[float, float]:
        tx, ty = self.tangent_unit
        s = 1.0 if self.swing_side >= 0 else -1.0
        return (-ty * s, tx * s)

    def swing_bbox(self) -> tuple[float, float, float, float]:
        """Axis-aligned bounding box of the door leaf swept quarter-circle."""
        if self.door_type in ("sliding", "opening"):
            return (min(self.x0, self.x1), min(self.y0, self.y1), max(self.x0, self.x1), max(self.y0, self.y1))
        hx, hy = self.hinge_point
        lx, ly = self.latch_point
        nx, ny = self.swing_normal
        r = self.width_m
        # Quarter-arc sample points
        pts = [(hx, hy), (lx, ly)]
        ux, uy = (lx - hx) / max(r, 1e-6), (ly - hy) / max(r, 1e-6)
        for k in range(1, 9):
            ang = math.radians(self.swing_angle_deg * (k / 8.0))
            px = hx + r * (ux * math.cos(ang) + nx * math.sin(ang))
            py = hy + r * (uy * math.cos(ang) + ny * math.sin(ang))
            pts.append((px, py))
        return (
            min(p[0] for p in pts),
            min(p[1] for p in pts),
            max(p[0] for p in pts),
            max(p[1] for p in pts),
        )


@dataclass
class WindowSpec:
    """Exterior glazing / sliding terrace door aperture."""

    id: str
    x0: float
    y0: float
    x1: float
    y1: float
    sill_z_m: float = 0.0
    head_z_m: float = 2.86
    window_type: str = "sliding_terrace"  # "sliding_terrace", "casement", "fixed"
    cracked_open_m: float = 0.90

    @property
    def width_m(self) -> float:
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)

    @property
    def height_m(self) -> float:
        return max(0.0, self.head_z_m - self.sill_z_m)


@dataclass
class FurnitureSpec:
    """Furniture, bespoke joinery, or sanitary fixture footprint in 3D."""

    id: str
    name: str
    label_zh: str
    category: str  # "bed", "sofa", "console", "wardrobe", "kitchen_base", "dining_table", "coffee_table", "armchair", "bench", "nightstand", "vanity", "wc", "shower", "planter", "artwork"
    room_id: str
    cx: float
    cy: float
    width_m: float
    depth_m: float
    height_m: float
    z_base_m: float = 0.0
    rot_z_deg: float = 0.0
    is_custom_joinery: bool = False
    material_tag: str = "walnut"
    needs_water: bool = False
    needs_drain: bool = False
    needs_power: bool = False

    def bbox_2d(self) -> tuple[float, float, float, float]:
        """World-space 2D AABB accounting for Z rotation."""
        rad = math.radians(self.rot_z_deg)
        c, s = abs(math.cos(rad)), abs(math.sin(rad))
        hw = 0.5 * (self.width_m * c + self.depth_m * s)
        hd = 0.5 * (self.width_m * s + self.depth_m * c)
        return (self.cx - hw, self.cy - hd, self.cx + hw, self.cy + hd)


@dataclass
class WetZoneSpec:
    """Wet boundary rectangle (shower enclosure, bathtub, wet sink zone) for G16 safety clearances."""

    id: str
    room_id: str
    x0: float
    y0: float
    x1: float
    y1: float
    zone_kind: str = "shower"  # "shower", "tub", "sink"

    def distance_to_point(self, x: float, y: float) -> float:
        dx = max(min(self.x0, self.x1) - x, 0.0, x - max(self.x0, self.x1))
        dy = max(min(self.y0, self.y1) - y, 0.0, y - max(self.y0, self.y1))
        return math.hypot(dx, dy)


@dataclass
class CalibrationRef:
    """Scale calibration verification anchor comparing declared drawing dimension vs model span."""

    label: str
    declared_m: float
    measured_m: float
    source: str = "dimension_chain"  # "cad_vector", "dimension_chain", "laser_site_measure"

    @property
    def error_pct(self) -> float:
        if self.declared_m <= 1e-6:
            return 0.0
        return abs(self.measured_m - self.declared_m) / self.declared_m * 100.0


@dataclass
class DimensionChainSpec:
    """Architectural dimension chain used by G17 reconciliation & DXF/SVG dimensioning."""

    label: str
    axis: str  # "x" or "y"
    segments_m: list[float]
    declared_total_m: float


@dataclass
class ArchitecturalPlan:
    """Canonical single-source-of-truth architectural floorplan & 3D envelope."""

    project_id: str
    title: str
    title_zh: str
    style_preset: str = "milanese-quiet-luxury"
    ceiling_h: float = 3.05
    db_box_xy: tuple[float, float] = (0.35, 0.20)       # Main electrical distribution panel (DB box)
    elv_box_xy: tuple[float, float] = (0.85, 0.20)      # Low-voltage fiber/network hub (>= 300mm from DB!)
    water_riser_xy: tuple[float, float] = (7.30, 5.45)  # Main cold/hot water supply riser
    drain_stack_xy: tuple[float, float] = (7.35, 5.15)  # Main vertical drainage stack
    rooms: list[RoomSpec] = field(default_factory=list)
    walls: list[WallSpec] = field(default_factory=list)
    doors: list[DoorSpec] = field(default_factory=list)
    windows: list[WindowSpec] = field(default_factory=list)
    furniture: list[FurnitureSpec] = field(default_factory=list)
    wet_zones: list[WetZoneSpec] = field(default_factory=list)
    calibrations: list[CalibrationRef] = field(default_factory=list)
    dimension_chains: list[DimensionChainSpec] = field(default_factory=list)

    def bounds_2d(self) -> tuple[float, float, float, float]:
        xs: list[float] = []
        ys: list[float] = []
        for r in self.rooms:
            xs.extend([r.x0, r.x1])
            ys.extend([r.y0, r.y1])
        for w in self.walls:
            xs.extend([w.x0, w.x1])
            ys.extend([w.y0, w.y1])
        if not xs:
            return (0.0, 0.0, 6.0, 5.0)
        return (min(xs), min(ys), max(xs), max(ys))

    def total_floor_area_m2(self) -> float:
        return round(sum(r.area_m2 for r in self.rooms), 2)

    def room_by_id(self, room_id: str) -> RoomSpec | None:
        return next((r for r in self.rooms if r.id == room_id), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save_json(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArchitecturalPlan":
        return cls(
            project_id=str(data["project_id"]),
            title=str(data["title"]),
            title_zh=str(data.get("title_zh", data["title"])),
            style_preset=str(data.get("style_preset", "milanese-quiet-luxury")),
            ceiling_h=float(data.get("ceiling_h", 3.05)),
            db_box_xy=tuple(float(v) for v in data.get("db_box_xy", (0.35, 0.20))),  # type: ignore[arg-type]
            elv_box_xy=tuple(float(v) for v in data.get("elv_box_xy", (0.85, 0.20))),  # type: ignore[arg-type]
            water_riser_xy=tuple(float(v) for v in data.get("water_riser_xy", (7.30, 5.45))),  # type: ignore[arg-type]
            drain_stack_xy=tuple(float(v) for v in data.get("drain_stack_xy", (7.35, 5.15))),  # type: ignore[arg-type]
            rooms=[RoomSpec(**r) for r in data.get("rooms", [])],
            walls=[WallSpec(**w) for w in data.get("walls", [])],
            doors=[DoorSpec(**d) for d in data.get("doors", [])],
            windows=[WindowSpec(**w) for w in data.get("windows", [])],
            furniture=[FurnitureSpec(**f) for f in data.get("furniture", [])],
            wet_zones=[WetZoneSpec(**z) for z in data.get("wet_zones", [])],
            calibrations=[CalibrationRef(**c) for c in data.get("calibrations", [])],
            dimension_chains=[DimensionChainSpec(**dc) for dc in data.get("dimension_chains", [])],
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "ArchitecturalPlan":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def build_demo_milan_suite_plan() -> ArchitecturalPlan:
    """
    Open-source Showcase Demo 01: Milanese Quiet-Luxury Master Suite + Ensuite Bath (7.60m x 5.80m).
    Zero client data — exact spatial envelope of ArchLux Demo 01 extended with an adjacent
    walk-in wardrobe + wet ensuite bath so all 5 MEP layers, CAD/DXF, BQ, and VR walkthrough shine.
    """
    H = 3.05
    rooms = [
        RoomSpec(
            id="master_bed",
            name="Master Bedroom",
            label_zh="主卧套房",
            room_type="bedroom",
            x0=0.0, y0=0.0, x1=5.0, y1=5.8,
            ceiling_h=H, floor_finish="oak_plank", is_wet_zone=False, has_cove_led=True,
        ),
        RoomSpec(
            id="ensuite_bath",
            name="Ensuite Bath",
            label_zh="主卫浴间",
            room_type="bathroom",
            x0=5.0, y0=2.8, x1=7.6, y1=5.8,
            ceiling_h=2.80, floor_finish="travertine_tile", is_wet_zone=True, has_cove_led=True,
        ),
        RoomSpec(
            id="dressing_foyer",
            name="Walk-In Wardrobe",
            label_zh="步入式衣帽间",
            room_type="corridor",
            x0=5.0, y0=0.0, x1=7.6, y1=2.8,
            ceiling_h=H, floor_finish="oak_plank", is_wet_zone=False, has_cove_led=True,
        ),
    ]
    walls = [
        # Outer perimeter shell (7.60 x 5.80)
        WallSpec("W_South", 0.0, 0.0, 7.6, 0.0, 0.20, H, is_exterior=True, is_structural=True),
        WallSpec("W_North", 0.0, 5.8, 7.6, 5.8, 0.20, H, is_exterior=True, is_structural=True),
        WallSpec("W_West",  0.0, 0.0, 0.0, 5.8, 0.20, H, is_exterior=True, is_structural=True),
        WallSpec("W_East",  7.6, 0.0, 7.6, 5.8, 0.20, H, is_exterior=True, is_structural=True),
        # Interior partition between Master Bedroom & Wardrobe/Bath (x = 5.0)
        WallSpec("W_Int_BedEast", 5.0, 0.0, 5.0, 5.8, 0.14, H, finish_material="walnut_panel"),
        # Interior wet partition between Walk-in Wardrobe & Ensuite Bath (y = 2.8)
        WallSpec("W_Int_BathSouth", 5.0, 2.8, 7.6, 2.8, 0.14, H, finish_material="roman_travertine"),
    ]
    doors = [
        # Main suite entry door at South wardrobe foyer (hinge East, swings inward +Y, latch West => switch on West side!)
        DoorSpec(
            id="D_Entry", room_from="corridor_ext", room_to="dressing_foyer",
            x0=5.65, y0=0.0, x1=6.55, y1=0.0, height_m=2.25,
            hinge_at="end", swing_side=1, door_type="single",
        ),
        # Passage from Wardrobe to Master Bedroom (on x=5.0, y=0.95..1.85, swings into bedroom -X, hinge South)
        DoorSpec(
            id="D_Master", room_from="dressing_foyer", room_to="master_bed",
            x0=5.0, y0=0.95, x1=5.0, y1=1.85, height_m=2.25,
            hinge_at="start", swing_side=1, door_type="single",
        ),
        # Ensuite bathroom door (on y=2.8, x=5.45..6.25, swings into bath +Y, hinge West)
        DoorSpec(
            id="D_Ensuite", room_from="dressing_foyer", room_to="ensuite_bath",
            x0=5.45, y0=2.8, x1=6.25, y1=2.8, height_m=2.20,
            hinge_at="start", swing_side=1, door_type="single",
        ),
    ]
    windows = [
        WindowSpec("Win_West_Terrace", 0.0, 1.0, 0.0, 4.95, sill_z_m=0.0, head_z_m=2.86, window_type="sliding_terrace", cracked_open_m=0.94),
        WindowSpec("Win_Bath_North", 5.65, 5.8, 6.95, 5.8, sill_z_m=1.15, head_z_m=2.65, window_type="casement", cracked_open_m=0.35),
    ]
    furniture = [
        FurnitureSpec("F_Bed", "Sculpted Upholstered Bed", "意式软包双人床", "bed", "master_bed", 2.65, 4.65, 2.04, 2.18, 1.08, material_tag="linen_ivory"),
        FurnitureSpec("F_Bench", "Tufted Velvet Bench", "床尾丝绒长凳", "bench", "master_bed", 2.65, 3.00, 1.48, 0.48, 0.45, material_tag="velvet_taupe"),
        FurnitureSpec("F_NS_L", "Fluted Nightstand L", "左侧长虹床头柜", "nightstand", "master_bed", 1.22, 5.45, 0.56, 0.46, 0.52, material_tag="fluted_oak", needs_power=True),
        FurnitureSpec("F_NS_R", "Fluted Nightstand R", "右侧长虹床头柜", "nightstand", "master_bed", 4.08, 5.45, 0.56, 0.46, 0.52, material_tag="fluted_oak", needs_power=True),
        FurnitureSpec("F_Chair", "Cognac Leather Armchair", "焦糖皮休闲椅", "armchair", "master_bed", 1.15, 1.55, 0.88, 0.86, 0.78, rot_z_deg=35.0, material_tag="cognac_leather"),
        FurnitureSpec("F_Console", "Floating Walnut Dressing Ledge", "悬浮烟熏胡桃木梳妆台", "console", "master_bed", 4.72, 2.80, 0.46, 1.55, 0.08, z_base_m=0.70, is_custom_joinery=True, material_tag="smoked_walnut", needs_power=True),
        FurnitureSpec("F_Planter", "Italian Terracotta Urn & Ficus", "意式粗陶瓮绿植", "planter", "master_bed", 4.46, 4.78, 0.50, 0.50, 1.47, material_tag="travertine_terracotta"),
        FurnitureSpec("F_Wardrobe_E", "Full-Height Walnut Wardrobe", "通顶胡桃木定制衣柜", "wardrobe", "dressing_foyer", 7.22, 1.45, 0.60, 2.40, 2.95, is_custom_joinery=True, material_tag="smoked_walnut"),
        FurnitureSpec("F_Vanity", "Travertine Double Vanity", "洞石悬空双盆浴室柜", "vanity", "ensuite_bath", 5.85, 5.38, 1.35, 0.54, 0.84, is_custom_joinery=True, material_tag="roman_travertine", needs_water=True, needs_drain=True, needs_power=True),
        FurnitureSpec("F_WC", "Wall-Hung Smart WC", "挂墙式智能马桶", "wc", "ensuite_bath", 5.38, 4.10, 0.42, 0.62, 0.44, material_tag="ceramic_white", needs_water=True, needs_drain=True, needs_power=True),
        FurnitureSpec("F_Shower", "Walk-In Glass Shower", "步入式极简淋浴房", "shower", "ensuite_bath", 7.02, 4.65, 1.00, 1.80, 2.25, material_tag="glass_clear", needs_water=True, needs_drain=True),
    ]
    wet_zones = [
        WetZoneSpec("WZ_Shower", "ensuite_bath", 6.52, 3.75, 7.52, 5.55, zone_kind="shower"),
    ]
    calibrations = [
        CalibrationRef("Overall East-West Structural Span", declared_m=7.60, measured_m=7.60, source="cad_vector"),
        CalibrationRef("Overall North-South Structural Span", declared_m=5.80, measured_m=5.80, source="cad_vector"),
    ]
    dimension_chains = [
        DimensionChainSpec("X-Axis Structural Bay", "x", [5.00, 2.60], 7.60),
        DimensionChainSpec("Y-Axis East Wing", "y", [2.80, 3.00], 5.80),
    ]
    return ArchitecturalPlan(
        project_id="archlux-demo-01",
        title="Milanese Quiet-Luxury Master Suite & Ensuite",
        title_zh="米兰静奢主卧套房与卫浴空间",
        style_preset="milanese-quiet-luxury",
        ceiling_h=H,
        db_box_xy=(5.22, 0.25),
        elv_box_xy=(5.22, 0.68),
        water_riser_xy=(7.42, 5.62),
        drain_stack_xy=(7.42, 5.30),
        rooms=rooms,
        walls=walls,
        doors=doors,
        windows=windows,
        furniture=furniture,
        wet_zones=wet_zones,
        calibrations=calibrations,
        dimension_chains=dimension_chains,
    )


def build_demo_roman_loft_plan() -> ArchitecturalPlan:
    """
    Open-source Showcase Demo 02: Roman Travertine & Wabi-Sabi Living Loft + Open Galley Kitchen (9.00m x 5.50m).
    Zero client data — matches ArchLux Demo 02 living room + side galley kitchen/pantry for complete MEP/BQ showcase.
    """
    H = 3.10
    rooms = [
        RoomSpec(
            id="living_loft",
            name="Roman Travertine Living Loft",
            label_zh="罗马洞石侘寂客厅",
            room_type="living",
            x0=0.0, y0=0.0, x1=6.4, y1=5.5,
            ceiling_h=H, floor_finish="oak_plank", is_wet_zone=False, has_cove_led=True,
        ),
        RoomSpec(
            id="galley_kitchen",
            name="Architectural Galley Kitchen",
            label_zh="极简开放西厨",
            room_type="kitchen",
            x0=-2.6, y0=0.0, x1=0.0, y1=5.5,
            ceiling_h=2.90, floor_finish="travertine_tile", is_wet_zone=True, has_cove_led=True,
        ),
    ]
    walls = [
        WallSpec("W_South", -2.6, 0.0, 6.4, 0.0, 0.20, H, is_exterior=True, is_structural=True),
        WallSpec("W_North", -2.6, 5.5, 6.4, 5.5, 0.20, H, is_exterior=True, is_structural=True, finish_material="roman_travertine"),
        WallSpec("W_West",  -2.6, 0.0, -2.6, 5.5, 0.20, H, is_exterior=True, is_structural=True),
        WallSpec("W_East",   6.4, 0.0,  6.4, 5.5, 0.20, H, is_exterior=True, is_structural=True),
        # Partial sculptural dividing wing wall between Living & Kitchen (y=1.8..5.5, open arch y=0.0..1.8)
        WallSpec("W_Int_Kitchen", 0.0, 1.8, 0.0, 5.5, 0.16, H, finish_material="limewash_plaster"),
    ]
    doors = [
        DoorSpec(
            id="D_Loft_Entry", room_from="foyer_ext", room_to="galley_kitchen",
            x0=-1.80, y0=0.0, x1=-0.85, y1=0.0, height_m=2.30,
            hinge_at="start", swing_side=1, door_type="single",
        ),
    ]
    windows = [
        WindowSpec("Win_East_Terrace", 6.4, 0.65, 6.4, 4.85, sill_z_m=0.0, head_z_m=2.90, window_type="sliding_terrace", cracked_open_m=0.96),
    ]
    furniture = [
        FurnitureSpec("F_Sofa", "Italian Modular Velvet Sofa", "意式模块绒布沙发", "sofa", "living_loft", 0.72, 2.82, 1.05, 2.55, 0.78, material_tag="velvet_oatmeal"),
        FurnitureSpec("F_CoffeeTable", "Oval Marble & Bronze Table", "椭圆大理石茶几", "coffee_table", "living_loft", 2.45, 2.82, 1.15, 0.78, 0.36, material_tag="calacatta_marble"),
        FurnitureSpec("F_Armchair", "Cognac Swivel Lounge Chair", "焦糖皮单人休闲椅", "armchair", "living_loft", 4.28, 2.25, 0.92, 0.90, 0.78, rot_z_deg=-30.0, material_tag="cognac_leather"),
        FurnitureSpec("F_Console", "Floating Smoked-Walnut Console", "悬浮烟熏胡桃木电视柜", "console", "living_loft", 3.15, 5.20, 3.10, 0.44, 0.26, z_base_m=0.23, is_custom_joinery=True, material_tag="smoked_walnut", needs_power=True),
        FurnitureSpec("F_Artwork", "2K Wabi-Sabi Plaster Relief", "侘寂石灰浮雕挂画", "artwork", "living_loft", 3.15, 5.41, 1.64, 0.05, 1.08, z_base_m=1.14, material_tag="wabisabi_plaster"),
        FurnitureSpec("F_Planter", "Italian Travertine Urn & Ficus", "意式洞石粗陶瓮绿植", "planter", "living_loft", 5.28, 4.86, 0.53, 0.53, 1.59, material_tag="travertine_terracotta"),
        FurnitureSpec("F_Kitchen_Base", "Galley Sintered-Stone Kitchen Run", "岩板台面定制地柜", "kitchen_base", "galley_kitchen", -2.22, 3.40, 0.65, 3.40, 0.86, is_custom_joinery=True, material_tag="sintered_stone", needs_water=True, needs_drain=True, needs_power=True),
    ]
    wet_zones = [
        WetZoneSpec("WZ_Kitchen_Sink", "galley_kitchen", -2.55, 3.55, -1.90, 4.35, zone_kind="sink"),
    ]
    calibrations = [
        CalibrationRef("Total Loft Width", declared_m=9.00, measured_m=9.00, source="cad_vector"),
        CalibrationRef("Total Loft Depth", declared_m=5.50, measured_m=5.50, source="cad_vector"),
    ]
    dimension_chains = [
        DimensionChainSpec("X-Axis Loft + Kitchen", "x", [2.60, 6.40], 9.00),
        DimensionChainSpec("Y-Axis Living Depth", "y", [5.50], 5.50),
    ]
    return ArchitecturalPlan(
        project_id="archlux-demo-02",
        title="Roman Travertine & Wabi-Sabi Living Loft",
        title_zh="罗马洞石侘寂客餐厅",
        style_preset="roman-travertine-wabi-sabi",
        ceiling_h=H,
        db_box_xy=(-0.20, 0.25),
        elv_box_xy=(-0.20, 0.72),
        water_riser_xy=(-2.42, 5.28),
        drain_stack_xy=(-2.42, 4.95),
        rooms=rooms,
        walls=walls,
        doors=doors,
        windows=windows,
        furniture=furniture,
        wet_zones=wet_zones,
        calibrations=calibrations,
        dimension_chains=dimension_chains,
    )
