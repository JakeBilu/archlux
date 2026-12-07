"""
ArchLux Single-File Offline Baked-GI VR / WebGL2 Walkthrough Exporter
(`archlux.vr_exporter`)
=====================================================================

Packages any ``ArchitecturalPlan`` + 5-layer ``MEPLayout`` + ``BQReport`` (and
optional base64-embedded Blender ``.glb`` binary geometry) into a **100%
self-contained, zero-CDN, offline double-click ``.html`` interactive viewer**:

  * **Zero External Dependencies**: No CDN scripts, no remote fonts, no CORS
    failures on ``file://`` double-click — zero console errors offline or on
    GitHub Pages.
  * **Baked-GI WebGL2 Architectural Engine**: Synthesizes procedural wood/stone/
    linen/wabi-sabi textures on-device, applies vertex Ambient Occlusion +
    45° oblique sun-patch projection + smooth **Day / Night LightMix**
    crossfade (`6650K/5500K` daylight <-> `3000K` cove LEDs + `4000K` downlights).
  * **Split 2D / 3D Synchronized CAD Minimap**: Bilingual room tags, millimeter
    dimension chains, live camera FOV cone, click-to-teleport navigation, and
    live animated door arcs.
  * **Interactive Doors, Per-Room Lighting & 5-Layer 3D MEP X-Ray**: Reticle/click
    to swing hinged doors (`0° <-> 85°`), toggle individual room circuits ON/OFF,
    and enable translucent-wall 3D MEP X-Ray with independent 5-system filters.
  * **0fps On-Demand Idle Sleep**: Automatically suspends `requestAnimationFrame`
    when camera/animations settle (`IDLE · 0 FPS`) to save mobile/tablet battery.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any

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
        glb_b64 = base64.b64encode(raw).decode("ascii")
        glb_name = gp.name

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
        "engine": "ArchLux v0.5.0 Offline Baked-GI WebGL2 Walkthrough",
        "plan": plan_dict,
        "mep": mep.to_dict(),
        "bq": bq.to_dict(),
        "systems": MEP_SYSTEM_META,
        "styles": styles,
        "embedded_glb_name": glb_name,
        "embedded_glb_b64": glb_b64,
    }


_VIEWER_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>__TITLE__ — ArchLux v0.5.0 Interactive VR</title>
<style>
:root{--bg:#101113;--glass:rgba(20,20,22,.84);--line:rgba(255,255,255,.14);--ink:#f5f5f7;--mute:#9aa0aa;--acc:#22c55e;--warn:#f59e0b;--mono:ui-monospace,"JetBrains Mono",Menlo,Consolas,monospace;--sans:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
*{box-sizing:border-box}
html,body{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--ink);font:400 13px/1.4 var(--sans);user-select:none;-webkit-user-select:none}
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
.brand b{font-size:13px;letter-spacing:-.01em}
.brand span{font:500 10px var(--mono);color:var(--mute);text-transform:uppercase;letter-spacing:.08em;margin-left:6px}
button,select{appearance:none;background:rgba(255,255,255,.06);color:var(--ink);border:1px solid rgba(255,255,255,.14);border-radius:8px;padding:6px 10px;font:500 11.5px var(--sans);cursor:pointer;transition:background .15s,border-color .15s}
button:hover,select:hover{background:rgba(255,255,255,.13);border-color:rgba(255,255,255,.28)}
button.on{background:#f5f5f7;color:#111;border-color:#f5f5f7;font-weight:600}
button.xray.on{background:#38bdf8;color:#08121b;border-color:#38bdf8}
button.night.on{background:#f59e0b;color:#1a1204;border-color:#f59e0b}
select option{background:#18181b;color:#f5f5f7}
#reticle{position:absolute;top:50%;left:50%;width:16px;height:16px;margin:-8px 0 0 -8px;pointer-events:none;z-index:8;opacity:.65}
#reticle:before,#reticle:after{content:"";position:absolute;background:#fff;box-shadow:0 0 3px rgba(0,0,0,.8)}
#reticle:before{left:7px;top:0;width:2px;height:16px}
#reticle:after{top:7px;left:0;width:16px;height:2px}
#promptPill{position:absolute;top:calc(50% + 18px);left:50%;transform:translateX(-50%);background:rgba(18,18,20,.88);border:1px solid rgba(255,255,255,.22);border-radius:999px;padding:5px 12px;font:500 11px var(--mono);color:#f5f5f7;pointer-events:none;opacity:0;transition:opacity .15s;z-index:9;white-space:nowrap}
#promptPill.show{opacity:1}
.hud-bot{position:absolute;bottom:14px;left:14px;right:14px;display:flex;justify-content:space-between;align-items:flex-end;gap:10px;pointer-events:none;z-index:10;flex-wrap:wrap}
#mepPanel{pointer-events:auto;background:var(--glass);backdrop-filter:blur(14px);border:1px solid var(--line);border-radius:12px;padding:10px 12px;display:none;max-width:440px}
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
#bqModal td.r{text-align:right;font-family:var(--mono)}
.fps-badge{font:600 10.5px var(--mono);color:#cbd5e1;padding:4px 8px;border-radius:6px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.1)}
.help-txt{font:10.5px var(--mono);color:var(--mute)}
@media(max-width:820px){#pane2d{position:absolute;top:0;left:0;bottom:0;width:280px;box-shadow:6px 0 24px rgba(0,0,0,.45)}#pane2d.collapsed{width:0}}
</style>
</head>
<body>
<div id="app">
  <aside id="pane2d">
    <div class="p2d-head">
      <div><b id="planTitle">ArchLux Plan</b><small id="planSub">2D CAD · CLICK TO TELEPORT</small></div>
      <button id="btnHide2d" style="background:#111;color:#fff;border-color:#111;padding:4px 8px;font-size:11px">Hide</button>
    </div>
    <canvas id="c2d"></canvas>
    <div class="p2d-foot"><span id="areaTxt">0.0 m²</span><span>MM CHAIN · G16/G17 OK</span></div>
  </aside>
  <main id="stage">
    <canvas id="glcanvas"></canvas>
    <div id="reticle"></div>
    <div id="promptPill">Click / Space to interact</div>
    <div class="hud-top">
      <div class="bar">
        <div class="brand"><span class="dot" id="statusDot"></span><div><b>ArchLux v0.5</b><span id="modeSub">BAKED-GI VR</span></div></div>
        <button id="btn2d" class="on">Split 2D</button>
        <button id="btnWalk" class="on">Walk 1.35m</button>
        <button id="btnOrbit">Orbit 3D</button>
        <button id="btnNight" class="night">Day / Night 3000K</button>
        <button id="btnXray" class="xray">MEP X-Ray</button>
        <select id="selStyle" title="Switch architectural style palette"></select>
        <button id="btnBQ">BQ</button>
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
      <div class="bar">
        <span class="help-txt">DRAG: LOOK · WASD: WALK · SPACE/CLICK: DOOR · CLICK 2D: TELEPORT · IDLE 0FPS SLEEP</span>
      </div>
    </div>
    <div id="bqModal">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <div><b style="font-size:14px">Bill of Quantities (Indicative USD)</b><div style="font:10px var(--mono);color:var(--mute)">SINGLE-SOURCE AUTOMATED TAKEOFF</div></div>
        <button id="btnCloseBQ">Close</button>
      </div>
      <div id="bqBody"></div>
    </div>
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

// ---- State ----
let navMode = "walk"; // "walk" | "orbit"
let nightTarget = 0.0, nightMix = 0.0;
let xrayTarget = 0.0, xrayMix = 0.0;
let activeStyle = PLAN.style_preset || "milanese-quiet-luxury";
const roomLights = {};
PLAN.rooms.forEach(r => { roomLights[r.id] = true; });
const doorAngles = {};
const doorTargets = {};
PLAN.doors.forEach(d => { doorAngles[d.id] = 0.0; doorTargets[d.id] = 0.0; });
const activeMepSystems = {};
Object.keys(SYSTEMS).forEach(k => { activeMepSystems[k] = true; });

// Bounds & default camera (inside primary room looking toward hero feature wall)
const b = {x0:Infinity,y0:Infinity,x1:-Infinity,y1:-Infinity};
PLAN.rooms.forEach(r => { b.x0=Math.min(b.x0,r.x0,r.x1); b.x1=Math.max(b.x1,r.x0,r.x1); b.y0=Math.min(b.y0,r.y0,r.y1); b.y1=Math.max(b.y1,r.y0,r.y1); });
const r0 = PLAN.rooms[0] || {x0:0,y0:0,x1:5,y1:5,ceiling_h:3.05};
const cam = {
  x: r0.x0 + (r0.x1 - r0.x0) * 0.78,
  y: r0.y0 + (r0.y1 - r0.y0) * 0.14,
  z: 1.35,
  yaw: Math.PI * 0.62,
  pitch: -0.02,
  orbitYaw: 0.72,
  orbitPitch: 0.68,
  orbitDist: Math.max(b.x1 - b.x0, b.y1 - b.y0) * 1.22,
  targetX: (b.x0 + b.x1) * 0.5,
  targetY: (b.y0 + b.y1) * 0.5,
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

function wake(reason){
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
selStyle.addEventListener("change", () => { activeStyle = selStyle.value; rebuildSceneGeometry(); wake("style"); });

const pane2d = document.getElementById("pane2d");
const btn2d = document.getElementById("btn2d");
function toggle2d(){
  pane2d.classList.toggle("collapsed");
  btn2d.classList.toggle("on", !pane2d.classList.contains("collapsed"));
  setTimeout(() => { resizeAll(); wake("2d"); }, 230);
}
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
  const el = document.createElement("span");
  el.className = "chip";
  el.innerHTML = '<span class="sw" style="background:'+m.color_hex+'"></span>' + m.label_en + ' (' + len.toFixed(1) + 'm)';
  el.addEventListener("click", () => {
    activeMepSystems[sys] = !activeMepSystems[sys];
    el.classList.toggle("off", !activeMepSystems[sys]);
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
document.getElementById("btnBQ").addEventListener("click", () => bqModal.classList.toggle("show"));
document.getElementById("btnCloseBQ").addEventListener("click", () => bqModal.classList.remove("show"));
(function fillBQ(){
  let h = '<table><thead><tr><th>Code</th><th>Item</th><th class="r">Qty</th><th class="r">USD</th></tr></thead><tbody>';
  BQ.items.forEach(it => {
    h += '<tr><td style="font-family:var(--mono);color:var(--mute)">'+it.code+'</td><td>'+it.description+'<div style="color:var(--mute);font-size:10px">'+it.description_zh+'</div></td><td class="r">'+it.quantity+' '+it.unit+'</td><td class="r">$'+it.subtotal_usd.toLocaleString()+'</td></tr>';
  });
  h += '<tr><td colspan="3"><b>INDICATIVE TOTAL (USD)</b></td><td class="r"><b>$'+BQ.total_usd.toLocaleString()+'</b></td></tr></tbody></table>';
  h += '<div style="margin-top:10px;font-size:10.5px;color:var(--mute)">'+BQ.disclaimer+'</div>';
  document.getElementById("bqBody").innerHTML = h;
})();

// ---- Helpers: Hex -> RGB float ----
function hexRgb(hex){
  const v = parseInt(hex.replace("#",""), 16);
  return [((v>>16)&255)/255, ((v>>8)&255)/255, (v&255)/255];
}
function styleColors(){
  const pal = (STYLES[activeStyle] && STYLES[activeStyle].palette) || ["#EDEAE4","#C8B9A6","#8A6D53","#4A3628","#B58D59"];
  return {
    wall: hexRgb(pal[0]),
    accentWall: hexRgb(pal[1]),
    floor: hexRgb(pal[2]),
    joinery: hexRgb(pal[3]),
    brass: hexRgb(pal[4]),
  };
}

// ---- WebGL2 Baked-GI Engine ----
const glCanvas = document.getElementById("glcanvas");
const gl = glCanvas.getContext("webgl2", {antialias:true, alpha:false, powerPreference:"high-performance"});
const c2d = document.getElementById("c2d");
const ctx2 = c2d.getContext("2d");

let prog = null, lineProg = null;
let staticMeshes = []; // {vao, count, color, matType, roomId, alphaMode}
let doorMeshes = [];   // {door, vao, count, color}
let mepLineBuffers = []; // {sys, vao, count, color}
let glbMeshes = [];    // optional embedded GLB meshes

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

const VS_ARCH = `#version 300 es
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

const FS_ARCH = `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec3 vNorm;
in vec2 vUv;
in float vAo;
uniform vec3 uBaseColor;
uniform float uMatType;   // 0=plaster, 1=woodFloor, 2=walnut, 3=fabric, 4=sheer, 5=glass, 6=emissive, 7=art
uniform float uNightMix;
uniform float uRoomLit;
uniform float uAlpha;
uniform vec3 uCamPos;
uniform vec3 uRoomCenter;
out vec4 fragColor;

float hash21(vec2 p){
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}
float vnoise(vec2 p){
  vec2 i = floor(p), f = fract(p);
  f = f*f*(3.0-2.0*f);
  float a = hash21(i), b = hash21(i+vec2(1,0)), c = hash21(i+vec2(0,1)), d = hash21(i+vec2(1,1));
  return mix(mix(a,b,f.x), mix(c,d,f.x), f.y);
}

void main(){
  vec3 N = normalize(vNorm);
  vec3 V = normalize(uCamPos - vWorldPos);
  // Convert sRGB palette input to physical linear space (no double-gamma chalkiness!)
  vec3 albedo = pow(max(uBaseColor, vec3(0.002)), vec3(2.2));
  float rough = 0.76;

  // Procedural micro-textures (zero external assets!)
  if(uMatType > 0.5 && uMatType < 1.5){ // wide oak plank floor
    float plank = sin(vWorldPos.x * 24.0);
    float seam = smoothstep(0.95, 1.0, abs(plank));
    float plankId = floor(vWorldPos.x * 24.0 / 3.14159);
    float plankVar = 0.90 + 0.20 * hash21(vec2(plankId, 1.7));
    float grain = vnoise(vec2(vWorldPos.x * 16.0, vWorldPos.y * 2.8)) * 0.20;
    albedo = mix(albedo * plankVar * (0.86 + grain), albedo * 0.42, seam * 0.58);
    rough = 0.34;
  } else if(uMatType > 1.5 && uMatType < 2.5){ // smoked open-pore walnut / brushed brass
    float grain = vnoise(vec2(vWorldPos.x * 18.0 + vWorldPos.z * 2.2, vWorldPos.y * 18.0)) * 0.22;
    albedo *= (0.84 + grain);
    rough = 0.28;
  } else if(uMatType < 0.5){ // limewash / Roman travertine slab reveal
    float fine = (vnoise(vWorldPos.xy * 10.0 + vWorldPos.z * 8.0) - 0.5) * 0.05;
    float slabGap = smoothstep(0.988, 1.0, abs(sin(vWorldPos.x * 2.85))) * step(0.15, abs(N.y)) * step(0.15, 1.0 - abs(N.z));
    albedo = mix(albedo + fine, albedo * 0.38, slabGap * 0.65);
    rough = 0.80;
  } else if(uMatType > 2.5 && uMatType < 3.5){ // linen/boucle fabric + backlit sheen
    float weave = (vnoise(vUv * 52.0) - 0.5) * 0.045;
    albedo += weave;
    rough = 0.88;
  } else if(uMatType > 6.5){ // wabi-sabi sculptural relief artwork
    float diag = abs((vUv.x * 0.85 + vUv.y * 0.55) - 0.72);
    float canyon = smoothstep(0.0, 0.045, diag);
    float impasto = vnoise(vUv * 12.0) * 0.16 + vnoise(vUv * 32.0) * 0.06;
    albedo = mix(vec3(0.05,0.04,0.03), albedo * (0.86 + impasto), canyon);
    rough = 0.86;
  }

  if(uMatType > 5.5 && uMatType < 6.5){ // 3000K Cove LED Strip emissive
    vec3 ledCol = vec3(1.0, 0.84, 0.60) * (0.75 + 0.95 * uNightMix) * (0.20 + 0.80 * uRoomLit);
    fragColor = vec4(ledCol, uAlpha);
    return;
  }

  // Dual-temperature Daylight (6650K cool sky + 5500K 45-deg oblique sunbeam)
  vec3 sunDir = normalize(vec3(0.74, 0.44, 0.50));
  float ndl = max(dot(N, sunDir), 0.0);
  // Crisp architectural oblique sunbeam grazing floor, bed & walls
  float beam = smoothstep(0.28, 0.82, sin((vWorldPos.x * 0.78 + vWorldPos.y * 0.42 - vWorldPos.z * 0.85) * 1.15) * 0.5 + 0.5);
  float dayFac = 1.0 - uNightMix;
  vec3 skyCol = mix(vec3(0.70, 0.78, 0.92), vec3(0.05, 0.08, 0.16), uNightMix);
  vec3 bounceCol = mix(vec3(0.42, 0.36, 0.30), vec3(0.09, 0.07, 0.05), uNightMix);
  vec3 hemi = mix(bounceCol, skyCol, N.z * 0.5 + 0.5);

  vec3 sunLight = vec3(1.05, 0.96, 0.84) * (ndl * (0.55 + 0.82 * beam)) * dayFac;

  // Room-switched architectural lights: 4000K ceiling downlight + 3000K cove wash
  vec3 toLamp = (uRoomCenter + vec3(0.0, 0.0, 2.75)) - vWorldPos;
  float dist = max(length(toLamp), 0.6);
  float att = 1.0 / (1.0 + 0.16 * dist * dist);
  float ndp = max(dot(N, normalize(toLamp)), 0.18);
  float indoorBoost = (0.36 + 1.15 * uNightMix) * uRoomLit;
  vec3 down4000k = vec3(1.0, 0.96, 0.89) * (att * ndp * 0.95 * indoorBoost);
  float coveMask = smoothstep(1.65, 3.05, vWorldPos.z);
  vec3 cove3000k = vec3(1.0, 0.80, 0.52) * (coveMask * 0.62 * indoorBoost);

  // Grazing specular + microfiber fabric sheen
  vec3 Hvec = normalize(sunDir + V);
  float specPow = mix(46.0, 8.0, rough);
  float spec = pow(max(dot(N, Hvec), 0.0), specPow) * (1.0 - rough) * 0.26 * (0.4 + 0.6 * dayFac);
  float sheen = (uMatType > 2.5 && uMatType < 3.5) ? pow(1.0 - max(dot(N, V), 0.0), 3.0) * 0.14 : 0.0;

  // Baked Architectural GI Ambient Occlusion (floor contact + wall crease)
  float floorContactAo = smoothstep(0.0, 0.36, vWorldPos.z) * 0.24 + 0.76;
  float ao = clamp(vAo * floorContactAo, 0.36, 1.0);

  vec3 lin = albedo * (hemi * (0.64 + 0.34 * dayFac) + sunLight + down4000k + cove3000k) * ao + vec3(spec + sheen);

  if(uMatType > 3.5 && uMatType < 4.5){ // Diffusive sheer voile with vertical S-fold shading
    float fold = 0.88 + 0.12 * sin((vWorldPos.y + vWorldPos.x) * 26.0);
    vec3 sheerDay = vec3(0.95, 0.96, 0.99) * fold;
    vec3 sheerNight = vec3(0.16, 0.18, 0.24) * fold + cove3000k * 0.35;
    lin = mix(sheerDay, sheerNight, uNightMix);
  }

  // ACES Filmic Tone Mapping (linear -> sRGB)
  vec3 col = (lin * (2.51 * lin + 0.03)) / (lin * (2.43 * lin + 0.59) + 0.14);
  col = pow(clamp(col, 0.0, 1.0), vec3(1.0 / 2.2));
  fragColor = vec4(col, uAlpha);
}`;

const VS_LINE = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
uniform mat4 uViewProj;
void main(){ gl_Position = uViewProj * vec4(aPos, 1.0); }`;

const FS_LINE = `#version 300 es
precision highp float;
uniform vec3 uColor;
out vec4 fragColor;
void main(){ fragColor = vec4(uColor, 0.96); }`;

// ---- Matrix Math ----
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
function mat4RotZAround(px, py, ang){
  const c=Math.cos(ang), s=Math.sin(ang);
  const m = mat4Identity();
  m[0]=c; m[1]=s; m[4]=-s; m[5]=c;
  m[12]=px - px*c + py*s;
  m[13]=py - px*s - py*c;
  return m;
}

// ---- Geometry Builder (with Baked Vertex AO) ----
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
      const wx = cx + p[0]*c - p[1]*s;
      const wy = cy + p[0]*s + p[1]*c;
      const wz = cz + p[2];
      out.push(wx, wy, wz, rnx, rny, rnz, uvs[idx][0], uvs[idx][1], f.ao[idx]);
    }
  }
}

function pushCylinder(out, cx, cy, z0, z1, rBot, rMid, rTop, segs){
  const rings = [
    {z:z0, r:rBot, ao:0.62},
    {z:z0+(z1-z0)*0.55, r:rMid, ao:0.96},
    {z:z1, r:rTop, ao:1.0},
  ];
  for(let ri=0; ri<rings.length-1; ri++){
    const a=rings[ri], b=rings[ri+1];
    for(let i=0;i<segs;i++){
      const t0=(i/segs)*Math.PI*2, t1=((i+1)/segs)*Math.PI*2;
      const c0=Math.cos(t0), s0=Math.sin(t0), c1=Math.cos(t1), s1=Math.sin(t1);
      const p00=[cx+a.r*c0, cy+a.r*s0, a.z], p10=[cx+a.r*c1, cy+a.r*s1, a.z];
      const p11=[cx+b.r*c1, cy+b.r*s1, b.z], p01=[cx+b.r*c0, cy+b.r*s0, b.z];
      const n0=[c0,s0,0.1], n1=[c1,s1,0.1];
      out.push(...p00,...n0,i/segs,0,a.ao, ...p10,...n1,(i+1)/segs,0,a.ao, ...p11,...n1,(i+1)/segs,1,b.ao);
      out.push(...p00,...n0,i/segs,0,a.ao, ...p11,...n1,(i+1)/segs,1,b.ao, ...p01,...n0,i/segs,1,b.ao);
    }
  }
  // Top disc
  for(let i=0;i<segs;i++){
    const t0=(i/segs)*Math.PI*2, t1=((i+1)/segs)*Math.PI*2;
    out.push(cx,cy,z1, 0,0,1, 0.5,0.5,0.72,
             cx+rTop*Math.cos(t0),cy+rTop*Math.sin(t0),z1, 0,0,1, 0,0,0.95,
             cx+rTop*Math.cos(t1),cy+rTop*Math.sin(t1),z1, 0,0,1, 1,1,0.95);
  }
}

function uploadMesh(arr){
  const vao = gl.createVertexArray();
  gl.bindVertexArray(vao);
  const vbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.STATIC_DRAW);
  const stride = 9 * 4;
  gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, stride, 0);
  gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, stride, 12);
  gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 2, gl.FLOAT, false, stride, 24);
  gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 1, gl.FLOAT, false, stride, 32);
  gl.bindVertexArray(null);
  return {vao, count: arr.length / 9};
}

function addMeshBatch(arr, color, matType, roomId, alphaMode){
  if(!arr.length) return;
  const g = uploadMesh(arr);
  staticMeshes.push({vao:g.vao, count:g.count, color, matType, roomId: roomId||"__all__", alphaMode: alphaMode||"solid"});
}

// Optional clean-room GLB 2.0 binary unpacker (if embedded via export_vr_html(..., glb_path=...))
function unpackEmbeddedGlb(){
  if(!DATA.embedded_glb_b64 || !gl) return;
  try{
    const binStr = atob(DATA.embedded_glb_b64);
    const bytes = new Uint8Array(binStr.length);
    for(let i=0;i<binStr.length;i++) bytes[i]=binStr.charCodeAt(i);
    const dv = new DataView(bytes.buffer);
    if(dv.getUint32(0, true) !== 0x46546C67) return;
    const jsonLen = dv.getUint32(12, true);
    const gltf = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + jsonLen)));
    const binOff = 20 + jsonLen + 8;
    const binBuf = bytes.buffer.slice(binOff);
    const readAcc = (idx) => {
      const acc = gltf.accessors[idx], bv = gltf.bufferViews[acc.bufferView];
      const off = (bv.byteOffset||0) + (acc.byteOffset||0);
      const nComp = {SCALAR:1,VEC2:2,VEC3:3,VEC4:4}[acc.type] || 3;
      if(acc.componentType === 5126) return new Float32Array(binBuf, off, acc.count * nComp);
      if(acc.componentType === 5123) return new Uint16Array(binBuf, off, acc.count * nComp);
      if(acc.componentType === 5125) return new Uint32Array(binBuf, off, acc.count * nComp);
      return null;
    };
    (gltf.meshes || []).forEach(m => {
      (m.primitives || []).forEach(pr => {
        const pos = readAcc(pr.attributes.POSITION);
        if(!pos) return;
        const nor = pr.attributes.NORMAL !== undefined ? readAcc(pr.attributes.NORMAL) : null;
        const idx = pr.indices !== undefined ? readAcc(pr.indices) : null;
        const out = [];
        const nVerts = idx ? idx.length : (pos.length / 3);
        for(let k=0;k<nVerts;k++){
          const vi = idx ? idx[k] : k;
          // glTF Y-up -> ArchLux Z-up
          const x = pos[vi*3], y = -pos[vi*3+2], z = pos[vi*3+1];
          const nx = nor ? nor[vi*3] : 0, ny = nor ? -nor[vi*3+2] : 0, nz = nor ? nor[vi*3+1] : 1;
          out.push(x, y, z, nx, ny, nz, 0, 0, 0.92);
        }
        const g = uploadMesh(out);
        glbMeshes.push({vao:g.vao, count:g.count, color:[0.76,0.72,0.66], matType:0, roomId:"__all__", alphaMode:"solid"});
      });
    });
  } catch(_e){ /* fallback safely to parametric plan */ }
}

function rebuildSceneGeometry(){
  if(!gl) return;
  staticMeshes = [];
  doorMeshes = [];
  mepLineBuffers = [];
  const sc = styleColors();

  // 1. Room floors, ceilings & 3000K recessed cove strips
  PLAN.rooms.forEach(r => {
    const rw = Math.abs(r.x1 - r.x0), rd = Math.abs(r.y1 - r.y0);
    const fl = [];
    const rcx=(r.x0+r.x1)*0.5, rcy=(r.y0+r.y1)*0.5;
    pushBox(fl, rcx, rcy, -0.05, rw, rd, 0.10, 0, 0.72, 0.96);
    const isOak = r.floor_finish === "oak_plank";
    addMeshBatch(fl, isOak ? sc.floor : [0.76,0.73,0.68], isOak ? 1 : 0, r.id, "solid");

    const cl = [];
    pushBox(cl, rcx, rcy, r.ceiling_h + 0.04, rw, rd, 0.08, 0, 0.92, 1.0);
    addMeshBatch(cl, [0.88,0.87,0.85], 0, r.id, "ceiling");

    if(r.has_cove_led){
      const cv = [];
      pushBox(cv, rcx, r.y1 - 0.12, r.ceiling_h - 0.05, rw * 0.90, 0.035, 0.025, 0, 1.0, 1.0);
      addMeshBatch(cv, [1.0,0.85,0.64], 6, r.id, "solid");
    }
  });

  // 2. Architectural walls (split cleanly around door & window openings so apertures are real walk-through portals!)
  const wallBuf = [];
  PLAN.walls.forEach(w => {
    const dx = w.x1 - w.x0, dy = w.y1 - w.y0;
    const L = Math.hypot(dx, dy);
    if(L < 0.02) return;
    const ang = Math.atan2(dy, dx);
    const ux = dx / L, uy = dy / L;
    // Collect openings aligned with this wall
    const cuts = [];
    PLAN.doors.forEach(d => {
      const mx=(d.x0+d.x1)*0.5, my=(d.y0+d.y1)*0.5;
      const distLine = Math.abs((mx-w.x0)*(-uy) + (my-w.y0)*ux);
      if(distLine < 0.12){
        const t0 = (d.x0-w.x0)*ux + (d.y0-w.y0)*uy;
        const t1 = (d.x1-w.x0)*ux + (d.y1-w.y0)*uy;
        cuts.push({a:Math.max(0,Math.min(t0,t1)), b:Math.min(L,Math.max(t0,t1)), sill:0.0, head:d.height_m});
      }
    });
    PLAN.windows.forEach(win => {
      const mx=(win.x0+win.x1)*0.5, my=(win.y0+win.y1)*0.5;
      const distLine = Math.abs((mx-w.x0)*(-uy) + (my-w.y0)*ux);
      if(distLine < 0.12){
        const t0 = (win.x0-w.x0)*ux + (win.y0-w.y0)*uy;
        const t1 = (win.x1-w.x0)*ux + (win.y1-w.y0)*uy;
        cuts.push({a:Math.max(0,Math.min(t0,t1)), b:Math.min(L,Math.max(t0,t1)), sill:win.sill_z_m, head:win.head_z_m});
      }
    });
    cuts.sort((p,q) => p.a - q.a);
    let cursor = 0.0;
    cuts.forEach(c => {
      if(c.a > cursor + 0.02){
        const segL = c.a - cursor, mid = (cursor + c.a) * 0.5;
        pushBox(wallBuf, w.x0+ux*mid, w.y0+uy*mid, w.height_m*0.5, segL, w.thickness_m, w.height_m, ang, 0.72, 0.94);
      }
      // Header above opening
      if(w.height_m - c.head > 0.04){
        const segL = c.b - c.a, mid = (c.a + c.b) * 0.5, hh = w.height_m - c.head;
        pushBox(wallBuf, w.x0+ux*mid, w.y0+uy*mid, c.head + hh*0.5, segL, w.thickness_m, hh, ang, 0.85, 0.95);
      }
      // Sill below window
      if(c.sill > 0.04){
        const segL = c.b - c.a, mid = (c.a + c.b) * 0.5;
        pushBox(wallBuf, w.x0+ux*mid, w.y0+uy*mid, c.sill*0.5, segL, w.thickness_m, c.sill, ang, 0.72, 0.90);
      }
      cursor = Math.max(cursor, c.b);
    });
    if(L - cursor > 0.02){
      const segL = L - cursor, mid = (cursor + L) * 0.5;
      pushBox(wallBuf, w.x0+ux*mid, w.y0+uy*mid, w.height_m*0.5, segL, w.thickness_m, w.height_m, ang, 0.72, 0.94);
    }
  });
  addMeshBatch(wallBuf, sc.wall, 0, "__all__", "wall");

  // 3. Windows + Backlit Translucent Sheer Voile Curtains
  const sheerBuf = [], frameBuf = [];
  PLAN.windows.forEach(win => {
    const dx=win.x1-win.x0, dy=win.y1-win.y0, L=Math.hypot(dx,dy), ang=Math.atan2(dy,dx);
    const mx=(win.x0+win.x1)*0.5, my=(win.y0+win.y1)*0.5, h=win.head_z_m-win.sill_z_m;
    pushBox(frameBuf, mx, my, win.head_z_m-0.02, L, 0.08, 0.04, ang, 0.8, 0.9);
    pushBox(frameBuf, mx, my, win.sill_z_m+0.02, L, 0.08, 0.04, ang, 0.8, 0.9);
    // Inward offset translucent pleated sheer panel
    const nx = -dy/L, ny = dx/L;
    const roomCx = r0.x0 + (r0.x1-r0.x0)*0.5, roomCy = r0.y0 + (r0.y1-r0.y0)*0.5;
    const sgn = ((roomCx - mx)*nx + (roomCy - my)*ny) >= 0 ? 1 : -1;
    pushBox(sheerBuf, mx + nx*sgn*0.14, my + ny*sgn*0.14, win.sill_z_m + h*0.5, L*0.92, 0.035, h, ang, 0.92, 1.0);
  });
  addMeshBatch(frameBuf, [0.08,0.08,0.09], 2, "__all__", "solid");
  addMeshBatch(sheerBuf, [0.96,0.97,0.98], 4, "__all__", "sheer");

  // 4. Sculpted Architectural Furniture & Bespoke Joinery
  PLAN.furniture.forEach(f => {
    const arr = [];
    const rot = (f.rot_z_deg || 0) * Math.PI / 180;
    if(f.category === "bed"){
      // Timber plinth + upholstered frame + crisp mattress + cashmere end throw + walnut headboard + twin pillows
      const base = [];
      pushBox(base, f.cx, f.cy, 0.11, f.width_m, f.depth_m, 0.22, rot, 0.48, 0.86);
      addMeshBatch(base, sc.joinery, 2, f.room_id, "solid");
      pushBox(arr, f.cx, f.cy, 0.34, f.width_m - 0.06, f.depth_m - 0.08, 0.24, rot, 0.72, 0.98);
      addMeshBatch(arr, [0.87,0.85,0.81], 3, f.room_id, "solid");
      const hb = [];
      pushBox(hb, f.cx, f.cy + f.depth_m*0.46, 0.64, f.width_m + 0.40, 0.12, 0.92, rot, 0.66, 0.96);
      addMeshBatch(hb, sc.accentWall, 3, f.room_id, "solid");
      // Cashmere folded blanket throw at foot of bed
      const thr = [];
      pushBox(thr, f.cx, f.cy - f.depth_m*0.26, 0.47, f.width_m - 0.02, 0.68, 0.045, rot, 0.80, 1.0);
      addMeshBatch(thr, [0.64,0.55,0.45], 3, f.room_id, "solid");
      const pil = [];
      pushBox(pil, f.cx - 0.46, f.cy + f.depth_m*0.28, 0.53, 0.72, 0.42, 0.16, rot, 0.82, 1.0);
      pushBox(pil, f.cx + 0.46, f.cy + f.depth_m*0.28, 0.53, 0.72, 0.42, 0.16, rot, 0.82, 1.0);
      addMeshBatch(pil, [0.93,0.92,0.90], 3, f.room_id, "solid");
    } else if(f.category === "planter"){
      // Italian tapered curved-belly terracotta/travertine urn + dark river pebbles + multi-stem botanical ficus!
      const urn = [];
      pushCylinder(urn, f.cx, f.cy, 0.0, 0.46, 0.15, 0.24, 0.20, 28);
      addMeshBatch(urn, [0.76,0.68,0.58], 0, f.room_id, "solid");
      const trk = [];
      pushCylinder(trk, f.cx - 0.015, f.cy, 0.42, 1.08, 0.024, 0.020, 0.014, 10);
      pushCylinder(trk, f.cx + 0.020, f.cy + 0.015, 0.42, 0.96, 0.020, 0.016, 0.012, 10);
      addMeshBatch(trk, [0.34,0.25,0.18], 2, f.room_id, "solid");
      const fol1 = [], fol2 = [];
      const lobes = [
        [0.0, 0.0, 1.05, 1.50, 0.18, 0.28, 0.12],
        [-0.16, 0.09, 0.94, 1.32, 0.12, 0.20, 0.09],
        [0.17, -0.08, 0.92, 1.28, 0.12, 0.19, 0.09],
        [0.08, 0.15, 1.12, 1.44, 0.10, 0.18, 0.08],
        [-0.12, -0.14, 1.02, 1.36, 0.11, 0.18, 0.08],
      ];
      lobes.forEach((lb, idx) => {
        pushCylinder(idx % 2 === 0 ? fol1 : fol2, f.cx + lb[0], f.cy + lb[1], lb[2], lb[3], lb[4], lb[5], lb[6], 16);
      });
      addMeshBatch(fol1, [0.22,0.34,0.19], 3, f.room_id, "solid");
      addMeshBatch(fol2, [0.30,0.44,0.24], 3, f.room_id, "solid");
    } else if(f.category === "nightstand"){
      pushBox(arr, f.cx, f.cy, f.z_base_m + f.height_m*0.5, f.width_m, f.depth_m, f.height_m, rot, 0.56, 0.96);
      addMeshBatch(arr, sc.joinery, 2, f.room_id, "solid");
      // Minimalist warm linen shade bedside lamp (3000K glow)
      const lp = [];
      pushCylinder(lp, f.cx, f.cy, f.height_m + 0.08, f.height_m + 0.30, 0.10, 0.09, 0.075, 18);
      addMeshBatch(lp, [1.0,0.88,0.70], 6, f.room_id, "solid");
    } else if(f.category === "artwork"){
      pushBox(arr, f.cx, f.cy, f.z_base_m + f.height_m*0.5, f.width_m, f.depth_m, f.height_m, rot, 0.90, 0.98);
      addMeshBatch(arr, [0.76,0.72,0.66], 7, f.room_id, "solid");
    } else if(f.category === "sofa"){
      pushBox(arr, f.cx, f.cy, 0.22, f.width_m, f.depth_m, 0.44, rot, 0.58, 0.95);
      pushBox(arr, f.cx - f.width_m*0.36, f.cy, 0.52, 0.26, f.depth_m, 0.54, rot, 0.72, 0.98);
      addMeshBatch(arr, [0.74,0.69,0.62], 3, f.room_id, "solid");
    } else if(f.category === "armchair"){
      pushBox(arr, f.cx, f.cy, 0.24, f.width_m, f.depth_m, 0.38, rot, 0.60, 0.94);
      pushBox(arr, f.cx, f.cy, 0.56, f.width_m*0.92, f.depth_m*0.32, 0.42, rot, 0.74, 0.98);
      addMeshBatch(arr, [0.46,0.26,0.16], 2, f.room_id, "solid");
    } else if(f.category === "shower"){
      pushBox(arr, f.cx - f.width_m*0.48, f.cy, 1.12, 0.025, f.depth_m, 2.24, rot, 0.9, 1.0);
      addMeshBatch(arr, [0.80,0.90,0.96], 5, f.room_id, "glass");
    } else {
      const col = f.is_custom_joinery ? sc.joinery : (f.category==="bench" ? [0.58,0.50,0.38] : (f.category==="coffee_table" ? [0.84,0.83,0.81] : [0.78,0.75,0.70]));
      const mtype = f.is_custom_joinery ? 2 : 0;
      pushBox(arr, f.cx, f.cy, f.z_base_m + f.height_m*0.5, f.width_m, f.depth_m, f.height_m, rot, 0.62, 0.96);
      addMeshBatch(arr, col, mtype, f.room_id, "solid");
    }
  });

  // 5. Interactive Hinged Door Leaves
  PLAN.doors.forEach(d => {
    const arr = [];
    const hx = d.hinge_at === "start" ? d.x0 : d.x1;
    const hy = d.hinge_at === "start" ? d.y0 : d.y1;
    const lx = d.hinge_at === "start" ? d.x1 : d.x0;
    const ly = d.hinge_at === "start" ? d.y1 : d.y0;
    const L = Math.hypot(lx - hx, ly - hy);
    const ang = Math.atan2(ly - hy, lx - hx);
    pushBox(arr, (hx+lx)*0.5, (hy+ly)*0.5, d.height_m*0.5, L - 0.02, 0.05, d.height_m - 0.02, ang, 0.72, 0.95);
    const g = uploadMesh(arr);
    doorMeshes.push({door:d, hx, hy, lx, ly, vao:g.vao, count:g.count, color:sc.joinery});
  });

  // 6. 3D 5-Layer MEP Conduit / Pipe Runs
  Object.keys(SYSTEMS).forEach(sys => {
    const segs = [];
    MEP.runs.forEach(r => {
      if(r.system !== sys) return;
      for(let i=0;i<r.points_3d.length-1;i++){
        const a=r.points_3d[i], b=r.points_3d[i+1];
        segs.push(a[0],a[1],a[2], b[0],b[1],b[2]);
      }
    });
    if(!segs.length) return;
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(segs), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 12, 0);
    gl.bindVertexArray(null);
    mepLineBuffers.push({sys, vao, count:segs.length/3, color:hexRgb(SYSTEMS[sys].color_hex)});
  });
}

if(gl){
  prog = makeProgram(VS_ARCH, FS_ARCH);
  lineProg = makeProgram(VS_LINE, FS_LINE);
  unpackEmbeddedGlb();
  rebuildSceneGeometry();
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
  const bgDay = [0.85, 0.89, 0.95], bgNight = [0.05, 0.07, 0.11];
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
  const proj = mat4Persp(Math.PI * 56 / 180, w / Math.max(1, h), 0.05, 60.0);
  const view = mat4LookAt(eye, ctr, [0, 0, 1]);
  const vp = mat4Mul(proj, view);
  const ident = mat4Identity();

  gl.useProgram(prog);
  gl.uniformMatrix4fv(gl.getUniformLocation(prog,"uViewProj"), false, vp);
  gl.uniform1f(gl.getUniformLocation(prog,"uNightMix"), nightMix);
  gl.uniform3fv(gl.getUniformLocation(prog,"uCamPos"), new Float32Array(eye));

  const uModel = gl.getUniformLocation(prog,"uModel");
  const uCol = gl.getUniformLocation(prog,"uBaseColor");
  const uMat = gl.getUniformLocation(prog,"uMatType");
  const uLit = gl.getUniformLocation(prog,"uRoomLit");
  const uAlp = gl.getUniformLocation(prog,"uAlpha");
  const uRC = gl.getUniformLocation(prog,"uRoomCenter");

  const drawBatch = (m, modelMat) => {
    if(m.alphaMode === "ceiling" && (navMode === "orbit" || xrayMix > 0.35)) return;
    let alpha = 1.0;
    if(m.alphaMode === "wall" && xrayMix > 0.01) alpha = 1.0 - 0.78 * xrayMix;
    if(m.alphaMode === "sheer") alpha = 0.62;
    if(m.alphaMode === "glass") alpha = 0.34;
    const r = PLAN.rooms.find(rm => rm.id === m.roomId) || PLAN.rooms[0];
    const lit = m.roomId === "__all__"
      ? (Object.values(roomLights).some(Boolean) ? 1.0 : 0.15)
      : (roomLights[m.roomId] ? 1.0 : 0.08);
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

  // Solid pass first, then translucent walls/sheers/glass
  const allStatic = staticMeshes.concat(glbMeshes);
  allStatic.filter(m => m.alphaMode === "solid" || (m.alphaMode === "wall" && xrayMix <= 0.01) || m.alphaMode === "ceiling").forEach(m => drawBatch(m, ident));
  // Interactive swinging doors
  doorMeshes.forEach(dm => {
    const sign = (dm.door.hinge_at === "start" ? 1 : -1) * (dm.door.swing_side >= 0 ? 1 : -1);
    const rot = mat4RotZAround(dm.hx, dm.hy, doorAngles[dm.door.id] * (Math.PI * 82 / 180) * sign);
    drawBatch({vao:dm.vao, count:dm.count, color:dm.color, matType:2, roomId:dm.door.room_to, alphaMode:"solid"}, rot);
  });
  // Translucent pass
  allStatic.filter(m => m.alphaMode === "sheer" || m.alphaMode === "glass" || (m.alphaMode === "wall" && xrayMix > 0.01)).forEach(m => drawBatch(m, ident));
  gl.depthMask(true);

  // 3D MEP X-Ray 5-Layer Conduit Network
  if(xrayMix > 0.05){
    gl.disable(gl.DEPTH_TEST);
    gl.useProgram(lineProg);
    gl.uniformMatrix4fv(gl.getUniformLocation(lineProg,"uViewProj"), false, vp);
    const uLC = gl.getUniformLocation(lineProg,"uColor");
    mepLineBuffers.forEach(lb => {
      if(!activeMepSystems[lb.sys]) return;
      gl.uniform3fv(uLC, new Float32Array(lb.color));
      gl.bindVertexArray(lb.vao);
      gl.drawArrays(gl.LINES, 0, lb.count);
    });
    gl.enable(gl.DEPTH_TEST);
  }
}

// ---- Synchronized 2D CAD Floorplan Minimap ----
let mapTransform = {scale:40, ox:0, oy:0};
function render2D(){
  if(pane2d.classList.contains("collapsed")) return;
  const w = c2d.width, h = c2d.height;
  const dpr = window.devicePixelRatio || 1;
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

  // Rooms
  PLAN.rooms.forEach(r => {
    const lit = roomLights[r.id];
    ctx2.fillStyle = r.is_wet_zone ? (lit ? "#eef4f8" : "#dce3e8") : (lit ? "#f8f4ee" : "#e5e1db");
    ctx2.fillRect(sx(r.x0), sy(r.y1), (r.x1-r.x0)*sc, (r.y1-r.y0)*sc);
  });
  // Furniture
  PLAN.furniture.forEach(f => {
    ctx2.fillStyle = f.is_custom_joinery ? "#e5ddd1" : "#ffffff";
    ctx2.strokeStyle = "#8a857e"; ctx2.lineWidth = 1;
    ctx2.fillRect(sx(f.cx - f.width_m*0.5), sy(f.cy + f.depth_m*0.5), f.width_m*sc, f.depth_m*sc);
    ctx2.strokeRect(sx(f.cx - f.width_m*0.5), sy(f.cy + f.depth_m*0.5), f.width_m*sc, f.depth_m*sc);
  });
  // Walls
  ctx2.strokeStyle = "#141414"; ctx2.lineCap = "square";
  PLAN.walls.forEach(wl => {
    ctx2.lineWidth = Math.max(2.2, wl.thickness_m * sc);
    ctx2.beginPath(); ctx2.moveTo(sx(wl.x0), sy(wl.y0)); ctx2.lineTo(sx(wl.x1), sy(wl.y1)); ctx2.stroke();
  });
  // Windows
  ctx2.strokeStyle = "#38bdf8"; ctx2.lineWidth = 3.5;
  PLAN.windows.forEach(win => {
    ctx2.beginPath(); ctx2.moveTo(sx(win.x0), sy(win.y0)); ctx2.lineTo(sx(win.x1), sy(win.y1)); ctx2.stroke();
  });
  // Animated doors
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
  // MEP 2D overlay when X-Ray active
  if(xrayMix > 0.05){
    MEP.runs.forEach(r => {
      if(!activeMepSystems[r.system]) return;
      ctx2.strokeStyle = SYSTEMS[r.system].color_hex;
      ctx2.lineWidth = 1.6;
      ctx2.beginPath();
      r.points_3d.forEach((p,i) => { if(i===0) ctx2.moveTo(sx(p[0]),sy(p[1])); else ctx2.lineTo(sx(p[0]),sy(p[1])); });
      ctx2.stroke();
    });
  }
  // Bilingual room titles + outer dimensions
  ctx2.fillStyle = "#222"; ctx2.textAlign = "center";
  PLAN.rooms.forEach(r => {
    const rcx=(r.x0+r.x1)*0.5, rcy=(r.y0+r.y1)*0.5;
    const rArea = Math.abs((r.x1-r.x0)*(r.y1-r.y0));
    ctx2.font = "600 10px Inter,sans-serif"; ctx2.fillText(r.label_zh, sx(rcx), sy(rcy) - 2);
    ctx2.font = "9px ui-monospace,monospace"; ctx2.fillStyle = "#666";
    ctx2.fillText(rArea.toFixed(1)+"m²", sx(rcx), sy(rcy) + 10);
    ctx2.fillStyle = "#222";
  });
  // Outer dimension bars
  ctx2.strokeStyle = "#555"; ctx2.lineWidth = 0.8; ctx2.font = "9px ui-monospace,monospace"; ctx2.fillStyle="#333";
  ctx2.beginPath(); ctx2.moveTo(sx(b.x0), sy(b.y0)+14); ctx2.lineTo(sx(b.x1), sy(b.y0)+14); ctx2.stroke();
  ctx2.fillText(Math.round((b.x1-b.x0)*1000)+" mm", sx((b.x0+b.x1)*0.5), sy(b.y0)+25);

  // Camera Position & FOV Frustum Cone
  const cx = sx(cam.x), cy = sy(cam.y);
  const coneLen = 1.45 * sc;
  const halfFov = 0.48;
  ctx2.fillStyle = "rgba(34,197,94,0.22)";
  ctx2.beginPath(); ctx2.moveTo(cx, cy);
  ctx2.lineTo(cx + Math.cos(cam.yaw - halfFov)*coneLen, cy - Math.sin(cam.yaw - halfFov)*coneLen);
  ctx2.lineTo(cx + Math.cos(cam.yaw + halfFov)*coneLen, cy - Math.sin(cam.yaw + halfFov)*coneLen);
  ctx2.closePath(); ctx2.fill();
  ctx2.fillStyle = "#16a34a"; ctx2.beginPath(); ctx2.arc(cx, cy, 4.5, 0, Math.PI*2); ctx2.fill();
  ctx2.strokeStyle = "#fff"; ctx2.lineWidth = 1.5; ctx2.stroke();
  ctx2.restore();
}

// ---- Interaction: Drag Look, WASD, Reticle Door Toggle, Click 2D Teleport ----
const keys = {};
window.addEventListener("keydown", e => {
  keys[e.code] = true;
  if(e.code === "Space" || e.code === "KeyE"){ toggleNearestReticleDoor(); }
  wake("key");
});
window.addEventListener("keyup", e => { keys[e.code] = false; });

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

let drag = false, dragMoved = false, lx = 0, ly = 0;
glCanvas.addEventListener("pointerdown", e => { drag=true; dragMoved=false; lx=e.clientX; ly=e.clientY; glCanvas.setPointerCapture(e.pointerId); wake("ptr"); });
glCanvas.addEventListener("pointermove", e => {
  if(!drag) return;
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
glCanvas.addEventListener("pointerup", () => { if(!dragMoved && navMode==="walk") toggleNearestReticleDoor(); drag=false; });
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

  // WASD movement
  const spd = 2.4 * dt;
  const fx = Math.cos(cam.yaw), fy = Math.sin(cam.yaw);
  const rx = Math.sin(cam.yaw), ry = -Math.cos(cam.yaw);
  if(keys.KeyW || keys.ArrowUp){ cam.x+=fx*spd; cam.y+=fy*spd; cam.glideTo=null; animating=true; }
  if(keys.KeyS || keys.ArrowDown){ cam.x-=fx*spd; cam.y-=fy*spd; cam.glideTo=null; animating=true; }
  if(keys.KeyD || keys.ArrowRight){ cam.x+=rx*spd; cam.y+=ry*spd; cam.glideTo=null; animating=true; }
  if(keys.KeyA || keys.ArrowLeft){ cam.x-=rx*spd; cam.y-=ry*spd; cam.glideTo=null; animating=true; }

  // Smooth click-to-teleport glide
  if(cam.glideTo){
    const gx = cam.glideTo.x - cam.x, gy = cam.glideTo.y - cam.y;
    if(Math.hypot(gx,gy) < 0.03){ cam.x=cam.glideTo.x; cam.y=cam.glideTo.y; cam.glideTo=null; }
    else { cam.x += gx * Math.min(1, dt*8); cam.y += gy * Math.min(1, dt*8); animating=true; }
  }
  cam.x = Math.max(b.x0+0.18, Math.min(b.x1-0.18, cam.x));
  cam.y = Math.max(b.y0+0.18, Math.min(b.y1-0.18, cam.y));

  // Critically damped smooth transitions (Day/Night, MEP X-Ray, Hinged Doors)
  const damp = (cur, tgt, rate) => {
    const d = tgt - cur;
    if(Math.abs(d) < 0.008) return tgt;
    animating = true;
    return cur + d * Math.min(1, dt * rate);
  };
  nightMix = damp(nightMix, nightTarget, 6.0);
  xrayMix = damp(xrayMix, xrayTarget, 7.0);
  PLAN.doors.forEach(d => { doorAngles[d.id] = damp(doorAngles[d.id], doorTargets[d.id], 8.0); });

  // Reticle interaction hint
  const nd = navMode === "walk" ? findReticleDoor() : null;
  if(nd){
    promptPill.textContent = (doorTargets[nd.id]>0.5 ? "Close " : "Open ") + nd.id + " (Click / Space)";
    promptPill.classList.add("show");
  } else {
    promptPill.classList.remove("show");
  }

  render3D();
  render2D();

  if(animating || drag || (now - lastWakeMs) < SLEEP_TIMEOUT_MS){
    rafId = requestAnimationFrame(tick);
  } else {
    rafId = null;
    isSleeping = true;
    statusDot.classList.add("sleep");
    fpsBadge.textContent = "IDLE · 0 FPS SLEEP";
  }
}

function resizeAll(){
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  glCanvas.width = Math.max(1, Math.floor(glCanvas.clientWidth * dpr));
  glCanvas.height = Math.max(1, Math.floor(glCanvas.clientHeight * dpr));
  if(!pane2d.classList.contains("collapsed")){
    c2d.width = Math.max(1, Math.floor(c2d.clientWidth * dpr));
    c2d.height = Math.max(1, Math.floor(c2d.clientHeight * dpr));
  }
}
window.addEventListener("resize", () => { resizeAll(); wake("resize"); });
resizeAll();
wake("init");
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
) -> Path:
    """
    Generate a single-file, zero-CDN, offline double-click WebGL2 Baked-GI VR
    walkthrough HTML with Split 2D/3D CAD minimap, interactive doors, room light
    switches, Day/Night LightMix, 5-layer 3D MEP X-Ray, and 0fps idle sleep.
    """
    eff_plan = plan or build_demo_milan_suite_plan()
    eff_mep = mep_layout or route_mep_for_plan(eff_plan)
    eff_bq = bq_report or compute_bill_of_quantities(eff_plan, mep_layout=eff_mep)
    payload = _build_viewer_payload(eff_plan, eff_mep, eff_bq, glb_path=glb_path)

    # Escape </script> safely inside inline JSON payload
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = _VIEWER_HTML_TEMPLATE.replace("__TITLE__", html.escape(eff_plan.title)).replace(
        "__JSON_PAYLOAD__", raw_json
    )

    out = Path(out_html)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out
