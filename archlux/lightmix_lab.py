"""
ArchLux Zero-CDN Interactive LightMix & Studio Post-Stack Lab Exporter (v0.6.3)
===============================================================================

Packages either:
  * the 4 clean-room multi-scene benchmark rooms (`S01..S04`), OR
  * one or more real Blender 5.2+ Multi-Layer Studio `.exr` renders

into a 100% offline, zero-CDN, single-file interactive HTML5 darkroom where
architects, look-dev artists, and clients can interactively adjust:
  * 5 linear LightMix channels (`LG_Sky`, `LG_Sun`, `LG_CoveLED`, `LG_Pendant`,
    `LG_Downlight`) plus live Kelvin tint shifting on `LG_CoveLED`
  * Localized `LG_Sun` wall hot-spot soft shoulder
  * 200mm highlight-protected `AO` crevice multiply
  * IEEE-754 `Cryptomatte` material-selective dark-wood shadow recovery (+EV)
  * `Reflect` grazing pop, `Trans` backlit glow, and `Depth` aerial perspective
  * ACES 2.0 darkroom with log-domain shadow-detail lift, Before/After drag split,
    8-channel pass inspector, live `G5/G6/G12` optical badges, and `StudioStackConfig`
    JSON export — running at event-driven `0 fps` idle sleep.
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image

from archlux import __version__
from archlux.lint_gate import lint_studio_layers
from archlux.studio_benchmark import BENCHMARK_SCENE_SPECS, build_synthetic_studio_scene
from archlux.studio_stack import (
    EXTENDED_LIGHTGROUPS,
    StudioLayers,
    StudioStackConfig,
    load_multilayer_exr,
    select_dark_wood_mask,
    solve_adaptive_lightmix,
)


def _resize_array(arr: np.ndarray, target_w: int, target_h: int, *, nearest: bool = False) -> np.ndarray:
    h, w = arr.shape[:2]
    if w == target_w and h == target_h:
        return arr
    # Fast bilinear/nearest resize in float32 via PIL per-channel to preserve HDR range cleanly
    resample = Image.Resampling.NEAREST if nearest else Image.Resampling.BILINEAR
    if arr.ndim == 2:
        im = Image.fromarray(arr.astype(np.float32), mode="F").resize((target_w, target_h), resample)
        return np.asarray(im, dtype=np.float32)
    chans = []
    for c in range(arr.shape[2]):
        im = Image.fromarray(arr[:, :, c].astype(np.float32), mode="F").resize((target_w, target_h), resample)
        chans.append(np.asarray(im, dtype=np.float32))
    return np.stack(chans, axis=-1).astype(np.float32)


def _encode_hdr_png_b64(
    arr: np.ndarray,
    *,
    max_scale: float | None = None,
    gamma_sqrt: bool = True,
    use_webp: bool = False,
) -> dict[str, Any]:
    """
    Encode a linear float32 HxW or HxWx3 pass as a compact PNG/WebP data URI
    with exact `scale` metadata so the browser reconstructs float32 linear HDR:
      if gamma_sqrt: linear = (u8 / 255.0) ** 2 * scale
      else:          linear = (u8 / 255.0) * scale
    """
    a = np.maximum(np.nan_to_num(np.asarray(arr, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0), 0.0)
    peak = float(np.max(a)) if a.size else 0.0
    scale = float(max_scale) if max_scale is not None else max(peak, 1e-4)
    norm = np.clip(a / max(scale, 1e-6), 0.0, 1.0)
    enc = np.sqrt(norm) if gamma_sqrt else norm
    u8 = np.clip(np.rint(enc * 255.0), 0, 255).astype(np.uint8)
    mode = "L" if u8.ndim == 2 else "RGB"
    buf = io.BytesIO()
    if use_webp and mode == "RGB":
        Image.fromarray(u8, mode=mode).save(buf, format="WEBP", quality=92, method=6)
        mime = "image/webp"
    else:
        Image.fromarray(u8, mode=mode).save(buf, format="PNG", optimize=True, compress_level=9)
        mime = "image/png"
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "uri": f"data:{mime};base64,{b64}",
        "scale": round(scale, 5),
        "sqrt": bool(gamma_sqrt),
        "channels": 1 if mode == "L" else 3,
    }


def _pack_scene_payload(
    scene_id: str,
    title: str,
    layers: StudioLayers,
    *,
    max_width: int = 256,
    stress_profile: str = "",
) -> dict[str, Any]:
    h, w = layers.beauty.shape[:2]
    if max_width > 0 and w > max_width:
        tw = int(max_width)
        th = max(16, int(round(h * (tw / float(w)))))
    else:
        tw, th = w, h

    cfg = StudioStackConfig()
    solved_gains, lm_diag = solve_adaptive_lightmix(layers, cfg)
    g21 = lint_studio_layers(layers, label=scene_id, strict=False)
    dw_mask, dw_mats = select_dark_wood_mask(layers, cfg)

    passes: dict[str, Any] = {
        "beauty": _encode_hdr_png_b64(_resize_array(layers.beauty, tw, th), use_webp=True),
    }
    lg_keys: list[str] = []
    for k in EXTENDED_LIGHTGROUPS:
        if k in layers.lightgroups:
            lg_keys.append(k)
            passes[k] = _encode_hdr_png_b64(_resize_array(layers.lightgroups[k], tw, th), use_webp=True)
    for k in layers.lightgroups:
        if k not in lg_keys:
            lg_keys.append(k)
            passes[k] = _encode_hdr_png_b64(_resize_array(layers.lightgroups[k], tw, th), use_webp=True)

    if layers.ao is not None:
        passes["ao"] = _encode_hdr_png_b64(_resize_array(layers.ao, tw, th), max_scale=1.0, gamma_sqrt=False)
    if layers.diff_col is not None:
        passes["diff_col"] = _encode_hdr_png_b64(
            _resize_array(layers.diff_col, tw, th), max_scale=1.0, gamma_sqrt=False, use_webp=True
        )
    if dw_mask is not None:
        passes["wood_mask"] = _encode_hdr_png_b64(_resize_array(dw_mask, tw, th), max_scale=1.0, gamma_sqrt=False)
    if layers.reflect is not None:
        passes["reflect"] = _encode_hdr_png_b64(_resize_array(layers.reflect, tw, th), use_webp=True)
    if layers.trans is not None:
        passes["trans"] = _encode_hdr_png_b64(_resize_array(layers.trans, tw, th), use_webp=True)
    if layers.depth is not None:
        d_clamped = np.where((layers.depth > 0.1) & (layers.depth < 80.0), layers.depth, 0.0).astype(np.float32)
        passes["depth"] = _encode_hdr_png_b64(_resize_array(d_clamped, tw, th, nearest=True), max_scale=20.0, gamma_sqrt=False)

    return {
        "scene_id": scene_id,
        "title": title,
        "stress_profile": stress_profile,
        "width": tw,
        "height": th,
        "room_archetype": lm_diag.get("room_archetype", "unknown"),
        "sun_hotspot_detected": bool(lm_diag.get("sun_hotspot_detected", False)),
        "lightgroup_keys": lg_keys,
        "solved_gains": {k: round(float(solved_gains.get(k, 1.0)), 3) for k in lg_keys},
        "dark_wood_materials": dw_mats,
        "g21_passed": bool(g21.passed),
        "g21_residual": g21.summary.get("lightgroup_energy_residual"),
        "passes": passes,
    }


_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ArchLux __VERSION__ LightMix &amp; Studio Post-Stack Lab — Zero-CDN Interactive HDR Darkroom</title>
<style>
:root{--bg:#FFFFFF;--panel:#f4f6f6;--line:#c3ceca;--ink:#182b29;--mute:#4d605b;--sig:#ba361c;--ok:#22c55e;--warn:#f59e0b;--mono:ui-monospace,"SF Mono","JetBrains Mono",Menlo,Consolas,monospace;--sans:"Inter","Helvetica Neue",Helvetica,Arial,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:400 13px/1.45 var(--sans);min-height:100vh;display:flex;flex-direction:column;font-variant-numeric:tabular-nums}
header{border-bottom:1px solid var(--line);padding:12px 20px;display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap;background:var(--bg)}
.brand{margin:0;font:700 16px var(--sans);letter-spacing:-.02em;display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.brand i{font-style:normal;color:var(--sig)}
.brand span{font:500 11px var(--mono);color:var(--mute);text-transform:uppercase;letter-spacing:.08em}
.top-links{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.top-links a,.btn{appearance:none;background:none;border:1px solid var(--line);color:var(--ink);padding:6px 11px;font:500 11px/1 var(--mono);text-transform:uppercase;letter-spacing:.06em;text-decoration:none;cursor:pointer}
.top-links a:hover,.btn:hover{border-color:var(--sig);color:#fff;background:var(--sig)}
.btn.pri{background:var(--sig);border-color:var(--sig);color:#fff}
.btn.active{border-color:var(--ink);background:var(--ink);color:white}
.layout{flex:1;display:grid;grid-template-columns:1fr 340px;min-height:0}
.stage-col{display:flex;flex-direction:column;border-right:1px solid var(--line);min-width:0}
.bar{display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:10px 16px;border-bottom:1px solid var(--line);background:var(--bg)}
.bar .label{font:500 10px var(--mono);color:var(--mute);text-transform:uppercase;letter-spacing:.08em;margin-right:4px}
.canvas-wrap{flex:1;display:grid;place-items:center;padding:18px;background:#090b0d;position:relative;overflow:hidden;min-height:360px}
.viewport{position:relative;width:100%;max-width:960px;aspect-ratio:16/9;background:#000;border:1px solid var(--line);user-select:none;touch-action:none}
.viewport canvas{width:100%;height:100%;display:block;image-rendering:auto}
#splitSlider{position:absolute;inset:0;width:100%;height:100%;margin:0;cursor:ew-resize;opacity:0}
.viewport:focus-within{outline:3px solid #70d3ff;outline-offset:3px}
.split-line{position:absolute;top:0;bottom:0;left:50%;width:2px;margin-left:-1px;background:#fff;pointer-events:none;display:none;box-shadow:0 0 0 1px rgba(0,0,0,.4)}
.split-tag{pointer-events:none;max-width:44%;position:absolute;bottom:10px;font:600 10px/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;background:rgba(14,16,19,.86);color:#fff;padding:5px 8px;border:1px solid rgba(255,255,255,.2);pointer-events:none;display:none}
.split-tag.l{left:10px}.split-tag.r{right:10px}
.idle-pill{pointer-events:none;position:absolute;top:10px;right:10px;font:600 10px/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;padding:5px 8px;background:rgba(14,16,19,.85);border:1px solid var(--line);color:var(--ok)}
.hud{display:grid;grid-template-columns:repeat(6,1fr);border-top:1px solid var(--line);background:var(--bg)}
.hud-cell{min-inline-size:0;overflow-wrap:anywhere;padding:10px 12px;border-right:1px solid var(--line)}
.hud-cell:last-child{border-right:0}
.hud-cell small{display:block;font:500 10px/1.2 var(--mono);color:var(--mute);text-transform:uppercase;letter-spacing:.06em;margin-bottom:4px}
.hud-cell b{font:600 14px/1.1 var(--mono);display:block}
.pill{display:inline-block;padding:2px 6px;font:600 10px/1.2 var(--mono);border-radius:2px;margin-right:4px}
.pill.pass{background:rgba(34,197,94,.16);color:#14552c;border:1px solid rgba(34,197,94,.4)}
.pill.fail{background:rgba(217,58,28,.2);color:#7e200a;border:1px solid rgba(217,58,28,.5)}
.ctrl-col{background:var(--panel);overflow-y:auto;padding:14px 16px;display:flex;flex-direction:column;gap:14px}
.grp{border:1px solid var(--line);padding:11px 12px;background:var(--bg)}
.grp h2{margin:0 0 10px;font:600 11px/1 var(--mono);text-transform:uppercase;letter-spacing:.09em;color:var(--mute);display:flex;justify-content:space-between;align-items:center}
.row{margin-bottom:9px}
.row:last-child{margin-bottom:0}
.row-head{display:flex;justify-content:space-between;font:500 11px/1.2 var(--mono);margin-bottom:4px}
.row-head span.val{color:var(--ink)}
.row input[type=range]{width:100%;min-height:24px;accent-color:var(--sig);cursor:pointer;margin:0}
.presets{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.chk{display:flex;align-items:center;gap:7px;font:500 11px var(--mono);color:var(--ink);cursor:pointer;margin-top:6px}
.chk input{accent-color:var(--sig)}
.meta-note{font:400 11px/1.45 var(--mono);color:var(--mute);border-top:1px solid var(--line);padding-top:8px}
@media(max-width:960px){.layout{grid-template-columns:1fr}.stage-col{border-right:0;border-bottom:1px solid var(--line)}.hud{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:385px){.hud{grid-template-columns:repeat(2,minmax(0,1fr))}}
:focus-visible{outline:3px solid #0765aa;outline-offset:2px}
</style>
</head>
<body>
<header>
  <h1 class="brand">Arch<i>Lux</i> __VERSION__ <span>LightMix &amp; Studio Post-Stack Lab · Zero-CDN</span></h1>
  <div class="top-links">
    <a href="index.html">Overview</a>
    <a href="viewer_demo.html">Baked-GI VR</a>
    <a href="swatch_lab.html">Swatch PBR Lab</a>
    <button class="btn pri" id="btnExportJson" type="button">Export Studio JSON</button>
  </div>
</header>

<main class="layout">
  <div class="stage-col">
    <div class="bar" id="sceneBar"><span class="label">Room</span></div>
    <div class="bar" id="viewBar"><span class="label">Inspect</span></div>
    <div class="canvas-wrap">
      <div class="viewport" id="viewport">
        <canvas id="canvas" aria-label="Lighting preview"></canvas>
        <input type="range" min="5" max="95" value="50" id="splitSlider" aria-label="Raw and graded split position" hidden>
        <div class="split-line" id="splitLine"></div>
        <div class="split-tag l" id="splitL">Baseline Raw Beauty</div>
        <div class="split-tag r" id="splitR">ArchLux Studio Stack</div>
        <div class="idle-pill" id="idlePill">IDLE · 0 FPS</div>
      </div>
    </div>
    <div class="hud">
      <div class="hud-cell"><small>Room Archetype</small><b id="hudArch">-</b></div>
      <div class="hud-cell"><small>Wall R-B Cast</small><b id="hudWallRb">-</b></div>
      <div class="hud-cell"><small>Wood Shadow Lift</small><b id="hudWoodLift">-</b></div>
      <div class="hud-cell"><small>Black Crush &lt;0.02</small><b id="hudCrush">-</b></div>
      <div class="hud-cell"><small>Highlight p99.5</small><b id="hudP995">-</b></div>
      <div class="hud-cell"><small>Live Optical Gates</small><div id="hudGates">-</div></div>
    </div>
  </div>

  <aside class="ctrl-col">
    <div class="grp">
      <h2>Quick Presets <span id="g21Badge"></span></h2>
      <div class="presets">
        <button class="btn active" id="preAuto" type="button">Auto-Solve</button>
        <button class="btn" id="preRaw" type="button">Raw Baseline</button>
        <button class="btn" id="preCozy" type="button">Evening 3000K</button>
        <button class="btn" id="preCrisp" type="button">Crisp Daylight</button>
      </div>
    </div>

    <div class="grp">
      <h2>1. Linear LightMix Channels</h2>
      <div id="lgSliders"></div>
      <div class="row">
        <div class="row-head"><label for="slCoveK">CoveLED Kelvin Tint</label><span class="val" id="valCoveK">3000 K</span></div>
        <input id="slCoveK" type="range" min="2600" max="3600" step="50" value="3000">
      </div>
      <label class="chk"><input id="chkSunCap" type="checkbox" checked> Sun-Patch Hot-Spot Soft Cap (1.65)</label>
    </div>

    <div class="grp">
      <h2>2. Studio Linear Post-Stack</h2>
      <div class="row">
        <div class="row-head"><label for="slAO">200mm AO Crevice Multiply</label><span class="val" id="valAO">10%</span></div>
        <input id="slAO" type="range" min="0" max="0.30" step="0.01" value="0.10">
      </div>
      <div class="row">
        <div class="row-head"><label for="slWood">Cryptomatte Wood Recovery</label><span class="val" id="valWood">+0.55 EV</span></div>
        <input id="slWood" type="range" min="0" max="1.20" step="0.05" value="0.55">
      </div>
      <div class="row">
        <div class="row-head"><label for="slRefl">Reflect Grazing Pop</label><span class="val" id="valRefl">16%</span></div>
        <input id="slRefl" type="range" min="0" max="0.40" step="0.01" value="0.16">
      </div>
      <div class="row">
        <div class="row-head"><label for="slTrans">Trans Backlit Glow</label><span class="val" id="valTrans">18%</span></div>
        <input id="slTrans" type="range" min="0" max="0.40" step="0.01" value="0.18">
      </div>
      <div class="row">
        <div class="row-head"><label for="slDepth">Depth Aerial Veil (&gt;5.5m)</label><span class="val" id="valDepth">2.0%</span></div>
        <input id="slDepth" type="range" min="0" max="0.10" step="0.005" value="0.02">
      </div>
    </div>

    <div class="grp">
      <h2>3. ACES 2.0 Optical Darkroom</h2>
      <div class="row">
        <div class="row-head"><label for="slEv">Exposure Offset</label><span class="val" id="valEv">0.00 EV</span></div>
        <input id="slEv" type="range" min="-1.5" max="1.5" step="0.05" value="0.0">
      </div>
      <div class="row">
        <div class="row-head"><label for="slShad">Shadow Detail Lift</label><span class="val" id="valShad">2.00</span></div>
        <input id="slShad" type="range" min="0" max="3.0" step="0.1" value="2.0">
      </div>
      <div class="row">
        <div class="row-head"><label for="slSat">Saturation</label><span class="val" id="valSat">0.86</span></div>
        <input id="slSat" type="range" min="0.60" max="1.20" step="0.02" value="0.86">
      </div>
      <label class="chk"><input id="chkAutoEv" type="checkbox" checked> Auto-Normalize Midtone Exposure</label>
    </div>

    <div class="grp">
      <h2>4. Temporal LightMix Curve (G32)</h2>
      <div class="row">
        <div class="row-head"><label for="slTimeOfDay">Day &rarr; Evening Scrubber (C2)</label><span class="val" id="valTimeOfDay">10:00 Morning</span></div>
        <input id="slTimeOfDay" type="range" min="0" max="100" step="1" value="0">
      </div>
    </div>

    <div class="meta-note" id="sceneNote">Zero external CDN · Event-driven 0 fps idle sleep · Runs 100% locally in browser.</div>
  </aside>
</main>

<script>
window.__ARCHLUX_LIGHTMIX_DATA__ = __PAYLOAD_JSON__;
(function(){
  const DATA = window.__ARCHLUX_LIGHTMIX_DATA__;
  const $ = id => document.getElementById(id);
  const canvas = $("canvas"), ctx = canvas.getContext("2d");
  const VIEWS = [
    ["final","Final ACES 2.0"],
    ["split","Split Before / After"],
    ["raw","Raw Baseline"],
    ["ao","AO Pass"],
    ["diff_col","DiffCol Albedo"],
    ["wood_mask","Cryptomatte Wood"],
    ["reflect","Reflect"],
    ["trans","Trans"],
    ["depth","Depth Z"]
  ];
  let curIdx = 0, viewMode = "final", splitPos = 0.5;
  const cache = new Map();
  const state = {
    gains: {}, coveK: 3000, sunCap: true,
    ao: 0.10, woodEv: 0.55, refl: 0.16, trans: 0.18, depth: 0.02,
    ev: 0.0, shad: 2.0, sat: 0.86, autoEv: true
  };

  function kelvinToRgb(k){
    const t = Math.max(1500, Math.min(12000, k)) / 100;
    let r, g, b;
    if (t <= 66){
      r = 255;
      g = 99.4708025861 * Math.log(t) - 161.1195681661;
      b = t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
    } else {
      r = 329.698727446 * Math.pow(t - 60, -0.1332047592);
      g = 288.1221695283 * Math.pow(t - 60, -0.0755148492);
      b = 255;
    }
    const lin = v => Math.pow(Math.max(0, Math.min(255, v)) / 255, 2.2);
    const out = [lin(r), lin(g), lin(b)];
    const m = Math.max(out[0], out[1], out[2], 1e-4);
    return [out[0]/m, out[1]/m, out[2]/m];
  }
  function kelvinShift(fromK, toK){
    const s = kelvinToRgb(fromK), d = kelvinToRgb(toK);
    const r = [d[0]/Math.max(s[0],1e-4), d[1]/Math.max(s[1],1e-4), d[2]/Math.max(s[2],1e-4)];
    const lum = 0.2126*r[0] + 0.7152*r[1] + 0.0722*r[2];
    return [r[0]/lum, r[1]/lum, r[2]/lum];
  }

  function decodePass(meta, w, h){
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const oc = document.createElement("canvas");
        oc.width = w; oc.height = h;
        const octx = oc.getContext("2d");
        octx.drawImage(img, 0, 0, w, h);
        const px = octx.getImageData(0, 0, w, h).data;
        const n = w * h;
        const out = new Float32Array(n * meta.channels);
        const sc = meta.scale, sq = meta.sqrt;
        if (meta.channels === 1){
          for (let i = 0; i < n; i++){
            let v = px[i * 4] / 255;
            out[i] = (sq ? v * v : v) * sc;
          }
        } else {
          for (let i = 0; i < n; i++){
            let r = px[i*4]/255, g = px[i*4+1]/255, b = px[i*4+2]/255;
            out[i*3]   = (sq ? r*r : r) * sc;
            out[i*3+1] = (sq ? g*g : g) * sc;
            out[i*3+2] = (sq ? b*b : b) * sc;
          }
        }
        resolve(out);
      };
      img.onerror = reject;
      img.src = meta.uri;
    });
  }

  async function loadScene(idx){
    if (cache.has(idx)) return cache.get(idx);
    const s = DATA.scenes[idx];
    const decoded = {};
    const keys = Object.keys(s.passes);
    await Promise.all(keys.map(async k => { decoded[k] = await decodePass(s.passes[k], s.width, s.height); }));
    cache.set(idx, decoded);
    return decoded;
  }

  function aces2(x){
    // Smooth ACES filmic tone curve + soft highlight shoulder
    const a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
    let y = Math.max(0, (x * (a * x + b)) / (x * (c * x + d) + e));
    if (y > 0.90) y = 0.90 + 0.095 * Math.tanh((y - 0.90) / 0.095);
    return Math.min(0.996, y);
  }
  function linToSrgb(x){
    const c = Math.max(0, Math.min(1, x));
    return c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055;
  }

  function applyVfb(lin, n, opts){
    const out = new Float32Array(n * 3);
    // Auto exposure from interior median
    let evGain = Math.pow(2, opts.ev);
    if (opts.autoEv){
      const sample = [];
      const stride = Math.max(1, Math.floor(n / 2048));
      for (let i = 0; i < n; i += stride){
        const l = 0.2126*lin[i*3] + 0.7152*lin[i*3+1] + 0.0722*lin[i*3+2];
        if (l > 0.004 && l < 2.5) sample.push(l);
      }
      if (sample.length > 16){
        sample.sort((a,b) => a - b);
        const med = sample[sample.length >> 1];
        evGain *= Math.max(0.25, Math.min(4.5, 0.24 / Math.max(med, 0.005)));
      }
    }
    const shad = opts.shad, sat = opts.sat, ped = opts.pedestal;
    for (let i = 0; i < n; i++){
      let r = lin[i*3] * evGain, g = lin[i*3+1] * evGain, b = lin[i*3+2] * evGain;
      r = aces2(r); g = aces2(g); b = aces2(b);
      if (shad > 0.01){
        const l = Math.max(1e-5, 0.2126*r + 0.7152*g + 0.0722*b);
        const logd = Math.log10(l / 0.010);
        const sigma = logd < 0 ? 0.90 : 0.50;
        const lift = 1 + 0.36 * shad * Math.exp(-0.5 * (logd / sigma) * (logd / sigma));
        r = Math.min(0.996, r * lift + ped);
        g = Math.min(0.996, g * lift + ped);
        b = Math.min(0.996, b * lift + ped);
      }
      let sr = linToSrgb(r), sg = linToSrgb(g), sb = linToSrgb(b);
      const sl = 0.2126*sr + 0.7152*sg + 0.0722*sb;
      sr = Math.max(0, Math.min(1, sl + (sr - sl) * sat));
      sg = Math.max(0, Math.min(1, sl + (sg - sl) * sat));
      sb = Math.max(0, Math.min(1, sl + (sb - sl) * sat));
      out[i*3] = sr; out[i*3+1] = sg; out[i*3+2] = sb;
    }
    return out;
  }

  function composeLinear(s, dec){
    const n = s.width * s.height;
    const rgb = new Float32Array(dec.beauty);
    const coveTint = kelvinShift(3000, state.coveK);
    for (const k of s.lightgroup_keys){
      const lg = dec[k];
      if (!lg) continue;
      const g = state.gains[k] ?? 1.0;
      const t = k === "LG_CoveLED" ? coveTint : [1, 1, 1];
      const isSunCap = k === "LG_Sun" && state.sunCap;
      for (let i = 0; i < n; i++){
        const idx = i * 3;
        let nr = lg[idx]*g*t[0], ng = lg[idx+1]*g*t[1], nb = lg[idx+2]*g*t[2];
        if (isSunCap){
          const l = 0.2126*nr + 0.7152*ng + 0.0722*nb;
          if (l > 1.65){
            const ex = l - 1.65;
            const nl = 1.65 + (ex * 0.65) / (ex + 0.65);
            const sc = nl / l;
            nr *= sc; ng *= sc; nb *= sc;
          }
        }
        rgb[idx]   = Math.max(0, rgb[idx]   + (nr - lg[idx]));
        rgb[idx+1] = Math.max(0, rgb[idx+1] + (ng - lg[idx+1]));
        rgb[idx+2] = Math.max(0, rgb[idx+2] + (nb - lg[idx+2]));
      }
    }
    if (dec.ao && state.ao > 1e-4){
      const ao = dec.ao, st = state.ao;
      for (let i = 0; i < n; i++){
        const idx = i * 3;
        const l = 0.2126*rgb[idx] + 0.7152*rgb[idx+1] + 0.0722*rgb[idx+2];
        const t = Math.max(0, Math.min(1, (l - 0.55) / 0.80));
        const hi = t * t * (3 - 2 * t);
        const f = 1 - st * (1 - ao[i]) * (1 - hi);
        rgb[idx] *= f; rgb[idx+1] *= f; rgb[idx+2] *= f;
      }
    }
    let woodBeforeSum = 0, woodAfterSum = 0, woodCnt = 0;
    if (dec.wood_mask && state.woodEv > 1e-4){
      const wm = dec.wood_mask, ev = state.woodEv;
      for (let i = 0; i < n; i++){
        const m = wm[i];
        if (m < 0.01) continue;
        const idx = i * 3;
        const l = 0.2126*rgb[idx] + 0.7152*rgb[idx+1] + 0.0722*rgb[idx+2];
        const sw = 1 / (1 + Math.pow(l / 0.14, 1.6));
        const ct = Math.max(0.25, Math.min(1, l / 0.0015));
        const gn = Math.pow(2, ev * m * sw * ct);
        if (m > 0.5){ woodBeforeSum += l; woodAfterSum += l * gn; woodCnt++; }
        rgb[idx] *= gn; rgb[idx+1] *= gn; rgb[idx+2] *= gn;
      }
    }
    if (dec.reflect && state.refl > 1e-4){
      const rf = dec.reflect, st = state.refl;
      for (let i = 0; i < n; i++){
        const idx = i * 3;
        const rl = 0.2126*rf[idx] + 0.7152*rf[idx+1] + 0.0722*rf[idx+2];
        const bl = 0.2126*rgb[idx] + 0.7152*rgb[idx+1] + 0.0722*rgb[idx+2];
        const k = st / ((1 + rl / 1.8) * (1 + Math.pow(bl / 1.4, 2)));
        rgb[idx] += k * rf[idx]; rgb[idx+1] += k * rf[idx+1]; rgb[idx+2] += k * rf[idx+2];
      }
    }
    if (dec.trans && state.trans > 1e-4){
      const tr = dec.trans, st = state.trans;
      for (let i = 0; i < n; i++){
        const idx = i * 3;
        const tl = 0.2126*tr[idx] + 0.7152*tr[idx+1] + 0.0722*tr[idx+2];
        const bl = 0.2126*rgb[idx] + 0.7152*rgb[idx+1] + 0.0722*rgb[idx+2];
        const k = st / ((1 + tl / 2.0) * (1 + Math.pow(bl / 1.6, 2)));
        rgb[idx] += k * tr[idx]; rgb[idx+1] += k * tr[idx+1]; rgb[idx+2] += k * tr[idx+2];
      }
    }
    if (dec.depth && state.depth > 1e-4){
      const dp = dec.depth, st = state.depth;
      for (let i = 0; i < n; i++){
        const d = dp[i];
        if (d <= 5.5) continue;
        const dn = Math.min(1, (d - 5.5) / 9.5);
        const w = st * dn * dn * (3 - 2 * dn);
        const idx = i * 3;
        rgb[idx]   = rgb[idx]*(1-w)   + 0.22*0.95*w;
        rgb[idx+1] = rgb[idx+1]*(1-w) + 0.22*0.97*w;
        rgb[idx+2] = rgb[idx+2]*(1-w) + 0.22*1.00*w;
      }
    }
    return { rgb, woodLift: woodCnt > 0 ? woodAfterSum / Math.max(woodBeforeSum, 1e-5) : 1.0 };
  }

  function updateHud(s, dec, srgb, woodLift){
    const n = s.width * s.height;
    const lumas = new Float32Array(n);
    let crush = 0, hiRbSum = 0, hiCnt = 0;
    for (let i = 0; i < n; i++){
      const r = srgb[i*3], g = srgb[i*3+1], b = srgb[i*3+2];
      const l = 0.2126*r + 0.7152*g + 0.0722*b;
      lumas[i] = l;
      if (l < 0.02) crush++;
      if (l >= 0.58){ hiRbSum += (r - b); hiCnt++; }
    }
    const sorted = Float32Array.from(lumas).sort();
    const p995 = sorted[Math.min(n - 1, Math.floor(n * 0.995))];
    const crushPct = (crush / n) * 100;
    const hiRb = hiCnt > 16 ? hiRbSum / hiCnt : 0;

    $("hudArch").textContent = s.room_archetype;
    $("hudWallRb").textContent = (hiRb >= 0 ? "+" : "") + hiRb.toFixed(3);
    $("hudWoodLift").textContent = woodLift.toFixed(2) + "x";
    $("hudCrush").textContent = crushPct.toFixed(2) + "%";
    $("hudP995").textContent = p995.toFixed(3);
    const g5 = p995 >= 0.945, g6 = hiRb <= 0.140, g12 = crushPct <= 1.2;
    $("hudGates").innerHTML =
      '<span class="pill '+(g5?'pass':'fail')+'">G5</span>' +
      '<span class="pill '+(g6?'pass':'fail')+'">G6</span>' +
      '<span class="pill '+(g12?'pass':'fail')+'">G12</span>';
  }

  async function render(){
    $("idlePill").textContent = "COMPUTING...";
    const s = DATA.scenes[curIdx];
    const dec = await loadScene(curIdx);
    const w = s.width, h = s.height, n = w * h;
    canvas.width = w; canvas.height = h;
    const imgData = ctx.createImageData(w, h);
    const out = imgData.data;

    const { rgb, woodLift } = composeLinear(s, dec);
    const afterSrgb = applyVfb(rgb, n, { ev: state.ev, shad: state.shad, sat: state.sat, autoEv: state.autoEv, pedestal: 0.0016 });
    const beforeSrgb = applyVfb(dec.beauty, n, { ev: 0, shad: 0, sat: 0.96, autoEv: true, pedestal: 0 });
    updateHud(s, dec, viewMode === "raw" ? beforeSrgb : afterSrgb, woodLift);

    const isSplit = viewMode === "split";
    $("splitLine").style.display = isSplit ? "block" : "none";
    $("splitL").style.display = isSplit ? "block" : "none";
    $("splitR").style.display = isSplit ? "block" : "none";
    $("splitSlider").hidden = !isSplit;
    if (isSplit) $("splitLine").style.left = (splitPos * 100) + "%";

    if (viewMode === "final" || viewMode === "raw" || viewMode === "split"){
      const cutX = Math.floor(splitPos * w);
      for (let y = 0; y < h; y++){
        for (let x = 0; x < w; x++){
          const i = y * w + x;
          const src = viewMode === "raw" || (isSplit && x < cutX) ? beforeSrgb : afterSrgb;
          out[i*4]   = Math.round(src[i*3] * 255);
          out[i*4+1] = Math.round(src[i*3+1] * 255);
          out[i*4+2] = Math.round(src[i*3+2] * 255);
          out[i*4+3] = 255;
        }
      }
    } else if (viewMode === "ao" || viewMode === "wood_mask" || viewMode === "depth"){
      const arr = dec[viewMode];
      const div = viewMode === "depth" ? 15.0 : 1.0;
      for (let i = 0; i < n; i++){
        const v = arr ? Math.max(0, Math.min(1, arr[i] / div)) : 0;
        const u = Math.round(v * 255);
        out[i*4]   = viewMode === "wood_mask" ? u : u;
        out[i*4+1] = viewMode === "wood_mask" ? Math.round(u * 0.55) : u;
        out[i*4+2] = viewMode === "wood_mask" ? Math.round(u * 0.25) : u;
        out[i*4+3] = 255;
      }
    } else {
      const arr = dec[viewMode] || dec.beauty;
      const gain = viewMode === "diff_col" ? 1.0 : 2.5;
      for (let i = 0; i < n; i++){
        out[i*4]   = Math.round(linToSrgb(arr[i*3] * gain) * 255);
        out[i*4+1] = Math.round(linToSrgb(arr[i*3+1] * gain) * 255);
        out[i*4+2] = Math.round(linToSrgb(arr[i*3+2] * gain) * 255);
        out[i*4+3] = 255;
      }
    }
    ctx.putImageData(imgData, 0, 0);
    $("idlePill").textContent = "IDLE · 0 FPS";
  }

  function syncSlidersToState(){
    const s = DATA.scenes[curIdx];
    const box = $("lgSliders");
    box.innerHTML = "";
    for (const k of s.lightgroup_keys){
      const val = state.gains[k] ?? 1.0;
      const row = document.createElement("div");
      row.className = "row";
      row.innerHTML = '<div class="row-head"><span>'+k+'</span><span class="val" id="v_'+k+'">'+val.toFixed(2)+'x</span></div>' +
        '<input type="range" min="0" max="3.0" step="0.02" value="'+val+'" data-lg="'+k+'">';
      row.querySelector("input").setAttribute("aria-label", k);
      row.querySelector("input").addEventListener("input", e => {
        const nv = parseFloat(e.target.value);
        state.gains[k] = nv;
        $("v_" + k).textContent = nv.toFixed(2) + "x";
        render();
      });
      box.appendChild(row);
    }
    $("slCoveK").value = state.coveK; $("valCoveK").textContent = state.coveK + " K";
    $("chkSunCap").checked = state.sunCap;
    $("slAO").value = state.ao; $("valAO").textContent = Math.round(state.ao * 100) + "%";
    $("slWood").value = state.woodEv; $("valWood").textContent = "+" + state.woodEv.toFixed(2) + " EV";
    $("slRefl").value = state.refl; $("valRefl").textContent = Math.round(state.refl * 100) + "%";
    $("slTrans").value = state.trans; $("valTrans").textContent = Math.round(state.trans * 100) + "%";
    $("slDepth").value = state.depth; $("valDepth").textContent = (state.depth * 100).toFixed(1) + "%";
    $("slEv").value = state.ev; $("valEv").textContent = (state.ev >= 0 ? "+" : "") + state.ev.toFixed(2) + " EV";
    $("slShad").value = state.shad; $("valShad").textContent = state.shad.toFixed(2);
    $("slSat").value = state.sat; $("valSat").textContent = state.sat.toFixed(2);
    $("chkAutoEv").checked = state.autoEv;
    $("g21Badge").innerHTML = '<span class="pill '+(s.g21_passed?'pass':'fail')+'">G21 '+(s.g21_passed?'PASS':'FAIL')+'</span>';
    $("sceneNote").textContent = (s.stress_profile ? s.stress_profile + " · " : "") +
      "Cryptomatte targets: " + (s.dark_wood_materials.join(", ") || "none");
  }

  function applyPreset(mode){
    const s = DATA.scenes[curIdx];
    for (const id of ["preAuto","preRaw","preCozy","preCrisp"]) $(id).classList.toggle("active", id === mode);
    if (mode === "preAuto"){
      state.gains = Object.assign({}, s.solved_gains);
      state.coveK = 3050; state.sunCap = true;
      state.ao = 0.10; state.woodEv = 0.55; state.refl = 0.16; state.trans = 0.18; state.depth = 0.02;
      state.ev = 0.0; state.shad = 2.0; state.sat = 0.86; state.autoEv = true;
    } else if (mode === "preRaw"){
      state.gains = {}; s.lightgroup_keys.forEach(k => state.gains[k] = 1.0);
      state.coveK = 3000; state.sunCap = false;
      state.ao = 0.0; state.woodEv = 0.0; state.refl = 0.0; state.trans = 0.0; state.depth = 0.0;
      state.ev = 0.0; state.shad = 0.0; state.sat = 0.96; state.autoEv = true;
    } else if (mode === "preCozy"){
      state.gains = Object.assign({}, s.solved_gains);
      state.gains.LG_Sky = Math.min(0.45, state.gains.LG_Sky ?? 0.45);
      state.gains.LG_Sun = 0.15;
      state.gains.LG_CoveLED = 1.35; state.gains.LG_Pendant = 1.40;
      state.coveK = 2850; state.sunCap = true;
      state.ao = 0.12; state.woodEv = 0.65; state.refl = 0.20; state.trans = 0.12; state.depth = 0.015;
      state.ev = 0.0; state.shad = 2.1; state.sat = 0.90; state.autoEv = true;
    } else if (mode === "preCrisp"){
      state.gains = Object.assign({}, s.solved_gains);
      state.gains.LG_Sky = Math.min(2.8, (state.gains.LG_Sky ?? 1.0) * 1.25);
      state.gains.LG_CoveLED = Math.max(0.20, (state.gains.LG_CoveLED ?? 1.0) * 0.70);
      state.coveK = 3200; state.sunCap = true;
      state.ao = 0.10; state.woodEv = 0.50; state.refl = 0.18; state.trans = 0.22; state.depth = 0.025;
      state.ev = 0.0; state.shad = 1.9; state.sat = 0.84; state.autoEv = true;
    }
    syncSlidersToState();
    render();
  }

  // Build scene & view buttons
  DATA.scenes.forEach((s, i) => {
    const b = document.createElement("button");
    b.className = "btn" + (i === 0 ? " active" : "");
    b.type = "button";
    b.textContent = s.title;
    b.onclick = () => {
      curIdx = i;
      [...$("sceneBar").querySelectorAll("button")].forEach((x, j) => x.classList.toggle("active", j === i));
      applyPreset("preAuto");
    };
    $("sceneBar").appendChild(b);
  });
  VIEWS.forEach(([key, label], i) => {
    const b = document.createElement("button");
    b.className = "btn" + (i === 0 ? " active" : "");
    b.type = "button";
    b.textContent = label;
    b.onclick = () => {
      viewMode = key;
      [...$("viewBar").querySelectorAll("button")].forEach((x, j) => x.classList.toggle("active", j === i));
      render();
    };
    $("viewBar").appendChild(b);
  });

  // Wire controls
  const bind = (id, fn) => $(id).addEventListener("input", e => { fn(e.target); render(); });
  bind("slCoveK", el => { state.coveK = parseInt(el.value, 10); $("valCoveK").textContent = state.coveK + " K"; });
  bind("chkSunCap", el => { state.sunCap = el.checked; });
  bind("slAO", el => { state.ao = parseFloat(el.value); $("valAO").textContent = Math.round(state.ao * 100) + "%"; });
  bind("slWood", el => { state.woodEv = parseFloat(el.value); $("valWood").textContent = "+" + state.woodEv.toFixed(2) + " EV"; });
  bind("slRefl", el => { state.refl = parseFloat(el.value); $("valRefl").textContent = Math.round(state.refl * 100) + "%"; });
  bind("slTrans", el => { state.trans = parseFloat(el.value); $("valTrans").textContent = Math.round(state.trans * 100) + "%"; });
  bind("slDepth", el => { state.depth = parseFloat(el.value); $("valDepth").textContent = (state.depth * 100).toFixed(1) + "%"; });
  bind("slEv", el => { state.ev = parseFloat(el.value); $("valEv").textContent = (state.ev >= 0 ? "+" : "") + state.ev.toFixed(2) + " EV"; });
  bind("slShad", el => { state.shad = parseFloat(el.value); $("valShad").textContent = state.shad.toFixed(2); });
  bind("slSat", el => { state.sat = parseFloat(el.value); $("valSat").textContent = state.sat.toFixed(2); });
  bind("chkAutoEv", el => { state.autoEv = el.checked; });

  // C2 minimum-jerk Day -> Golden -> Dusk -> Evening temporal LightMix scrubber (G32)
  function minJerk(u){ const c = Math.max(0, Math.min(1, u)); return c*c*c*(10 + c*(-15 + 6*c)); }
  const TOD_STOPS = [
    { t: 0.00, label: "10:00 Morning",   sky: 1.10, sun: 0.95, cove: 0.75, pend: 0.75, down: 0.85, k: 3100, wood: 0.55 },
    { t: 0.35, label: "16:45 Golden",    sky: 0.95, sun: 1.08, cove: 0.90, pend: 0.92, down: 0.90, k: 3050, wood: 0.58 },
    { t: 0.70, label: "19:05 Dusk",      sky: 0.78, sun: 0.55, cove: 1.02, pend: 1.05, down: 0.95, k: 3000, wood: 0.60 },
    { t: 1.00, label: "21:15 Evening",   sky: 0.65, sun: 0.30, cove: 1.08, pend: 1.12, down: 1.00, k: 2950, wood: 0.62 }
  ];
  $("slTimeOfDay").addEventListener("input", e => {
    const t = parseFloat(e.target.value) / 100.0;
    const s = DATA.scenes[curIdx];
    let a = TOD_STOPS[0], b = TOD_STOPS[TOD_STOPS.length - 1];
    for (let i = 0; i < TOD_STOPS.length - 1; i++){
      if (t >= TOD_STOPS[i].t && t <= TOD_STOPS[i+1].t + 1e-6){ a = TOD_STOPS[i]; b = TOD_STOPS[i+1]; break; }
    }
    const w = minJerk((t - a.t) / Math.max(b.t - a.t, 1e-6));
    const lerp = (x, y) => x + (y - x) * w;
    const sg = s.solved_gains;
    state.gains = Object.assign({}, sg);
    if ("LG_Sky" in sg) state.gains.LG_Sky = +(sg.LG_Sky * lerp(a.sky, b.sky)).toFixed(3);
    if ("LG_Sun" in sg) state.gains.LG_Sun = +(sg.LG_Sun * lerp(a.sun, b.sun)).toFixed(3);
    if ("LG_CoveLED" in sg) state.gains.LG_CoveLED = +(sg.LG_CoveLED * lerp(a.cove, b.cove)).toFixed(3);
    if ("LG_Pendant" in sg) state.gains.LG_Pendant = +(sg.LG_Pendant * lerp(a.pend, b.pend)).toFixed(3);
    if ("LG_Downlight" in sg) state.gains.LG_Downlight = +(sg.LG_Downlight * lerp(a.down, b.down)).toFixed(3);
    state.coveK = Math.round(lerp(a.k, b.k) / 50) * 50;
    state.woodEv = +lerp(a.wood, b.wood).toFixed(2);
    $("valTimeOfDay").textContent = w < 0.5 ? a.label : b.label;
    syncSlidersToState();
    render();
  });

  ["preAuto","preRaw","preCozy","preCrisp"].forEach(id => $(id).onclick = () => applyPreset(id));

  // Native range supports keyboard, touch and mouse comparison.
  $("splitSlider").addEventListener("input", e => {
    splitPos = e.target.valueAsNumber / 100;
    render();
  });

  $("btnExportJson").onclick = () => {
    const s = DATA.scenes[curIdx];
    const recipe = {
      scene_id: s.scene_id,
      auto_lightmix: false,
      lightmix_gains: state.gains,
      lightmix_tints: state.coveK === 3000 ? {} : { LG_CoveLED: kelvinShift(3000, state.coveK).map(v => +v.toFixed(4)) },
      sun_hotspot_p99_cap: state.sunCap ? 1.65 : 0.0,
      ao_strength: state.ao,
      dark_wood_recovery_ev: state.woodEv,
      reflect_pop: state.refl,
      translucency_glow: state.trans,
      atmospheric_depth_strength: state.depth,
      vfb_overrides: { auto_exposure: state.autoEv, exposure_ev: state.ev, shadow_lift: state.shad, saturation: state.sat }
    };
    const blob = new Blob([JSON.stringify(recipe, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = s.scene_id + "_studio_config.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  };

  applyPreset("preAuto");
})();
</script>
</body>
</html>
"""


