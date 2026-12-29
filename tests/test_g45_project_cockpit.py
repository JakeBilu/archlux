"""Cross-discipline geometry, score roll-up and offline cockpit parity."""

import json
import math
import re
import runpy
import shutil
import subprocess
import textwrap
from copy import deepcopy
from pathlib import Path

import pytest

from archlux import (
    PROJECT_PRESETS, __version__, audit_project, compile_project_audit, demo_project_manifest,
    lint_project_readiness, render_readiness_html,
)
from archlux.cli import main
from archlux.lint_gate import ArchLuxGateError, G45_PROJECT_READINESS
from archlux.project_cockpit import ENGINES, GATES

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"


def audit_room(room):
    return audit_project({"rooms": [room]})


def codes(report):
    return {v["code"] for v in report["violations"]}


def row(report, code):
    return next(line for line in report["matrix"] if line["gate"] == code)


@pytest.mark.parametrize("preset,status,spaces,passes,warns,holds,checks", [
    ("semi-d", "PASS", 6, 25, 0, 0, 668),
    ("commercial", "WARN", 6, 24, 1, 0, 655),
    ("homestay", "HOLD", 10, 22, 0, 3, 772),
])
def test_whole_project_score_uses_worst_room_per_gate(preset, status, spaces, passes, warns, holds, checks):
    s = demo_project_manifest(preset)
    before = deepcopy(s)
    r = audit_project(s)
    assert r == audit_project(s) and s == before
    assert r["project"] == PROJECT_PRESETS[preset] and r["version"] == __version__
    assert r["status"] == status and r["passed"] == (status != "HOLD")
    assert r["metrics"] == dict(room_count=spaces, gates_run=25, check_count=checks,
                                score_pct=100*(passes+warns/2)/25,
                                counts={"PASS": passes, "WARN": warns, "HOLD": holds, "NA": 0})
    assert [c["gate"] for c in r["matrix"]] == [f"G{i}" for i in range(33, 58)]
    assert len(r["checks"]) == sum(len(c["results"]) for c in r["matrix"])
    assert row(r, "G33")["results"][0]["evidence"] == ("2 tiles" if preset == "commercial" else "4 tiles")
    assert row(r, "G38")["results"][0]["evidence"] == "0 collisions"
    if status == "WARN":
        assert row(r, "G40")["status"] == "WARN" and len(r["warnings"]) == 1
    elif status == "HOLD":
        assert codes(r) == {"HOLD_TEMPLATE_REQUIRED", "PARTITION_PRIVACY", "HOOD_BEAM", "CASSETTE_COVE"}
        assert row(r, "G44")["results"][2]["room"] == "Bedroom 3"
        assert row(r, "G44")["results"][2]["status"] == "HOLD"
        assert row(r, "G45")["status"] == "HOLD" and r["violation_count"] == 4
    else:
        assert not r["violations"] and not r["warnings"]
    json.dumps(r, allow_nan=False)


def test_scope_excludes_omitted_disciplines_and_warn_counts_half():
    room = demo_project_manifest()["rooms"][3]
    room["gates"]["G35"]["threshold_mm"] = 20
    r = audit_room(room)
    assert r["project"] == "Measured project"
    assert r["status"] == "WARN" and r["passed"]
    assert r["metrics"]["score_pct"] == 50 and r["metrics"]["counts"]["NA"] == 24
    assert row(r, "G45")["status"] == "NA"
    assert render_readiness_html(r).count("Outside the declared scope") == 24
    room["gates"]["G35"]["threshold_mm"] = 15
    r = audit_room(room)
    assert not r["passed"] and r["metrics"]["score_pct"] == 0


def test_same_data_is_memoized_only_within_one_audit(monkeypatch):
    gate = ENGINES["G44"]
    calls = []

    def traced(spec):
        calls.append(spec)
        return gate(spec)

    monkeypatch.setitem(ENGINES, "G44", traced)
    part = demo_project_manifest()["rooms"][5]["gates"]["G44"]
    s = {"rooms": [{"kind": "bedroom", "gates": {"G44": deepcopy(part)}} for _ in range(12)]}
    assert audit_project(s)["passed"] and len(calls) == 1
    s["rooms"][4]["gates"]["G44"]["partition"]["door"]["drop_seal"] = False
    changed = audit_project(s)
    assert len(calls) == 3 and changed["violation_count"] == 1
    assert changed["violations"][0]["target"].startswith("R05 / G44")
    assert changed["rooms"][-1] == dict(id="R12", label="Bedroom 12")


