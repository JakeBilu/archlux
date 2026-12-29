"""Keep the offline calculations, CLI, measurements and benchmark in sync."""

import csv
import io
import json
import re
import runpy
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

from archlux import (
    __version__, audit_ceiling_cove, audit_wardrobe_joinery, audit_wet_area,
    audit_wetworks_takeoff, audit_facade_stair, audit_cctv_poe, audit_entrance_gate,
    demo_tropical_hvac_spec, demo_acoustics_spec, audit_tropical_hvac, audit_acoustics,
    demo_dxf_spec, audit_architectural_dxf, render_architectural_dxf, demo_electrical_db_spec, audit_electrical_db,
    demo_daylight_spec, audit_equatorial_daylight,
    demo_sanitary_plumbing_spec, audit_sanitary_plumbing,
    demo_sheet_nesting_spec, audit_hpl_sheet_nesting,
    demo_quantity_takeoff_spec, audit_quantity_reconciliation,
    demo_roof_stormwater_pv_spec, audit_roof_stormwater_pv,
    demo_fire_egress_spec, audit_fire_egress, demo_structural_screening_spec, audit_structural_reno,
    demo_accessibility_spec, audit_accessibility, render_accessibility_svg, render_accessibility_csv,
    demo_staircase_spec, audit_staircase, render_staircase_svg, render_staircase_csv,
    demo_handover_punchlist_spec, audit_handover_punchlist, render_handover_punchlist_svg, render_handover_punchlist_csv,
    demo_wetworks_spec, demo_facade_stair_spec, demo_cctv_poe_spec, demo_entrance_gate_spec,
    demo_ceiling_cove_spec, demo_shop_sheet_spec, demo_wardrobe_spec, demo_wet_area_spec,
    render_shop_sheet_html, render_shop_sheet_svg,
)
from archlux.cli import main
from archlux.studio_benchmark import format_benchmark_markdown, run_craft_suite_benchmark, run_multi_scene_benchmark

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
LABS = [
    ("wet_area", "G35", demo_wet_area_spec, audit_wet_area),
    ("wardrobe", "G36", demo_wardrobe_spec, audit_wardrobe_joinery),
    ("ceiling_cove", "G37", demo_ceiling_cove_spec, audit_ceiling_cove),
    ("wetworks", "G39", demo_wetworks_spec, audit_wetworks_takeoff),
    ("facade_stair", "G40", demo_facade_stair_spec, audit_facade_stair),
    ("cctv_poe", "G41", demo_cctv_poe_spec, audit_cctv_poe),
    ("entrance_gate", "G42", demo_entrance_gate_spec, audit_entrance_gate),
    ("tropical_hvac", "G43", demo_tropical_hvac_spec, audit_tropical_hvac),
    ("acoustics", "G44", demo_acoustics_spec, audit_acoustics),
    ("dxf_cad", "G46", demo_dxf_spec, audit_architectural_dxf),
    ("db_panel", "G47", demo_electrical_db_spec, audit_electrical_db),
    ("daylight_glare", "G48", demo_daylight_spec, audit_equatorial_daylight),
    ("sanitary_plumbing", "G49", demo_sanitary_plumbing_spec, audit_sanitary_plumbing),
    ("sheet_nesting", "G50", demo_sheet_nesting_spec, audit_hpl_sheet_nesting),
    ("quantity_takeoff", "G51", demo_quantity_takeoff_spec, audit_quantity_reconciliation),
    ("roof_stormwater_pv", "G52", demo_roof_stormwater_pv_spec, audit_roof_stormwater_pv),
    ("fire_egress", "G53", demo_fire_egress_spec, audit_fire_egress),
    ("structural_screening", "G54", demo_structural_screening_spec, audit_structural_reno),
    ("accessibility", "G55", demo_accessibility_spec, audit_accessibility),
    ("staircase", "G56", demo_staircase_spec, audit_staircase),
    ("handover_punchlist", "G57", demo_handover_punchlist_spec, audit_handover_punchlist),
]


