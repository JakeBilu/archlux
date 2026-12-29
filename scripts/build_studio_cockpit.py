"""Generate the offline cockpit and its three full project inputs.

Run from the repository root with `python -m scripts.build_studio_cockpit`.
The catalogue stores the actual gate receipts for the discrete room options.
The two installation dimensions and the score are recomputed in the browser.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from archlux import __version__
from archlux.project_cockpit import (
    GATES, PROJECT_PRESETS, REPORT_NOTE, REPORT_STYLE, _receipt, _record, audit_project, demo_project_manifest,
)

SOURCE = Path(__file__).parent / "craft"
DOCS = SOURCE.parents[1] / "docs"


def _options(manifest):
    guest = manifest["preset"] == "homestay"
    rooms = manifest["rooms"]
    main_hp = rooms[5]["gates"]["G43"]["unit"]["hp"]
    return [
        ("printer", "G33", 0, "Build plate", ["options", "printer"], [
            ("Compact resin", "msla_compact_6in"), ("256 mm FDM", "fdm_256")]),
        ("template", "G34", 2, "Hob template", ["hob", "template", "locked"], [
            ("Locked", True), ("Unverified", False)]),
        ("water", "G35", 3, "Door water stop", ["threshold_mm"], [
            ("25 mm", 25), ("20 mm", 20), ("15 mm", 15)]),
        ("lift", "G36", 5, "Drawer height", ["drawers", "top_mm"], [
            ("650 mm", 650), ("1,000 mm", 1000)]),
        ("lip", "G37", 4, "Cove lip above LED", ["cove", "lip_above_led_mm"], [
            ("45 mm", 45), ("20 mm", 20)]),
        ("infill", "G39", 0, "Infill sill", ["walls", 2, "sill_mm"], [
            ("900 mm", 900), ("Unmeasured", None)]),
        ("rail", "G40", 1, "Nosing handrail", ["stair", "handrail_mm"], [
            ("900 mm", 900), ("950 mm", 950), ("850 mm", 850)]),
        ("camera", "G41", 4, "Camera A height", ["cameras", 0, "z_mm"], [
            ("2,150 mm", 2150), ("2,690 mm", 2690)]),
        ("order", "G42", 1, "Gate order", ["gate", "catalogue_mm"], [
            ("4,600 mm", 4600), ("4,877 mm", 4877)]),
        ("capacity", "G43", 5, "Cooling class", ["unit", "hp"], [
            ("Design · "+str(main_hp)+" HP", main_hp), ("1 HP", 1), ("5 HP", 5)]),
        ("seal", "G44", 7 if guest else 5, "Door drop seal", ["partition", "door", "drop_seal"], [
            ("Engaged", True), ("Open", False)]),
        ("dimension", "G46", 0, "Plan master dimension", ["chains", 0, "overall_mm"], [
            ("9,000 mm", 9000), ("8,999.9 mm", 8999.9)]),
        ("enclosure", "G47", 0, "Board capacity", ["enclosure_ways"], [
            ("54 ways", 54), ("72 ways", 72), ("36 ways", 36)]),
        ("overhang", "G48", 5, "West window shade", ["windows", 0, "overhang_mm"], [
            ("1,600 mm", 1600), ("No projection", 0)]),
        ("trap", "G49", 0, "Floor trap seal", ["branches", 1, "trap_seal_mm"], [
            ("75 mm", 75), ("50 mm", 50)]),
        ("blank", "G50", 2, "Visible door width", ["parts", 0, "width_mm"], [
            ("560 mm", 560), ("610 mm", 610), ("1,210 mm", 1210)]),
        ("skirting", "G51", 0, "Scheduled skirting", ["schedule", "skirting_m"], [
            ("12.9 m", 12.9), ("13.3 m", 13.3), ("14.5 m", 14.5)]),
        ("weir", "G52", 0, "Overflow discharge", ["catchments", 0, "overflow", "external"], [
            ("Independent outside", True), ("Blocked", False)]),
        ("escape", "G53", 0, "Second exit", ["exits", 1, "available"], [
            ("Available", True), ("Locked", False)]),
        ("lintel", "G54", 0, "RC lintel depth", ["walls", 0, "openings", 0, "depth_mm"], [
            ("200 mm", 200), ("120 mm", 120), ("350 mm", 350)]),
        ("entry", "G55", 0, "Bathroom clear opening", ["rooms", 0, "door", "clear_mm"], [
            ("900 mm", 900), ("820 mm", 820), ("860 mm", 860)]),
        ("finish", "G56", 1, "Lower floor build-up", ["lower_finish_mm"], [
            ("30 mm", 30), ("45 mm", 45), ("33 mm", 33)]),
        ("closure", "G57", 0, "P01 waterproofing", ["pins", 0, "status"], [
            ("Verified closed", "verified_closed"), ("Rectified", "rectified"), ("Open", "open")]),
    ]


def _scenario(name):
    manifest = demo_project_manifest(name)
    report = audit_project(manifest)
    options = []
    for key, gate, index, title, path, variants in _options(manifest):
        room = report["rooms"][index]
        rows = []
        for text, value in variants:
            spec = deepcopy(manifest["rooms"][index]["gates"][gate])
            obj = spec
            for token in path[:-1]:
                obj = obj[token]
            initial = obj[path[-1]]
            obj[path[-1]] = value
            result = _receipt(gate, spec)
            record = _record(gate, result, room["id"], room["label"])
            rows.append(dict(text=text, value=value, record=record))
        default = next(i for i, v in enumerate(rows) if v["value"] == initial)
        options.append(dict(id=key, title=title, gate=gate, index=index, path=path, options=rows, initial=default))
    return dict(manifest=manifest, rooms=report["rooms"], matrix=report["matrix"], controls=options)


def render_cockpit():
    data = dict(version=__version__, presets={k: _scenario(k) for k in PROJECT_PRESETS},
                titles=PROJECT_PRESETS, reportStyle=REPORT_STYLE, reportNote=REPORT_NOTE)
    template = (SOURCE/"studio_cockpit.html").read_text(encoding="utf-8")
    for scenario in data["presets"].values():
        if [row["gate"] for row in scenario["matrix"]] != list(GATES):
            raise ValueError("Missing gate in cockpit")
    shared = (SOURCE/"air_throw.js").read_text(encoding="utf-8")
    return (template.replace("{{VERSION}}", __version__)
            .replace("{{DATA}}", json.dumps(data, separators=(",", ":"), ensure_ascii=False,
                                            allow_nan=False).replace("<", "\\u003c"))
            .replace("{{MODEL}}", shared+(SOURCE/"project_model.js").read_text(encoding="utf-8")))


def main():
    for slug in PROJECT_PRESETS:
        (DOCS/"examples"/f"project-{slug}.json").write_text(
            json.dumps(demo_project_manifest(slug), indent=2, ensure_ascii=False, allow_nan=False)+"\n",
            encoding="utf-8")
    (DOCS/"studio_cockpit.html").write_text(render_cockpit(), encoding="utf-8")


if __name__ == "__main__":
    main()