def test_print_gate_runs_actual_mesh_and_shop_sheet_is_independent(tmp_path, monkeypatch):
    room = demo_project_manifest()["rooms"][0]
    monkeypatch.chdir(tmp_path)
    room["gates"]["G33"]["options"]["auto_tile"] = False
    r = audit_room(room)
    assert codes(r) == {"PRINTABILITY"} and row(r, "G38")["status"] == "PASS"
    room["gates"]["G33"]["options"]["printer"] = "fdm_256"
    r = audit_room(room)
    assert r["passed"] and row(r, "G33")["results"][0]["evidence"] == "2 tiles"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("x,expected", [
    (480, {"CASSETTE_COVE"}), (590, set()), (2050, set()), (2700, {"CASSETTE_FAN"}),
    (3600, {"CASSETTE_FAN", "SHARED_FAN_THROW"}), (6610, set()), (6611, {"CASSETTE_COVE"}),
])
def test_cassette_cove_strip_fan_disc_and_shared_throw(x, expected):
    room = demo_project_manifest()["rooms"][4]
    ac = room["gates"]["G43"]
    ac["unit"]["x_mm"] = ac["drain"]["route_mm"][0][0] = x
    r = audit_room(room)
    assert codes(r) == expected
    assert all(row(r, k)["status"] == "PASS" for k in ("G37", "G41", "G43"))
    evidence = {c["code"]: c for c in row(r, "G45")["results"][0]["measurements"]}
    assert evidence["CASSETTE_COVE"]["observed"] == min(x, 7200-x)-420-170
    gap = math.hypot(max(0, abs(x-3600)-420), 330)-720
    assert evidence["CASSETTE_FAN"]["observed"] == pytest.approx(gap, abs=1e-6)
    assert bool(evidence["SHARED_FAN_THROW"]["observed"]) == ("SHARED_FAN_THROW" in expected)


def test_shared_camera_strobe_and_room_origin_and_plenum_datums():
    room = demo_project_manifest()["rooms"][4]
    g = room["gates"]
    g["G41"]["cameras"][0]["z_mm"] = 2690
    r = audit_room(room)
    assert codes(r) == {"FAN_STROBE", "SHARED_FAN_STROBE"}
    assert row(r, "G41")["status"] == row(r, "G45")["status"] == "HOLD"
    g["G41"]["cameras"][0]["z_mm"] = 2150
    g["G43"]["unit"]["body_mm"] = 315
    g["G43"]["room"]["length_mm"] += 1
    r = audit_room(room)
    assert codes(r) == {"CASSETTE_DATUM", "CASSETTE_PLENUM", "CAMERA_DATUM"}
    assert row(r, "G37")["status"] == "PASS"
    assert row(r, "G43")["status"] == "PASS"


def test_room_mismatch_tolerance_and_independent_failure_reporting():
    room = demo_project_manifest()["rooms"][5]
    room["gates"]["G44"]["room"]["width_mm"] += .1
    assert audit_room(room)["passed"]
    room["gates"]["G44"]["room"]["width_mm"] += .01
    assert codes(audit_room(room)) == {"ROOM_ENVELOPE"}
    room["gates"]["G36"] = {}
    r = audit_room(room)
    assert codes(r) == {"INVALID_SPEC", "ROOM_ENVELOPE"}
    assert row(r, "G36")["status"] == "HOLD" and row(r, "G43")["status"] == "PASS"


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_hood_duct_touching_and_volumetric_intersection(axis):
    room = demo_project_manifest()["rooms"][2]
    duct = [0., 0., 0., 100., 100., 100.]
    beam = [10., 10., 10., 200., 200., 200.]
    room["coordination"] = {"hood_ducts_mm": [duct], "beams_mm": [beam]}
    beam[axis] = 100
    assert audit_room(room)["passed"]
    beam[axis] -= .1
    r = audit_room(room)
    assert codes(r) == {"HOOD_BEAM"} and row(r, "G34")["status"] == "PASS"
    measurements = row(r, "G45")["results"][0]["measurements"]
    assert measurements[0]["observed"] == pytest.approx(.1)
    room["coordination"]["hood_ducts_mm"].append([500, 500, 500, 550, 550, 550])
    room["coordination"]["beams_mm"].append([520, 530, 510, 720, 540, 560])
    r = audit_room(room)
    assert r["violation_count"] == 2
    assert row(r, "G45")["results"][0]["checks"] == 4


