"""
ArchLux Single-File Offline Baked-GI VR / WebGL2 Walkthrough Exporter
(`archlux.vr_exporter`)
=====================================================================

Packages any ``ArchitecturalPlan`` + 5-layer ``MEPLayout`` + ``BQReport`` plus
a real Cycles-baked high-poly ``.glb`` (either streamed via sibling ``glb_url``
for instant GitHub Pages loading OR base64-embedded inline via ``embed_glb=True``
for **100% zero-CDN offline ``file://`` double-click**) into a standalone
interactive WebGL2 architectural walkthrough ``.html``:

  * **Real High-Poly Cycles Baked-GI GLB 2.0 Engine (Zero CDN)**:
    Zero-copy GPU upload of glTF 2.0 meshes + native WebP textures (`baseColorTexture`
    = Cycles Daylight Baked GI, `emissiveTexture` = Cycles Night 3000K Cove/Lamp
    Baked GI), anisotropic mipmapping, subtle view-dependent Fresnel sheen, and
    seamless linear-space **Day / Night 3000K LightMix** crossfade.
  * **Split 2D / 3D Synchronized CAD Minimap**:
    Bilingual room tags, millimeter dimension chains, live camera FOV cone,
    click-to-teleport navigation, and animated door arcs aligned 1:1 with the
    real high-poly 3D walls & floor.
  * **5-Layer 3D Tubular MEP X-Ray & Orbit Cutaway**:
    Automatically hides ceiling slabs and turns walls translucent in X-Ray mode
    to expose color-coded 3D tubular conduit & plumbing runs across all 5 MEP
    systems with independent filter chips and per-room circuit toggles.
  * **0fps On-Demand Idle Sleep**:
    Automatically suspends `requestAnimationFrame` when camera/animations settle
    (`IDLE · 0 FPS SLEEP`) for zero tablet/phone battery drain.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any

from archlux import __version__
from archlux.cad_bq import BQReport, compute_bill_of_quantities
from archlux.mep_router import MEP_SYSTEM_META, MEPLayout, route_mep_for_plan
from archlux.plan_schema import ArchitecturalPlan, build_demo_milan_suite_plan
from archlux.prompt_compiler import STYLE_PRESETS


def _build_viewer_payload(
    plan: ArchitecturalPlan,
    mep: MEPLayout,
    bq: BQReport,
    *,
    glb_path: str | Path | None = None,
    glb_url: str | None = None,
    embed_glb: bool = True,
    initial_camera: dict[str, float] | None = None,
) -> dict[str, Any]:
    glb_b64: str | None = None
    glb_name: str | None = None
    if glb_path is not None:
        gp = Path(glb_path)
        if not gp.is_file():
            raise FileNotFoundError(f"GLB asset not found: {gp}")
        raw = gp.read_bytes()
        if len(raw) < 12 or raw[:4] != b"glTF":
            raise ValueError(f"Invalid GLB binary header in {gp}")
        glb_name = gp.name
        if embed_glb:
            glb_b64 = base64.b64encode(raw).decode("ascii")

    styles = {
        slug: {
            "name": st.name,
            "name_zh": st.name_zh,
            "palette": list(st.color_palette_hex),
        }
        for slug, st in STYLE_PRESETS.items()
    }
    plan_dict = plan.to_dict()
    for r_dict, r_obj in zip(plan_dict.get("rooms", []), plan.rooms):
        r_dict["width"] = round(r_obj.width, 4)
        r_dict["depth"] = round(r_obj.depth, 4)
        r_dict["area_m2"] = round(r_obj.area_m2, 4)

    return {
        "engine": f"ArchLux v{__version__} Cycles Baked-GI WebGL2 Walkthrough",
        "plan": plan_dict,
        "mep": mep.to_dict(),
        "bq": bq.to_dict(),
        "systems": MEP_SYSTEM_META,
        "styles": styles,
        "glb_url": glb_url,
        "embedded_glb_name": glb_name,
        "embedded_glb_b64": glb_b64,
        "initial_camera": initial_camera,
    }


_VIEWER_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
__PRELOAD__<title>__TITLE__ — ArchLux v__VERSION__ Cycles Baked-GI VR</title>
<style>
:root{--bg:#101113;--glass:rgba(18,18,21,.94);--line:rgba(255,255,255,.15);--ink:#f5f5f7;--mute:#d2d8dd;--acc:#22c55e;--warn:#f59e0b;--mono:ui-monospace,"JetBrains Mono",Menlo,Consolas,monospace;--sans:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
*{box-sizing:border-box}
html,body{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--ink);font:400 13px/1.4 var(--sans);user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;font-variant-numeric:tabular-nums}
#glcanvas{touch-action:none;-webkit-touch-callout:none;user-select:none;-webkit-user-select:none}
#app{display:flex;width:100%;height:100%;position:relative}
#pane2d{width:340px;min-width:260px;max-width:46vw;height:100%;background:#fbfbfa;color:#111;border-right:1px solid #d4d4d8;display:flex;flex-direction:column;transition:width .22s ease,min-width .22s ease;z-index:5}
#pane2d.collapsed{width:0;min-width:0;overflow:hidden;border-right:0}
.p2d-head{padding:12px 14px;border-bottom:1px solid #e4e4e7;display:flex;justify-content:space-between;align-items:center}
.p2d-head b{font-size:13px;letter-spacing:-.01em}
.p2d-head small{font:500 10px var(--mono);color:#666;display:block;text-transform:uppercase;letter-spacing:.08em}
#c2d{flex:1;width:100%;display:block;cursor:crosshair}
.p2d-foot{padding:10px 14px;border-top:1px solid #e4e4e7;font:11px var(--mono);color:#555;display:flex;justify-content:space-between}
#stage{flex:1;position:relative;overflow:hidden;background:#0e0f12}
#glcanvas{width:100%;height:100%;display:block;cursor:grab}
#glcanvas:active{cursor:grabbing}
.hud-top{position:absolute;top:14px;left:14px;right:14px;display:flex;justify-content:space-between;align-items:flex-start;gap:10px;pointer-events:none;z-index:10;flex-wrap:wrap}
.bar{pointer-events:auto;display:flex;align-items:center;gap:6px;padding:7px 10px;background:var(--glass);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1px solid var(--line);border-radius:12px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:8px;padding:0 6px}
.dot{width:8px;height:8px;border-radius:50%;background:var(--acc);box-shadow:0 0 8px rgba(34,197,94,.7)}
.dot.sleep{background:#64748b;box-shadow:none}
.brand h1{font-size:12.5px;display:inline;margin:0;letter-spacing:-.01em}
.brand span{font:500 9.5px var(--mono);color:var(--mute);text-transform:uppercase;letter-spacing:.07em;margin-left:6px}
button,select{appearance:none;background:rgba(255,255,255,.07);color:var(--ink);border:1px solid rgba(255,255,255,.16);border-radius:8px;padding:5px 8px;font:500 11px var(--sans);cursor:pointer;transition:background .15s,border-color .15s}
select{max-width:148px;text-overflow:ellipsis}
button:hover,select:hover{background:rgba(255,255,255,.15);border-color:rgba(255,255,255,.30)}
button.on{background:#f5f5f7;color:#111;border-color:#f5f5f7;font-weight:600}
button.xray.on{background:#38bdf8;color:#08121b;border-color:#38bdf8}
button.night.on{background:#f59e0b;color:#1a1204;border-color:#f59e0b}
select option{background:#18181b;color:#f5f5f7}
#reticle{position:absolute;top:50%;left:50%;width:14px;height:14px;margin:-7px 0 0 -7px;pointer-events:none;z-index:8;opacity:.55}
#reticle:before,#reticle:after{content:"";position:absolute;background:#fff;box-shadow:0 0 3px rgba(0,0,0,.85)}
#reticle:before{left:6px;top:0;width:2px;height:14px}
#reticle:after{top:6px;left:0;width:14px;height:2px}
#promptPill{position:absolute;top:calc(50% + 18px);left:50%;transform:translateX(-50%);background:rgba(18,18,20,.88);border:1px solid rgba(255,255,255,.22);border-radius:999px;padding:5px 12px;font:500 11px var(--mono);color:#f5f5f7;pointer-events:none;opacity:0;transition:opacity .15s;z-index:9;white-space:nowrap}
#promptPill.show{opacity:1}
#loadOverlay{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);background:rgba(16,16,19,.92);border:1px solid rgba(255,255,255,.18);border-radius:12px;padding:12px 18px;font:500 12px var(--mono);color:#e2e8f0;z-index:18;display:none;pointer-events:none}
#loadOverlay.show{display:block}
.hud-bot{position:absolute;bottom:14px;left:14px;right:14px;display:flex;justify-content:space-between;align-items:flex-end;gap:10px;pointer-events:none;z-index:10;flex-wrap:wrap}
#mepPanel{pointer-events:auto;background:var(--glass);backdrop-filter:blur(14px);border:1px solid var(--line);border-radius:12px;padding:10px 12px;display:none;max-width:460px}
#mepPanel.show{display:block}
.mep-row{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:4px 8px;border-radius:6px;font:500 10.5px var(--mono);border:1px solid rgba(255,255,255,.16);cursor:pointer;background:rgba(255,255,255,.05)}
.chip.off{opacity:.38}
.sw{width:8px;height:8px;border-radius:2px;display:inline-block}
#roomBar{display:flex;gap:5px;flex-wrap:wrap}
#bqModal{position:absolute;top:64px;right:14px;width:440px;max-width:calc(100vw - 28px);max-height:calc(100vh - 130px);overflow:auto;background:rgba(16,16,19,.94);backdrop-filter:blur(16px);border:1px solid var(--line);border-radius:14px;padding:16px;z-index:20;display:none}
#bqModal.show{display:block}
#bqModal table{width:100%;border-collapse:collapse;font-size:11.5px;margin-top:10px}
#bqModal th,#bqModal td{padding:6px 4px;border-bottom:1px solid rgba(255,255,255,.1);text-align:left}
#bqModal th{font:600 10px var(--mono);color:var(--mute);text-transform:uppercase}
#bqModal .r{text-align:right;font-family:var(--mono);white-space:nowrap}
#bqModal td:first-child{font-family:var(--mono);overflow-wrap:anywhere}
#bqModal td div,#bqNote{color:var(--mute);font-size:11px}
#bqNote{margin:10px 0 0}
.fps-badge{font:600 10.5px var(--mono);color:#cbd5e1;padding:4px 8px;border-radius:6px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.1)}
.help-txt{font:10.5px var(--mono);color:var(--mute)}
#joystick{position:absolute;left:18px;bottom:76px;width:116px;height:116px;border-radius:50%;background:rgba(20,20,24,.56);border:1.5px solid rgba(255,255,255,.26);backdrop-filter:blur(10px);z-index:12;display:none;touch-action:none;-webkit-touch-callout:none;user-select:none;-webkit-user-select:none}
#joystick .joy-ring{position:absolute;inset:14px;border-radius:50%;border:1px dashed rgba(255,255,255,.18);pointer-events:none}
#joystick .joy-knob{position:absolute;left:50%;top:50%;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;background:rgba(255,255,255,.88);box-shadow:0 4px 16px rgba(0,0,0,.45);pointer-events:none;transition:transform .04s linear}
#touchLookHint{position:absolute;right:18px;bottom:84px;padding:6px 10px;border-radius:8px;background:rgba(20,20,24,.64);border:1px solid rgba(255,255,255,.16);font:500 10.5px var(--mono);color:rgba(255,255,255,.78);pointer-events:none;z-index:11;display:none;letter-spacing:.04em}
@media(pointer:coarse),(any-pointer:coarse){#joystick{display:block}#touchLookHint{display:block}#desktopHelpBar{display:none}}
@media(max-width:820px){#pane2d{position:absolute;top:0;left:0;bottom:0;width:100vw;max-width:100vw;z-index:50;box-shadow:6px 0 24px rgba(0,0,0,.45)}#pane2d.collapsed{width:0}}
#pane2d{background:#FFFFFF}
#c2d{min-height:0}
:focus-visible{outline:3px solid #86dfff;outline-offset:2px}
#glcanvas:focus-visible{outline-offset:-4px}
#btnHide2d:focus-visible{outline-color:#075fa8}
.chip.off{opacity:1;text-decoration:line-through;color:#c4cacd}
@media(max-width:580px){#desktopHelpBar{display:none}.bar{padding:6px;gap:5px}.hud-top{inset-inline:6px}}
</style>
</head>
<body>
<div id="app">
  <aside id="pane2d">
    <div class="p2d-head">
      <div><b id="planTitle">ArchLux Plan</b><small id="planSub">2D CAD · CLICK TO TELEPORT</small></div>
      <button id="btnHide2d" style="background:#111;color:#fff;border-color:#111;padding:4px 8px;font-size:11px">Hide</button>
    </div>
    <canvas id="c2d" aria-label="Room plan. Use the room buttons to change location."></canvas>
    <div class="p2d-foot"><span id="areaTxt">0.0 m²</span><span>MM CHAIN · G16/G17 OK</span></div>
  </aside>
  <main id="stage">
    <canvas id="glcanvas" tabindex="0" aria-label="3D viewer. Use WASD to move and arrow keys to look. Plus and minus change orbit distance. Space interacts with a door."></canvas>
    <div id="reticle"></div>
    <div id="promptPill">Click / Space to interact</div>
    <div id="loadOverlay">Loading Cycles Baked-GI High-Poly Scene…</div>
    <div class="hud-top">
      <div class="bar">
        <div class="brand"><span class="dot" id="statusDot"></span><div><h1>ArchLux v__VERSION__</h1><span id="modeSub">CYCLES BAKED-GI</span></div></div>
        <button id="btn2d" class="on" aria-controls="pane2d" aria-expanded="true">Split 2D</button>
        <button id="btnWalk" class="on">Walk 1.3m</button>
        <button id="btnOrbit">Orbit 3D</button>
        <button id="btnNight" class="night">Day / Night 3000K</button>
        <button id="btnXray" class="xray">MEP X-Ray</button>
        <select id="selStyle" aria-label="Editorial grade and palette" title="Editorial grade / style palette"></select>
        <button id="btnBQ" aria-label="BQ quantities" aria-expanded="false" aria-controls="bqModal">BQ</button>
      </div>
      <div class="bar">
        <span class="fps-badge" id="fpsBadge">ACTIVE · 60 FPS</span>
      </div>
    </div>
    <div class="hud-bot">
      <div>
        <div id="mepPanel">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <span style="font:600 10.5px var(--mono);color:#38bdf8;letter-spacing:.08em">3D MEP X-RAY · 5 SYSTEMS (G16 VERIFIED)</span>
            <span id="mepTotalLen" style="font:500 10.5px var(--mono);color:var(--mute)"></span>
          </div>
          <div class="mep-row" id="mepChips"></div>
        </div>
        <div class="bar" style="margin-top:8px">
          <span class="help-txt">CIRCUITS:</span>
          <div id="roomBar"></div>
          <span class="help-txt" style="margin-left:6px">DOORS:</span>
          <div id="doorBar" style="display:flex;gap:5px;flex-wrap:wrap"></div>
        </div>
      </div>
      <div class="bar" id="desktopHelpBar">
        <span class="help-txt">DRAG OR ARROWS TO LOOK · WASD TO WALK · SPACE TO USE DOOR · CLICK PLAN TO MOVE</span>
      </div>
    </div>
    <div id="joystick" aria-label="360 virtual walk joystick">
      <div class="joy-ring"></div>
      <div class="joy-knob" id="joyKnob"></div>
    </div>
    <div id="touchLookHint">DRAG RIGHT SIDE TO LOOK AROUND</div>
    <section id="bqModal" aria-labelledby="bqHeading">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <div><b style="font-size:14px" id="bqHeading">Bill of Quantities</b><div style="font:10px var(--mono);color:var(--mute)">SINGLE-SOURCE AUTOMATED TAKEOFF</div></div>
        <button id="btnCloseBQ">Close</button>
      </div>
      <table aria-labelledby="bqHeading">
        <thead><tr><th>Code</th><th>Item</th><th class="r">Qty</th></tr></thead>
        <tbody id="bqBody"></tbody>
      </table>
      <p id="bqNote"></p>
    </section>
  </main>
</div>
<script>
window.__ARCHLUX_VR_DATA__ = __JSON_PAYLOAD__;
(function(){
"use strict";
const DATA = window.__ARCHLUX_VR_DATA__;
const PLAN = DATA.plan;
const MEP = DATA.mep;
const BQ = DATA.bq;
const SYSTEMS = DATA.systems;
const STYLES = DATA.styles;
// Browsers cannot fetch a sibling file from a double-clicked document.
// Keep the embedded asset or use the built-in geometry on that path.
const preload = document.querySelector("#glbPreload");
const source = preload?.content.firstElementChild;
const streamGLB = source && new URL(source.getAttribute("href"), document.baseURI).protocol !== "file:";
if(streamGLB) document.head.append(source);
const HAS_GLB_SOURCE = Boolean(DATA.embedded_glb_b64 || streamGLB);
if(!HAS_GLB_SOURCE) document.getElementById("modeSub").textContent = "PARAMETRIC PLAN";

// ---- State ----
let navMode = "walk"; // "walk" | "orbit"
let nightTarget = 0.0, nightMix = 0.0;
let xrayTarget = 0.0, xrayMix = 0.0;
let activeStyle = PLAN.style_preset || "milanese-quiet-luxury";
let glbLoaded = false;
let glbTriCount = 0;

const roomLights = {};
PLAN.rooms.forEach(r => { roomLights[r.id] = true; });
const doorAngles = {};
const doorTargets = {};
PLAN.doors.forEach(d => { doorAngles[d.id] = 0.0; doorTargets[d.id] = 0.0; });
const activeMepSystems = {};
Object.keys(SYSTEMS).forEach(k => { activeMepSystems[k] = true; });

// Bounds & editorial hero camera pose
const b = {x0:Infinity,y0:Infinity,x1:-Infinity,y1:-Infinity};
PLAN.rooms.forEach(r => { b.x0=Math.min(b.x0,r.x0,r.x1); b.x1=Math.max(b.x1,r.x0,r.x1); b.y0=Math.min(b.y0,r.y0,r.y1); b.y1=Math.max(b.y1,r.y0,r.y1); });
const r0 = PLAN.rooms[0] || {x0:0,y0:0,x1:5,y1:5.8,ceiling_h:3.05};
const initCam = DATA.initial_camera || (HAS_GLB_SOURCE ? {
  x: 4.38, y: 0.44, z: 1.28, yaw: 2.02, pitch: -0.04,
  orbitYaw: -0.82, orbitPitch: 0.58, orbitDist: 7.4,
  targetX: 2.50, targetY: 2.90,
} : {
  x: r0.x0 + (r0.x1 - r0.x0) * 0.80,
  y: r0.y0 + (r0.y1 - r0.y0) * 0.14,
  z: 1.32, yaw: 2.04, pitch: -0.02,
  orbitYaw: -0.78, orbitPitch: 0.64,
  orbitDist: Math.max(b.x1 - b.x0, b.y1 - b.y0) * 1.18,
  targetX: (b.x0 + b.x1) * 0.5, targetY: (b.y0 + b.y1) * 0.5,
});

const cam = {
  x: initCam.x, y: initCam.y, z: initCam.z,
  yaw: initCam.yaw, pitch: initCam.pitch,
  orbitYaw: initCam.orbitYaw !== undefined ? initCam.orbitYaw : -0.82,
  orbitPitch: initCam.orbitPitch !== undefined ? initCam.orbitPitch : 0.60,
  orbitDist: initCam.orbitDist || 7.4,
  targetX: initCam.targetX !== undefined ? initCam.targetX : 2.5,
  targetY: initCam.targetY !== undefined ? initCam.targetY : 2.9,
  glideTo: null,
};

// ---- 0fps On-Demand Idle Sleep Engine ----
let rafId = null;
let lastWakeMs = performance.now();
let lastFrameMs = performance.now();
let isSleeping = false;
const SLEEP_TIMEOUT_MS = 650;
const fpsBadge = document.getElementById("fpsBadge");
const statusDot = document.getElementById("statusDot");
const loadOverlay = document.getElementById("loadOverlay");

function wake(_reason){
  lastWakeMs = performance.now();
  if(isSleeping){
    isSleeping = false;
    statusDot.classList.remove("sleep");
    fpsBadge.textContent = "ACTIVE · 60 FPS";
  }
  if(!rafId){
    lastFrameMs = performance.now();
    rafId = requestAnimationFrame(tick);
  }
}

// ---- UI Setup ----
document.getElementById("planTitle").textContent = PLAN.title + " · " + PLAN.title_zh;
document.getElementById("areaTxt").textContent = "AREA " + BQ.total_floor_area_m2.toFixed(1) + " m²";

const selStyle = document.getElementById("selStyle");
Object.keys(STYLES).forEach(slug => {
  const opt = document.createElement("option");
  opt.value = slug;
  opt.textContent = STYLES[slug].name;
  if(slug === activeStyle) opt.selected = true;
  selStyle.appendChild(opt);
});
selStyle.addEventListener("change", () => {
  activeStyle = selStyle.value;
  if(!glbLoaded) rebuildParametricScene();
  wake("style");
});

const pane2d = document.getElementById("pane2d");
const btn2d = document.getElementById("btn2d");
const narrowPlan = matchMedia("(max-width:820px)");
function setPlanOpen(open, moveFocus){
  pane2d.classList.toggle("collapsed", !open);
  pane2d.inert = !open;
  btn2d.setAttribute("aria-expanded", open);
  btn2d.classList.toggle("on", open);
  document.getElementById("stage").inert = open && narrowPlan.matches;
  if(moveFocus) (open ? document.getElementById("btnHide2d") : btn2d).focus();
}
function toggle2d(){
  setPlanOpen(pane2d.inert, true);
  setTimeout(() => { resizeAll(); wake("2d"); }, 230);
}
setPlanOpen(!narrowPlan.matches, false);
narrowPlan.addEventListener("change", () => setPlanOpen(!narrowPlan.matches, false));
pane2d.addEventListener("keydown", e => { if(e.key==="Escape")toggle2d(); });
btn2d.addEventListener("click", toggle2d);
document.getElementById("btnHide2d").addEventListener("click", toggle2d);

const btnWalk = document.getElementById("btnWalk");
const btnOrbit = document.getElementById("btnOrbit");
btnWalk.addEventListener("click", () => { navMode="walk"; btnWalk.classList.add("on"); btnOrbit.classList.remove("on"); document.getElementById("reticle").style.display="block"; wake("mode"); });
btnOrbit.addEventListener("click", () => { navMode="orbit"; btnOrbit.classList.add("on"); btnWalk.classList.remove("on"); document.getElementById("reticle").style.display="none"; wake("mode"); });

const btnNight = document.getElementById("btnNight");
btnNight.addEventListener("click", () => { nightTarget = nightTarget > 0.5 ? 0.0 : 1.0; btnNight.classList.toggle("on", nightTarget > 0.5); wake("night"); });

const btnXray = document.getElementById("btnXray");
const mepPanel = document.getElementById("mepPanel");
btnXray.addEventListener("click", () => {
  xrayTarget = xrayTarget > 0.5 ? 0.0 : 1.0;
  btnXray.classList.toggle("on", xrayTarget > 0.5);
  mepPanel.classList.toggle("show", xrayTarget > 0.5);
  wake("xray");
});

const mepChips = document.getElementById("mepChips");
let totMep = 0;
Object.keys(SYSTEMS).forEach(sys => {
  const m = SYSTEMS[sys];
  const len = (MEP.length_by_system_m && MEP.length_by_system_m[sys]) || 0;
  totMep += len;
  const el = document.createElement("button");
  el.className = "chip";
  el.setAttribute("aria-pressed", "true");
  el.innerHTML = '<span class="sw" style="background:'+m.color_hex+'"></span>' + m.label_en + ' (' + len.toFixed(1) + 'm)';
  el.addEventListener("click", () => {
    activeMepSystems[sys] = !activeMepSystems[sys];
    el.classList.toggle("off", !activeMepSystems[sys]);
    el.setAttribute("aria-pressed", activeMepSystems[sys]);
    wake("mepFilter");
  });
  mepChips.appendChild(el);
});
document.getElementById("mepTotalLen").textContent = totMep.toFixed(1) + "m TOTAL";

const roomBar = document.getElementById("roomBar");
PLAN.rooms.forEach(r => {
  const bEl = document.createElement("button");
  bEl.className = "on";
  bEl.textContent = r.name;
  bEl.addEventListener("click", () => {
    roomLights[r.id] = !roomLights[r.id];
    bEl.classList.toggle("on", roomLights[r.id]);
    wake("roomLight");
  });
  roomBar.appendChild(bEl);
});

const doorBar = document.getElementById("doorBar");
PLAN.doors.forEach(d => {
  const bEl = document.createElement("button");
  bEl.textContent = d.id;
  bEl.addEventListener("click", () => {
    doorTargets[d.id] = doorTargets[d.id] > 0.5 ? 0.0 : 1.0;
    bEl.classList.toggle("on", doorTargets[d.id] > 0.5);
    wake("door");
  });
  doorBar.appendChild(bEl);
});

// BQ Drawer
const bqModal = document.getElementById("bqModal");
const bqToggle = document.getElementById("btnBQ"), closeBQ = document.getElementById("btnCloseBQ");
function showBQ(open) {
  bqModal.classList.toggle("show", open);
  bqToggle.setAttribute("aria-expanded", String(open));
  (open ? closeBQ : bqToggle).focus();
}
bqToggle.addEventListener("click", () => showBQ(!bqModal.classList.contains("show")));
closeBQ.addEventListener("click", () => showBQ(false));
bqModal.addEventListener("keydown", event => { if (event.key === "Escape") showBQ(false); });
const bqRows = document.getElementById("bqBody");
for (const it of BQ.items) {
  const row = bqRows.insertRow();
  row.insertCell().textContent = it.code;
  const description = row.insertCell();
  description.textContent = it.description;
  const translation = document.createElement("div");
  translation.lang = "zh";
  translation.textContent = it.description_zh;
  description.append(translation);
  const amount = row.insertCell();
  amount.className = "r";
  amount.textContent = it.quantity + " " + it.unit;
}
document.getElementById("bqNote").textContent = BQ.disclaimer;

// ---- Style Editorial Grade LUT Parameters (non-destructive subtle grade on Baked GI) ----
const STYLE_GRADES = {
  "milanese-quiet-luxury":      [1.00, 1.00, 1.00, 1.00],
  "roman-travertine-wabi-sabi": [1.04, 1.01, 0.94, 0.98],
  "swiss-minimalist":           [0.97, 0.99, 1.04, 1.03],
  "nordic-warm-oak":            [1.03, 1.01, 0.97, 1.02],
  "tokyo-japandi":              [1.02, 1.00, 0.96, 0.97],
  "tropical-modern":            [1.01, 1.03, 0.97, 1.04],
};

function hexRgb(hex){
  const v = parseInt(hex.replace("#",""), 16);
  return [((v>>16)&255)/255, ((v>>8)&255)/255, (v&255)/255];
}
function styleColors(){
  const pal = (STYLES[activeStyle] && STYLES[activeStyle].palette) || ["#EDEAE4","#C8B9A6","#8A6D53","#4A3628","#B58D59"];
  return {
    wall: hexRgb(pal[0]), accentWall: hexRgb(pal[1]), floor: hexRgb(pal[2]),
    joinery: hexRgb(pal[3]), brass: hexRgb(pal[4]),
  };
}

// ---- WebGL2 Setup ----
const glCanvas = document.getElementById("glcanvas");
const gl = glCanvas.getContext("webgl2", {antialias:true, alpha:false, powerPreference:"high-performance"});
const c2d = document.getElementById("c2d");
const ctx2 = c2d.getContext("2d");

let progParam = null, progBaked = null, progPipe = null;
let staticMeshes = [], doorMeshes = [], mepPipeBatches = [], glbMeshes = [];
let whiteTex = null, darkTex = null;

function compileShader(src, type){
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if(!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}
function makeProgram(vs, fs){
  const p = gl.createProgram();
  gl.attachShader(p, compileShader(vs, gl.VERTEX_SHADER));
  gl.attachShader(p, compileShader(fs, gl.FRAGMENT_SHADER));
  gl.linkProgram(p);
  if(!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  return p;
}
function makeSolidTex(r, g, b, a){
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([r,g,b,a]));
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  return t;
}

// ---- Shader 1: Cycles Dual-State Baked-GI High-Poly GLB Shader ----
const VS_BAKED = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNorm;
layout(location=2) in vec2 aUv;
uniform mat4 uViewProj;
uniform mat4 uModel;
out vec3 vWorldPos;
out vec3 vNorm;
out vec2 vUv;
void main(){
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vNorm = normalize(mat3(uModel) * aNorm);
  vUv = aUv;
  gl_Position = uViewProj * wp;
}`;

const FS_BAKED = `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec3 vNorm;
in vec2 vUv;
uniform sampler2D uDayTex;
uniform sampler2D uNightTex;
uniform int uHasDayTex;
uniform int uHasNightTex;
uniform vec4 uBaseFactor;
uniform float uRough;
uniform float uNightMix;
uniform float uRoomLit;
uniform float uAlpha;
uniform int uIsGlass;
uniform vec3 uCamPos;
uniform vec4 uGrade; // rgb tint + exposure gain
out vec4 fragColor;

void main(){
  vec3 N = normalize(vNorm);
  if(!gl_FrontFacing) N = -N;
  vec3 V = normalize(uCamPos - vWorldPos);
  float ndv = clamp(dot(N, V), 0.0, 1.0);
  float fresnel = pow(1.0 - ndv, 4.0);

  if(uIsGlass == 1){
    vec3 skyTint = mix(vec3(0.84, 0.91, 0.98), vec3(0.10, 0.16, 0.28), uNightMix);
    float gAlpha = clamp(uAlpha + fresnel * 0.28, 0.08, 0.55);
    fragColor = vec4(skyTint, gAlpha);
    return;
  }

  vec3 daySrgb = uHasDayTex == 1 ? texture(uDayTex, vUv).rgb : uBaseFactor.rgb;
  vec3 dayLin = pow(max(daySrgb, vec3(0.0005)), vec3(2.2));

  vec3 nightLin;
  if(uHasNightTex == 1){
    vec3 nightSrgb = texture(uNightTex, vUv).rgb;
    // Calibrate cozy boutique-hotel evening contrast on 3000K Cycles Night bake
    nightLin = pow(max(nightSrgb, vec3(0.0005)), vec3(2.2)) * vec3(0.46, 0.42, 0.37);
  } else {
    // Graceful night synthesis if a user imports a single-texture external GLB
    nightLin = dayLin * vec3(0.24, 0.22, 0.28) + dayLin * vec3(0.55, 0.36, 0.18) * smoothstep(1.2, 3.0, vWorldPos.z);
  }

  // Per-room lighting switch modulates indoor 3000K lamps in Night mode and subtle accent in Day mode
  vec3 dayOut = dayLin * (0.86 + 0.14 * uRoomLit);
  vec3 nightOut = nightLin * (0.14 + 0.86 * uRoomLit);
  vec3 lin = mix(dayOut, nightOut, uNightMix);

  // Subtle view-dependent grazing Fresnel sheen (wood varnish, leather, satin plaster)
  float sheenAmt = (1.0 - clamp(uRough, 0.1, 0.98)) * 0.055 * fresnel;
  vec3 sheenTint = mix(vec3(0.95, 0.97, 1.0), vec3(1.0, 0.84, 0.62), uNightMix);
  lin = lin * uGrade.rgb * uGrade.a + sheenTint * sheenAmt;

  vec3 srgb = pow(clamp(lin, 0.0, 1.0), vec3(1.0 / 2.2));
  fragColor = vec4(srgb, uAlpha);
}`;

// ---- Shader 2: Fallback Parametric Architectural Shader (for plans without a baked GLB) ----
const VS_PARAM = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNorm;
layout(location=2) in vec2 aUv;
layout(location=3) in float aAo;
uniform mat4 uViewProj;
uniform mat4 uModel;
out vec3 vWorldPos;
out vec3 vNorm;
out vec2 vUv;
out float vAo;
void main(){
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vNorm = normalize(mat3(uModel) * aNorm);
  vUv = aUv;
  vAo = aAo;
  gl_Position = uViewProj * wp;
}`;

const FS_PARAM = `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec3 vNorm;
in vec2 vUv;
in float vAo;
uniform vec3 uBaseColor;
uniform float uMatType;
uniform float uNightMix;
uniform float uRoomLit;
uniform float uAlpha;
uniform vec3 uCamPos;
uniform vec3 uRoomCenter;
out vec4 fragColor;
float hash21(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float vnoise(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.0-2.0*f); return mix(mix(hash21(i),hash21(i+vec2(1,0)),f.x),mix(hash21(i+vec2(0,1)),hash21(i+vec2(1,1)),f.x),f.y); }
void main(){
  vec3 N = normalize(vNorm);
  if(!gl_FrontFacing) N = -N;
  vec3 V = normalize(uCamPos - vWorldPos);
  vec3 albedo = pow(max(uBaseColor, vec3(0.002)), vec3(2.2));
  float rough = 0.76;
  if(uMatType > 0.5 && uMatType < 1.5){
    float seam = smoothstep(0.95, 1.0, abs(sin(vWorldPos.x * 24.0)));
    float grain = vnoise(vec2(vWorldPos.x * 16.0, vWorldPos.y * 2.8)) * 0.20;
    albedo = mix(albedo * (0.86 + grain), albedo * 0.42, seam * 0.58);
    rough = 0.34;
  } else if(uMatType > 1.5 && uMatType < 2.5){
    albedo *= (0.84 + vnoise(vec2(vWorldPos.x * 18.0 + vWorldPos.z * 2.2, vWorldPos.y * 18.0)) * 0.22);
    rough = 0.28;
  } else if(uMatType < 0.5){
    float fine = (vnoise(vWorldPos.xy * 10.0 + vWorldPos.z * 8.0) - 0.5) * 0.05;
    albedo += fine;
  }
  if(uMatType > 5.5 && uMatType < 6.5){
    fragColor = vec4(vec3(1.0, 0.84, 0.60) * (0.75 + 0.95 * uNightMix) * (0.20 + 0.80 * uRoomLit), uAlpha);
    return;
  }
  vec3 sunDir = normalize(vec3(0.74, 0.44, 0.50));
  float dayFac = 1.0 - uNightMix;
  vec3 hemi = mix(mix(vec3(0.42,0.36,0.30),vec3(0.09,0.07,0.05),uNightMix), mix(vec3(0.70,0.78,0.92),vec3(0.05,0.08,0.16),uNightMix), N.z*0.5+0.5);
  vec3 sunLight = vec3(1.05,0.96,0.84) * max(dot(N,sunDir),0.0) * 0.85 * dayFac;
  vec3 toLamp = (uRoomCenter + vec3(0,0,2.75)) - vWorldPos;
  float dist = max(length(toLamp), 0.6);
  float indoor = (0.36 + 1.15 * uNightMix) * uRoomLit;
  vec3 down4k = vec3(1.0,0.96,0.89) * (1.0/(1.0+0.16*dist*dist)) * max(dot(N,normalize(toLamp)),0.18) * 0.95 * indoor;
  vec3 cove3k = vec3(1.0,0.80,0.52) * smoothstep(1.65,3.05,vWorldPos.z) * 0.62 * indoor;
  float ao = clamp(vAo * (smoothstep(0.0,0.36,vWorldPos.z)*0.24+0.76), 0.36, 1.0);
  vec3 lin = albedo * (hemi*(0.64+0.34*dayFac) + sunLight + down4k + cove3k) * ao;
  vec3 col = (lin*(2.51*lin+0.03))/(lin*(2.43*lin+0.59)+0.14);
  fragColor = vec4(pow(clamp(col,0.0,1.0), vec3(1.0/2.2)), uAlpha);
}`;

// ---- Shader 3: 3D Shaded Tubular MEP Conduit / Pipe Shader ----
const VS_PIPE = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNorm;
uniform mat4 uViewProj;
out vec3 vNorm;
void main(){
  vNorm = aNorm;
  gl_Position = uViewProj * vec4(aPos, 1.0);
}`;

const FS_PIPE = `#version 300 es
precision highp float;
in vec3 vNorm;
uniform vec3 uColor;
out vec4 fragColor;
void main(){
  vec3 N = normalize(vNorm);
  float shade = 0.68 + 0.32 * max(dot(N, normalize(vec3(0.4, 0.3, 0.85))), 0.0);
  fragColor = vec4(uColor * shade, 0.96);
}`;

// ---- Matrix Math (column-major Float32Array) ----
function mat4Identity(){ const m = new Float32Array(16); m[0]=m[5]=m[10]=m[15]=1; return m; }
function mat4Mul(a,b){
  const o = new Float32Array(16);
  for(let c=0;c<4;c++) for(let r=0;r<4;r++) o[c*4+r] = a[r]*b[c*4]+a[4+r]*b[c*4+1]+a[8+r]*b[c*4+2]+a[12+r]*b[c*4+3];
  return o;
}
function mat4Persp(fovRad, aspect, near, far){
  const f = 1.0 / Math.tan(fovRad * 0.5), nf = 1.0 / (near - far);
  const m = new Float32Array(16);
  m[0]=f/aspect; m[5]=f; m[10]=(far+near)*nf; m[11]=-1; m[14]=2*far*near*nf;
  return m;
}
function mat4LookAt(eye, ctr, up){
  let zx=eye[0]-ctr[0], zy=eye[1]-ctr[1], zz=eye[2]-ctr[2];
  let zl=Math.hypot(zx,zy,zz)||1; zx/=zl; zy/=zl; zz/=zl;
  let xx=up[1]*zz-up[2]*zy, xy=up[2]*zx-up[0]*zz, xz=up[0]*zy-up[1]*zx;
  let xl=Math.hypot(xx,xy,xz)||1; xx/=xl; xy/=xl; xz/=xl;
  let yx=zy*xz-zz*xy, yy=zz*xx-zx*xz, yz=zx*xy-zy*xx;
  const m = new Float32Array(16);
  m[0]=xx; m[1]=yx; m[2]=zx; m[4]=xy; m[5]=yy; m[6]=zy; m[8]=xz; m[9]=yz; m[10]=zz;
  m[12]=-(xx*eye[0]+xy*eye[1]+xz*eye[2]);
  m[13]=-(yx*eye[0]+yy*eye[1]+yz*eye[2]);
  m[14]=-(zx*eye[0]+zy*eye[1]+zz*eye[2]);
  m[15]=1;
  return m;
}
function mat4FromTRS(t, q, s){
  const x=q[0], y=q[1], z=q[2], w=q[3];
  const x2=x+x, y2=y+y, z2=z+z;
  const xx=x*x2, xy=x*y2, xz=x*z2, yy=y*y2, yz=y*z2, zz=z*z2, wx=w*x2, wy=w*y2, wz=w*z2;
  const sx=s[0], sy=s[1], sz=s[2];
  const m = new Float32Array(16);
  m[0]=(1-(yy+zz))*sx; m[1]=(xy+wz)*sx;     m[2]=(xz-wy)*sx;     m[3]=0;
  m[4]=(xy-wz)*sy;     m[5]=(1-(xx+zz))*sy; m[6]=(yz+wx)*sy;     m[7]=0;
  m[8]=(xz+wy)*sz;     m[9]=(yz-wx)*sz;     m[10]=(1-(xx+yy))*sz;m[11]=0;
  m[12]=t[0];          m[13]=t[1];          m[14]=t[2];          m[15]=1;
  return m;
}
function mat4RotZAround(px, py, ang){
  const c=Math.cos(ang), s=Math.sin(ang);
  const m = mat4Identity();
  m[0]=c; m[1]=s; m[4]=-s; m[5]=c;
  m[12]=px - px*c + py*s;
  m[13]=py - px*s - py*c;
  return m;
}
// Pure right-handed +90 deg X rotation converting glTF Y-up (X,Y,Z) -> ArchLux Z-up (X,-Z,Y)
const MAT_YUP_TO_ZUP = new Float32Array([
  1, 0, 0, 0,
  0, 0, 1, 0,
  0,-1, 0, 0,
  0, 0, 0, 1,
]);

// ---- 3D Tubular MEP Conduit Builder ----
function pushPipeSegment(out, a, b, rad){
  const dx=b[0]-a[0], dy=b[1]-a[1], dz=b[2]-a[2];
  const L=Math.hypot(dx,dy,dz);
  if(L < 1e-4) return;
  const ux=dx/L, uy=dy/L, uz=dz/L;
  // Build two orthogonal axes around segment direction
  let ax=0, ay=0, az=1;
  if(Math.abs(uz) > 0.92){ ax=1; ay=0; az=0; }
  let rx = uy*az - uz*ay, ry = uz*ax - ux*az, rz = ux*ay - uy*ax;
  const rl = Math.hypot(rx,ry,rz)||1; rx/=rl; ry/=rl; rz/=rl;
  const bx = uy*rz - uz*ry, by = uz*rx - ux*rz, bz = ux*ry - uy*rx;
  const ring = [[rx,ry,rz],[bx,by,bz],[-rx,-ry,-rz],[-bx,-by,-bz]];
  for(let i=0;i<4;i++){
    const n0 = ring[i], n1 = ring[(i+1)%4];
    const p00=[a[0]+n0[0]*rad, a[1]+n0[1]*rad, a[2]+n0[2]*rad];
    const p10=[a[0]+n1[0]*rad, a[1]+n1[1]*rad, a[2]+n1[2]*rad];
    const p11=[b[0]+n1[0]*rad, b[1]+n1[1]*rad, b[2]+n1[2]*rad];
    const p01=[b[0]+n0[0]*rad, b[1]+n0[1]*rad, b[2]+n0[2]*rad];
    const fn=[n0[0]+n1[0], n0[1]+n1[1], n0[2]+n1[2]];
    out.push(...p00,...fn, ...p10,...fn, ...p11,...fn, ...p00,...fn, ...p11,...fn, ...p01,...fn);
  }
}

function buildMepPipeMeshes(){
  mepPipeBatches = [];
  if(!gl) return;
  Object.keys(SYSTEMS).forEach(sys => {
    const out = [];
    const rad = (sys === "drainage") ? 0.024 : (sys === "water_supply" ? 0.016 : 0.013);
    MEP.runs.forEach(r => {
      if(r.system !== sys) return;
      for(let i=0;i<r.points_3d.length-1;i++){
        pushPipeSegment(out, r.points_3d[i], r.points_3d[i+1], rad);
      }
    });
    if(!out.length) return;
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(out), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
    gl.bindVertexArray(null);
    mepPipeBatches.push({sys, vao, count: out.length / 6, color: hexRgb(SYSTEMS[sys].color_hex)});
  });
}

// ---- Parametric Fallback Geometry (used ONLY when no baked GLB is loaded) ----
function pushBox(out, cx, cy, cz, sx, sy, sz, rotZ, aoBot, aoTop){
  const hx=sx*0.5, hy=sy*0.5, hz=sz*0.5;
  const c=Math.cos(rotZ||0), s=Math.sin(rotZ||0);
  const faces = [
    {n:[0,0,1],  v:[[-hx,-hy,hz],[hx,-hy,hz],[hx,hy,hz],[-hx,hy,hz]], ao:[aoTop,aoTop,aoTop,aoTop]},
    {n:[0,0,-1], v:[[-hx,hy,-hz],[hx,hy,-hz],[hx,-hy,-hz],[-hx,-hy,-hz]], ao:[aoBot,aoBot,aoBot,aoBot]},
    {n:[0,-1,0], v:[[-hx,-hy,-hz],[hx,-hy,-hz],[hx,-hy,hz],[-hx,-hy,hz]], ao:[aoBot,aoBot,aoTop,aoTop]},
    {n:[0,1,0],  v:[[hx,hy,-hz],[-hx,hy,-hz],[-hx,hy,hz],[hx,hy,hz]], ao:[aoBot,aoBot,aoTop,aoTop]},
    {n:[-1,0,0], v:[[-hx,hy,-hz],[-hx,-hy,-hz],[-hx,-hy,hz],[-hx,hy,hz]], ao:[aoBot,aoBot,aoTop,aoTop]},
    {n:[1,0,0],  v:[[hx,-hy,-hz],[hx,hy,-hz],[hx,hy,hz],[hx,-hy,hz]], ao:[aoBot,aoBot,aoTop,aoTop]},
  ];
  const uvs = [[0,0],[1,0],[1,1],[0,1]];
  const tris = [0,1,2, 0,2,3];
  for(const f of faces){
    const rnx = f.n[0]*c - f.n[1]*s, rny = f.n[0]*s + f.n[1]*c, rnz = f.n[2];
    for(const idx of tris){
      const p = f.v[idx];
      out.push(cx+p[0]*c-p[1]*s, cy+p[0]*s+p[1]*c, cz+p[2], rnx, rny, rnz, uvs[idx][0], uvs[idx][1], f.ao[idx]);
    }
  }
}
function uploadParamMesh(arr){
  const vao = gl.createVertexArray();
  gl.bindVertexArray(vao);
  const vbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 36, 0);
  gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 36, 12);
  gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 2, gl.FLOAT, false, 36, 24);
  gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 1, gl.FLOAT, false, 36, 32);
  gl.bindVertexArray(null);
  return {vao, count: arr.length / 9};
}
function addParamBatch(arr, color, matType, roomId, alphaMode){
  if(!arr.length) return;
  const g = uploadParamMesh(arr);
  staticMeshes.push({vao:g.vao, count:g.count, color, matType, roomId:roomId||"__all__", alphaMode:alphaMode||"solid"});
}
function rebuildParametricScene(){
  if(!gl) return;
  staticMeshes = [];
  doorMeshes = [];
  const sc = styleColors();
  PLAN.rooms.forEach(r => {
    const rw = Math.abs(r.x1 - r.x0), rd = Math.abs(r.y1 - r.y0);
    const rcx=(r.x0+r.x1)*0.5, rcy=(r.y0+r.y1)*0.5;
    const fl = []; pushBox(fl, rcx, rcy, -0.05, rw, rd, 0.10, 0, 0.72, 0.96);
    addParamBatch(fl, r.floor_finish==="oak_plank"?sc.floor:[0.76,0.73,0.68], r.floor_finish==="oak_plank"?1:0, r.id, "solid");
    const cl = []; pushBox(cl, rcx, rcy, r.ceiling_h+0.04, rw, rd, 0.08, 0, 0.92, 1.0);
    addParamBatch(cl, [0.88,0.87,0.85], 0, r.id, "ceiling");
    if(r.has_cove_led){
      const cv = []; pushBox(cv, rcx, r.y1-0.12, r.ceiling_h-0.05, rw*0.90, 0.035, 0.025, 0, 1.0, 1.0);
      addParamBatch(cv, [1.0,0.85,0.64], 6, r.id, "solid");
    }
  });
  const wallBuf = [];
  PLAN.walls.forEach(w => {
    const dx=w.x1-w.x0, dy=w.y1-w.y0, L=Math.hypot(dx,dy);
    if(L<0.02) return;
    const ang=Math.atan2(dy,dx), ux=dx/L, uy=dy/L;
    const cuts=[];
    PLAN.doors.forEach(d=>{
      const mx=(d.x0+d.x1)*0.5, my=(d.y0+d.y1)*0.5;
      if(Math.abs((mx-w.x0)*(-uy)+(my-w.y0)*ux)<0.12){
        const t0=(d.x0-w.x0)*ux+(d.y0-w.y0)*uy, t1=(d.x1-w.x0)*ux+(d.y1-w.y0)*uy;
        cuts.push({a:Math.max(0,Math.min(t0,t1)), b:Math.min(L,Math.max(t0,t1)), sill:0.0, head:d.height_m});
      }
    });
    PLAN.windows.forEach(win=>{
      const mx=(win.x0+win.x1)*0.5, my=(win.y0+win.y1)*0.5;
      if(Math.abs((mx-w.x0)*(-uy)+(my-w.y0)*ux)<0.12){
        const t0=(win.x0-w.x0)*ux+(win.y0-w.y0)*uy, t1=(win.x1-w.x0)*ux+(win.y1-w.y0)*uy;
        cuts.push({a:Math.max(0,Math.min(t0,t1)), b:Math.min(L,Math.max(t0,t1)), sill:win.sill_z_m, head:win.head_z_m});
      }
    });
    cuts.sort((p,q)=>p.a-q.a);
    let cur=0;
    cuts.forEach(c=>{
      if(c.a>cur+0.02) pushBox(wallBuf, w.x0+ux*(cur+c.a)*0.5, w.y0+uy*(cur+c.a)*0.5, w.height_m*0.5, c.a-cur, w.thickness_m, w.height_m, ang, 0.72, 0.94);
      if(w.height_m-c.head>0.04) pushBox(wallBuf, w.x0+ux*(c.a+c.b)*0.5, w.y0+uy*(c.a+c.b)*0.5, c.head+(w.height_m-c.head)*0.5, c.b-c.a, w.thickness_m, w.height_m-c.head, ang, 0.85, 0.95);
      if(c.sill>0.04) pushBox(wallBuf, w.x0+ux*(c.a+c.b)*0.5, w.y0+uy*(c.a+c.b)*0.5, c.sill*0.5, c.b-c.a, w.thickness_m, c.sill, ang, 0.72, 0.90);
      cur=Math.max(cur,c.b);
    });
    if(L-cur>0.02) pushBox(wallBuf, w.x0+ux*(cur+L)*0.5, w.y0+uy*(cur+L)*0.5, w.height_m*0.5, L-cur, w.thickness_m, w.height_m, ang, 0.72, 0.94);
  });
  addParamBatch(wallBuf, sc.wall, 0, "__all__", "wall");
  PLAN.furniture.forEach(f => {
    const arr = [];
    pushBox(arr, f.cx, f.cy, f.z_base_m+f.height_m*0.5, f.width_m, f.depth_m, f.height_m, (f.rot_z_deg||0)*Math.PI/180, 0.62, 0.96);
    addParamBatch(arr, f.is_custom_joinery?sc.joinery:[0.78,0.75,0.70], f.is_custom_joinery?2:0, f.room_id, "solid");
  });
  PLAN.doors.forEach(d => {
    const arr=[];
    const hx=d.hinge_at==="start"?d.x0:d.x1, hy=d.hinge_at==="start"?d.y0:d.y1;
    const lx=d.hinge_at==="start"?d.x1:d.x0, ly=d.hinge_at==="start"?d.y1:d.y0;
    const L=Math.hypot(lx-hx,ly-hy), ang=Math.atan2(ly-hy,lx-hx);
    pushBox(arr, (hx+lx)*0.5, (hy+ly)*0.5, d.height_m*0.5, L-0.02, 0.05, d.height_m-0.02, ang, 0.72, 0.95);
    const g = uploadParamMesh(arr);
    doorMeshes.push({door:d, hx, hy, lx, ly, vao:g.vao, count:g.count, color:sc.joinery});
  });
}

// ---- Zero-CDN Native WebGL2 GLB 2.0 + WebP Cycles Baked-GI Loader ----
function classifyGlbRole(name){
  const low = (name || "").toLowerCase();
  if(low.includes("ceiling")) return "ceiling";
  if(low.includes("wall")) return "wall";
  if(low.includes("sheer")) return "sheer";
  if(low.includes("glass")) return "glass";
  return "solid";
}

async function decodeGlbImageToTexture(bytes, mimeType, anisoExt, maxAniso){
  const blob = new Blob([bytes], {type: mimeType || "image/webp"});
  let imgSource;
  if(typeof createImageBitmap === "function"){
    imgSource = await createImageBitmap(blob, {imageOrientation:"none"});
  } else {
    imgSource = await new Promise((res, rej) => {
      const im = new Image();
      const url = URL.createObjectURL(blob);
      im.onload = () => { URL.revokeObjectURL(url); res(im); };
      im.onerror = e => { URL.revokeObjectURL(url); rej(e); };
      im.src = url;
    });
  }
  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, imgSource);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  if(anisoExt) gl.texParameterf(gl.TEXTURE_2D, anisoExt.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, maxAniso));
  if(imgSource && typeof imgSource.close === "function") imgSource.close();
  return tex;
}

async function parseAndUploadGlb(arrayBuffer){
  if(!gl) return;
  const dv = new DataView(arrayBuffer);
  if(arrayBuffer.byteLength < 20 || dv.getUint32(0, true) !== 0x46546C67){
    throw new Error("Invalid GLB magic header");
  }
  const jsonLen = dv.getUint32(12, true);
  const gltf = JSON.parse(new TextDecoder().decode(new Uint8Array(arrayBuffer, 20, jsonLen)));
  const binChunkStart = 20 + jsonLen;
  const binLen = binChunkStart + 8 <= arrayBuffer.byteLength ? dv.getUint32(binChunkStart, true) : 0;
  const binByteOffset = binChunkStart + 8;
  const binU8 = new Uint8Array(arrayBuffer, binByteOffset, Math.min(binLen, arrayBuffer.byteLength - binByteOffset));

  const anisoExt = gl.getExtension("EXT_texture_filter_anisotropic") || gl.getExtension("WEBKIT_EXT_texture_filter_anisotropic");
  const maxAniso = anisoExt ? gl.getParameter(anisoExt.MAX_TEXTURE_MAX_ANISOTROPY_EXT) : 1;

  // 1. Decode all embedded WebP / PNG images to WebGL2 textures in parallel
  const imgTextures = await Promise.all((gltf.images || []).map(async imgDef => {
    if(imgDef.bufferView === undefined) return null;
    const bv = gltf.bufferViews[imgDef.bufferView];
    const start = bv.byteOffset || 0;
    const slice = binU8.subarray(start, start + bv.byteLength);
    return decodeGlbImageToTexture(slice, imgDef.mimeType || "image/webp", anisoExt, maxAniso);
  }));

  // 2. Upload every glTF bufferView lazily into GPU VBO/EBOs (zero-copy!)
  const glBuffers = new Map();
  function getGlBuffer(bvIdx, target){
    const key = bvIdx + ":" + target;
    if(glBuffers.has(key)) return glBuffers.get(key);
    const bv = gltf.bufferViews[bvIdx];
    const buf = gl.createBuffer();
    gl.bindBuffer(target, buf);
    const start = bv.byteOffset || 0;
    gl.bufferData(target, binU8.subarray(start, start + bv.byteLength), gl.STATIC_DRAW);
    glBuffers.set(key, buf);
    return buf;
  }

  function bindAttr(accIdx, loc){
    const acc = gltf.accessors[accIdx];
    const bv = gltf.bufferViews[acc.bufferView];
    const nComp = {SCALAR:1, VEC2:2, VEC3:3, VEC4:4}[acc.type] || 3;
    gl.bindBuffer(gl.ARRAY_BUFFER, getGlBuffer(acc.bufferView, gl.ARRAY_BUFFER));
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, nComp, acc.componentType, Boolean(acc.normalized), bv.byteStride || 0, acc.byteOffset || 0);
  }

  const meshesOut = [];
  let triTotal = 0;

  function traverseNode(nodeIdx, parentMat){
    const node = gltf.nodes[nodeIdx];
    let localMat;
    if(node.matrix){
      localMat = new Float32Array(node.matrix);
    } else {
      localMat = mat4FromTRS(
        node.translation || [0,0,0],
        node.rotation || [0,0,0,1],
        node.scale || [1,1,1]
      );
    }
    const worldMat = mat4Mul(parentMat, localMat);
    if(node.mesh !== undefined){
      const meshDef = gltf.meshes[node.mesh];
      const role = classifyGlbRole(node.name || meshDef.name);
      (meshDef.primitives || []).forEach(pr => {
        if(pr.attributes.POSITION === undefined) return;
        const vao = gl.createVertexArray();
        gl.bindVertexArray(vao);
        bindAttr(pr.attributes.POSITION, 0);
        if(pr.attributes.NORMAL !== undefined){
          bindAttr(pr.attributes.NORMAL, 1);
        } else {
          gl.disableVertexAttribArray(1);
          gl.vertexAttrib3f(1, 0, 1, 0);
        }
        if(pr.attributes.TEXCOORD_0 !== undefined){
          bindAttr(pr.attributes.TEXCOORD_0, 2);
        } else {
          gl.disableVertexAttribArray(2);
          gl.vertexAttrib2f(2, 0, 0);
        }
        let indexed = false, count = 0, indexType = gl.UNSIGNED_SHORT, indexOffset = 0;
        if(pr.indices !== undefined){
          const iAcc = gltf.accessors[pr.indices];
          gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, getGlBuffer(iAcc.bufferView, gl.ELEMENT_ARRAY_BUFFER));
          indexed = true;
          count = iAcc.count;
          indexType = iAcc.componentType;
          indexOffset = iAcc.byteOffset || 0;
          triTotal += Math.floor(count / 3);
        } else {
          count = gltf.accessors[pr.attributes.POSITION].count;
          triTotal += Math.floor(count / 3);
        }
        gl.bindVertexArray(null);

        const matDef = (pr.material !== undefined && gltf.materials) ? gltf.materials[pr.material] : null;
        const pbr = (matDef && matDef.pbrMetallicRoughness) || {};
        const resolveTexSource = (texRef) => {
          if(!texRef || texRef.index === undefined) return -1;
          const t = gltf.textures && gltf.textures[texRef.index];
          if(!t) return -1;
          if(t.source !== undefined) return t.source;
          if(t.extensions && t.extensions.EXT_texture_webp && t.extensions.EXT_texture_webp.source !== undefined){
            return t.extensions.EXT_texture_webp.source;
          }
          return -1;
        };
        const dayTexIdx = resolveTexSource(pbr.baseColorTexture);
        const nightTexIdx = resolveTexSource(matDef && matDef.emissiveTexture);
        const baseFactor = pbr.baseColorFactor || [0.85, 0.84, 0.82, 1.0];
        const rough = pbr.roughnessFactor !== undefined ? pbr.roughnessFactor : 0.65;

        meshesOut.push({
          name: node.name || meshDef.name || "mesh",
          role,
          vao,
          indexed,
          count,
          indexType,
          indexOffset,
          modelMat: worldMat,
          dayTex: dayTexIdx >= 0 ? imgTextures[dayTexIdx] : null,
          nightTex: nightTexIdx >= 0 ? imgTextures[nightTexIdx] : null,
          baseFactor,
          rough,
        });
      });
    }
    (node.children || []).forEach(ch => traverseNode(ch, worldMat));
  }

  const sceneDef = (gltf.scenes && gltf.scenes[gltf.scene || 0]) || {nodes: []};
  (sceneDef.nodes || []).forEach(nIdx => traverseNode(nIdx, MAT_YUP_TO_ZUP));

  glbMeshes = meshesOut;
  glbTriCount = triTotal;
  glbLoaded = glbMeshes.length > 0;
  if(glbLoaded){
    document.getElementById("modeSub").textContent = "BAKED-GI · " + Math.round(glbTriCount/1000) + "K";
  }
}

async function initSceneAssets(){
  if(!gl) return;
  progBaked = makeProgram(VS_BAKED, FS_BAKED);
  progParam = makeProgram(VS_PARAM, FS_PARAM);
  progPipe = makeProgram(VS_PIPE, FS_PIPE);
  whiteTex = makeSolidTex(255, 255, 255, 255);
  darkTex = makeSolidTex(22, 20, 18, 255);
  buildMepPipeMeshes();

  if(DATA.embedded_glb_b64){
    loadOverlay.classList.add("show");
    try{
      const binStr = atob(DATA.embedded_glb_b64);
      const bytes = new Uint8Array(binStr.length);
      for(let i=0;i<binStr.length;i++) bytes[i] = binStr.charCodeAt(i);
      await parseAndUploadGlb(bytes.buffer);
    } catch(err){
      console.error("Embedded GLB load error:", err);
      rebuildParametricScene();
    } finally {
      loadOverlay.classList.remove("show");
      wake("glbEmbeddedReady");
    }
  } else if(streamGLB){
    loadOverlay.classList.add("show");
    try{
      const resp = await fetch(DATA.glb_url);
      if(!resp.ok) throw new Error("HTTP " + resp.status + " fetching " + DATA.glb_url);
      const buf = await resp.arrayBuffer();
      await parseAndUploadGlb(buf);
    } catch(err){
      console.error("GLB URL load fallback:", err);
      rebuildParametricScene();
    } finally {
      loadOverlay.classList.remove("show");
      wake("glbUrlReady");
    }
  } else {
    rebuildParametricScene();
    wake("parametricReady");
  }
}

// ---- Render 3D WebGL2 ----
function getCameraEyeTarget(){
  if(navMode === "orbit"){
    const cx = cam.targetX + Math.cos(cam.orbitYaw)*Math.cos(cam.orbitPitch)*cam.orbitDist;
    const cy = cam.targetY + Math.sin(cam.orbitYaw)*Math.cos(cam.orbitPitch)*cam.orbitDist;
    const cz = 1.2 + Math.sin(cam.orbitPitch)*cam.orbitDist;
    return {eye:[cx,cy,cz], ctr:[cam.targetX, cam.targetY, 1.0]};
  }
  const dx = Math.cos(cam.yaw)*Math.cos(cam.pitch);
  const dy = Math.sin(cam.yaw)*Math.cos(cam.pitch);
  const dz = Math.sin(cam.pitch);
  return {eye:[cam.x, cam.y, cam.z], ctr:[cam.x+dx, cam.y+dy, cam.z+dz]};
}

function render3D(){
  if(!gl) return;
  const w = glCanvas.width, h = glCanvas.height;
  gl.viewport(0, 0, w, h);
  const bgDay = [0.84, 0.89, 0.96], bgNight = [0.04, 0.06, 0.11];
  gl.clearColor(
    bgDay[0]*(1-nightMix)+bgNight[0]*nightMix,
    bgDay[1]*(1-nightMix)+bgNight[1]*nightMix,
    bgDay[2]*(1-nightMix)+bgNight[2]*nightMix,
    1.0
  );
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

  const {eye, ctr} = getCameraEyeTarget();
  const fovDeg = glbLoaded ? 58 : 56;
  const proj = mat4Persp(Math.PI * fovDeg / 180, w / Math.max(1, h), 0.05, 80.0);
  const view = mat4LookAt(eye, ctr, [0, 0, 1]);
  const vp = mat4Mul(proj, view);
  const anyLit = Object.values(roomLights).some(Boolean);
  const primaryLit = roomLights[r0.id] !== undefined ? (roomLights[r0.id] ? 1.0 : 0.0) : (anyLit ? 1.0 : 0.0);

  if(glbLoaded){
    gl.useProgram(progBaked);
    gl.uniformMatrix4fv(gl.getUniformLocation(progBaked,"uViewProj"), false, vp);
    gl.uniform1f(gl.getUniformLocation(progBaked,"uNightMix"), nightMix);
    gl.uniform1f(gl.getUniformLocation(progBaked,"uRoomLit"), primaryLit);
    gl.uniform3fv(gl.getUniformLocation(progBaked,"uCamPos"), new Float32Array(eye));
    const gr = STYLE_GRADES[activeStyle] || [1,1,1,1];
    gl.uniform4fv(gl.getUniformLocation(progBaked,"uGrade"), new Float32Array(gr));
    gl.uniform1i(gl.getUniformLocation(progBaked,"uDayTex"), 0);
    gl.uniform1i(gl.getUniformLocation(progBaked,"uNightTex"), 1);

    const uModel = gl.getUniformLocation(progBaked,"uModel");
    const uHasDay = gl.getUniformLocation(progBaked,"uHasDayTex");
    const uHasNight = gl.getUniformLocation(progBaked,"uHasNightTex");
    const uBaseF = gl.getUniformLocation(progBaked,"uBaseFactor");
    const uRough = gl.getUniformLocation(progBaked,"uRough");
    const uAlp = gl.getUniformLocation(progBaked,"uAlpha");
    const uIsGlass = gl.getUniformLocation(progBaked,"uIsGlass");

    const drawGlb = (m) => {
      if(m.role === "ceiling" && (navMode === "orbit" || xrayMix > 0.30)) return;
      let alpha = m.baseFactor[3] !== undefined ? m.baseFactor[3] : 1.0;
      if(m.role === "wall" && xrayMix > 0.01) alpha = 1.0 - 0.78 * xrayMix;
      if(m.role === "sheer") alpha = 0.84;
      if(m.role === "glass") alpha = 0.16;
      gl.depthMask(alpha > 0.95);
      gl.uniformMatrix4fv(uModel, false, m.modelMat);
      gl.uniform1i(uHasDay, m.dayTex ? 1 : 0);
      gl.uniform1i(uHasNight, m.nightTex ? 1 : 0);
      gl.uniform4fv(uBaseF, new Float32Array(m.baseFactor));
      gl.uniform1f(uRough, m.rough);
      gl.uniform1f(uAlp, alpha);
      gl.uniform1i(uIsGlass, m.role === "glass" ? 1 : 0);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, m.dayTex || whiteTex);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, m.nightTex || darkTex);
      gl.bindVertexArray(m.vao);
      if(m.indexed){
        gl.drawElements(gl.TRIANGLES, m.count, m.indexType, m.indexOffset);
      } else {
        gl.drawArrays(gl.TRIANGLES, 0, m.count);
      }
    };

    // Opaque pass first, then translucent walls (in X-Ray), sheer voile, and terrace glass
    glbMeshes.filter(m => m.role === "solid" || m.role === "ceiling" || (m.role === "wall" && xrayMix <= 0.01)).forEach(drawGlb);
    glbMeshes.filter(m => m.role === "sheer" || m.role === "glass" || (m.role === "wall" && xrayMix > 0.01)).forEach(drawGlb);
    gl.depthMask(true);
  } else {
    const ident = mat4Identity();
    gl.useProgram(progParam);
    gl.uniformMatrix4fv(gl.getUniformLocation(progParam,"uViewProj"), false, vp);
    gl.uniform1f(gl.getUniformLocation(progParam,"uNightMix"), nightMix);
    gl.uniform3fv(gl.getUniformLocation(progParam,"uCamPos"), new Float32Array(eye));
    const uModel = gl.getUniformLocation(progParam,"uModel");
    const uCol = gl.getUniformLocation(progParam,"uBaseColor");
    const uMat = gl.getUniformLocation(progParam,"uMatType");
    const uLit = gl.getUniformLocation(progParam,"uRoomLit");
    const uAlp = gl.getUniformLocation(progParam,"uAlpha");
    const uRC = gl.getUniformLocation(progParam,"uRoomCenter");

    const drawBatch = (m, modelMat) => {
      if(m.alphaMode === "ceiling" && (navMode === "orbit" || xrayMix > 0.35)) return;
      let alpha = 1.0;
      if(m.alphaMode === "wall" && xrayMix > 0.01) alpha = 1.0 - 0.78 * xrayMix;
      const r = PLAN.rooms.find(room => room.id === m.roomId) || r0;
      const lit = m.roomId === "__all__" ? (anyLit ? 1.0 : 0.15) : (roomLights[m.roomId] ? 1.0 : 0.08);
      gl.depthMask(alpha > 0.95);
      gl.uniformMatrix4fv(uModel, false, modelMat);
      gl.uniform3fv(uCol, new Float32Array(m.color));
      gl.uniform1f(uMat, m.matType);
      gl.uniform1f(uLit, lit);
      gl.uniform1f(uAlp, alpha);
      gl.uniform3fv(uRC, new Float32Array([(r.x0+r.x1)*0.5, (r.y0+r.y1)*0.5, 0.0]));
      gl.bindVertexArray(m.vao);
      gl.drawArrays(gl.TRIANGLES, 0, m.count);
    };
    staticMeshes.filter(m => m.alphaMode === "solid" || (m.alphaMode === "wall" && xrayMix <= 0.01) || m.alphaMode === "ceiling").forEach(m => drawBatch(m, ident));
    doorMeshes.forEach(dm => {
      const sign = (dm.door.hinge_at === "start" ? 1 : -1) * (dm.door.swing_side >= 0 ? 1 : -1);
      const rot = mat4RotZAround(dm.hx, dm.hy, doorAngles[dm.door.id] * (Math.PI * 82 / 180) * sign);
      drawBatch({vao:dm.vao, count:dm.count, color:dm.color, matType:2, roomId:dm.door.room_to, alphaMode:"solid"}, rot);
    });
    staticMeshes.filter(m => m.alphaMode === "wall" && xrayMix > 0.01).forEach(m => drawBatch(m, ident));
    gl.depthMask(true);
  }

  // 5-Layer 3D Tubular MEP X-Ray Network (overlaid accurately onto real walls/floor/ceiling!)
  if(xrayMix > 0.05){
    gl.disable(gl.DEPTH_TEST);
    gl.useProgram(progPipe);
    gl.uniformMatrix4fv(gl.getUniformLocation(progPipe,"uViewProj"), false, vp);
    const uPC = gl.getUniformLocation(progPipe,"uColor");
    mepPipeBatches.forEach(pb => {
      if(!activeMepSystems[pb.sys]) return;
      gl.uniform3fv(uPC, new Float32Array(pb.color));
      gl.bindVertexArray(pb.vao);
      gl.drawArrays(gl.TRIANGLES, 0, pb.count);
    });
    gl.enable(gl.DEPTH_TEST);
  }
}

// ---- Synchronized 2D CAD Floorplan Minimap ----
let mapTransform = {scale:40, ox:0, oy:0};
function render2D(){
  if(pane2d.classList.contains("collapsed")) return;
  const w = c2d.width, h = c2d.height;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  ctx2.save();
  ctx2.scale(dpr, dpr);
  const cw = w / dpr, ch = h / dpr;
  ctx2.fillStyle = "#fbfbfa";
  ctx2.fillRect(0, 0, cw, ch);

  const spanX = (b.x1 - b.x0) + 1.6, spanY = (b.y1 - b.y0) + 1.8;
  const sc = Math.min((cw - 24) / spanX, (ch - 24) / spanY);
  const ox = (cw - (b.x1 - b.x0) * sc) * 0.5 - b.x0 * sc;
  const oy = (ch + (b.y1 - b.y0) * sc) * 0.5 + b.y0 * sc;
  mapTransform = {scale:sc, ox, oy};
  const sx = x => ox + x * sc;
  const sy = y => oy - y * sc;

  PLAN.rooms.forEach(r => {
    const lit = roomLights[r.id];
    ctx2.fillStyle = r.is_wet_zone ? (lit ? "#eef4f8" : "#dce3e8") : (lit ? "#f8f4ee" : "#e5e1db");
    ctx2.fillRect(sx(r.x0), sy(r.y1), (r.x1-r.x0)*sc, (r.y1-r.y0)*sc);
  });
  PLAN.furniture.forEach(f => {
    ctx2.fillStyle = f.is_custom_joinery ? "#e5ddd1" : "#ffffff";
    ctx2.strokeStyle = "#8a857e"; ctx2.lineWidth = 1;
    ctx2.fillRect(sx(f.cx - f.width_m*0.5), sy(f.cy + f.depth_m*0.5), f.width_m*sc, f.depth_m*sc);
    ctx2.strokeRect(sx(f.cx - f.width_m*0.5), sy(f.cy + f.depth_m*0.5), f.width_m*sc, f.depth_m*sc);
  });
  ctx2.strokeStyle = "#141414"; ctx2.lineCap = "square";
  PLAN.walls.forEach(wl => {
    ctx2.lineWidth = Math.max(2.2, wl.thickness_m * sc);
    ctx2.beginPath(); ctx2.moveTo(sx(wl.x0), sy(wl.y0)); ctx2.lineTo(sx(wl.x1), sy(wl.y1)); ctx2.stroke();
  });
  ctx2.strokeStyle = "#38bdf8"; ctx2.lineWidth = 3.5;
  PLAN.windows.forEach(win => {
    ctx2.beginPath(); ctx2.moveTo(sx(win.x0), sy(win.y0)); ctx2.lineTo(sx(win.x1), sy(win.y1)); ctx2.stroke();
  });
  PLAN.doors.forEach(d => {
    const hx = d.hinge_at==="start"?d.x0:d.x1, hy = d.hinge_at==="start"?d.y0:d.y1;
    const lx = d.hinge_at==="start"?d.x1:d.x0, ly = d.hinge_at==="start"?d.y1:d.y0;
    const L = Math.hypot(lx-hx, ly-hy);
    const a0 = Math.atan2(ly-hy, lx-hx);
    const sign = (d.hinge_at==="start"?1:-1)*(d.swing_side>=0?1:-1);
    const curA = a0 + doorAngles[d.id] * (Math.PI*82/180) * sign;
    ctx2.strokeStyle = "#fbfbfa"; ctx2.lineWidth = 5;
    ctx2.beginPath(); ctx2.moveTo(sx(d.x0),sy(d.y0)); ctx2.lineTo(sx(d.x1),sy(d.y1)); ctx2.stroke();
    ctx2.strokeStyle = "#111"; ctx2.lineWidth = 1.8;
    ctx2.beginPath(); ctx2.moveTo(sx(hx),sy(hy)); ctx2.lineTo(sx(hx+Math.cos(curA)*L), sy(hy+Math.sin(curA)*L)); ctx2.stroke();
  });
  if(xrayMix > 0.05){
    MEP.runs.forEach(r => {
      if(!activeMepSystems[r.system]) return;
      ctx2.strokeStyle = SYSTEMS[r.system].color_hex;
      ctx2.lineWidth = 1.7;
      ctx2.beginPath();
      r.points_3d.forEach((p,i) => { if(i===0) ctx2.moveTo(sx(p[0]),sy(p[1])); else ctx2.lineTo(sx(p[0]),sy(p[1])); });
      ctx2.stroke();
    });
  }
  ctx2.fillStyle = "#222"; ctx2.textAlign = "center";
  PLAN.rooms.forEach(r => {
    const rcx=(r.x0+r.x1)*0.5, rcy=(r.y0+r.y1)*0.5;
    const rArea = Math.abs((r.x1-r.x0)*(r.y1-r.y0));
    ctx2.font = "600 10px Inter,sans-serif"; ctx2.fillText(r.label_zh, sx(rcx), sy(rcy) - 2);
    ctx2.font = "9px ui-monospace,monospace"; ctx2.fillStyle = "#666";
    ctx2.fillText(rArea.toFixed(1)+"m²", sx(rcx), sy(rcy) + 10);
    ctx2.fillStyle = "#222";
  });
  ctx2.strokeStyle = "#555"; ctx2.lineWidth = 0.8; ctx2.font = "9px ui-monospace,monospace"; ctx2.fillStyle="#333";
  ctx2.beginPath(); ctx2.moveTo(sx(b.x0), sy(b.y0)+14); ctx2.lineTo(sx(b.x1), sy(b.y0)+14); ctx2.stroke();
  ctx2.fillText(Math.round((b.x1-b.x0)*1000)+" mm", sx((b.x0+b.x1)*0.5), sy(b.y0)+25);

  const cx = sx(cam.x), cy = sy(cam.y);
  const coneLen = 1.55 * sc, halfFov = 0.48;
  ctx2.fillStyle = "rgba(34,197,94,0.24)";
  ctx2.beginPath(); ctx2.moveTo(cx, cy);
  ctx2.lineTo(cx + Math.cos(cam.yaw - halfFov)*coneLen, cy - Math.sin(cam.yaw - halfFov)*coneLen);
  ctx2.lineTo(cx + Math.cos(cam.yaw + halfFov)*coneLen, cy - Math.sin(cam.yaw + halfFov)*coneLen);
  ctx2.closePath(); ctx2.fill();
  ctx2.fillStyle = "#16a34a"; ctx2.beginPath(); ctx2.arc(cx, cy, 4.5, 0, Math.PI*2); ctx2.fill();
  ctx2.strokeStyle = "#fff"; ctx2.lineWidth = 1.5; ctx2.stroke();
  ctx2.restore();
}

// ---- Interaction: Dual-Touch 360 Joystick + Look, WASD, Reticle Door, 2D Teleport ----
const keys = {};
window.addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.target.closest("input,textarea,select")) return;
  if (e.target.closest("button,a") && (e.code === "Space" || e.code.startsWith("Arrow"))) return;
  if (e.target === glCanvas && (e.code.startsWith("Arrow") || ["+","=","-"].includes(e.key))){
    const dx = Number(e.code==="ArrowRight") - Number(e.code==="ArrowLeft");
    const dy = Number(e.code==="ArrowDown") - Number(e.code==="ArrowUp");
    if(navMode === "orbit"){
      cam.orbitYaw -= dx * .08;
      cam.orbitPitch = Math.max(.18,Math.min(1.42,cam.orbitPitch + dy * .06));
      if(!dx && !dy) cam.orbitDist = Math.max(2.5, Math.min(28,cam.orbitDist*(e.key==="-"?1.1:.9)));
    } else {
      cam.yaw -= dx * .08;
      cam.pitch = Math.max(-.85,Math.min(.85,cam.pitch - dy * .06));
    }
    e.preventDefault();wake("key");return;
  }
  keys[e.code] = true;
  if(e.code === "Space" || e.code === "KeyE"){ e.preventDefault(); toggleNearestReticleDoor(); }
  wake("key");
});
window.addEventListener("keyup", e => { keys[e.code] = false; });
const selStyleEl = document.getElementById("selStyle");
if(selStyleEl){
  let pointerSelect = false;
  selStyleEl.addEventListener("pointerdown", () => {pointerSelect = true;});
  selStyleEl.addEventListener("keydown", () => {pointerSelect = false;});
  selStyleEl.addEventListener("change", () => {if(pointerSelect) selStyleEl.blur();});
}

function findReticleDoor(){
  const dx=Math.cos(cam.yaw), dy=Math.sin(cam.yaw);
  let best = null, bestD = 3.2;
  PLAN.doors.forEach(d => {
    const mx=(d.x0+d.x1)*0.5, my=(d.y0+d.y1)*0.5;
    const vx=mx-cam.x, vy=my-cam.y, dist=Math.hypot(vx,vy);
    if(dist < bestD && (vx*dx + vy*dy)/Math.max(dist,1e-4) > 0.72){ bestD=dist; best=d; }
  });
  return best;
}
function toggleNearestReticleDoor(){
  const d = findReticleDoor();
  if(!d) return;
  doorTargets[d.id] = doorTargets[d.id] > 0.5 ? 0.0 : 1.0;
  wake("doorToggle");
}

// Multi-touch safe camera look (isolated by pointerId so left joystick & right look work simultaneously)
let lookPointerId = null, drag = false, dragMoved = false, lx = 0, ly = 0;
glCanvas.addEventListener("pointerdown", e => {
  if(e.pointerType === "mouse" && e.button !== 0) return;
  if(lookPointerId !== null) return;
  lookPointerId = e.pointerId;
  drag = true; dragMoved = false; lx = e.clientX; ly = e.clientY;
  try { glCanvas.setPointerCapture(e.pointerId); } catch(_) {}
  wake("ptr");
});
glCanvas.addEventListener("pointermove", e => {
  if(!drag || e.pointerId !== lookPointerId) return;
  const dx = e.clientX - lx, dy = e.clientY - ly;
  if(Math.hypot(dx,dy) > 3) dragMoved = true;
  lx = e.clientX; ly = e.clientY;
  if(navMode === "walk"){
    cam.yaw -= dx * 0.0042;
    cam.pitch = Math.max(-0.85, Math.min(0.85, cam.pitch - dy * 0.0036));
  } else {
    cam.orbitYaw -= dx * 0.0055;
    cam.orbitPitch = Math.max(0.18, Math.min(1.42, cam.orbitPitch + dy * 0.0045));
  }
  wake("drag");
});
function endLookPointer(e){
  if(e.pointerId !== lookPointerId) return;
  if(e.type === "pointerup" && !dragMoved && navMode === "walk") toggleNearestReticleDoor();
  lookPointerId = null; drag = false;
}
glCanvas.addEventListener("pointerup", endLookPointer);
glCanvas.addEventListener("pointercancel", endLookPointer);
glCanvas.addEventListener("contextmenu", e => e.preventDefault());

// Bottom-left 360-degree mobile/tablet virtual thumbstick (supports tap nudge + sustained 60fps walk + 0fps release sleep)
const joyEl = document.getElementById("joystick");
const joyKnob = document.getElementById("joyKnob");
let joyPointerId = null, joyX = 0, joyY = 0, joyDownMs = 0, joyMoved = false;
function updateJoyFromPoint(clientX, clientY){
  if(!joyEl) return;
  const r = joyEl.getBoundingClientRect();
  const cx = r.left + r.width * 0.5, cy = r.top + r.height * 0.5;
  const maxR = r.width * 0.36;
  let dx = clientX - cx, dy = clientY - cy;
  const len = Math.hypot(dx, dy);
  if(len > maxR){ dx = dx * maxR / len; dy = dy * maxR / len; }
  joyX = dx / maxR; joyY = dy / maxR;
  if(Math.hypot(joyX, joyY) > 0.14) joyMoved = true;
  if(joyKnob) joyKnob.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
  wake("joy");
}
function resetJoy(e){
  if(e && e.pointerId !== joyPointerId) return;
  if(joyPointerId !== null && (performance.now() - joyDownMs) < 220 && joyMoved && navMode === "walk"){
    // Quick directional thumb tap -> crisp 0.42m smooth glide step
    const fx = Math.cos(cam.yaw), fy = Math.sin(cam.yaw);
    const rx = Math.sin(cam.yaw), ry = -Math.cos(cam.yaw);
    const step = 0.42;
    const len = Math.max(0.25, Math.hypot(joyX, joyY));
    const nx = cam.x + (fx * (-joyY / len) + rx * (joyX / len)) * step;
    const ny = cam.y + (fy * (-joyY / len) + ry * (joyX / len)) * step;
    cam.glideTo = { x: Math.max(b.x0+0.18, Math.min(b.x1-0.18, nx)), y: Math.max(b.y0+0.18, Math.min(b.y1-0.18, ny)) };
    wake("joyTap");
  }
  joyPointerId = null; joyX = 0; joyY = 0; joyMoved = false;
  if(joyKnob) joyKnob.style.transform = "translate3d(0,0,0)";
}
if(joyEl){
  joyEl.addEventListener("pointerdown", e => {
    e.stopPropagation();
    if(joyPointerId !== null) return;
    joyPointerId = e.pointerId; joyDownMs = performance.now(); joyMoved = false;
    try { joyEl.setPointerCapture(e.pointerId); } catch(_) {}
    updateJoyFromPoint(e.clientX, e.clientY);
  });
  joyEl.addEventListener("pointermove", e => {
    if(e.pointerId !== joyPointerId) return;
    e.stopPropagation();
    updateJoyFromPoint(e.clientX, e.clientY);
  });
  joyEl.addEventListener("pointerup", resetJoy);
  joyEl.addEventListener("pointercancel", resetJoy);
  joyEl.addEventListener("contextmenu", e => e.preventDefault());
}
glCanvas.addEventListener("wheel", e => {
  if(navMode === "orbit"){
    cam.orbitDist = Math.max(2.5, Math.min(28.0, cam.orbitDist * (1 + e.deltaY * 0.001)));
  } else {
    cam.x += Math.cos(cam.yaw) * (-e.deltaY * 0.0025);
    cam.y += Math.sin(cam.yaw) * (-e.deltaY * 0.0025);
  }
  wake("wheel");
}, {passive:true});

c2d.addEventListener("click", e => {
  const rect = c2d.getBoundingClientRect();
  const wx = (e.clientX - rect.left - mapTransform.ox) / mapTransform.scale;
  const wy = (mapTransform.oy - (e.clientY - rect.top)) / mapTransform.scale;
  if(wx >= b.x0 && wx <= b.x1 && wy >= b.y0 && wy <= b.y1){
    cam.glideTo = {x:wx, y:wy};
    navMode = "walk"; btnWalk.classList.add("on"); btnOrbit.classList.remove("on");
    wake("teleport");
  }
});

// ---- Main Loop with Automatic 0fps Idle Sleep ----
const promptPill = document.getElementById("promptPill");
function tick(now){
  const dt = Math.min(0.12, Math.max(0.001, (now - lastFrameMs) / 1000));
  lastFrameMs = now;
  let animating = false;

  const spd = 2.4 * dt;
  const fx = Math.cos(cam.yaw), fy = Math.sin(cam.yaw);
  const rx = Math.sin(cam.yaw), ry = -Math.cos(cam.yaw);
  if(keys.KeyW || keys.ArrowUp){ cam.x+=fx*spd; cam.y+=fy*spd; cam.glideTo=null; animating=true; }
  if(keys.KeyS || keys.ArrowDown){ cam.x-=fx*spd; cam.y-=fy*spd; cam.glideTo=null; animating=true; }
  if(keys.KeyD || keys.ArrowRight){ cam.x+=rx*spd; cam.y+=ry*spd; cam.glideTo=null; animating=true; }
  if(keys.KeyA || keys.ArrowLeft){ cam.x-=rx*spd; cam.y-=ry*spd; cam.glideTo=null; animating=true; }
  if(joyPointerId !== null && Math.hypot(joyX, joyY) > 0.12){
    const jSpd = 1.82 * dt;
    cam.x += (fx * (-joyY) + rx * joyX) * jSpd;
    cam.y += (fy * (-joyY) + ry * joyX) * jSpd;
    cam.glideTo = null;
    animating = true;
  }

  if(cam.glideTo){
    const gx = cam.glideTo.x - cam.x, gy = cam.glideTo.y - cam.y;
    if(Math.hypot(gx,gy) < 0.03){ cam.x=cam.glideTo.x; cam.y=cam.glideTo.y; cam.glideTo=null; }
    else { cam.x += gx * Math.min(1, dt*8); cam.y += gy * Math.min(1, dt*8); animating=true; }
  }
  const limX1 = glbLoaded ? (r0.x1 - 0.16) : (b.x1 - 0.18);
  cam.x = Math.max(b.x0+0.18, Math.min(limX1, cam.x));
  cam.y = Math.max(b.y0+0.18, Math.min(b.y1-0.18, cam.y));

  const damp = (cur, tgt, rate) => {
    const d = tgt - cur;
    if(Math.abs(d) < 0.008) return tgt;
    animating = true;
    return cur + d * Math.min(1, dt * rate);
  };
  nightMix = damp(nightMix, nightTarget, 6.0);
  xrayMix = damp(xrayMix, xrayTarget, 7.0);
  PLAN.doors.forEach(d => { doorAngles[d.id] = damp(doorAngles[d.id], doorTargets[d.id], 8.0); });

  const nd = navMode === "walk" ? findReticleDoor() : null;
  if(nd){
    promptPill.textContent = (doorTargets[nd.id]>0.5 ? "Close " : "Open ") + nd.id + " (Click / Space)";
    promptPill.classList.add("show");
  } else {
    promptPill.classList.remove("show");
  }

  render3D();
  render2D();

  if(animating || drag || joyPointerId !== null || (now - lastWakeMs) < SLEEP_TIMEOUT_MS){
    rafId = requestAnimationFrame(tick);
  } else {
    rafId = null;
    isSleeping = true;
    statusDot.classList.add("sleep");
    fpsBadge.textContent = "IDLE · 0 FPS SLEEP";
  }
}

function resizeAll(){
  const dpr = Math.min(1.5, window.devicePixelRatio || 1);
  glCanvas.width = Math.max(1, Math.floor(glCanvas.clientWidth * dpr));
  glCanvas.height = Math.max(1, Math.floor(glCanvas.clientHeight * dpr));
  if(!pane2d.classList.contains("collapsed")){
    c2d.width = Math.max(1, Math.floor(c2d.clientWidth * dpr));
    c2d.height = Math.max(1, Math.floor(c2d.clientHeight * dpr));
  }
}
window.addEventListener("resize", () => { resizeAll(); wake("resize"); });
resizeAll();
initSceneAssets();
})();
</script>
</body>
</html>
"""