@pytest.mark.parametrize("lab,gate,demo,audit", LABS)
def test_offline_labs_are_reproducible_with_matching_inputs(lab, gate, demo, audit):
    page = (DOCS / (lab + "_lab.html")).read_text(encoding="utf-8")
    build = runpy.run_path(str(ROOT / "scripts/build_craft_labs.py"))
    assert build["render"](lab) == page
    assert not re.search(r'https?://|<script[^>]+src=|@import|\bfetch\(|<link\b', page, re.I)
    assert all(f'id="{key}"' in page for key in ("export", "saveDrawing", "stress", "reset", "controls", "drawing"))
    assert gate in page and __version__ in page and "tabular-nums" in page
    assert 'role="status"' in page and "aria-label=" in page and ":focus-visible" in page
    base = json.loads(page.split('type="application/json">')[1].split("</script>")[0])
    path = DOCS / "examples" / (lab.replace("_", "-") + ".json")
    assert demo() == base == json.loads(path.read_text())
    assert audit(base)["passed"]


@pytest.mark.parametrize("lab,gate,demo,audit", LABS)
def test_offline_lab_and_python_audit_agree_for_seeded_controls(lab, gate, demo, audit):
    if not shutil.which("node"):
        pytest.skip("Node.js is needed to execute inline browser calculations")
    page = (DOCS / (lab + "_lab.html")).read_text(encoding="utf-8")
    model, ui = re.findall(r'<script id="(?:model|ui)">(.*?)</script>', page, re.S)
    subprocess.run(["node", "--check", "-"], input=ui, check=True, text=True, timeout=10)
    exercise = model + "\nconst base=" + json.dumps(demo()) + ";\n" + """
let seed=37;
const rand=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
const fields=groups.flatMap(group=>group[2]);
const initial=Object.fromEntries(fields.map(([id,,value])=>[id,value]));
function run(v){
  const s=measurements(base,v), r=evaluate(s);
  const checks=r.checks.map(c=>[c.code,c.ok]);
  const extras=r.hits?.map(h=>[h.kind,h.part,h.angle]) ?? [];
  const drawing=typeof sheetFor==="function"&&r.passed?sheetFor(s,"http://www.w3.org/2000/svg").markup:null;
  const cad=typeof dxfFile==="function"?dxfFile(s):null;
  const board=typeof panelCSV==="function"?[r.circuits,r.devices,r.phase_currents_a,panelCSV(r)]:null;
  const daylight=typeof solarTerms==="function"?[r.grid.cells,r.patches]:null;
  const physical=typeof schedule==="function"?csvRows(schedule(r)):null;
  const nesting=typeof layoutSVG==="function"?[r.sheets,r.offcuts,r.passed?layoutSVG(r,"http://www.w3.org/2000/svg"):null]:null;
  const site=typeof siteDrawing==="function"?siteDrawing(r,"http://www.w3.org/2000/svg"):null;
  console.log(JSON.stringify({s,site,status:r.status,metrics:r.metrics,checks,passed:r.passed,extras,drawing,cad,board,daylight,physical,nesting}));
}
run(initial);
run({...initial,...faults});
for(let i=0;i<100;i++){
  const state={};
  for(const [id,,value,options] of fields){
    if(typeof value==="boolean")state[id]=rand()>.5;
    else if(Array.isArray(options[0]))state[id]=options[Math.floor(rand()*options.length)][0];
    else{
      const [min,max,step]=options;
      const n=Math.round((max-min)/step);
      const index=i<2?i*n:Math.floor(rand()*(n+1));
      state[id]=Number((min+index*step).toFixed(5));
    }
  }
  run(state);
}
"""
    out = subprocess.run(["node", "-"], input=exercise, capture_output=True, check=True, text=True, timeout=15)
    cases = [json.loads(row) for row in out.stdout.splitlines()]
    assert len(cases) == 102 and cases[0]["s"] == demo()
    assert cases[0]["passed"] and not cases[1]["passed"]
    for case in cases:
        result = audit(case["s"])
        assert result["gate"] == gate and result["status"] != "INVALID_SPEC", result.get("violations")
        assert case["passed"] == result["passed"]
        assert case["checks"] == [[c["code"], c["passed"]] for c in result["checks"]]
        assert case["metrics"].keys() == result["metrics"].keys()
        for name, value in result["metrics"].items():
            assert case["metrics"][name] == pytest.approx(value, abs=1e-7), name
        if gate in ("G55", "G56", "G57"):
            assert case["status"] == result["status"]
            renderer = {"G55": render_accessibility_svg, "G56": render_staircase_svg, "G57": render_handover_punchlist_svg}
            assert case["site"] == renderer[gate](case["s"])
        if case["physical"] and (lab != "sheet_nesting" or result["passed"]):
            from archlux import render_cutlist_csv, render_quantity_csv, render_sanitary_csv
            from archlux import render_roof_stormwater_pv_csv, render_fire_egress_csv, render_structural_screening_csv
            render = {"G49": render_sanitary_csv, "G50": render_cutlist_csv, "G51": render_quantity_csv,
                      "G52": render_roof_stormwater_pv_csv, "G53": render_fire_egress_csv,
                      "G54": render_structural_screening_csv, "G55": render_accessibility_csv,
                      "G56": render_staircase_csv, "G57": render_handover_punchlist_csv}[gate]
            assert case["physical"] == render(case["s"])
        if case["nesting"]:
            from archlux import render_sheet_nesting_svg
            sheets, offcuts, svg = case["nesting"]
            assert sheets == result["sheets"] and offcuts == result["offcuts"]
            if svg:
                assert svg == render_sheet_nesting_svg(case["s"])
        if case["drawing"]:
            from archlux import audit_wetworks_svg, render_wetworks_svg
            assert audit_wetworks_svg(case["drawing"])["passed"]
            assert case["drawing"] == render_wetworks_svg(case["s"])
        if case["cad"]:
            assert audit_architectural_dxf(case["cad"]) == result
            if result["passed"]:
                assert case["cad"].replace("\r\n", "\n") == render_architectural_dxf(case["s"])
        if case["board"]:
            circuits, devices, currents, data = case["board"]
            assert devices == result["devices"]
            assert currents == pytest.approx(result["phase_currents_a"])
            exported = list(csv.DictReader(io.StringIO(data)))
            for actual, expected, record in zip(circuits, result["circuits"], exported, strict=True):
                assert actual.keys() == expected.keys()
                for field, value in expected.items():
                    assert actual[field] == (pytest.approx(value) if isinstance(value, float) else value)
                assert record["Circuit"] == expected["id"] and record["Phase"] == expected["phase"]
                assert record["Board_result"] == result["status"]
                assert float(record["Drop_pct"]) == pytest.approx(expected["drop_pct"], abs=.0005001)
        if case["daylight"]:
            cells, patches = case["daylight"]
            for actual, expected in zip(cells, result["grid"]["cells"], strict=True):
                assert actual == pytest.approx(expected, abs=1e-6)
            for actual, expected in zip(patches, result["patches"], strict=True):
                for prop in ("floor_mm", "workplane_mm"):
                    for p, q in zip(actual[prop], expected[prop], strict=True):
                        assert p == pytest.approx(q, abs=1e-6)
        if lab == "wardrobe":
            for (kind, part, angle), hit in zip(case["extras"], result["sweep"]["collisions"], strict=True):
                assert [kind, part] == [hit["kind"], hit["part"]]
                assert angle == pytest.approx(hit["angle_deg"], abs=1e-7)