@pytest.mark.parametrize("context", [
    {"beams_mm": []}, {"beams_mm": [], "hood_ducts_mm": []},
    {"beams_mm": [[0, 1, 2]], "hood_ducts_mm": [[1, 2, 3, 4, 5, 6]]},
    {"beams_mm": [], "hood_ducts_mm": [[1, 2, 3, 4, 5, 3]]},
    {"beams_mm": [], "hood_ducts_mm": [[1, 2, 3, math.nan, 5, 6]]}, {"other": "unknown"},
])
def test_invalid_shared_geometry_cannot_pass(context):
    room = demo_project_manifest()["rooms"][2]
    room["coordination"] = context
    r = audit_room(room)
    assert row(r, "G45")["status"] == "HOLD" and codes(r) == {"INVALID_SPEC"}
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("gate", list(ENGINES))
def test_malformed_individual_gates_do_not_expose_input_or_inflate_passes(gate):
    r = audit_room({"kind": "site", "gates": {gate: {"unknown": "<marker>"}}})
    assert r["status"] == "HOLD" and row(r, gate)["status"] == "HOLD"
    assert "<marker>" not in json.dumps(r, allow_nan=False)
    assert "<marker>" not in render_readiness_html(r)


@pytest.mark.parametrize("manifest", [
    None, [], {}, {"rooms": []}, {"preset": "invalid", "rooms": [{}]}, {"rooms": [{}]},
    {"rooms": [{"kind": "kitchen", "gates": {}}]}, {"rooms": [{"kind": "studio", "gates": {"G45": {}}}]},
    {"rooms": [{"kind": "<marker>", "gates": {"G33": {}}}]},
    {"rooms": [{"kind": "studio", "name": "<marker>", "gates": {"G43": {}}}]},
    {"rooms": [{"kind": "bedroom", "gates": {"G43": {}}}]*101},
])
def test_invalid_manifest_fails_closed_without_printing_user_labels(manifest):
    r = audit_project(manifest)
    assert r["status"] == "INVALID_SPEC" and codes(r) == {"INVALID_SPEC"}
    assert r["matrix"] == [] and "<marker>" not in json.dumps(r)
    with pytest.raises(ValueError, match="complete project"):
        render_readiness_html(r)


def test_portable_reports_escape_content_and_reject_path_aliases(tmp_path):
    s = demo_project_manifest("homestay")
    out = tmp_path / "reports/result.json"
    page = out.with_suffix(".html")
    r = compile_project_audit(s, out_json=out, out_html=page)
    assert not r["passed"] and json.loads(out.read_text()) == r
    html = page.read_text()
    assert html == render_readiness_html(r)+"\n"
    assert html.count('<th scope="row">') == 25 and "88.0%" in html
    assert all(code in html for code in codes(r))
    assert "@page{size:A4" in html and "tabular-nums" in html and "NA means" in html
    assert not re.search(r"<script|https?://|@import|<link", html, re.I)
    r["project"] = '<script>marker</script>'
    r["matrix"][0]["results"][0]["evidence"] = "<sample>"
    safe = render_readiness_html(r)
    assert "<script" not in safe and "&lt;script&gt;" in safe and "&lt;sample&gt;" in safe
    with pytest.raises(ValueError, match="distinct"):
        compile_project_audit(s, out_html=page, out_json=page)
    assert page.read_text() == html
    with pytest.raises(ArchLuxGateError):
        lint_project_readiness(s)


@pytest.mark.parametrize("preset,rc", [("semi-d", 0), ("commercial", 0), ("homestay", 1)])
def test_cli_json_html_manifest_round_trip(preset, rc, tmp_path, capsys):
    dest = tmp_path / "report"
    out, page, source = [dest / p for p in ("audit.json", "audit.html", "project.json")]
    assert main(["audit-project", "--preset", preset, "--out-json", str(out), "--out-html", str(page),
                 "--out-manifest", str(source), "--json"]) == rc
    result = json.loads(capsys.readouterr().out)
    assert result == json.loads(out.read_text())
    assert result.pop("checks_run") == [G45_PROJECT_READINESS]
    assert json.loads(source.read_text()) == demo_project_manifest(preset)
    assert result == lint_project_readiness(source, strict=False).summary
    assert page.read_text() == render_readiness_html(result)+"\n"
    assert main(["audit-project", "--input", str(source)]) == rc
    text = capsys.readouterr().out
    assert "Readiness " in text and all(k in text for k in GATES)
    assert f'{result["metrics"]["score_pct"]:.1f}%' in text