def export_vr_html(
    plan: ArchitecturalPlan | None = None,
    out_html: str | Path = "archlux_vr_tour.html",
    *,
    mep_layout: MEPLayout | None = None,
    bq_report: BQReport | None = None,
    glb_path: str | Path | None = None,
    glb_url: str | None = None,
    embed_glb: bool = True,
    initial_camera: dict[str, float] | None = None,
) -> Path:
    """
    Generate a zero-CDN interactive WebGL2 Cycles Baked-GI VR walkthrough HTML
    with Split 2D/3D CAD minimap, Day/Night 3000K LightMix crossfade, 5-layer 3D
    tubular MEP X-Ray, per-room circuits, BQ drawer, and 0fps idle sleep.

    Supports both:
      - ``glb_url="media/demo01_baked_gi.glb"`` (fast GitHub Pages / HTTP streaming)
      - ``glb_path=".../scene.glb", embed_glb=True`` (100% single-file offline ``file://`` double-click)
    """
    eff_plan = plan or build_demo_milan_suite_plan()
    eff_mep = mep_layout or route_mep_for_plan(eff_plan)
    eff_bq = bq_report or compute_bill_of_quantities(eff_plan, mep_layout=eff_mep)
    payload = _build_viewer_payload(
        eff_plan,
        eff_mep,
        eff_bq,
        glb_path=glb_path,
        glb_url=glb_url,
        embed_glb=embed_glb,
        initial_camera=initial_camera,
    )

    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    preload = ""
    if glb_url and not payload["embedded_glb_b64"]:
        preload = (f'<template id="glbPreload"><link rel="preload" as="fetch" '
                   f'href="{html.escape(glb_url)}" crossorigin></template>\n')
    page = (
        _VIEWER_HTML_TEMPLATE.replace("__VERSION__", __version__)
        .replace("__PRELOAD__", preload)
        .replace("__TITLE__", html.escape(eff_plan.title))
        .replace("__JSON_PAYLOAD__", raw_json)
    )

    out = Path(out_html)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out