def export_lightmix_lab_html(
    out_html: str | Path,
    *,
    exr_path: str | Path | None = None,
    exr_dir: str | Path | None = None,
    scene_ids: Sequence[str] | None = None,
    max_width: int = 256,
) -> dict[str, Any]:
    """
    Export a 100% offline, zero-CDN, single-file interactive LightMix & Studio
    Post-Stack Lab HTML from either:
      * a single Blender 5.2+ Multi-Layer `.exr` (`exr_path`),
      * a directory of `.exr` renders (`exr_dir`), OR
      * the built-in 4 clean-room benchmark rooms (default).
    """
    scenes_payload: list[dict[str, Any]] = []
    if exr_path is not None:
        p = Path(exr_path)
        layers = load_multilayer_exr(p)
        scenes_payload.append(_pack_scene_payload(p.stem, p.name, layers, max_width=max_width))
    elif exr_dir is not None:
        d = Path(exr_dir)
        files = sorted(d.glob("*.exr"))
        if not files:
            raise FileNotFoundError(f"No .exr files found in {d}")
        for p in files:
            layers = load_multilayer_exr(p)
            scenes_payload.append(_pack_scene_payload(p.stem, p.name, layers, max_width=max_width))
    else:
        specs = (
            [s for s in BENCHMARK_SCENE_SPECS if s.scene_id in set(scene_ids)]
            if scene_ids
            else list(BENCHMARK_SCENE_SPECS)
        )
        if not specs:
            raise ValueError("No benchmark scenes selected for LightMix Lab export.")
        for spec in specs:
            th = max(16, int(round(max_width * 9.0 / 16.0)))
            layers = build_synthetic_studio_scene(spec.scene_id, width=max_width, height=th)
            scenes_payload.append(
                _pack_scene_payload(
                    spec.scene_id,
                    spec.title,
                    layers,
                    max_width=max_width,
                    stress_profile=spec.stress_profile,
                )
            )

    payload = {
        "engine": f"ArchLux v{__version__} Zero-CDN LightMix & Studio Post-Stack Lab",
        "scene_count": len(scenes_payload),
        "scenes": scenes_payload,
    }
    html = (
        _HTML_TEMPLATE.replace("__VERSION__", f"v{__version__}")
        .replace("__PAYLOAD_JSON__", json.dumps(payload, separators=(",", ":")))
    )
    out_p = Path(out_html)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(html, encoding="utf-8")
    return {
        "exported_html": str(out_p),
        "size_bytes": out_p.stat().st_size,
        "scene_count": len(scenes_payload),
        "scene_ids": [s["scene_id"] for s in scenes_payload],
    }
