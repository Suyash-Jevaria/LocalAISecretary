/* The black hole: what Qwen4 is doing, drawn on the processor (no graphics card). On Today it is the whole home view
   (your pages orbit it, click one to open it); on other pages it is a side panel.
   Numbers come from /api/monitor. While the panel is hidden or the window is minimized it draws nothing. */
"use strict";
(() => {
const CSS = `
:host { --bg:#08090b; --ink:#f3ede4; --mid:#b9b2a8; --dim:#8f887e; --hair:#1f1e1e; --c:#ffd9a8;
  --num:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif; display:block; flex:none; height:100%; color:var(--ink); font:300 14px/1.45 var(--num); }
:host([hidden]) { display:none; } :host(.b-home) { position:absolute; inset:0; } :host(.b-full) { flex:1; min-width:0; } :host(.b-mini) { position:fixed; right:18px; bottom:18px; width:232px; height:232px; z-index:40; } :host(.b-mini.up) { bottom:100px; }
* { box-sizing:border-box; } [hidden] { display:none!important; }
button { font:300 13px var(--num); color:var(--mid); background:none; border:1px solid transparent; border-radius:6px; padding:5px 10px; cursor:pointer; }
button:hover { color:var(--ink); border-color:#3a3631; } button:focus-visible { outline:1px solid #ffd9a8; outline-offset:1px; }
.mon { background:var(--bg); position:relative; width:420px; height:100%; overflow:hidden; display:flex; flex-direction:column; border-left:1px solid var(--hair); }
.mon { contain:strict; } .now, .ctl, .data > *, .grp > * { contain:layout style; } .mon canvas { display:block; margin:0 auto; } .hero { position:relative; flex:none; cursor:grab; touch-action:none; } .hero:active { cursor:grabbing; }
.now { position:absolute; left:22px; top:18px; pointer-events:none; } .now .s { color:var(--c); font-weight:400; font-size:14px; } .now .n { font:300 46px/1.05 var(--num); font-variant-numeric:tabular-nums; letter-spacing:-.02em; } .now .n small { font-size:14px; color:var(--mid); letter-spacing:0; margin-left:6px; } .now .w { color:var(--mid); font-size:13px; }
.ctl { position:absolute; right:12px; top:12px; display:flex; z-index:2; }
.ap { position:absolute; left:50%; bottom:10px; transform:translateX(-50%); background:#13100b; border:1px solid #6b5432; color:#ffd9a8; border-radius:999px; padding:6px 14px; white-space:nowrap; z-index:2; } .ap:hover { border-color:#ffdcae; color:#fff; }
.data { padding:2px 22px 18px; display:flex; flex-direction:column; gap:13px; flex:1; min-height:0; overflow-y:auto; scrollbar-width:thin; scrollbar-color:#3a3631 transparent; } .grp { display:flex; flex-direction:column; gap:13px; }
.h { display:flex; justify-content:space-between; font-size:13px; color:var(--mid); margin-bottom:4px; } .h b { font-weight:400; color:var(--ink); }
.rq { display:grid; grid-template-columns:68px 1fr 44px; gap:10px; align-items:center; font-size:13px; color:var(--mid); padding:2px 0; width:100%; text-align:left; border-radius:0; border:0; min-height:24px; }
.rq:hover, .rq.cur { color:var(--ink); } .rq .b { display:flex; gap:2px; height:4px; } .rq .b i { height:4px; border-radius:1px; } .rq .e { text-align:right; font-variant-numeric:tabular-nums; }
.steps { font-size:13px; color:var(--mid); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; height:19px; }
.hw { display:grid; grid-template-columns:repeat(3,1fr); gap:16px; } .hw div { font-size:13px; color:var(--mid); } .hw b, .fig b { display:block; font:300 20px/1.25 var(--num); color:var(--ink); font-variant-numeric:tabular-nums; } .hw b small, .fig b small { font-size:13px; color:var(--mid); }
.hw u { display:block; height:2px; background:#1f1e1e; margin:5px 0 4px; text-decoration:none; } .hw u i { display:block; height:2px; background:#ffd9a8; }
.fig { display:grid; grid-template-columns:repeat(3,1fr); gap:10px 16px; padding-top:11px; border-top:1px solid var(--hair); } .fig div { font-size:13px; color:var(--mid); } .fig .sv b { font-size:17px; line-height:25px; white-space:nowrap; } .fig .w2 { grid-column:span 2; }
.day { display:flex; align-items:flex-end; gap:2px; height:22px; margin-top:4px; } .day i { flex:1; background:#3a3631; } .day i.p { background:#ffd9a8; }
.grip { position:absolute; left:0; top:0; bottom:0; width:10px; cursor:ew-resize; touch-action:none; z-index:3; } .grip::after { content:''; position:absolute; left:0; top:0; bottom:0; width:2px; background:#ffd9a8; opacity:0; transition:opacity .15s; } .grip::before { content:''; position:absolute; left:3px; top:50%; width:3px; height:44px; margin-top:-22px; border-radius:2px; background:#5b5348; } .grip:hover::after, .grip:focus-visible::after, .grip.on::after { opacity:.8; } .grip:hover::before, .grip.on::before { background:#ffd9a8; } .grip:focus-visible { outline:0; }
.wide .data { flex-direction:row; gap:40px; } .wide .grp { flex:1; min-width:0; }
.full .mon { width:auto; border:0; } .full .hero { position:absolute; inset:0; } .full .data { position:absolute; inset:0; pointer-events:none; padding:0; display:block; overflow:visible; } .full .grp { position:absolute; bottom:26px; width:330px; pointer-events:auto; } .full .grp.l { left:28px; } .full .grp.r { right:28px; }
.full .now { left:28px; top:24px; } .full .now .n { font-size:68px; } .full .ap { bottom:26px; }
.mini .mon { width:232px; height:232px; border:1px solid #3a3631; border-radius:14px; } .mini .data { display:none; } .mini .now { left:14px; top:10px; } .mini .now .n { font-size:26px; } .mini .now .w { display:none; } .mini .ctl { right:4px; top:4px; } .mini .ctl button { padding:4px 7px; } .mini .ap { font-size:12px; padding:3px 10px; }
.home .mon { width:auto; height:100%; border:0; } .home .hero { position:absolute; inset:0; } .home .data, .home .ctl, .home .ap { display:none; }
.home .now { left:50%; top:auto; bottom:calc(4px + var(--tail, 0px)); transform:translateX(-50%); display:flex; align-items:baseline; gap:10px; white-space:nowrap; }
.home .now .s { font-size:14px; } .home .now .n { font-size:24px; } .home .now .w { font-size:14px; }
`;
const TAU = Math.PI * 2, clamp = (v, a, b) => v < a ? a : v > b ? b : v, el = (t, c, h) => { const e = document.createElement(t); if (c) e.className = c; if (h != null) e.innerHTML = h; return e; };
let seed = 11; const rn = () => (seed = (seed * 16807) % 2147483647) / 2147483647, rr = (a, b) => a + rn() * (b - a);
const k1 = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : "" + Math.round(n);
const HEX = {draw:"#8fd0c8", read:"#9cc3ff", think:"#c3b1ff", tool:"#ffc98f", write:"#b5ead0", idle:"#aeb7c3", stuck:"#ff8d85"};
const RGB = Object.fromEntries(Object.entries(HEX).map(([k, h]) => [k, [1, 3, 5].map(i => Math.pow(parseInt(h.slice(i, i + 2), 16) / 255, 1.6))]));
const WORD = {draw:"Drawing", read:"Reading", think:"Thinking", tool:"Using", write:"Writing", idle:"Resting", stuck:"Looks stuck"};
const TOOLS = ["Gmail", "Calendar", "Web", "Canvas", "People", "Notes", "Past chats", "Research", "Texts", "Sources", "Telegram", "Images"], PHONE = 10, IMG = 11;
// List prices on 2026-12-17, dollars per million tokens: [read, reused, written], cheapest and biggest model
const PRICE = {Claude:[[.1, .01, .5], [8, .2, 40]], GPT:[[.1, .01, .5], [8, .4, 40]]};

/* ================= live numbers ================= */
const ASKER = {You:"chat", "Check-in":"chat", Quick:"solve", Research:"research", Autopilot:"inbox", Email:"email", People:"people"};       // who asked -> the page it belongs to
const pageNow = () => S.replay ? ASKER[S.replay.who] || "" : S.asker, toolName = k => k === "Research" || k === "People" ? k + " tool" : k;      // Research and People are pages too
const S = {hold:{}, askT:0, asker:"", uses:null, asks:null, pct:0, tin:0, tout:0, ph:null, t:0, state:"idle", tool:"", who:"", since:0, tps:0, job:null, log:[], replay:null, ht:0, hist:[], watt:[0, 0], live:null};
function step(dt) {              // between two readings: move smoothly, and play a replay if one was picked
  S.t += dt; S.since += dt; S.tin -= dt; S.tout -= dt; S.askT -= dt; for (const k in S.hold) if ((S.hold[k] -= dt) <= 0) delete S.hold[k]; const L = S.live; let want = 0;
  if (S.replay) { const p = S.replay.s; if (S.since > p[S.ri][1]) { if (++S.ri >= p.length) { S.replay = null; take(); } else { S.state = p[S.ri][0]; S.tool = p[S.ri][2]; S.since = 0; } } want = S.replay && (S.state === "write" || S.state === "think") ? (L && L.day.best || 40) : 0; }
  else if (L) want = L.tps;
  S.tps += (want - S.tps) * Math.min(1, dt * 4); if (S.tps < .1) S.tps = 0; if (S.state === "draw" && L && L.images && L.images.job) S.pct += (L.images.job.pct - S.pct) * Math.min(1, dt * 2);
  S.ht += dt; if (S.ht > .2) { S.ht %= .2; S.hist.push([S.tps, S.state]); if (S.hist.length > 240) S.hist.shift(); }
}
function take() {                // use the newest reading
  const L = S.live; if (!L) return; if (L.phone) { if (S.ph && L.phone.in > S.ph.in) S.tin = 2.5; if (S.ph && L.phone.out > S.ph.out) S.tout = 2.5; S.ph = L.phone; }
  // most tools finish in a split second: keep each one lit for 2.5 seconds, and the page that asked as well
  if (L.uses) { if (S.uses) for (const k in L.uses) if (L.uses[k] > (S.uses[k] || 0)) S.hold[k] = 2.5; S.uses = L.uses; }
  if (L.asks) { if (S.asks) for (const k in L.asks) if (L.asks[k] > (S.asks[k] || 0) && ASKER[k]) { S.asker = ASKER[k]; S.askT = 2.5; } S.asks = L.asks; }
  if (L.state !== "idle") { S.asker = ASKER[L.who] || ""; S.askT = S.asker ? Math.max(S.askT, 1.5) : 0; } S.log = L.log; for (const i of [0, 1]) S.watt[i] = L.gpu[i] ? L.gpu[i].watt : 0; if (S.replay && (L.state !== "idle" || L.images && L.images.job)) S.replay = null;      // real work always wins over a replay
  if (S.replay) return; S.state = L.state; S.tool = L.tool; S.who = L.who; S.since = L.since; S.job = L.job;
  const j = L.images && L.images.job; if (j && L.state === "idle") { if (S.drawn !== true) S.pct = 0; S.state = "draw"; S.since = j.secs; } S.drawn = !!j; }
function replay(r) { if (!r || !r.s.length || (S.live && S.live.state !== "idle")) return; S.replay = r; S.ri = 0; S.who = r.who; S.state = r.s[0][0]; S.tool = r.s[0][2]; S.since = 0; }

// One clock for the window. A new canvas just picks up the next frame.
const ease = (a, b, t) => { const x = clamp((t - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
const seconds = () => performance.now() / 1000;
const newBoot = () => ({phase:"sky", seed:173, start:0, ready:Infinity, bright:-Infinity, fade:Infinity, duration:1,
  orbit:0, time:0, page:.4, still:matchMedia("(prefers-reduced-motion: reduce)").matches});
let boot;
try { boot = newBoot(); } catch (e) { failed(e); }
function failed(e) { boot = null; console.error("Startup animation", e); }
// The top bar owns warm-up. The monitor can already say ready during cache restore.
let watchOff = false;
const topModel = () => typeof lastState === "undefined" ? undefined : lastState?.model || null;
const barBusy = () => document.getElementById("tmbar")?.classList.contains("on");
function warming(r) {
  const m = topModel();
  return r?.warming || r?.who === "Warm-up" && r.state !== "idle" || m?.warming || m?.status === "loading" || barBusy();
}
function reading(r) {
  const m = topModel(), now = seconds(), hidden = document.hidden || r.minimized || r.covered || !size;
  let model = r.model;
  if (model !== "error" && model !== "paused" && warming(r)) model = "loading";
  if (!boot && watchOff) {
    if (model === "off") return;
    watchOff = false;
    if (model !== "loading") return;
    boot = newBoot();
  }
  const b = boot;
  if (!b || b.seek != null || b.duration !== 1) return;
  if (model === "ready" && m !== undefined && m?.status !== "ready") return;
  if (model === "ready" && (hidden || b.away || b.phase === "sky")) { boot = null; return; }
  b.away = hidden;
  if (b.phase === "sky") {
    b.start = now; b.phase = model === "off" ? "off" : "star";
    if (b.phase === "off") b.bright = Infinity;
  }
  if (model === "loading" && b.phase === "off") {
    b.phase = "star"; b.bright = now; b.fade = Infinity;
  }
  if (b.fade !== Infinity || b.ready !== Infinity) return;
  if (model === "ready") {
    if (b.phase === "off") b.fade = now;
    else { b.ready = Math.max(now, (b.visible ?? now) + 1.5); if (b.still) b.fade = b.ready; }
  } else if (model === "paused" || model === "error" || model === "off" && b.phase !== "off") b.fade = now;
}
function advance(b) {
  const now = seconds();
  const busy = b.seek == null && warming(S.live);
  if (busy && b.duration === 1 && S.live?.model !== "paused" && S.live?.model !== "error") {
    if (b.phase === "off") { b.phase = "star"; b.bright = now; }
    b.ready = b.fade = Infinity;
  }
  if (b.seek != null) { b.ready = now - b.seek; b.start = b.ready - 60; if (b.still && b.duration === 1) b.fade = b.ready; }
  if (b.phase === "off" && b.fade === Infinity && now >= b.start + 4) b.fade = b.start + 4;
  // background jobs never cut the sequence short, also after Qwen4 is ready; only your own work does
  const automatic = ["Warm-up", "Autopilot", "Side job", "Memory", "Check-in", "Email", "People"].includes(S.who);
  if (S.state !== "idle" && !automatic && now + .56 < b.fade + b.duration && b.duration === 1) {
    const progress = clamp(now - b.fade, 0, 1);
    b.duration = .56; b.fade = now - progress * b.duration;
  }
  const t = b.still ? 0 : Math.max(0, now - b.ready), fade = ease(0, b.duration, now - b.fade);
  if (t >= 7 || fade === 1) {
    watchOff = b.phase === "off" && b.duration === 1 && S.live?.model === "off";
    boot = null; return;
  }
  if (!b.away && b.phase !== "sky") b.visible ??= now;
  b.t = t; b.fadeMix = fade;
  b.bend = fade + (1 - fade) * ease(2.45, 5.55, t);
  b.ring = fade + (1 - fade) * ease(4.85, 5.95, t);
  b.disk = ease(2.35, 5.05, t);
  b.back = ease(2.55, 5.9, t);
  b.flash = ease(1.27, 1.55, t) * (1 - ease(1.55, 2.87, t));
  const u = clamp((t - 1.32) / 2.32, 0, 1);
  b.front = 1 - (1 - u) ** 3 * (1 + 3 * u);
  const age = b.still ? 0 : Math.max(0, now - b.start - t + (1 - Math.exp(-3 * t)) / 3);
  b.age = age; b.amber = 1 - Math.exp(-age / 45);
  b.radius = (4.85 + .68 * b.amber) * (1 + .012 * Math.sin(age * TAU / 6)) *
    (1 - .18 * ease(0, 1.18, t) - .64 * ease(1.08, 1.42, t));
  b.light = (.16 + .84 * ease(0, .85, now - b.bright)) * (1 - .55 * ease(0, 1.2, t)) * (1 - fade);
}
/* ================= renderer: light is added up in a plain number buffer, then turned into pixels. No graphics card. ================= */
const LUT = new Uint8Array(4096); for (let i = 0; i < 4096; i++) LUT[i] = 255 * Math.pow(1 - Math.exp(-i / 4096 * 5), .85);
class Light {
  constructor(w, h, bg = [8, 9, 11]) { this.bg = bg; this.b32 = (0xff000000 | bg[2] << 16 | bg[1] << 8 | bg[0]) >>> 0; this.q = Math.min(1.5, devicePixelRatio || 1, Math.max(1, Math.sqrt(1.2e6 / (w * h)))); this.w = Math.round(w * this.q); this.h = Math.round(h * this.q); this.W = w; this.H = h; const c = this.c = el("canvas"); c.width = this.w; c.height = this.h; c.style.width = w + "px"; c.style.height = h + "px"; this.x = c.getContext("2d", {alpha:false}); this.img = this.x.createImageData(this.w, this.h); this.px = new Uint32Array(this.img.data.buffer); this.b = new Float32Array(this.w * this.h * 3); this.px.fill(this.b32); this.tw = (this.w >> 4) + 1; this.tl = new Uint8Array(this.tw * ((this.h >> 4) + 1)); }
  dot(x, y, c, a) { x *= this.q; y *= this.q; const X = x | 0, Y = y | 0; if (X < 1 || Y < 1 || X >= this.w - 2 || Y >= this.h - 2) return; const T = this.tl, tw = this.tw, ti = (Y >> 4) * tw + (X >> 4), ex = (X & 15) === 15, ey = (Y & 15) === 15; T[ti] = 1; if (ex) T[ti + 1] = 1; if (ey) { T[ti + tw] = 1; if (ex) T[ti + tw + 1] = 1; } const fx = x - X, fy = y - Y, b = this.b, w3 = this.w * 3, i = (Y * this.w + X) * 3, r = c[0] * a, g = c[1] * a, l = c[2] * a; let m = (1 - fx) * (1 - fy); b[i] += r * m; b[i + 1] += g * m; b[i + 2] += l * m; m = fx * (1 - fy); b[i + 3] += r * m; b[i + 4] += g * m; b[i + 5] += l * m; m = (1 - fx) * fy; b[i + w3] += r * m; b[i + w3 + 1] += g * m; b[i + w3 + 2] += l * m; m = fx * fy; b[i + w3 + 3] += r * m; b[i + w3 + 4] += g * m; b[i + w3 + 5] += l * m; }
  orb(x, y, R, c, a) { x *= this.q; y *= this.q; R *= this.q; const x0 = Math.max(0, Math.ceil(x - R)), x1 = Math.min(this.w - 1, x + R), y0 = Math.max(0, Math.ceil(y - R)), y1 = Math.min(this.h - 1, y + R), k = 1 / (R * R), b = this.b; for (let j = y0 >> 4; j <= y1 >> 4; j++) for (let n = x0 >> 4; n <= x1 >> 4; n++) this.tl[j * this.tw + n] = 1; for (let j = y0; j <= y1; j++) { const dy = (j - y) * (j - y); let i = (j * this.w + x0) * 3; for (let n = x0; n <= x1; n++, i += 3) { let f = 1 - ((n - x) * (n - x) + dy) * k; if (f <= 0) continue; f = f * f * f * a; b[i] += c[0] * f; b[i + 1] += c[1] * f; b[i + 2] += c[2] * f; } } }
  star(x, y, R, c, a) { (this.sq ||= []).push(x, y, R, c, a); }
  stars() { const Q = this.sq, x = this.x; if (!Q) return; x.globalCompositeOperation = "lighter"; for (let i = 0; i < Q.length; i += 5) { const R = Q[i + 2], g = glow(Q[i + 3], Q[i + 4]); x.drawImage(g, Q[i] - R, Q[i + 1] - R, R * 2, R * 2); } x.globalCompositeOperation = "source-over"; Q.length = 0; }
  line(x0, y0, x1, y1, c, a) { const dx = x1 - x0, dy = y1 - y0, n = Math.max(1, Math.ceil(Math.max(Math.abs(dx), Math.abs(dy)) * this.q)); for (let i = 0; i < n; i++) this.dot(x0 + dx * i / n, y0 + dy * i / n, c, a); }
  show() {                       // light -> pixels, only where there is or was light
    if (!this.tr) { const [b0, b1, b2] = this.bg; this.tr = new Uint32Array(4096); this.tg = new Uint32Array(4096); this.tb = new Uint32Array(4096); for (let i = 0; i < 4096; i++) { this.tr[i] = Math.max(LUT[i], b0); this.tg[i] = Math.max(LUT[i], b1) << 8; this.tb[i] = (0xff000000 | Math.max(LUT[i], b2) << 16) >>> 0; } }
    const b32 = this.b32, b = this.b, p = this.px, w = this.w, TR = this.tr, TG = this.tg, TB = this.tb, n = this.tl.length;
    for (let t = 0; t < n; t++) { const on = this.tl[t]; if (!on) continue; this.tl[t] = on === 1 ? 2 : 0; const X0 = (t % this.tw) << 4, Y0 = (t / this.tw | 0) << 4, X1 = Math.min(w, X0 + 16), Y1 = Math.min(this.h, Y0 + 16);      // 1: lit now. 2: was lit last time, wipe it
      for (let y = Y0; y < Y1; y++) { let i = y * w + X0, j = i * 3; const e = y * w + X1; if (on === 2) { p.fill(b32, i, e); continue; } for (; i < e; i++, j += 3) { const g = b[j + 1]; if (g === 0) { p[i] = b32; continue; }
        let R = b[j] * 819 | 0, G = g * 819 | 0, B = b[j + 2] * 819 | 0; if (R > 4095) R = 4095; if (G > 4095) G = 4095; if (B > 4095) B = 4095; p[i] = TR[R] | TG[G] | TB[B]; b[j] = b[j + 1] = b[j + 2] = 0; } } }
    this.x.putImageData(this.img, 0, 0); this.x.setTransform(this.q, 0, 0, this.q, 0, 0); }
}

// a round glow, drawn once for each color and strength
const GLOW = new Map(); function glow(c, a) { const n = Math.max(1, Math.round(a < .6 ? a * 20 : a * 4)), key = c.join() + (a < .6 ? "s" : "b") + n; let g = GLOW.get(key); if (g) return g; const v = a < .6 ? n / 20 : n / 4, Z = 48; g = el("canvas"); g.width = g.height = Z; const x = g.getContext("2d"), im = x.createImageData(Z, Z), d = im.data;
  for (let j = 0; j < Z; j++) for (let i = 0; i < Z; i++) { const u = (i + .5) / Z * 2 - 1, w = (j + .5) / Z * 2 - 1, f = Math.pow(Math.max(0, 1 - u * u - w * w), 3) * v, k = (j * Z + i) * 4, T = c.map(q => LUT[Math.min(4095, q * f * 819 | 0)]), m = Math.max(...T); if (m) { d[k] = T[0] / m * 255; d[k + 1] = T[1] / m * 255; d[k + 2] = T[2] / m * 255; d[k + 3] = m; } } x.putImageData(im, 0, 0); GLOW.set(key, g); return g; }

/* ================= the far sky: stars, star clusters and galaxies. Each is drawn once, then only moved ================= */
let SKY = null;
function skyArt() { if (SKY) return SKY; const gs = () => { let v = 0; for (let k = 0; k < 4; k++) v += rn() - .5; return v; }, Z = 192;
  const make = (tilt, rot, put) => { const b = new Float32Array(Z * Z * 3), ct = Math.cos(rot), st = Math.sin(rot), add = (x, y, c, a) => { y *= tilt; const X = (x * ct - y * st) * Z * .46 + Z / 2, Y = (x * st + y * ct) * Z * .46 + Z / 2, i = X | 0, j = Y | 0; if (i < 0 || j < 0 || i > Z - 2 || j > Z - 2) return; const fx = X - i, fy = Y - j; for (const [m, n, w] of [[0, 0, (1 - fx) * (1 - fy)], [1, 0, fx * (1 - fy)], [0, 1, (1 - fx) * fy], [1, 1, fx * fy]]) { const k = ((j + n) * Z + i + m) * 3; b[k] += c[0] * a * w; b[k + 1] += c[1] * a * w; b[k + 2] += c[2] * a * w; } }; put(add);
    const cv = el("canvas"); cv.width = cv.height = Z; const x = cv.getContext("2d"), im = x.createImageData(Z, Z), d = im.data; for (let i = 0; i < Z * Z; i++) { const T = [0, 1, 2].map(k => LUT[Math.min(4095, b[i * 3 + k] * 819 | 0)]), m = Math.max(...T); if (m) { for (let k = 0; k < 3; k++) d[i * 4 + k] = T[k] / m * 255; d[i * 4 + 3] = m; } } x.putImageData(im, 0, 0); return cv; };
  const WARM = [1, .86, .66], WHITE = [1, .95, .88], COOL = [.72, .82, 1], ROSE = [1, .66, .62];
  const core = (add, n, r, a, c = WARM) => { for (let k = 0; k < n; k++) { const q = Math.pow(rn(), 2.2) * r, t = rn() * TAU; add(Math.cos(t) * q, Math.sin(t) * q, c, a); } };
  const spiral = (tilt, rot, arms, wind, far) => make(tilt, rot, add => { core(add, 5200, .36, .05); for (let k = 0; k < 15000; k++) { const t = Math.pow(rn(), .75), a = t * wind + (k % arms) * TAU / arms + gs() * (.5 - .22 * t), r = .1 + .86 * t + gs() * .05, lane = .35 + .65 * rn(), c = rn() < .035 ? ROSE : rn() < t ? far : WHITE; add(Math.cos(a) * r, Math.sin(a) * r, c, .085 * lane * (1 - t * .72)); } for (let k = 0; k < 5000; k++) { const r = rn() * .9, a = rn() * TAU; add(Math.cos(a) * r, Math.sin(a) * r, far, .016 * (1 - r)); } });
  const round = (tilt, rot) => make(tilt, rot, add => { core(add, 9000, .8, .04); });
  const edge = rot => make(1, rot, add => { for (let k = 0; k < 13000; k++) { const x = gs() * .55, y = gs() * .03 * (1.4 - Math.abs(x)), b = Math.abs(y + .004) < .009 && Math.abs(x) < .62 ? .012 : .07; add(x, y, Math.abs(x) > .4 ? COOL : WARM, b * (1 - Math.min(.95, Math.abs(x)))); } for (let k = 0; k < 4200; k++) { const y = gs() * .075; add(gs() * .13, y, WARM, Math.abs(y + .004) < .012 ? .01 : .05); } });
  const cluster = () => make(1, 0, add => { for (let k = 0; k < 420; k++) { const r = Math.pow(rn(), 1.9) * .8, a = rn() * TAU; add(Math.cos(a) * r, Math.sin(a) * r, [WARM, WHITE, COOL][k % 3], .3 + 1.5 * Math.pow(rn(), 6)); } });
  const pics = [spiral(.52, 0, 2, 4.6, COOL), edge(0), spiral(.86, 0, 2, 5.4, COOL), round(.7, 0), cluster(), spiral(.3, 0, 2, 4.2, [.8, .84, 1]), spiral(.7, 0, 3, 3.8, COOL), round(.45, 0)], size = [165, 150, 128, 60, 84, 112, 76, 48];
  // a direction in the sky for each one: even steps around, most of them near the height you normally look at
  const dir = (a, y) => { const r = Math.sqrt(1 - y * y); return [Math.cos(a) * r, y, Math.sin(a) * r]; };
  const g = Array.from({length:84}, (_, i) => { const k = (i * 3 + (i / 8 | 0)) % 8, y = i < 64 ? -.2 + (rn() - .5) * .62 : rr(-.95, .95); return [pics[k], dir(i * 2.39996, y), size[k] * rr(.6, 1.1), rr(.75, 1), rn() * TAU]; });
  const st = Array.from({length:9000}, () => { const q = rn(), c = rn(); return [...dir(rn() * TAU, rr(-1, 1)), .1 + .85 * Math.pow(rn(), 4), c < .55 ? WHITE : c < .8 ? COOL : WARM, q < .035 ? 1.5 + q * 30 : 0]; });
  return SKY = {g, st}; }

/* ================= shapes ================= */
const hash = (x, y, z) => { let h = Math.imul(x, 374761393) ^ Math.imul(y, 668265263) ^ Math.imul(z, 2147483629); h = Math.imul(h ^ h >>> 13, 1274126177); return ((h ^ h >>> 16) >>> 0) / 4294967296; };
function noise(x, y, z) { const X = Math.floor(x), Y = Math.floor(y), Z = Math.floor(z), s = t => t * t * (3 - 2 * t), u = s(x - X), v = s(y - Y), w = s(z - Z), L = (a, b, t) => a + (b - a) * t, c = (i, j, k) => hash(X + i, Y + j, Z + k); return L(L(L(c(0,0,0), c(1,0,0), u), L(c(0,1,0), c(1,1,0), u), v), L(L(c(0,0,1), c(1,0,1), u), L(c(0,1,1), c(1,1,1), u), v), w) * 2 - 1; }
const nrm = v => { const l = Math.hypot(...v) || 1; return v.map(q => q / l); };
/* ================= scene ================= */
// scroll on the picture to zoom, double-click to go back. Each picture keeps its own zoom while the app is open
const ZOOM = {hole:1};
function zoomer(L, k) { let z = ZOOM[k]; L.c.title = "Drag to turn, scroll to zoom, double-click to reset"; L.c.onwheel = e => { e.preventDefault(); ZOOM[k] = clamp(ZOOM[k] * Math.exp(-e.deltaY * .0015), .45, 2.2); }; L.c.ondblclick = () => { ZOOM[k] = 1; }; return dt => z += (ZOOM[k] - z) * (1 - Math.exp(-dt * 9)); }

/* ================= the singularity, in dots: every dot is a speck of gas on its own orbit, and its light is bent the way a real black hole bends it ================= */
// BEND answers: a speck at distance r, seen at angle psi from the viewer. How far from the center of the picture does its light arrive? Worked out once, then only looked up.
const NPS = 256, NRR = 96, RA = 1.4, RB = 34, LRR = (NRR - 1) / Math.log(RB / RA); let BEND = null;
function bendTable() {
  if (BEND) return BEND; const bs = []; for (let b = .05; b < 2.4; b += .05) bs.push(b); for (let k = 60; k > 0; k--) bs.push(2.598 - .2 * Math.pow(k / 60, 3)); for (let k = 1; k <= 90; k++) bs.push(2.598 + .9 * Math.pow(k / 90, 3)); for (let b = 3.53; b < 38; b *= 1.018) bs.push(b);
  const sub = 10, h = Math.PI * 2 / (NPS - 1) / sub, rows = bs.map(b => { const o = new Float32Array(NPS).fill(1e6); let u = 0, v = 1 / b, dead = 0; const f = q => 1.5 * q * q - q; for (let i = 1; i < NPS; i++) { for (let k = 0; k < sub && !dead; k++) { const k1 = f(u), k2 = f(u + h / 2 * v), k3 = f(u + h / 2 * v + h * h / 4 * k1), k4 = f(u + h * v + h * h / 2 * k2); u += h * v + h * h / 6 * (k1 + k2 + k3); v += h / 6 * (k1 + 2 * k2 + 2 * k3 + k4); if (u > 1) dead = 1; if (u <= 0) dead = 2; } o[i] = dead === 1 ? 0 : dead === 2 ? 1e6 : 1 / u; } return o; });
  const T = BEND = new Float32Array(NPS * NRR); for (let i = 1; i < NPS; i++) { let k = 0; for (let j = 0; j < NRR; j++) { const r = RA * Math.exp(j / LRR); while (k < bs.length - 1 && rows[k][i] < r) k++; const r1 = rows[k][i], r0 = k ? rows[k - 1][i] : 0, t = r1 > 1e5 ? 1 - r0 / r : clamp((r - r0) / (r1 - r0 || 1), 0, 1); T[i * NRR + j] = k ? bs[k - 1] + (bs[k] - bs[k - 1]) * t : bs[0]; } } return T; }

const ACOS = new Float32Array(4098); for (let k = 0; k <= 4097; k++) ACOS[k] = Math.acos(clamp(k / 2048 - 1, -1, 1)) * (NPS - 1) / TAU;
function holeScene(L) {
  const {W} = L, HC = L.H, tail = L.tail || 0, H = HC - tail, side = L.side, big = W > 600 && !side, mini = W < 300, T = bendTable(), U0 = side ? Math.min((W / 2 - 22) / 16.8, H / 12.4) : mini ? 8.9 : .92 * Math.min((W / 2 - 90) / 16.8, H / 12.4, L.slot ? 99 : 54), fit = L.slot ? 1 : clamp(Math.min(U0 / 35, Math.pow(32 / U0, 1.3)), .15, 1), cx = W / 2, cy = H * (L.slot ? .53 : big ? .41 : mini ? .58 : .57), DC = 46, q = L.q;
  const cam = {yaw:L.was ? L.was[0] : .6, pitch:L.was ? L.was[1] : .2, roll:-.07, drag:0}, act = new Float32Array(TOOLS.length), out = [0, 0, 0, 0, 0, 0], tmp = [0, 0, 0], zoom = zoomer(L, "hole"); let sp, cp, cr, sr, U = U0;
  // One address on the star for each sample of a gas strand.
  let surface = null, bend = 1, compact = 0;
  // Keep the planets inside the small window until the usual view takes over.
  function planet(x, y, z) {
    const p = see(x, y, z);
    if (compact) {
      const r = Math.sqrt(x * x + z * z) || 1;
      p[0] += (cx + 87 * x / r - p[0]) * compact;
      p[1] += (126 + 50 * z / r - p[1]) * compact;
    }
    return p;
  }
  // A tile of convection cells, wrapped around the sphere in longitude.
  let cells = null, longitude = null;
  function convection() {
    const grid = new Float32Array(512 * 256);
    const value = (x, y) => hash(x & 511, y & 255, 173);
    function octave(x, y, size) {
      const i = Math.floor(x / size) * size, j = Math.floor(y / size) * size;
      const u = ease(0, size, x - i), v = ease(0, size, y - j);
      return (value(i,j) * (1-u) + value(i+size,j) * u) * (1-v) +
        (value(i,j+size) * (1-u) + value(i+size,j+size) * u) * v;
    }
    for (let y = 0; y < 256; y++) for (let x = 0; x < 512; x++) {
      const field = octave(x, y, 32), a = x + field * 13, c = y + octave(x+71, y, 16) * 7;
      const n = octave(a, c, 8) * .55 + octave(a, c, 4) * .3 + octave(a, c, 2) * .15;
      const lane = 1 - Math.min(1, Math.abs(n - .51) * 14);
      grid[y * 512 + x] = .18 + .82 * n * n + .50 * field + .54 * lane * lane + .32 * value(x,y);
    }
    longitude = new Float32Array(4097);
    for (let i = 0; i <= 4096; i++) longitude[i] = Math.asin(i / 2048 - 1) * 512 / TAU;
    return grid;
  }
  // Trace the front hemisphere. The limb is darker, cooler and foreshortened.
  function photosphere(b, spin) {
    const t = b.t, power = b.light * (1 - ease(1.35, 1.76, t));
    if (!power) return;
    const g = cells ||= convection(), R = b.radius * U * q, ox = cx * q, oy = cy * q;
    const left = Math.max(0, Math.floor(ox-R)), right = Math.min(L.w-1, Math.ceil(ox+R));
    const top = Math.max(0, Math.floor(oy-R)), bottom = Math.min(L.h-1, Math.ceil(oy+R));
    const offset = 1024 + spin * 512 / TAU, tilt = b.still ? .2 : cam.pitch;
    const cp0 = Math.cos(tilt), sp0 = Math.sin(tilt), drift = Math.sin(b.age * .38) * 1.8;
    const light = L.b, inv = 1 / R, age = b.amber;
    for (let j = top >> 4; j <= bottom >> 4; j++) L.tl.fill(1, j * L.tw + (left >> 4), j * L.tw + (right >> 4) + 1);
    for (let j = top; j <= bottom; j++) {
      const v = (oy - j) * inv, span = Math.sqrt(Math.max(0, 1-v*v)) * R;
      const start = Math.max(left, Math.ceil(ox - span)), stop = Math.min(right, ox + span);
      let k = (j * L.w + start) * 3;
      for (let i = start; i <= stop; i++, k += 3) {
        const x = (i - ox) * inv, z = Math.sqrt(Math.max(0, 1-v*v-x*x));
        const y = v * cp0 + z * sp0, depth = z * cp0 - v * sp0;
        const lon = longitude[clamp(2048 + 2048 * x / Math.sqrt(1.000001 - y*y), 0, 4096) | 0];
        const u = offset + (depth < 0 ? 256 - lon : lon) + drift * y;
        const row = (clamp(127.5 - y * 127.5, 0, 255) | 0) << 9;
        const cell = g[row + (u & 511)] * (1 - (u - Math.floor(u))) + g[row + ((u + 1) & 511)] * (u - Math.floor(u));
        const heat = .14 + z * z * .86, m = power * (.39 + 2.12 * z * z + .42 * z) * cell;
        light[k] += m;
        light[k+1] += m * (.55 + .37 * heat - .12 * age);
        light[k+2] += m * (.17 + .61 * heat - .11 * age);
      }
    }
  }
  function addresses() {
    const a = new Float32Array(Math.ceil(N / 3) * 10);
    for (let i = 0; i < N; i += 3) {
      const k = i / 3 * 10, s = S_[i], u = A_[i], p = hash(s, 173, 1) * TAU;
      const h = hash(s, 3, 2), w = noise(u * 4, s, 7), knot = noise(u * 17, s, 4);
      const arc = h < .082, lat = Math.asin(hash(s, 9, 3) * 2 - 1) + .15 * w + .085 * Math.sin(u * 5 + p);
      const lon = p + u * (arc ? .3 : .85) + .04 * knot, r = Math.cos(lat);
      a[k] = r * Math.cos(lon); a[k+1] = Math.sin(lat); a[k+2] = r * Math.sin(lon);
      a[k+3] = arc ? .99 + (.08 + h) * Math.sin(u * 4) : .998 + .006 * knot;
      a[k+4] = (.28 + Math.abs(B_[i])) * (.32 + hash(i, 6, 2));
      const lane = hash(s, 8, 2);
      a[k+5] = lane;
      a[k+6] = (lane > .68 ? 15.8 : lane > .46 ? 10 + lane * 3 : 3 + lane * 12) + w * 1.45 + knot * .43;
      a[k+7] = hash(i, 7, 2);
      a[k+8] = p + u * 5;
      a[k+9] = hash(s, 4, 7);
    }
    return a;
  }
  function birth(b) {
    const a = surface ||= addresses(), t = b.t, f = b.front;
    const spin = b.still ? 0 : cam.yaw - .6 - .064 * b.age;
    const cs = Math.cos(spin), sn = Math.sin(spin), tilt = b.still ? .2 : cam.pitch;
    const c = Math.cos(tilt), s = Math.sin(tilt), scale = U * q;
    const density = clamp(scale * scale * 36 / N, .04, 4.5);
    const launch = ease(1.27, 1.64, t), fire = b.flash * (1 - b.fadeMix);
    const spiral = ease(2.24, 5.15, t), trail = launch * (1 - ease(2.3, 3.23, t));
    photosphere(b, spin);
    if (fire) L.orb(cx, cy, U * (1.32 + 2.38 * launch), HOT, fire * 3.4);
    // The thin, broken corona hugs the limb as the star contracts.
    const corona = b.light * (1 - launch) * clamp(scale / 32, .28, 1.5);
    if (corona) {
      const count = Math.ceil(scale * b.radius * TAU);
      for (let i = 0; i < count; i++) {
        const angle = TAU * i / count, x = Math.cos(angle), y = Math.sin(angle);
        const thread = .5 + .5 * Math.sin(17 * angle + b.age * .42 + 3 * Math.sin(9 * angle));
        const r = U * b.radius + .5;
        L.dot(cx+x*r, cy+y*r, GOLD, corona * (.42 + thread));
        const tip = r + U * (.014 + .14 * hash(i, 5, 2) * thread);
        L.dot(cx+x*tip, cy+y*tip, HOT, corona * (.11 + .57 * thread));
      }
    }
    let px = 0, py = 0;
    for (let i = 0; i < N; i += 3) {
      const k = i / 3 * 10, j = i * 2, lane = a[k+5];
      const back = ease(2.55 + lane * 1.05, 5.04 + lane * .86, t);
      if (b.back) path[j+5] = back;
      if (back === 1) continue;
      const x = a[k] * cs - a[k+2] * sn, z = a[k] * sn + a[k+2] * cs;
      const y = z * s - a[k+1] * c, depth = a[k+1] * s + z * c;
      const wave = Math.sin(a[k+8] + b.age * .63);
      const r = a[k+3] + .004 * wave, speck = a[k+7], edge = x*x + y*y;
      const side = ease(-.08, .12, depth), limb = ease(.95, 1.02, edge * r * r);
      const base = b.radius * r, burst = a[k+6] * (1 - .11 * speck ** 5);
      const radius = base + (burst - base) * f;
      let X = x * radius, Y = y * radius;
      if (spiral) {
        // Faster infall near the center. The remaining shell winds into the disk.
        const turn = -spiral * (1.1 + 16 / (2 + radius) + .58 * a[k+9]);
        const co = Math.cos(turn), si = Math.sin(turn), pull = 1 - spiral * (.72 - .28 * lane);
        const dx = X * co - Y * si, dy = X * si + Y * co;
        X = dx * pull; Y = dy * pull * (1 - .5 * spiral) - .07 * X * spiral;
      }
      const heat = clamp(.88 * depth + .21 - b.amber * .34 + launch * (.42 + .3 * lane), -.55, 1);
      const green = GOLD[1] + (HOT[1] - GOLD[1]) * heat, blue = GOLD[2] + (HOT[2] - GOLD[2]) * heat;
      const surfaceLight = b.light * (.26 * side * (.12 + depth * depth) + .85 * limb) * (1 - launch);
      const shell = launch * (1 - b.fadeMix) * (.25 + .85 * edge * edge + .36 * lane + .72 * spiral);
      const light = density * a[k+4] * (1 + .28 * wave) * (surfaceLight + fire * .83 + shell);
      tmp[0] = 1; tmp[1] = green; tmp[2] = blue;
      const sx = cx + U * X, sy = cy + U * Y;
      if (!b.back) {
        if (light) L.dot(sx, sy, tmp, light);
      } else {
        path[j] = X; path[j+1] = Y; path[j+2] = light; path[j+3] = green; path[j+4] = blue;
      }
      if (spiral && back < .58 && speck > .56) {
        const tail = light * spiral * (1 - ease(.1, .58, back)), length = .012 + .014 * a[k+9];
        const dx = (.46 * X - Y) * U * length, dy = (.46 * Y + X) * U * length;
        L.dot(sx + dx, sy + dy, tmp, tail * .86);
        L.dot(sx + 2 * dx, sy + 2 * dy, tmp, tail * .52);
      }
      if (trail && speck > .62) {
        const dx = X * U * .016 * speck, dy = Y * U * .016 * speck;
        L.dot(sx - dx, sy - dy, tmp, light * trail * .72);
        L.dot(sx - 2 * dx, sy - 2 * dy, tmp, light * trail * .41);
        L.dot(sx - 3 * dx, sy - 3 * dy, tmp, light * trail * .22);
      }
      if (i && S_[i] === S_[i-3] && light && (trail || r > 1.005)) {
        const dx = sx - px, dy = sy - py, n = Math.min(4, Math.ceil(Math.sqrt(dx*dx + dy*dy)));
        const w = light * (.48 * trail + .68 * (1-launch) * limb);
        if (w) for (let l = 1; l < n; l++) L.dot(px + dx*l/n, py + dy*l/n, tmp, w);
      }
      px = sx; py = sy;
    }
  }
  let path = null;

  // a spot in space -> where it shows up. out = x, y, nearness, and the faint second picture of it on the other side of the hole
  function see(x, y, z) { const d = y * sp + z * cp, Y = y * cp - z * sp, ro = Math.hypot(x, Y) + 1e-6, R = Math.hypot(ro, d), psi = Math.acos(clamp(d / R, -1, 1)) * (NPS - 1) / TAU, rj = clamp(Math.log(R / RA) * LRR, 0, NRR - 1.001), j = rj | 0, v = rj - j; let i = psi | 0, u = psi - i, k = i * NRR + j; const b = (T[k] * (1 - v) + T[k + 1] * v) * (1 - u) + (T[k + NRR] * (1 - v) + T[k + NRR + 1] * v) * u, f = U * DC / (DC - d), X = x / ro, Z = Y / ro, p2 = NPS - 1 - psi; i = Math.min(NPS - 2, p2 | 0); u = p2 - i; k = i * NRR + j; const b2 = ((T[k] * (1 - v) + T[k + 1] * v) * (1 - u) + (T[k + NRR] * (1 - v) + T[k + NRR + 1] * v) * u) * U, rx = X * cr - Z * sr, ry = X * sr + Z * cr; const image = bend === 1 ? b : ro + (b - ro) * bend; out[0] = cx + rx * image * f; out[1] = cy - ry * image * f; out[2] = d / R; out[3] = cx - rx * b2; out[4] = cy + ry * b2; return out; }
  if (boot) seed = 11;
  // the gas: long thin strands of dots. Each strand keeps its own pace, faster near the hole
  const want = (api.detail === "lighter" ? 37500 : 67500) * fit, St = [], dr = [], da = [], dh = [], db = [], ds = []; while (dr.length < want) { const t0 = rn(), inner = rn() < .2, fine = !inner && rn() < .5, r0 = inner ? 2.3 + 1.15 * rn() : 2.9 + 8.1 * Math.pow(t0, 1.25), len = fine ? rr(1.6, 4.2) : rr(.3, 2.1) * (inner ? 1.6 : 1), n = Math.round(len * r0 * (big ? 8.5 : mini ? 3.6 : 5.4) * (inner ? 1.4 : 1)), lum = (.3 + 1.1 * Math.pow(rn(), 2.2)) * (inner ? 1.35 * Math.pow(clamp((r0 - 2.2) / .95, .04, 1), 1.6) : 1) * Math.pow(3.4 / r0, .42) * (fine ? 1.25 : 2.7), tilt = rr(-.3, .3) * (inner ? .3 : 1), h0 = rr(-1, 1) * .022 * r0, a0 = rn() * TAU, sd = rn() * 90, s = St.length; St.push({r:r0, a:a0}); for (let i = 0; i < n; i++) { const t = (i + rn() * .7) / n, e = Math.pow(Math.sin(Math.PI * Math.min(1, t)), .6), w = noise(t * 5 + sd, sd, 1), k = rn() < (fine ? .008 : .03); dr.push(Math.max(2.2, r0 + tilt * t + w * (fine ? .2 : .11) + 0)); da.push(t * len); dh.push(h0 + noise(t * 4, sd, 7) * .05 * r0 * .6); db.push((k ? -1 : 1) * lum * e * (k ? 1 : 1 + .62 * noise(i * .31, sd, 3))); ds.push(s); } }
  const N = dr.length, RJ = new Float32Array(N), R_ = Float32Array.from(dr), A_ = Float32Array.from(da), H_ = Float32Array.from(dh), B_ = Float32Array.from(db), S_ = Uint16Array.from(ds), RC = new Float32Array(St.length), RS = new Float32Array(St.length), CA = A_.map(Math.cos), SA = A_.map(Math.sin), RN = new Float32Array(L.slot ? 2430 : Math.round(60 * U0)), C_ = new Float32Array(N * 3); for (let i = 0; i < N; i++) { const a = clamp((R_[i] - 2.9) / 3, 0, 1), b = clamp((R_[i] - 5.4) / 5.5, 0, 1); C_[i * 3] = 1 - .12 * b; C_[i * 3 + 1] = .93 - .17 * a - .24 * b; C_[i * 3 + 2] = .8 - .32 * a - .26 * b; }
  const stars = Array.from({length:mini ? 200 : 0}, () => { const y = rr(-1, 1), a = rn() * TAU, r = Math.sqrt(1 - y * y); return [Math.cos(a) * r * 33, y * 33, Math.sin(a) * r * 33, .12 + .75 * Math.pow(rn(), 5)]; }), GOLD = [1, .8, .52], HOT = [1, .94, .84], PALE = [.86, .8, .72];
  const hubR = L.home ? i => i >= 100 ? SPOT[i - 100][0] : i === IMG ? SPOT[IMGP][0] : 5 + (i * 7 % 5) * .85 : big ? i => 10.9 + (i * 7 % 3) * .4 : () => mini ? 9 : 9.5, hubH = i => [.9, -.5, 1.5, -.9, .4, 1.2, -.3, .8, -1, .2, .6, -.7][i % 100 < 12 && i < 100 ? i : 0] * (L.home ? 0 : big ? 1.15 : .9), leaf = TOOLS.map(() => Array.from({length:big ? 49 : mini ? 9 : 22}, () => { const v = nrm([rr(-1, 1), rr(-1, 1) * (L.home ? .06 : 1), rr(-1, 1)]), l = rr(.7, 1.7) * (L.home ? .5 : big ? 1 : .8); return v.map(k => k * l); }));
  let vyaw = 0, vpit = 0, tm = 0, tw = 1, spd = .6, lit = .7, parts = [], jets = [], waves = [], wa = 0, acc = 0, pacc = [0, 0, 0, 0, 0, 0], ja = 0, prev = "idle", ptool = "", tc = 0, land = 0, rest = 99, home = L.was ? L.was[2] : .6, tick = 0, first = true; const load = [0, 0];
  if (boot) {
    tc = boot.time;
    for (const s of St) s.a -= boot.orbit * 1.55 * Math.pow(3 / s.r, 1.5);
  }
  // drag to turn the whole thing, from any side. Let go while moving and it keeps gliding, then the slow turn comes back
  L.c.onpointerdown = e => { cam.drag = 1; vyaw = vpit = 0; tm = performance.now(); L.c.setPointerCapture(e.pointerId); }; L.c.onpointerup = L.c.onpointercancel = () => { if (!cam.drag) return; cam.drag = 0; tw = 0; rest = 0; if (performance.now() - tm > 90) vyaw = vpit = 0; };
  L.c.onpointermove = e => { if (!cam.drag) return; const n = performance.now(), d = Math.max(.008, (n - tm) / 1000), a = -e.movementX * .007, b = e.movementY * .005; tm = n; cam.yaw += a; cam.pitch = clamp(cam.pitch + b, -1.45, 1.45); vyaw = clamp(vyaw * .6 + a / d * .4, -7, 7); vpit = clamp(vpit * .6 + b / d * .4, -4, 4); };

  // ---- home only: your pages are small solar systems on two slow spiral arms; Approve hangs fixed at the front
  const PG = [["Inbox", "inbox"], ["Email", "email"], ["People", "people"], ["Chat", "chat"], ["Research", "research"], ["Screen Solve", "solve"], ["Images", "images"]];
  const feeds = i => i === IMG ? "images" : i === PHONE ? "chat" : pageNow();      // whoever asked gets the result
  const HX = {inbox:"#f0b878", email:"#eba68f", people:"#c0abea", chat:"#f2a7c3", research:"#a9b5ee", solve:"#e6d48a", images:"#8fd0c8", approve:"#ffd9a8"}, RGBH = h => [1, 3, 5].map(k => parseInt(h.slice(k, k + 2), 16) / 255);
  const lite = h => RGBH(h).map(v => v + (1 - v) * .42), css = c => "rgb(" + c.map(v => Math.round(v * 255)).join(",") + ")", LT = {}, LC = {}; for (const k in HX) { LC[k] = lite(HX[k]); LT[k] = css(LC[k]); }
  const NS = {inbox:2, research:3, people:2, images:2}, MATE = [[1, .95, .85], [.8, .87, 1]];
  let pa = boot ? boot.page : .4, pv = 1, over = 0, hov = "", PP = [], fr = 0;
  const ARM = [], SPOT = PG.map((g, i) => { const t = i / PG.length; return [12.3 + 4.2 * t, t * TAU]; });
  if (L.home) for (let k = 0; k < 9360 * Math.max(.3, fit); k++) { const t = rn() * 1.25, w = rr(-1, 1) * rr(0, 1); ARM.push([12.3 + 4.2 * t + w * .55, t * TAU + (k & 1) * Math.PI + w * .05, rr(-.12, .12), (.35 + 1.1 * Math.pow(rn(), 3)) * (1 - Math.abs(w) * .6) * .6, rn() < .3]); }
  const AC = new Float32Array(ARM.length * 2);
  if (L.home) { const od = L.c.onpointerdown, ou = L.c.onpointerup, om = L.c.onpointermove; let px = 0, py = 0;
    const pick = e => { const r = L.c.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top; let b = null, bd = 1e9; for (const p of PP) { const d1 = Math.hypot(p.x - mx, p.y - my), d2 = Math.abs(p.lx - mx) < p.w / 2 + 8 && Math.abs((p.ly ?? p.y) - my) < 14 ? 0 : 1e9, d = Math.min(d1, d2); if (d < 30 && d < bd) { bd = d; b = p; } } return b; };
    L.c.onpointerdown = e => { px = e.clientX; py = e.clientY; od(e); };
    L.c.onpointerup = L.c.onpointercancel = e => { const still = Math.hypot(e.clientX - px, e.clientY - py) < 6; ou(e); if (still && e.type === "pointerup") { const p = pick(e); if (p) opts.go(p.id); } };
    L.c.onpointermove = e => { om(e); const p = pick(e); hov = p ? p.id : ""; L.c.style.cursor = p ? "pointer" : ""; };
    L.c.onpointerenter = () => { over = 1; }; L.c.onpointerleave = () => { over = 0; hov = ""; }; }
  const IMGP = PG.findIndex(g => g[1] === "images"), hubA = i => i >= 100 ? SPOT[i - 100][1] + pa + cam.yaw : L.home && i === IMG ? SPOT[IMGP][1] + pa + cam.yaw : i * TAU / (L.home ? IMG : TOOLS.length) + cam.yaw - (L.home ? tc * .05 * Math.pow(6 / hubR(i), 1.5) : 0);
  const dust = clamp(U0 * q / 30, 1, 1.9), art = mini ? null : skyArt(), GS = clamp(U0 / 50, L.slot ? .5 : .3, 1.1), sk3 = [0, 0, 0];
  function far(v, yc, ys) { const X = v[0] * yc - v[2] * ys, z = v[0] * ys + v[2] * yc, d = v[1] * sp + z * cp; if (d > -.3) return false; const F = 24 * U / -d, a = X * F, b = (v[1] * cp - z * sp) * F, r = Math.hypot(a, b) + 1e-3, E = 4.3 * U, lens = (r + Math.sqrt(r * r + 4 * E * E)) / 2 / r, k = bend === 1 ? lens : 1 + (lens - 1) * bend; sk3[0] = cx + (a * cr - b * sr) * k; sk3[1] = cy - (a * sr + b * cr) * k; return true; }
  function skyStars(yc, ys) { for (const s of art.st) { if (!far(s, yc, ys)) continue; const x = sk3[0], y = sk3[1]; if (x < 0 || y < 0 || x > W || y > HC) continue; if (s[5]) L.orb(x, y, s[5], s[4], s[3] + .7); else L.dot(x, y, s[4], s[3] * dust * 1.2); } }
  function skyArtDraw(yc, ys) { const x = L.x, ds = (L.home ? 17.2 : 12) * U, z0 = U / U0; x.globalCompositeOperation = "lighter"; for (let i = 0; i < art.g.length; i += L.home ? 1 : 2) { const [im, v, z, al, rot] = art.g[i]; if (!far(v, yc, ys)) continue; const X = sk3[0], Y = sk3[1], R = z * GS * z0; if (X < -R || Y < -R || X > W + R || Y > HC + R) continue; const a = (X - cx) / ds, b = (Y - cy) / (ds * .36), f = clamp((a * a + b * b - .8) * 2.2, 0, 1) * (tail && Y > H - 30 ? clamp((Math.abs(X - cx) - Math.min(W * .24, 520)) / 90, 0, 1) : 1); if (f < .02) continue; x.save(); x.translate(X, Y); x.rotate(rot + cam.roll); x.globalAlpha = al * f; x.drawImage(im, -R / 2, -R / 2, R, R); x.restore(); } x.globalAlpha = 1; x.globalCompositeOperation = "source-over"; }
  // the bottom melts into the page instead of stopping at a line
  let veil = null, lid = null; function melt() { const x = L.x, y0 = H - tail * .35; if (!veil) { veil = x.createLinearGradient(0, y0, 0, HC); for (let i = 0; i <= 10; i++) { const t = i / 10; veil.addColorStop(t, "rgba(8,9,11," + (t * t * (3 - 2 * t)).toFixed(3) + ")"); } } x.fillStyle = veil; x.fillRect(0, y0, W, HC - y0); if (!lid) { lid = x.createLinearGradient(0, 0, 0, 40); for (let i = 0; i <= 5; i++) { const t = 1 - i / 5; lid.addColorStop(i / 5, "rgba(8,9,11," + (t * t * (3 - 2 * t)).toFixed(3) + ")"); } } x.fillStyle = lid; x.fillRect(0, 0, W, 40); }
  function gas(b, nw, gain, zg) {
    // the gas. Same sums as see() and dot(), written out here: calling them 20,000 times a picture cost most of the time
    if (first) for (let i = 0; i < N; i++) { const R = Math.hypot(R_[i], H_[i]); RJ[i] = clamp(Math.log(R / RA) * LRR, 0, NRR - 1.001); }
    const FW = 3 * clamp(U * q / 33, .45, 4) * (L.home || side ? 1 : big ? 1.1 : .8), far2 = Math.pow(.95 * U * q, 2); let ps = -1, x1p = 0, y1p = 0, x0p = 0, y0p = 0; const lb = L.b, w3 = L.w * 3, xm = L.w - 2, ym = L.h - 2, TL = L.tl, tw_ = L.tw, g0 = lit * gain * zg, pk = (NPS - 1) / TAU, l0 = .7 * load[0], l1 = .8 * load[1], le = land * 1.5;
    const falling = b && b.back > 0 && b.back < 1;
    if (!b || b.back || b.fadeMix) for (let i = 0; i < N; i += 3) {
      const j0 = i * 2, mix = falling ? path[j0 + 5] : 1;
      if (!mix && !b.fadeMix) {
        tmp[0] = 1; tmp[1] = path[j0+3]; tmp[2] = path[j0+4];
        L.dot(cx + U * path[j0], cy + U * path[j0+1], tmp, path[j0+2]);
        continue;
      }
      const r = R_[i], s = S_[i], joined = s === ps; ps = s; const x = r * (CA[i] * RC[s] - SA[i] * RS[s]), z = r * (SA[i] * RC[s] + CA[i] * RS[s]); let y = H_[i], e = 1; for (let w = 0; w < nw; w++) { const v = waves[w], d = (r - v[0]) * 1.7; if (d > -2.6 && d < 2.6) { const g = Math.exp(-d * d) * (1 - v[0] / 13); e += g * v[2]; y += g * .34; } } const b1 = r - 4.4, b2 = r - 7; if (b1 * b1 < 1) e += l0 * (1 - b1 * b1); if (b2 * b2 < 1.4) e += l1 * (1 - b2 * b2 / 1.4); if (r < 3.4) e += le;
      const d = y * sp + z * cp, Y = y * cp - z * sp, r2 = x * x + Y * Y, ro = Math.sqrt(r2) + 1e-6, near0 = d / Math.sqrt(r2 + d * d), near = near0 > 1 ? 1 : near0 < -1 ? -1 : near0, at = (near + 1) * 2048, ai = at | 0, psi = (ai < 4096 ? ACOS[ai] + (ACOS[ai + 1] - ACOS[ai]) * (at - ai) : 0), rj = RJ[i], j = rj | 0, v = rj - j, v1 = 1 - v, X = x / ro, Z = Y / ro, rx = X * cr - Z * sr, ry = X * sr + Z * cr, c = i * 3, bv = B_[i], m0 = (bv < 0 ? -bv : bv) * e * g0 * (1 + .42 * x / r);
      const strength = !b ? 1 : b.fadeMix + (1 - b.fadeMix) * (b.back ? ease(.18, 1, mix) : 0);
      for (let side = s % 3 || !strength || mix < .7 ? 1 : 0; side < 2; side++) {                      // side 1: the strand itself. side 0: its faint second picture, for every other strand
        const p = side ? psi : NPS - 1 - psi; let n = p | 0; if (n > NPS - 2) n = NPS - 2; const u = p - n, k = n * NRR + j, bb = ((T[k] * v1 + T[k + 1] * v) * (1 - u) + (T[k + NRR] * v1 + T[k + NRR + 1] * v) * u) * U, f = side ? (bend === 1 ? bb : ro * U * (1 - bend) + bb * bend) * DC / (DC - d) : -bb;
        let sx = cx + rx * f, sy = cy - ry * f;
        if (falling && side && mix < 1) {
          sx += (cx + U * path[j0] - sx) * (1 - mix);
          sy += (cy + U * path[j0+1] - sy) * (1 - mix);
          const dx = sx - cx, dy = sy - cy, edge = 2.6 * U * b.disk, dist = Math.sqrt(dx * dx + dy * dy);
          tmp[0] = 1; tmp[1] = path[j0+3]; tmp[2] = path[j0+4];
          const rim = 1 - ease(0, U * 1.25, Math.abs(dist - edge));
          const energy = path[j0+2] * (1 - ease(.15, 1, mix)) * ease(edge - 1, edge + 1, dist);
          L.dot(sx, sy, tmp, energy * (1 + 2.4 * rim * b.disk));
          // Thin tangential wakes where the returning gas brushes the growing shadow.
          const wake = rim * b.disk * energy;
          if (wake) {
            L.dot(sx - dy * .022, sy + dx * .022, HOT, wake * 1.6);
            L.dot(sx - dy * .044, sy + dx * .044, GOLD, wake * .85);
          }
          if (!strength) continue;
        }
        const qx = sx * q, qy = sy * q, ox = side ? x1p : x0p, oy = side ? y1p : y0p; if (side) { x1p = qx; y1p = qy; } else { x0p = qx; y0p = qy; }
        if (side && bv < 0) { tmp[0] = C_[c]; tmp[1] = C_[c + 1]; tmp[2] = C_[c + 2]; L.orb(sx, sy, big ? 1.9 : 1.5, tmp, strength * m0 * 1.5 * (.7 + .3 * near)); }
        if (!joined) continue; const ddx = qx - ox, ddy = qy - oy, d2 = ddx * ddx + ddy * ddy; if (d2 > far2) continue; const ns = Math.ceil(Math.sqrt(d2) * (falling ? .12 + .48 * ease(.78, 1, mix) : .6)) || 1, m = (side || !falling ? strength : strength * ease(.7, 1, mix)) * (side ? m0 * (.66 + .2 * near) : m0 * (.42 - .28 * near)) * FW / ns, cr_ = C_[c] * m, cg = C_[c + 1] * m, cb = C_[c + 2] * m, ix_ = ddx / ns, iy_ = ddy / ns; let X_ = ox, Y_ = oy;
        const bx0 = (ox < qx ? ox : qx) | 0, bx1 = ((ox > qx ? ox : qx) | 0) + 1, by0 = (oy < qy ? oy : qy) | 0, by1 = ((oy > qy ? oy : qy) | 0) + 1; if (bx0 < 1 || by0 < 1 || bx1 >= xm || by1 >= ym) continue;
        for (let ty = by0 >> 4; ty <= by1 >> 4; ty++) for (let tx = bx0 >> 4; tx <= bx1 >> 4; tx++) TL[ty * tw_ + tx] = 1;
        for (let g = 0; g < ns; g++) { X_ += ix_; Y_ += iy_; const ix = X_ | 0, iy = Y_ | 0;
          const fx = X_ - ix, fy = Y_ - iy, k0 = iy * w3 + ix * 3, k2 = k0 + w3; let h = (1 - fx) * (1 - fy); lb[k0] += cr_ * h; lb[k0 + 1] += cg * h; lb[k0 + 2] += cb * h; h = fx * (1 - fy); lb[k0 + 3] += cr_ * h; lb[k0 + 4] += cg * h; lb[k0 + 5] += cb * h; h = (1 - fx) * fy; lb[k2] += cr_ * h; lb[k2 + 1] += cg * h; lb[k2 + 2] += cb * h; h = fx * fy; lb[k2 + 3] += cr_ * h; lb[k2 + 4] += cg * h; lb[k2 + 5] += cb * h; } } }
  }
  function draw(dt) {
    const b = boot;
    bend = b ? b.bend : 1;
    compact = mini && b ? (1 - b.fadeMix) * (1 - ease(5.2, 6.95, b.t)) : 0;
    if (!b && surface) surface = path = cells = longitude = null;
    const zm = zoom(dt), zg = Math.min(1, Math.pow(zm, 1.3)); U = U0 * zm; const st = S.state, ti = TOOLS.indexOf(S.tool); tc += dt; if (st !== prev || S.tool !== ptool) { if (prev === "write" && st !== "write") waves.push([2.6, 7.5, 2.6]); else if (prev === "tool" || prev === "draw") waves.push([2.6, 6, 1.3]); prev = st; ptool = S.tool; }
    spd += (({idle:.5, read:1, think:.85, tool:1.15, write:.9 + S.tps / 60, stuck:.04, draw:1})[st] - spd) * Math.min(1, dt * 1.6); lit += (({idle:.72, stuck:.36})[st] || 1) * Math.min(1, dt * 2) - lit * Math.min(1, dt * 2);
    const turn = dt * .05 * Math.min(1, spd); home -= turn; L.fast = cam.drag || Math.hypot(vyaw, vpit) > .05 || (rest > 4 && Math.abs(cam.pitch - .2) > .01); if (!cam.drag) { rest += dt; tw = Math.min(1, tw + dt * .4); const k = Math.exp(-dt * 1.6), g = clamp((rest - 4) / 2.5, 0, 1), back = 1 - Math.exp(-dt * 1.3 * g * g); cam.pitch += (.2 - cam.pitch) * back; let dy = home - cam.yaw; dy -= TAU * Math.round(dy / TAU); cam.yaw += dy * back; cam.yaw += vyaw * dt - turn * tw; cam.pitch = clamp(cam.pitch + vpit * dt, -1.45, 1.45); vyaw *= k; vpit *= k; } const P = cam.pitch + .02 * Math.sin(tc * .21); sp = Math.sin(P); cp = Math.cos(P); cr = Math.cos(cam.roll); sr = Math.sin(cam.roll);
    for (let i = 0; i < act.length; i++) { const on = i === ti || S.hold[TOOLS[i]] > 0 || i === IMG && st === "draw" || i === PHONE && (S.tin > 0 || S.tout > 0); act[i] += ((on ? 1 : 0) - act[i]) * Math.min(1, dt * (on ? 6 : 1.3)); } load[0] += (clamp((S.watt[0] - 25) / 45, 0, 1) - load[0]) * dt * 2; load[1] += (clamp((S.watt[1] - 32) / 28, 0, 1) - load[1]) * dt * 2;
    // thinking sends waves through the gas that lift the dots as they pass
    wa -= dt; if (st === "think" && wa < 0) { wa = 1.05; waves.push([2.6, 3.1, 1.7]); } waves = waves.filter(w => (w[0] += dt * w[1]) < 13); land *= Math.exp(-dt * 2);
    const nw = waves.length, gain = .93 * Math.pow(clamp(35 / U0, 1, 4), .6) * (L.slot ? 1 : clamp(Math.pow(U0 / 32, .8), 1, 1.6)); const yc = Math.cos(cam.yaw), ys = Math.sin(cam.yaw); if (art) skyStars(yc, ys); else for (const s of stars) { const o = see(s[0] * yc - s[2] * ys, s[1], s[0] * ys + s[2] * yc); if (o[2] < -.2) L.dot(o[0], o[1], PALE, s[3]); } fr++;
    for (let i = 0; i < St.length; i++) { St[i].a -= dt * spd * 1.55 * Math.pow(3 / St[i].r, 1.5); RC[i] = Math.cos(St[i].a + cam.yaw); RS[i] = Math.sin(St[i].a + cam.yaw); }
    if (b) {
      b.time = tc; b.orbit += dt * spd;
      if (b.phase === "sky") fr = 0;
      if (b.phase === "sky" && !L.slot) { L.show(); if (art) skyArtDraw(yc, ys); if (tail) melt(); return; }
      if (b.back && b.back < 1) path ||= new Float32Array(Math.ceil(N / 3) * 6);
      if (b.phase !== "sky" && b.back < 1) birth(b);
      else surface = path = cells = longitude = null;
    }
    gas(b, nw, gain, zg);
    // the thin ring of light right at the edge of the dark
    if (!b || b.ring) { const nr = RN.length; tick = tick + 1 & 3; for (let i = 0; i < nr; i++) { const a = i / nr * TAU; if ((i & 3) === tick || first) RN[i] = noise(Math.cos(a) * 3, Math.sin(a) * 3, tc * .8 * spd + 5); const radius = 2.62 * U * (1 + .004 * Math.sin(i * 7.7)), g = lit * zg * (.5 + .3 * RN[i] + .16 * Math.cos(a)) * (1 + land * .8); L.dot(cx + Math.cos(a) * radius, cy + Math.sin(a) * radius, HOT, g * (big ? 1.25 : 1) * (b ? b.ring : 1)); } }
    first = false;
    // what falls in: dots from the tool in use, or from several places while reading
    if (!b || b.ring) {
    acc += dt * (st === "tool" ? 300 : st === "read" ? 190 : st === "think" ? 8 : 0) * (big ? 1 : .55); while (acc > 1) { acc--; const k = st === "tool" ? ti : st === "read" ? [0, 5, 6, 8, 1][Math.random() * 5 | 0] : Math.random() * 10 | 0, g = () => Math.random() - Math.random(); parts.push([k, 0, (st === "tool" ? .4 : .33) + Math.random() * .08, g() * .55, g() * .06, g() * .4, Math.random() < .1 ? 1 : 0]); }
    // Telegram: messages from you fall in, messages to you stream back out
    if (st === "draw") { pacc[2] += dt * 190 * (big ? 1 : .55); while (pacc[2] > 1) { pacc[2]--; const g = () => Math.random() - Math.random(); parts.push([IMG, 0, (.45 + Math.random() * .15) / clamp(spd, .08, 1.2), g() * .55, g() * .06, g() * .4, Math.random() < .12 ? 1 : 0, 1]); } }      // a picture being made streams out to Images
    const spill = (n, rate, k, way) => { pacc[n] += dt * rate * (big ? 1 : .55); while (pacc[n] > 1) { pacc[n]--; const g = () => Math.random() - Math.random(); parts.push([k, 0, (.6 + Math.random() * .2) / clamp(spd, .08, 1.2), g() * .55, g() * .06, g() * .4, Math.random() < .1 ? 1 : 0, way]); } };
    for (const k in S.hold) { const i = TOOLS.indexOf(k); if (i >= 0 && i !== ti) spill(3, 170, i, 0); }                 // a tool that was just used
    const ask = S.askT > 0 || S.replay ? PG.findIndex(g => g[1] === pageNow()) : -1; if (ask >= 0) { if (st === "write") spill(5, 170, 100 + ask, 1); else if (st === "read" || st === "think") spill(4, 130, 100 + ask, 0); }      // the question falls in from its page, the answer streams back
    for (const way of [0, 1]) if ((way ? S.tout : S.tin) > 0) { pacc[way] += dt * 150 * (big ? 1 : .55); while (pacc[way] > 1) { pacc[way]--; const g = () => Math.random() - Math.random(); parts.push([PHONE, 0, (.75 + Math.random() * .2) / clamp(spd, .08, 1.2), g() * .55, g() * .06, g() * .4, Math.random() < .1 ? 1 : 0, way]); } }
    parts = parts.filter(u => { u[1] += dt * u[2] * Math.max(.08, Math.min(1.2, spd)); if (u[1] >= 1) { if (!u[7]) land = Math.min(1, land + .03); return false; } const e = hubR(u[0]), hh = hubH(u[0]); for (let k = 0; k < 3; k++) { const t0 = Math.max(0, u[1] - k * .009), t = u[7] ? 1 - t0 : t0, s = Math.pow(t, 1.4), r = e - (e - 2.3) * s + u[3] * (1 - s), a = hubA(u[0]) - Math.pow(t, 1.7) * 4 + u[4], o = see(r * Math.cos(a), (hh + u[5]) * (1 - s) * (1 - s), r * Math.sin(a)); if (u[6] && !k) L.orb(o[0], o[1], big ? 2.6 : 1.9, HOT, 1.8); else L.dot(o[0], o[1], u[0] >= 100 ? LC[PG[u[0] - 100][1]] : GOLD, (1.25 - k * .35) * (u[0] >= 100 ? 1 : act[u[0]] > .3 ? 1.5 : .6)); } return true; });
    // writing: text leaves as two twisting jets of dots
    ja += st === "write" ? dt * S.tps * (big ? 17 : mini ? 4 : 8) : 0; while (ja > 1) { ja--; jets.push([0, .34 + Math.random() * .22, Math.random() * TAU, Math.pow(Math.random(), 1.6), Math.random() < .5 ? -1 : 1, Math.random() < .05 ? 1 : 0]); } const jl = big ? 8.6 : 9.2; jets = jets.filter(u => { u[0] += dt * u[1]; if (u[0] > 1) return false; const t = u[0], y = u[4] * (1.05 + jl * t), r = u[3] * (.12 + .95 * Math.pow(t, .75)), a = u[2] - t * 9, o = see(r * Math.cos(a), y, r * Math.sin(a)), f = Math.min(1, t * 8) * Math.pow(1 - t, 1.2); if (u[5]) L.orb(o[0], o[1], big ? 2.4 : 1.7, HOT, 2.2 * f); else L.dot(o[0], o[1], HOT, 1.5 * f); return true; });
    }
    // the tools and the notes, mails and people around them
    const hubs = TOOLS.map((nm, i) => { const alpha = b ? b.fadeMix + (1 - b.fadeMix) * ease(5.1 + i * .11, 5.8 + i * .11, b.t) : 1;
      if (!alpha) return {i, planet:1, a:0};
      const a = hubA(i), r = hubR(i), x = r * Math.cos(a), y = hubH(i), z = r * Math.sin(a), o = see(x, y, z), p = [o[0], o[1], o[2]], A = act[i], src = st === "read" && [0, 5, 6, 8, 1].includes(i) ? .35 : 0; if (L.home && i === IMG) return {nm, i, p, a:A, planet:1}; if (!mini || A > .05) { const al = (.95 + .3 * p[2]) * Math.max(.75, lit), c = A > .05 || src ? GOLD : PALE; for (const f of leaf[i]) { const e = see(x + f[0], y + f[1], z + f[2]), ex = e[0], ey = e[1]; L.line(p[0], p[1], ex, ey, c, alpha * (.13 * al + .5 * A + src * .4)); L.orb(ex, ey, big ? 2.1 : 1.6, c, alpha * (1.5 + 2 * A) * al); } L.orb(p[0], p[1], (big ? 4.6 : 3.5) + A * 2, A > .05 ? HOT : [1, .95, .88], alpha * (2.6 * al + 2 * A)); if (A > .05) { L.orb(p[0], p[1], big ? 46 : 28, GOLD, alpha * A * .8); let lx = p[0], ly = p[1]; for (let k = 1; k <= 44; k++) { const t = k / 44, s = Math.pow(t, 1.4), b = a - Math.pow(t, 1.7) * 4, q = r - (r - 2.3) * s, e = see(q * Math.cos(b), y * (1 - s) * (1 - s), q * Math.sin(b)), ex = e[0], ey = e[1]; if (Math.hypot(ex - lx, ey - ly) < U * 1.6) L.line(lx, ly, ex, ey, HOT, alpha * A * .75); lx = ex; ly = ey; } } } return {nm:i === IMG && st === "draw" ? "Images, " + Math.round(S.pct) + "%" : i === PHONE && A > .3 ? (S.tout > 0 ? "Telegram, sending" : S.tin > 0 ? "Telegram, message in" : nm) : toolName(nm), i, p, a:A * alpha, alpha}; });

    if (L.home) { pv += ((over ? 0 : 1) - pv) * Math.min(1, dt * 3); pa += dt * TAU / 120 * pv; if (b) b.page = pa; PP = [];
      const put = (g, o, fixed, multi, c) => { const id = g[1], h = hov === id, asked = (S.askT > 0 || S.replay) && pageNow() === id, live = asked || hubs.some(u => u.a > .3 && feeds(u.i) === id), al = (.5 + .5 * clamp(o[2] + .45, 0, 1)) * (h ? 1.35 : 1);
        if (!multi) L.star(o[0], o[1], big ? 3.6 : 2.8, c, (2.4 + (live ? 2.2 : 0) + (h ? 1.6 : 0) + (fixed ? 1 : 0)) * al); if (fixed) for (let k = 0; k < Math.min(6, g[2]); k++) { const b = tc * .8 + k * TAU / Math.min(6, g[2]); L.star(o[0] + 17 * Math.cos(b), o[1] + 5 * Math.sin(b), big ? 1.7 : 1.4, GOLD, 1.6); } if (live || h || fixed) L.star(o[0], o[1], big ? 30 : 22, fixed ? GOLD : c, fixed ? (g[2] ? .28 : .12) : .4);
        PP.push({id, x:o[0], y:Math.max(18, o[1]), z:o[2], nm:g[0], n:g[2] || "", live, h, fixed}); };
      const rot = pa + cam.yaw;
      if (!b || b.phase !== "sky") {
      for (let k = 0, f = fr % 3; k < ARM.length; k++) { const d = ARM[k], c = k * 2; if (k % 3 === f || fr < 4 || L.fast) { const a = d[1] + rot, o = see(d[0] * Math.cos(a), d[2], d[0] * Math.sin(a)); AC[c] = o[0]; AC[c + 1] = o[1]; } let light = d[3] * .75 * lit * dust;
        if (b && b.front && b.t < 4.6) {
          const delta = Math.sqrt((AC[c] - cx) ** 2 + (AC[c+1] - cy) ** 2) / U - b.front * 18;
          light *= 1 + 2.5 * (1 - ease(0, 2.1, Math.abs(delta))) * (1 - ease(3.3, 4.6, b.t)) * (1 - b.fadeMix);
        }
        L.dot(AC[c], AC[c + 1], d[4] ? GOLD : PALE, light); }
      PG.forEach((g, i) => { if (g[1] === "images" && !(S.live && S.live.maker)) return; const id = g[1], col = LC[id], a = SPOT[i][1] + rot, r = SPOT[i][0], X = r * Math.cos(a), Z = r * Math.sin(a), o = planet(X, 0, Z), n = Math.min(6, CNT[id] || 0);
        for (const [mr, on] of [[.85, 1], [1.4, n > 1]]) if (on) for (let k = 0; k < 64; k++) { const b = k / 64 * TAU, q = planet(X + mr * Math.cos(b), 0, Z + mr * Math.sin(b)); L.dot(q[0], q[1], col, .42); }
        for (let k = 0; k < Math.max(1, n); k++) { const mr = n ? (k % 2 ? 1.4 : .85) : .85, b = tc * (k % 2 ? .55 : .9) + k * TAU / Math.max(1, n) + i, q = planet(X + mr * Math.cos(b), 0, Z + mr * Math.sin(b)); L.star(q[0], q[1], big ? 2 : 1.6, col, n ? 1.9 : 1); }
        const ns = NS[id] || 1; if (ns > 1) for (let k = 0; k < ns; k++) { const b = tc * (ns === 3 ? 1.1 : 1.5) + k * TAU / ns + i, q = planet(X + .46 * Math.cos(b), 0, Z + .46 * Math.sin(b)), c = k ? MATE[k - 1] : col; L.star(q[0], q[1], big ? (k ? 3.2 : 3.8) : (k ? 2.5 : 3), c, k ? 2.8 : 3.4); L.star(q[0], q[1], big ? 12 : 9, c, .35); }
        put([id === "images" && st === "draw" ? "Images " + Math.round(S.pct) + "%" : g[0], id, CNT[id] || 0], [o[0], o[1], o[2]], false, ns > 1, col); });
      }
      if (L.slot) put(["Approve", "approve", CNT.approve || 0], [cx - 7.6 * U, H - 30, 1], true, false, LC.approve);
      for (const u of hubs) if (u.a > .05 && feeds(u.i)) { const p = PP.find(q => q.id === feeds(u.i)); const g = PG.findIndex(q => q[1] === feeds(u.i)); if (!p || g < 0 || u.planet) continue;      // the link curves around the hole, never across it
        const a0 = hubA(u.i), r0 = hubR(u.i), y0 = hubH(u.i), da = Math.atan2(Math.sin(hubA(100 + g) - a0), Math.cos(hubA(100 + g) - a0)), dr = hubR(100 + g) - r0; let lx = u.p[0], ly = u.p[1];
        for (let k = 1; k <= 40; k++) { const t = k / 40, b = a0 + da * t, q = r0 + dr * t, e = see(q * Math.cos(b), y0 * (1 - t), q * Math.sin(b)), ex = e[0], ey = e[1]; if (Math.hypot(ex - lx, ey - ly) < U * 2.5) L.line(lx, ly, ex, ey, LC[PG[g][1]], u.a * .55); lx = ex; ly = ey; } } }
    L.show(); if (art) skyArtDraw(yc, ys); if (tail) melt();
    if (b && b.disk && b.back < 1) {
      const x = L.x; x.globalAlpha = (1 - b.fadeMix) * (1 - ease(4.5, 5.9, b.t)); x.fillStyle = "#08090b";
      x.beginPath(); x.arc(cx, cy, 2.57 * U * b.disk, 0, TAU); x.fill(); x.globalAlpha = 1;
    }
    L.stars(); label(hubs); }
  function label(hs) { const x = L.x, z = 12.5, busy = Math.max(0, ...hs.map(u => u.planet ? 0 : u.a)); x.textBaseline = "middle"; const it = []; for (const u of hs) { if (u.planet) continue; const on = u.a > .3; if (U0 < 15 || U < U0 * .7 && !on) continue; /* small views: the line at the top names the tool */ const r = u.p[0] > cx; it.push({...u, on, r, y:u.p[1], x:u.p[0] + (r ? 10 : -10), al:on ? 1 : (.88 + .12 * u.p[2]) * (1 - .25 * busy)}); }
    for (const side of [true, false]) { const a = it.filter(o => o.r === side); if (!mini && !L.home) for (const o of a) if (side) o.y = Math.max(o.y, 46); else if (o.x < (big ? 330 : 215) && o.y < (big ? 160 : 124)) o.y = big ? 160 : 124; a.sort((p, t) => p.y - t.y); for (let k = 1; k < a.length; k++) if (a[k].y - a[k - 1].y < z + 3) a[k].y = a[k - 1].y + z + 3; }
    // a tool in use keeps its name clear of the page names next to it
    if (L.home) for (const o of it) if (o.on) { x.font = "600 " + (z + 2) + "px 'Segoe UI Variable Display','Segoe UI',sans-serif"; const w = x.measureText(o.nm).width, x0 = o.r ? o.x : o.x - w, hit = y => PP.some(p => { const pw = (p.nm.length + 3) * 7.5, p0 = p.x > cx ? Math.min(p.x + 13, W - pw - 8) : Math.max(p.x - 13, pw + 8) - pw; return Math.abs(p.y - y) < 17 && p0 < x0 + w && p0 + pw > x0; }); const d = [0, 9, -9, 18, -18, 27, -27, 36, -36, 48, -48, 60, -60].find(k => !hit(o.y + k)); o.y += d || 0; }
    for (const o of it) { x.font = (o.on ? "600 " + (z + 2) : "300 " + z) + "px 'Segoe UI Variable Display','Segoe UI',sans-serif"; const w = x.measureText(o.nm).width, X = o.r ? Math.min(o.x, W - w - 8) : Math.max(o.x, w + 8); x.textAlign = o.r ? "left" : "right"; x.globalAlpha = o.al * o.alpha; if (L.home || side) { x.lineJoin = "round"; x.lineWidth = 4; x.strokeStyle = "rgba(8,9,11,.8)"; x.strokeText(o.nm, X, o.y); } x.fillStyle = o.on ? "#fff0dc" : "#f3ede4"; x.fillText(o.nm, X, o.y); } x.globalAlpha = 1;
    if (L.home) { const F = n => "px 'Segoe UI Variable Display','Segoe UI',sans-serif", fs = big ? 16 : L.slot ? 14.5 : 14; for (const p of PP) { if (mini && (compact === 1 || !p.h && !p.live)) {
        if (compact) {
          x.font = "400 11px 'Segoe UI',sans-serif"; x.textAlign = "center"; x.globalAlpha = compact;
          p.w = x.measureText(p.nm).width; p.lx = clamp(p.x, p.w / 2 + 5, W - p.w / 2 - 5);
          p.ly = p.y + (p.y > 126 ? 13 : -13); x.lineJoin = "round"; x.lineWidth = 4;
          x.strokeStyle = "#08090b"; x.strokeText(p.nm, p.lx, p.ly); x.fillStyle = LT[p.id]; x.fillText(p.nm, p.lx, p.ly);
        }
        continue;
      } const r = p.x > cx, t = p.fixed && p.n ? p.n + " for approval" : p.nm + (p.n ? "  " + p.n : ""); x.font = (p.h || p.live || p.fixed ? "400 " : "350 ") + fs + F(); const w = x.measureText(t).width, X = r ? Math.min(p.x + 13, W - w - 8) : Math.max(p.x - 13, w + 8);
      x.textAlign = r ? "left" : "right"; x.globalAlpha = p.fixed || p.h ? 1 : .8 + .2 * clamp(p.z + .5, 0, 1); x.lineJoin = "round"; x.lineWidth = 5; x.strokeStyle = "rgba(8,9,11,.82)"; x.strokeText(t, X, p.y); x.fillStyle = LT[p.id]; x.fillText(t, X, p.y);
      const cap = p.h && CAP(p.id); if (cap) { x.font = "400 13.5" + F(); const cw = x.measureText(cap).width, cX = r ? Math.min(X, W - cw - 8) : Math.max(X, cw + 8); x.globalAlpha = 1; x.strokeText(cap, cX, p.y + 22); x.fillStyle = "#c9c1b6"; x.fillText(cap, cX, p.y + 22); x.font = "400 " + fs + F(); }
      p.w = w; p.lx = r ? X + w / 2 : X - w / 2; if (p.h) { x.globalAlpha = .8; x.fillStyle = LT[p.id]; x.fillRect(r ? X : X - w, p.y + 11, w, 1); } } x.globalAlpha = 1; }
  }
  return {draw, moving:() => L.fast, cam:() => [cam.yaw, cam.pitch, home]}; }

// what waits on each page: moons around its planet. Set by the app (Brain.counts)
const CNT = {};
const CAP = id => { const n = CNT[id] || 0, s = (k, one, many) => k + " " + (k === 1 ? one : many);
  return {inbox:n ? s(n, "thing", "things") + " found on your screen" : "Plans, deadlines and promises", email:n ? s(n, "email needs", "emails need") + " you" : "Sorted email and drafts",
    people:n ? s(n, "follow-up", "follow-ups") + " waiting" : "Everyone you've met", chat:"Talk to Qwen4", research:"Deep briefs on anything", solve:"Solve what's on your screen",
    images:S.state === "draw" ? "Making your picture now" : "Pauses Qwen4 while it draws", approve:n ? n + " waiting for approval" : "Nothing waiting"}[id]; };

/* ================= the panel ================= */
const txt = (e, v) => { if (e._v !== v) { e._v = v; e.textContent = v; } }, htm = (e, v) => { if (e._v !== v) { e._v = v; e.innerHTML = v; } };
const hour = h => (h % 12 || 12) + (h < 12 ? " AM" : " PM");
function mount(size, root, w, h, was) {
  const m = el("div", "mon"), two = size === "panel" && w > 760, heroH = size === "panel" ? Math.round(clamp(h - (two ? 262 : 418), 230, Math.max(462, w * .92))) : h; if (size === "panel") { m.style.width = w + 1 + "px"; m.classList.toggle("wide", two); m.append(grip(m)); }
  const L = new Light(size === "full" ? Math.min(w, Math.round(h * 1.6)) : w, heroH), hole = true; L.home = true; L.slot = size === "home"; L.side = size === "panel"; L.was = was; if (L.slot) { L.tail = Math.max(0, -parseFloat(getComputedStyle(opts.homeSlot).marginBottom) || 0); m.style.setProperty("--tail", L.tail + "px"); } const sc = holeScene(L), hero = el("div", "hero"); hero.append(L.c);
  const now = el("div", "now", '<div class="s"></div><div class="n"><span></span><small></small></div><div class="w"></div>'), ctl = el("div", "ctl");
  for (const [n, v] of size === "mini" ? [["Open", room() ? "panel" : "full"], ["Hide", ""]] : size === "full" ? [["Back", "back"]] : size === "home" ? [] : [["Full size", "full"], ["Mini", "mini"], ["Hide", ""]]) { const b = el("button", "", n); b.onclick = () => show(v); ctl.append(b); }
  const ap = el("button", "ap"); ap.onclick = () => opts.approve(); hero.append(now, ctl, ap); m.append(hero);
  const d = el("div", "data"), l = el("div", "grp l"), r = el("div", "grp r"); d.append(l, r); m.append(d); root.append(m);
  const CW = 330, q = Math.min(2, devicePixelRatio || 1), c = el("canvas"); c.width = CW * q; c.height = 46 * q; c.style.width = CW + "px"; c.style.height = "46px"; const x = c.getContext("2d"), showC = size === "full"; if (showC) { const s = el("div", "", '<div class="h"><b>Speed</b><span>last 40 seconds</span></div>'); s.append(c); l.append(s); }
  const rq = el("div", "", '<div class="h"><b>Requests</b><span>click one to replay it</span></div>'), rows = el("div"), steps = el("div", "steps"); rq.append(rows, steps); l.append(rq);
  for (let i = 0; i < 4; i++) { const b = el("button", "rq" + (i ? "" : " cur"), '<span></span><span class="b"></span><span class="e"></span>'); if (i) b.onclick = () => { replay(S.log[i - 1]); top(); }; rows.append(b); }
  const hw = el("div", "hw", "<div><span></span><b></b><u><i></i></u><span></span></div>".repeat(3)), fig = el("div", "fig", "<div><b></b>read</div><div><b></b>reused</div><div><b></b>written</div><div class='sv' title='Today, at list prices: Claude Haiku 5.5 to Claude Fable 5.2'><b></b>saved vs Claude</div><div class='sv' title='Today, at list prices: GPT-6 Luna to GPT-6.3 Astra'><b></b>saved vs GPT</div><div><b></b>best speed</div><div class='w2'><span></span><div class='day'>" + "<i></i>".repeat(24) + "</div></div><div><b></b>first word</div>"); r.append(hw, fig);
  const hb = [...hw.children], fb = fig.querySelectorAll("b"), recap = fig.querySelector(".w2 span"), bars = [...fig.querySelectorAll(".day i")]; let sig = "";
  function chart() { x.setTransform(q, 0, 0, q, 0, 0); x.clearRect(0, 0, CW, 46); const n = S.hist.length, off = S.ht / .2, X = i => CW - 3 - (n - 1 - i + off) * (CW / 200), top = Math.max(34, ...S.hist.map(v => v[0])), Y = v => 43 - v / top * 38; x.lineWidth = 1.4; x.lineJoin = "round"; for (let i = Math.max(1, n - 202); i < n;) { const k = S.hist[i][1]; x.beginPath(); x.moveTo(X(i - 1), Y(S.hist[i - 1][0])); while (i < n && S.hist[i][1] === k) { x.lineTo(X(i), Y(S.hist[i][0])); i++; } x.strokeStyle = HEX[k]; x.globalAlpha = S.hist[i - 1][0] < .5 ? .35 : 1; x.stroke(); } x.globalAlpha = 1; }
  function top() {               // the big number: several times a second
    const im = S.live && S.live.images, dw = st0 => st0 === "draw" && im && im.job, st = S.state, tl = st === "read" || st === "tool" || st === "stuck", A = S.live; if (m._c !== st) { m._c = st; m.style.setProperty("--c", "#ffd9a8"); }
    const off = !A ? "Connecting" : st !== "idle" ? "" : im && im.status === "starting" ? "Image maker is starting" : im && im.status === "ready" ? "Image maker is ready" : im && im.status === "stopping" ? "Qwen4 is coming back" : A.model === "ready" ? (warming(A) ? "Qwen4 warming up" : "") : A.model === "loading" ? "Qwen4 is loading" : A.model === "paused" ? "Qwen4 is paused" : A.model === "error" ? "Qwen4 has an error" : "Qwen4 is off";
    txt(now.children[0], (S.replay ? "Replay: " : "") + (off || (dw(st) && im.job.edit ? "Editing a photo" : dw(st) ? "Drawing a picture" : WORD[st]) + (st === "tool" ? " " + (S.tool ? toolName(S.tool) : "a tool") : "")));
    txt(now.children[1].firstChild, dw(st) ? "" + Math.round(S.pct) : (tl ? S.since : S.tps).toFixed(1)); txt(now.children[1].lastChild, dw(st) ? "%" : tl ? "seconds" : "tokens/s");
    txt(now.children[2], dw(st) ? Math.round(S.since) + " s so far" : st === "stuck" ? "nothing new for a while" : S.who && st !== "idle" ? "for " + (S.who === "You" ? "you" : S.who) + (st !== "tool" && Object.keys(S.hold).length ? ", used " + Object.keys(S.hold).map(toolName).join(" and ") : "") : off ? "" : "ready when you are"); }
  function rest() {              // everything below it: only when something changed
    const A = S.live; if (!A) return; ap.hidden = !A.approve; txt(ap, A.approve + " waiting for approval"); if (CNT.approve == null) CNT.approve = A.approve; if (size === "mini" || size === "home") return;
    const cur = S.replay || S.job || {who:"Ready", s:[]}, s2 = JSON.stringify([A.day, A.gpu, A.ram, A.ctx, A.log, cur, !!(A.images && A.images.job)]); if (s2 === sig) return; sig = s2;
    const rs = [cur, ...A.log], tot = r => r.s.reduce((a, s) => a + s[1], 0), mx = Math.max(8, ...rs.map(tot));
    [...rows.children].forEach((b, i) => { const r = rs[i], [a, g, e] = b.children; b.style.visibility = r ? "" : "hidden"; if (!r) return; txt(a, r.who); htm(g, r.s.map(s => '<i style="width:' + (s[1] / mx * 100).toFixed(1) + "%;background:" + HEX[s[0]] + (i ? ";opacity:.6" : "") + '"></i>').join("")); txt(e, tot(r) ? tot(r).toFixed(1) + " s" : ""); });
    txt(steps, cur.s.length ? cur.s.slice(-4).map(s => (s[2] || (s[0] === "tool" ? "Tool" : WORD[s[0]])) + " " + s[1].toFixed(1)).join("  ›  ") : A.images && A.images.job ? "Making a picture" : "Nothing running");
    const hwRows = A.gpu.slice(0, 2).map(g => [g.name, g.used, g.total, g.temp + "°C, " + g.watt + " W"]); hwRows.push(["PC memory", A.ram[0], A.ram[1], "chat is " + A.ctx + "% full"]);
    hb.forEach((b, i) => { const v = hwRows[i]; b.hidden = !v; if (!v) return; const [n, g, u, t] = b.children; txt(n, v[0]); htm(g, v[1].toFixed(1) + "<small> / " + v[2] + " GB</small>"); const pc = (v[1] / v[2] * 100).toFixed(0) + "%"; if (u._v !== pc) { u._v = pc; u.firstChild.style.width = pc; } txt(t, v[3]); });
    const D = A.day, cost = p => ((D.read * p[0] + D.cached * p[1] + D.wrote * p[2]) / 1e6).toFixed(2), range = p => "$" + cost(p[0]) + "<small> to </small>" + cost(p[1]);
    [k1(D.read), k1(D.cached), k1(D.wrote), range(PRICE.Claude), range(PRICE.GPT), D.best ? D.best.toFixed(1) : "–", D.first != null ? D.first.toFixed(1) + " s" : "–"].forEach((v, i) => htm(fb[i], v));
    const pk = Math.max(...D.hours), at = D.hours.indexOf(pk); txt(recap, pk ? "Busiest at " + hour(at) + (A.top_tool ? ", mostly " + A.top_tool : "") : "Nothing asked yet today"); if (bars._v !== "" + D.hours) { bars._v = "" + D.hours; bars.forEach((b, i) => { b.className = pk && i === at ? "p" : ""; b.style.height = Math.max(4, pk ? D.hours[i] / pk * 100 : 0) + "%"; }); } }
  top(); rest(); return {draw:dt => { sc.draw(dt); if (showC) chart(); }, top, rest, moving:sc.moving, cam:sc.cam, size}; }

/* ================= showing, hiding, reading the numbers ================= */
let side = "panel"; try { const v = localStorage.getItem("brainside"); if (v != null) side = v; } catch (e) {}     // panel, mini or "" (hidden) on pages other than Today
let onHome = true, host, root, wrap, up = true, opts = {}, size = "", mon = null, raf = 0, last = 0, slow = 0, asleep = false, timer = 0;
const perf = {frames:0, ms:0}; let cost = 0;                                  // average ms one picture takes                                              // for measuring what the panel costs
let wish = 420; try { wish = +localStorage.getItem("brainwidth") || wish; } catch (e) {}      // the side panel's width: drag its edge, it is remembered
const maxW = () => clamp(innerWidth - 640, 420, 1200), wide = () => Math.round(clamp(wish, 360, maxW()));
const room = () => innerWidth >= 1080;                                        // a narrower window has no space for the side panel
const real = () => size === "panel" && !room() ? "mini" : size;
const awake = () => size && !document.hidden && !asleep;
function grip(m) {
  const g = el("div", "grip"); g.title = "Drag to resize, double-click to reset"; g.tabIndex = 0; g.setAttribute("role", "separator"); g.setAttribute("aria-label", "Side panel width"); let x0 = 0, w0 = 0, on = false;
  const keep = () => { try { localStorage.setItem("brainwidth", wish); } catch (e) {} build(); };
  // while dragging, the picture is only stretched; it is drawn anew at its real size when you let go
  const live = w => { wish = clamp(w, 360, maxW()); m.style.width = wish + "px"; const c = m.querySelector(".hero canvas"); c.style.height = c.offsetHeight / c.offsetWidth * (wish - 1) + "px"; c.style.width = wish - 1 + "px"; };
  g.onpointerdown = e => { e.preventDefault(); on = true; x0 = e.clientX; w0 = wide(); g.classList.add("on"); g.setPointerCapture(e.pointerId); };
  g.onpointermove = e => { if (on) live(w0 + x0 - e.clientX); };
  g.onpointerup = g.onpointercancel = () => { if (!on) return; on = false; g.classList.remove("on"); if (wide() !== w0) keep(); };
  g.ondblclick = () => { wish = 420; keep(); };
  g.onkeydown = e => { const d = {ArrowLeft:40, ArrowRight:-40}[e.key]; if (!d) return; e.preventDefault(); e.stopPropagation(); wish = clamp(wide() + d, 360, maxW()); keep(); const n = root.querySelector(".grip"); if (n) n.focus(); };
  return g; }
function build() { const s = real(), was = mon && (boot || mon.size === s) ? mon.cam() : null; mon = null; wrap.textContent = ""; wrap.className = s; host.className = "b-" + s + (up ? " up" : ""); host.hidden = !s;
  const slot = s === "home" ? opts.homeSlot : opts.sideSlot; if (slot && host.parentNode !== slot) slot.append(host); if (!s) return;
  mon = mount(s, wrap, s === "panel" ? wide() - 1 : s === "mini" ? 230 : host.clientWidth, s === "mini" ? 230 : host.clientHeight, was); }
function frame(now) { raf = 0; if (!awake() || !mon) return; const calm = S.state === "idle" && !mon.moving(), gap = S.live && S.live.covered && !api.focused() ? 500 : Math.max(size === "home" ? (calm ? api.homeIdleGap : api.homeBusyGap) : calm ? api.idleGap : api.busyGap, cost / (calm ? api.idleShare : api.busyShare)), a = performance.now(); if (now - last < gap - 1) { raf = 1; requestAnimationFrame(frame); return; } const dt = clamp((now - last) / 1000, 0, .1); last = now;
  step(dt);
  if (boot) {
    try { advance(boot); mon.draw(dt); }
    catch (e) { failed(e); build(); mon.draw(0); }
  } else mon.draw(dt);
  slow += dt; if (slow > .2) { slow = 0; mon.top(); } const b = performance.now(); perf.frames++; perf.ms += b - a; cost += (b - a - cost) * .1; raf = 1; setTimeout(() => requestAnimationFrame(frame), Math.max(0, gap - (b - now) - 2)); }
async function poll() { clearTimeout(timer); if (!size) return; let wait = 2000;
  if (!document.hidden) { try { const r = await (await fetch("/api/monitor")).json(); S.live = r; asleep = r.minimized; take(); if (boot || watchOff) { try { reading(r); } catch (e) { failed(e); } } if (mon && !asleep) mon.rest(); wait = asleep ? 2000 : r.state === "idle" && !(r.images && r.images.job) ? 600 : 300; } catch (e) { S.live = null; } }
  if (awake() && !raf) { raf = 1; requestAnimationFrame(frame); } clearTimeout(timer); timer = setTimeout(poll, wait); }
function show(v) { if (v === "back") v = onHome ? "home" : side; if (onHome && !v) v = "home"; if (v !== "home" && v !== "full" && !onHome) { side = v; try { localStorage.setItem("brainside", v); } catch (e) {} }
  if (!v && boot) boot.away = true; size = v; S.replay = null; opts.changed(v); build(); if (v) poll(); else { S.hist = []; clearTimeout(timer); } }
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); else if (boot) boot.away = true; });
addEventListener("focus", () => { last = 0; });     // back in the window: full speed again at once
let rs = 0; addEventListener("resize", () => { clearTimeout(rs); rs = setTimeout(() => { if (size) build(); }, 200); }); let sh = 0; const slotSize = new ResizeObserver(() => { const h = opts.homeSlot.clientHeight; if (!h || size !== "home" || Math.abs(h - sh) < 3) return; sh = h; clearTimeout(rs); rs = setTimeout(() => { if (size) build(); }, 120); });     // Home gives the hole the room that is left
let detail = "full"; try { detail = localStorage.getItem("holedetail") || detail; } catch (e) {}
// Measured 2026-12-17: Home at 30 fps (about 60% of one core) left Qwen4's speed unchanged (40 vs 42 tokens/s), so the cap only guards slow PCs
const api = window.Brain = {idleShare:.85, busyShare:.85, focused:() => document.hasFocus(), busyGap:33.3, idleGap:33.3, homeBusyGap:33.3, homeIdleGap:33.3, detail, perf, show, size:() => size,
  setDetail(v) { api.detail = v; try { localStorage.setItem("holedetail", v); } catch (e) {} if (size) build(); },
  counts(o) { Object.assign(CNT, o); },
  side:() => side,
  setSide(v) { side = v; try { localStorage.setItem("brainside", v); } catch (e) {} if (!onHome && size !== "full") show(v); },
  page(p) { up = p === "chat"; onHome = p === "today"; const want = onHome ? "home" : side; if (size !== want) show(want); else host.classList.toggle("up", up); },   // up: keep the mini one off the message box
  init(h, o) { host = h; opts = o;
    if (o.preview) o.preview(t => {
      boot = newBoot();
      if (t != null) {
        boot.start = seconds() - 60; boot.phase = "star"; boot.visible = boot.start;
        boot.seek = t;
      }
      poll();
    });
    root = h.attachShadow({mode:"open"}); root.append(el("style", "", CSS)); wrap = el("div"); wrap.style.height = "100%"; root.append(wrap); slotSize.observe(opts.homeSlot); }};
})();