def test_cli_manifest_guard_and_invalid_project(tmp_path, capsys):
    source = tmp_path / "data.json"
    page = tmp_path / "result.html"
    source.write_text("{}")
    args = ["audit-project", "--input", str(source)]
    assert main([*args, "--out-manifest", str(page)]) == 1
    assert "synthetic" in capsys.readouterr().err
    assert main([*args, "--out-html", str(source)]) == 1
    assert "distinct" in capsys.readouterr().err and source.read_text() == "{}"
    assert main([*args, "--out-html", str(page), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "INVALID_SPEC"
    assert not page.exists()
    assert main(["audit-project", "--demo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["project"] == PROJECT_PRESETS["semi-d"]


def test_cockpit_is_a_reproducible_offline_page_with_all_gate_links():
    page = (DOCS / "studio_cockpit.html").read_text(encoding="utf-8")
    builder = runpy.run_path(str(ROOT / "scripts/build_studio_cockpit.py"))
    assert page == builder["render_cockpit"]()
    assert not re.search(r"https?://|@import|<script[^>]*src=|<link\b|fetch\(", page, re.I)
    assert all(text in page for text in ("#FFFFFF", "tabular-nums", ":focus-visible", 'role="status"',
                                         'scope="col"', 'scope="row"', "aria-pressed", "overflow:auto"))
    assert all('id="'+key+'"' in page for key in ("exportJson", "exportHtml", "exportManifest", "cassette", "hood"))
    for slug, title in PROJECT_PRESETS.items():
        path = DOCS / "examples" / ("project-"+slug+".json")
        assert json.loads(path.read_text()) == demo_project_manifest(slug)
        assert title in page
    for gate, (_, lab) in GATES.items():
        assert gate in page and lab in page and (DOCS / lab.split("#")[0]).is_file()


def test_browser_downloads_equal_fresh_project_audits_including_conflicting_options():
    if not shutil.which("node"):
        pytest.skip("Node.js is needed to execute the inline model")
    page = (DOCS / "studio_cockpit.html").read_text(encoding="utf-8")
    base = re.search(r'<script type="application/json" id="example">(.*?)</script>', page, re.S)[1]
    model, ui = re.findall(r'<script id="(?:model|ui)">(.*?)</script>', page, re.S)
    subprocess.run(["node", "--check", "-"], input=ui, text=True, check=True, timeout=10)
    exercise = model+"\nconst data="+base+";\n"+"""
for(const [key,source] of Object.entries(data.presets)){
  const start=initialConfig(source);
  const emit=config=>{
    const {manifest,report}=readiness(data,key,config);
    console.log(JSON.stringify([key,manifest,report,reportHTML(data,report)]));
  };
  emit(start);
  const a=Object.fromEntries(source.controls.map(c=>[c.id,0]));
  emit({...a,cassette:2050,hood:2300});
  const b=Object.fromEntries(source.controls.map(c=>[c.id,c.options.length-1]));
  emit({...b,cassette:3600,hood:2680});
  emit({...a,cassette:590,hood:2370,rail:1,water:1,capacity:1});
  emit({...a,cassette:6610,hood:2380,camera:1});
  emit({...a,cassette:2050,hood:2300,entry:2,finish:2,closure:0});
  emit({...a,cassette:2050,hood:2300,entry:1,finish:1,closure:1});
  emit({...a,cassette:6780,hood:2820,printer:1,seal:1});
  emit({...b,cassette:2690,hood:2150,lip:0,camera:0,capacity:0});
}
"""
    output = subprocess.run(["node", "-"], input=exercise, text=True, check=True, capture_output=True, timeout=15)
    results = output.stdout.splitlines()
    assert len(results) == 9*len(PROJECT_PRESETS)
    for i, line in enumerate(results):
        key, manifest, report, html = json.loads(line)
        if i % 9 == 0:
            assert manifest == demo_project_manifest(key)
        if i % 9 == 1:
            assert report["status"] == "PASS" and report["metrics"]["score_pct"] == 100
        assert report == audit_project(manifest), (key, i)
        assert html == render_readiness_html(report)+"\n"


def test_pages_workflow_uses_pinned_actions_and_minimal_deployment_permissions():
    yaml = (ROOT / ".github/workflows/pages.yml").read_text()
    refs = re.findall(r"uses: actions/([a-z-]+)@([0-9a-f]{40}) # v([0-9]+)\.", yaml)
    assert {name for name, _, _ in refs} == {"checkout", "upload-pages-artifact", "github-script"}
    minimum = {"checkout": 7, "upload-pages-artifact": 5, "github-script": 9}
    assert all(int(version) >= minimum[name] for name, _, version in refs)
    build, deploy = yaml.split("  deploy:")
    assert "path: docs" in build and "contents: read" in build and ": write" not in build
    assert "persist-credentials: false" in build and "branches: [main]" in build
    assert "pages: write" in deploy and "id-token: write" in deploy and "needs: build" in deploy
    assert "steps.site.outputs.artifact_id" in build and "needs.build.outputs.artifact_id" in deploy
    assert "NODE_NO_WARNINGS" not in yaml and "NODE_OPTIONS" not in yaml
    assert "contents: write" not in yaml and "pull_request_target" not in yaml


def test_pages_api_deploys_the_checked_artifact_and_propagates_errors():
    if not shutil.which("node"):
        pytest.skip("Node.js is needed to exercise the Pages workflow")
    yaml = (ROOT / ".github/workflows/pages.yml").read_text()
    script = textwrap.dedent(yaml.split("script: |\n")[1])
    exercise = "const deploy=async ({github,core,context,process,Date,setTimeout})=>{\n"+script+"\n};\n"+"""
const assert=require("node:assert/strict");
async function run(states,artifact="37"){
  let time=0,requests=[],outputs={},cancelled=false;
  const core={info(){},getIDToken:async()=>"fixture",setOutput:(key,value)=>outputs[key]=value};
  const context={repo:{owner:"example",repo:"site"},sha:"revision"};
  const github={request:async(route,body)=>{
    requests.push(route);
    if(route.endsWith("/cancel")){cancelled=true;return;}
    if(route.startsWith("POST")){
      assert.equal(body.artifact_id,37);
      assert.equal(body.oidc_token,"fixture");
      assert.equal(body.pages_build_version,context.sha);
      return {data:{id:"review",page_url:"site"}};
    }
    assert.equal(body.deployment_id,"review");
    const status=states.shift()??"pending";
    if(typeof status==="number")throw Object.assign(Error("Request error"),{status});
    return {data:{status}};
  }};
  try{
    await deploy({github,core,context,process:{env:{ARTIFACT_ID:artifact}},
      Date:{now:()=>time},setTimeout:(done,delay)=>{time+=delay;done();}});
    return {requests,outputs,cancelled};
  }catch(e){return {requests,outputs,cancelled,error:e.message};}
}
(async()=>{
 const ok=await run([404,503,"pending","succeed"]);
 assert.deepEqual(ok.outputs,{page_url:"site"});
 assert.equal(ok.requests.length,5);
 assert.equal(ok.requests.filter(x=>x.startsWith("POST")).length,1);
 for(const failure of ["deployment_content_failed","deployment_cancelled","deployment_lost","deployment_failed",403]){
   const bad=await run([failure]);
   assert(bad.error&&!bad.outputs.page_url&&!bad.cancelled);
   assert.equal(bad.requests.length,2);
 }
 const expired=await run([]);
 assert(expired.cancelled&&expired.error.includes("timed out")&&!expired.outputs.page_url);
 const missing=await run([],"");
 assert(missing.error&&missing.requests.length===0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
    subprocess.run(["node", "-"], input=exercise, text=True, check=True, timeout=10)


def test_drafting_board_and_sunlight_issues_roll_up_independently():
    s = demo_project_manifest()
    site = s["rooms"][0]["gates"]
    site["G46"]["chains"][0]["overall_mm"] = 8999.9
    site["G47"]["enclosure_ways"] = 36
    s["rooms"][5]["gates"]["G48"]["windows"][0]["overhang_mm"] = 0
    r = audit_project(s)
    assert {"DIMENSION_CLOSURE", "SPARE_WAYS", "GLARE_HOTSPOT"} <= codes(r)
    assert all(row(r, key)["status"] == "HOLD" for key in ("G46", "G47", "G48"))
    assert row(r, "G45")["status"] == "PASS"
    assert r["status"] == "HOLD" and r["metrics"]["score_pct"] == 100*22/25
    assert all(name in render_readiness_html(r) for name in ("CAD drafting", "Electrical board", "Daylight and glare"))


def test_daylight_registered_against_the_shared_acoustic_or_thermal_envelope():
    room = demo_project_manifest()["rooms"][5]
    room["gates"]["G48"]["room"]["length_mm"] += 1
    for ref in ("G43", "G44"):
        r = audit_room(room)
        assert codes(r) == {"DAYLIGHT_ENVELOPE"}
        assert ref+" / G48" in r["violations"][0]["target"]
        room["gates"].pop(ref)
    assert row(audit_room(room), "G45")["status"] == "NA"