def test_sheet_assets_have_one_source():
    s = demo_shop_sheet_spec()
    assert json.loads((DOCS / "examples/shop-sheet.json").read_text()) == s
    from archlux import render_wetworks_svg
    assert (DOCS / "wetworks.svg").read_text() == render_wetworks_svg(demo_wetworks_spec()) + "\n"
    assert (DOCS / "shop_sheet.svg").read_text() == render_shop_sheet_svg(s) + "\n"
    assert (DOCS / "shop_sheet.html").read_text() == render_shop_sheet_html(s) + "\n"
    from archlux import render_db_csv, render_db_svg
    examples = DOCS / "examples"
    assert (examples/"dxf-cad.dxf").read_text() == render_architectural_dxf(demo_dxf_spec())
    assert audit_architectural_dxf(examples/"dxf-cad.dxf")["passed"]
    spec = demo_electrical_db_spec()
    assert (examples/"db-panel.csv").read_text() == render_db_csv(spec).replace("\r\n", "\n")
    assert (examples/"db-panel.svg").read_text() == render_db_svg(spec)+"\n"


class _Assets(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {"src", "srcset", "poster", "data-src"} or (tag == "link" and key == "href" and
                                                              dict(attrs).get("rel") != "canonical"):
                assert value and not re.search(r"(?:^|\s)(?:https?:)?//", value, re.I), value


def test_public_html_assets_and_scripts_are_local():
    for path in DOCS.rglob("*.html"):
        html = path.read_text(encoding="utf-8")
        parser = _Assets()
        parser.feed(html)
        parser.close()
        assert not re.search(r"""(?:url\s*\(|@import|fetch\s*\()\s*["']?(?:https?:)?//""", html, re.I)
        assert '<meta name="viewport"' in html and "tabular-nums" in html, path.name
        assert "<main" in html and "<h1" in html and ":focus-visible" in html, path.name
        assert "user-scalable=no" not in html and "maximum-scale=1" not in html, path.name
        # Canonical metadata and links are navigation. SVG namespaces are identifiers.
        for js in re.findall(r"<script[^>]*>(.*?)</script>", html, re.S):
            assert not re.search(r"https?://", js.replace("http://www.w3.org/2000/svg", "")), path.name


def test_keyboard_alternatives_for_legacy_drawing_controls():
    swatch = (DOCS / "swatch_lab.html").read_text(encoding="utf-8")
    lightmix = (DOCS / "lightmix_lab.html").read_text(encoding="utf-8")
    mep = (DOCS / "mep_lab.html").read_text(encoding="utf-8")
    viewer = (DOCS / "viewer_demo.html").read_text(encoding="utf-8")
    for lab in (swatch, lightmix, mep):
        sliders = re.findall(r'<input (?=[^>]*type="range")(?=[^>]*id="([^"]+)")[^>]*>', lab)
        assert sliders
        for key in sliders:
            assert f'for="{key}"' in lab or key == "splitSlider" and 'aria-label="Raw and graded' in lab
    assert 'dz.addEventListener("keydown"' in swatch and 'canvas.addEventListener("keydown"' in swatch
    assert swatch.count('class="dl" data-dl=') == swatch.count('<button type="button" class="dl"') > 0
    assert 'id="glcanvas" tabindex="0"' in viewer and 'aria-controls="pane2d"' in viewer
    assert 'id="splitSlider"' in lightmix and '$("splitSlider").addEventListener("input"' in lightmix


def test_release_navigation_and_skill_mirror():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    site = (DOCS / "index.html").read_text(encoding="utf-8")
    guide = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert guide == (ROOT / "skills/archlux/SKILL.md").read_text(encoding="utf-8")
    for content in (site, readme, guide, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")):
        assert __version__ in content and all(f"G{n}" in content for n in range(35, 58))
    for page in [*(lab[0]+"_lab.html" for lab in LABS), "shop_sheet.html", "shop_sheet.svg", "studio_cockpit.html"]:
        assert f'href="{page}"' in site and page in readme


@pytest.mark.parametrize("lab,gate,demo,audit", LABS)
def test_cli_success_failure_and_file_alias_guard(lab, gate, demo, audit, tmp_path, capsys):
    plain = ("wetworks", "cctv_poe", "acoustics", "tropical_hvac", "dxf_cad", "db_panel", "daylight_glare",
             "sanitary_plumbing", "sheet_nesting", "quantity_takeoff", "roof_stormwater_pv", "fire_egress",
             "structural_screening", "accessibility", "staircase", "handover_punchlist")
    name = lab.replace("_", "-")+("" if lab in plain else "-qa")
    spec, out = tmp_path / "spec.json", tmp_path / "output" / "audit.json"
    assert main([name, "--demo", "--json", "--out-json", str(out)]) == 0
    saved = json.loads(out.read_text())
    assert saved == json.loads(capsys.readouterr().out)
    assert saved["gate"] == gate and saved["metrics"] == audit(demo())["metrics"]
    spec.write_text("{}")
    assert main([name, "--input", str(spec), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "INVALID_SPEC"
    assert main([name, "--input", str(spec), "--out-json", str(spec)]) == 1
    assert spec.read_text() == "{}"
    assert "distinct paths" in capsys.readouterr().err
    spec.write_text("[]")
    assert main([name, "--input", str(spec), "--json"]) == 1
    assert not json.loads(capsys.readouterr().err)["passed"]


def test_studio_benchmark_includes_all_four_gates_and_propagates_failures(tmp_path, capsys):
    complete = run_craft_suite_benchmark()
    assert complete["all_passed"] and complete["passed_count"] == 4
    assert [c["checks_run"][0][:3] for c in complete["checks"].values()] == ["G35", "G36", "G37", "G38"]
    s = demo_wardrobe_spec()
    s["toe_radius_mm"] = 45
    report = run_multi_scene_benchmark(width=160, height=90, include_ablation=False, craft_specs={"wardrobe": s})
    assert report["aggregate"]["g35_g38_passed"] == "3/4"
    assert report["with_craft_suite"] and not report["aggregate"]["all_passed"]
    assert "G36_WARDROBE_JOINERY_QA | FAIL" in format_benchmark_markdown(report)
    with pytest.raises(ValueError):
        run_craft_suite_benchmark({"unrecognized": {}})
    out = tmp_path / "summary.md"
    args = ["benchmark-studio", "--width", "160", "--height", "90", "--no-ablation",
            "--with-craft-suite", "--out-md", str(out)]
    status = main(args)
    summary = json.loads(capsys.readouterr().out)
    assert summary["g35_g38_passed"] == "4/4" and status == int(not summary["all_passed"])
    assert "G38_FOURVIEW_SHOP_SHEET | PASS" in out.read_text()


def test_landed_benchmark_propagates_failures_and_combines_with_earlier_checks(tmp_path, capsys):
    from archlux.studio_benchmark import run_landed_site_benchmark

    result = run_landed_site_benchmark()
    assert result["all_passed"] and result["passed_count"] == 4
    assert [c["checks_run"][0][:3] for c in result["checks"].values()] == ["G39", "G40", "G41", "G42"]
    with pytest.raises(ValueError):
        run_landed_site_benchmark({"unknown": {}})
    bad = demo_entrance_gate_spec()
    bad["gate"]["catalogue_mm"] = 4877
    report = run_multi_scene_benchmark(width=160, height=90, include_ablation=False, with_craft_suite=True,
                                       landed_specs={"entrance_gate": bad})
    assert report["aggregate"]["g39_g42_passed"] == "3/4" and report["aggregate"]["g35_g38_passed"] == "4/4"
    assert report["with_landed_suite"] and not report["aggregate"]["all_passed"]
    assert "G42_ENTRANCE_GATE_QA | FAIL" in format_benchmark_markdown(report)
    unapproved = demo_wetworks_spec()
    unapproved["walls"][0]["height_mm"] = None
    assert run_landed_site_benchmark({"wetworks": unapproved})["passed_count"] == 3
    out = tmp_path / "landed.md"
    status = main(["benchmark-studio", "--width", "160", "--height", "90", "--no-ablation",
                   "--with-craft-suite", "--with-landed-suite", "--out-md", str(out)])
    summary = json.loads(capsys.readouterr().out)
    assert status == 0 and summary["g35_g38_passed"] == summary["g39_g42_passed"] == "4/4"
    assert all(name in out.read_text() for name in ("G39_WETWORKS_TAKEOFF", "G41_CCTV_POE_LAYOUT"))


def test_design_benchmark_covers_drafting_scheduling_and_daylight(tmp_path, capsys):
    from archlux.studio_benchmark import run_design_suite_benchmark

    clean = run_design_suite_benchmark()
    assert clean["passed_count"] == 3 and clean["all_passed"]
    assert [v["checks_run"][0][:3] for v in clean["checks"].values()] == ["G46", "G47", "G48"]
    spec = demo_electrical_db_spec()
    spec["enclosure_ways"] = 36
    changed = run_multi_scene_benchmark(width=160, height=90, include_ablation=False,
                                        design_specs={"db_panel": spec})
    assert changed["with_design_suite"] and not changed["aggregate"]["all_passed"]
    assert changed["aggregate"]["g46_g48_passed"] == "2/3"
    assert "G47_ELECTRICAL_DB_SCHEDULE | FAIL" in format_benchmark_markdown(changed)
    with pytest.raises(ValueError):
        run_design_suite_benchmark({"unknown": {}})
    out = tmp_path / "design.md"
    rc = main(["benchmark-studio", "--width", "160", "--height", "90", "--no-ablation",
               "--with-design-suite", "--out-md", str(out)])
    summary = json.loads(capsys.readouterr().out)
    assert rc == int(not summary["all_passed"]) and summary["g46_g48_passed"] == "3/3"
    assert "G46_DXF_ARCHITECTURAL | PASS" in out.read_text()
