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
.full .mon { width:auto; border:0; } .full .hero { position:absolute; inset:0; } .full .data { position:absolute; inset:0; pointer-events:none; padding:0; display:block; overflow:visible; } .full .grp { position:absolute; bottom:26px; width:330px; pointer-events:auto; } .full .grp.l { left:28px; } .full .grp.r { right:28px; }
.full .now { left:28px; top:24px; } .full .now .n { font-size:68px; } .full .ap { bottom:26px; }
.mini .mon { width:232px; height:232px; border:1px solid #3a3631; border-radius:14px; } .mini .data { display:none; } .mini .now { left:14px; top:10px; } .mini .now .n { font-size:26px; } .mini .now .w { display:none; } .mini .ctl { right:4px; top:4px; } .mini .ctl button { padding:4px 7px; } .mini .ap { font-size:12px; padding:3px 10px; }
.home .mon { width:auto; height:100%; border:0; } .home .hero { position:absolute; inset:0; } .home .data, .home .ctl, .home .ap { display:none; }
.home .now { left:50%; top:auto; bottom:4px; transform:translateX(-50%); display:flex; align-items:baseline; gap:10px; white-space:nowrap; }
.home .now .s { font-size:14px; } .home .now .n { font-size:24px; } .home .now .w { font-size:14px; }
`;
const TAU = Math.PI * 2, clamp = (v, a, b) => v < a ? a : v > b ? b : v, el = (t, c, h) => { const e = document.createElement(t); if (c) e.className = c; if (h != null) e.innerHTML = h; return e; };
let seed = 11; const rn = () => (seed = (seed * 16807) % 2147483647) / 2147483647, rr = (a, b) => a + rn() * (b - a);
const k1 = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : "" + Math.round(n);
const HEX = {read:"#9cc3ff", think:"#c3b1ff", tool:"#ffc98f", write:"#b5ead0", idle:"#aeb7c3", stuck:"#ff8d85"};
const RGB = Object.fromEntries(Object.entries(HEX).map(([k, h]) => [k, [1, 3, 5].map(i => Math.pow(parseInt(h.slice(i, i + 2), 16) / 255, 1.6))]));
const WORD = {read:"Reading", think:"Thinking", tool:"Using", write:"Writing", idle:"Resting", stuck:"Looks stuck"};
const TOOLS = ["Gmail", "Calendar", "Web", "Canvas", "People", "Notes", "Past chats", "Research", "Texts", "Sources"];
// List prices on 2026-12-17, dollars per million tokens: [read, reused, written], cheapest and biggest model
const PRICE = {Claude:[[.1, .01, .5], [8, .2, 40]], GPT:[[.1, .01, .5], [8, .4, 40]]};

/* ================= live numbers ================= */
const S = {t:0, state:"idle", tool:"", who:"", since:0, tps:0, job:null, log:[], replay:null, ht:0, hist:[], watt:[0, 0], live:null};
function step(dt) {              // between two readings: move smoothly, and play a replay if one was picked
  S.t += dt; S.since += dt; const L = S.live; let want = 0;
  if (S.replay) { const p = S.replay.s; if (S.since > p[S.ri][1]) { if (++S.ri >= p.length) { S.replay = null; take(); } else { S.state = p[S.ri][0]; S.tool = p[S.ri][2]; S.since = 0; } } want = S.replay && (S.state === "write" || S.state === "think") ? (L && L.day.best || 40) : 0; }
  else if (L) want = L.tps;
  S.tps += (want - S.tps) * Math.min(1, dt * 4); if (S.tps < .1) S.tps = 0;
  S.ht += dt; if (S.ht > .2) { S.ht %= .2; S.hist.push([S.tps, S.state]); if (S.hist.length > 240) S.hist.shift(); }
}
function take() {                // use the newest reading
  const L = S.live; if (!L) return; S.log = L.log; for (const i of [0, 1]) S.watt[i] = L.gpu[i] ? L.gpu[i].watt : 0; if (S.replay && L.state !== "idle") S.replay = null;      // real work always wins over a replay
  if (S.replay) return; S.state = L.state; S.tool = L.tool; S.who = L.who; S.since = L.since; S.job = L.job; }
function replay(r) { if (!r || !r.s.length || (S.live && S.live.state !== "idle")) return; S.replay = r; S.ri = 0; S.who = r.who; S.state = r.s[0][0]; S.tool = r.s[0][2]; S.since = 0; }

/* ================= renderer: light is added up in a plain number buffer, then turned into pixels. No graphics card. ================= */
const LUT = new Uint8Array(4096); for (let i = 0; i < 4096; i++) LUT[i] = 255 * Math.pow(1 - Math.exp(-i / 4096 * 5), .85);
class Light {
  constructor(w, h, bg = [8, 9, 11]) { this.bg = bg; this.b32 = (0xff000000 | bg[2] << 16 | bg[1] << 8 | bg[0]) >>> 0; this.q = Math.min(1.5, devicePixelRatio || 1, Math.sqrt(1.2e6 / (w * h))); this.w = Math.round(w * this.q); this.h = Math.round(h * this.q); this.W = w; this.H = h; const c = this.c = el("canvas"); c.width = this.w; c.height = this.h; c.style.width = w + "px"; c.style.height = h + "px"; this.x = c.getContext("2d", {alpha:false}); this.img = this.x.createImageData(this.w, this.h); this.px = new Uint32Array(this.img.data.buffer); this.b = new Float32Array(this.w * this.h * 3); this.px.fill(this.b32); this.tw = (this.w >> 5) + 1; this.tl = new Uint8Array(this.tw * ((this.h >> 5) + 1)); this.old = new Uint8Array(this.tl.length); }
  dot(x, y, c, a) { x *= this.q; y *= this.q; const X = x | 0, Y = y | 0; if (X < 1 || Y < 1 || X >= this.w - 2 || Y >= this.h - 2) return; const T = this.tl, tw = this.tw, ti = (Y >> 5) * tw + (X >> 5), ex = (X & 31) === 31, ey = (Y & 31) === 31; T[ti] = 1; if (ex) T[ti + 1] = 1; if (ey) { T[ti + tw] = 1; if (ex) T[ti + tw + 1] = 1; } const fx = x - X, fy = y - Y, b = this.b, w3 = this.w * 3, i = (Y * this.w + X) * 3, r = c[0] * a, g = c[1] * a, l = c[2] * a; let m = (1 - fx) * (1 - fy); b[i] += r * m; b[i + 1] += g * m; b[i + 2] += l * m; m = fx * (1 - fy); b[i + 3] += r * m; b[i + 4] += g * m; b[i + 5] += l * m; m = (1 - fx) * fy; b[i + w3] += r * m; b[i + w3 + 1] += g * m; b[i + w3 + 2] += l * m; m = fx * fy; b[i + w3 + 3] += r * m; b[i + w3 + 4] += g * m; b[i + w3 + 5] += l * m; }
  orb(x, y, R, c, a) { x *= this.q; y *= this.q; R *= this.q; const x0 = Math.max(0, Math.ceil(x - R)), x1 = Math.min(this.w - 1, x + R), y0 = Math.max(0, Math.ceil(y - R)), y1 = Math.min(this.h - 1, y + R), k = 1 / (R * R), b = this.b; for (let j = y0 >> 5; j <= y1 >> 5; j++) for (let n = x0 >> 5; n <= x1 >> 5; n++) this.tl[j * this.tw + n] = 1; for (let j = y0; j <= y1; j++) { const dy = (j - y) * (j - y); let i = (j * this.w + x0) * 3; for (let n = x0; n <= x1; n++, i += 3) { let f = 1 - ((n - x) * (n - x) + dy) * k; if (f <= 0) continue; f = f * f * f * a; b[i] += c[0] * f; b[i + 1] += c[1] * f; b[i + 2] += c[2] * f; } } }
  line(x0, y0, x1, y1, c, a) { const dx = x1 - x0, dy = y1 - y0, n = Math.max(1, Math.ceil(Math.max(Math.abs(dx), Math.abs(dy)) * this.q)); for (let i = 0; i < n; i++) this.dot(x0 + dx * i / n, y0 + dy * i / n, c, a); }
  show() { const b32 = this.b32, [b0, b1, b2] = this.bg, b = this.b, p = this.px, w = this.w; for (let t = 0; t < this.tl.length; t++) { const now = this.tl[t]; if (!now && !this.old[t]) continue; this.old[t] = now; this.tl[t] = 0; const X0 = (t % this.tw) << 5, Y0 = (t / this.tw | 0) << 5, X1 = Math.min(w, X0 + 32), Y1 = Math.min(this.h, Y0 + 32);
      for (let y = Y0; y < Y1; y++) { let i = y * w + X0, j = i * 3; for (let x = X0; x < X1; x++, i++, j += 3) { const r = b[j], g = b[j + 1], l = b[j + 2]; if (r + g + l === 0) { p[i] = b32; continue; } let R = r * 819 | 0, G = g * 819 | 0, B = l * 819 | 0; if (R > 4095) R = 4095; if (G > 4095) G = 4095; if (B > 4095) B = 4095; R = LUT[R]; G = LUT[G]; B = LUT[B]; p[i] = 0xff000000 | (B > b2 ? B : b2) << 16 | (G > b1 ? G : b1) << 8 | (R > b0 ? R : b0); b[j] = b[j + 1] = b[j + 2] = 0; } } }
    this.x.putImageData(this.img, 0, 0); this.x.setTransform(this.q, 0, 0, this.q, 0, 0); }
}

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
  const {W, H} = L, big = W > 600, mini = W < 300, T = bendTable(), U0 = L.home ? Math.min((W / 2 - 90) / 16.8, H / 12.4) : big ? Math.min(W / 29.5, H / 21) : mini ? 8.9 : Math.min(15.6, H / 22), cx = W / 2, cy = H * (L.home ? .53 : big ? .41 : mini ? .58 : .57), DC = 46, q = L.q;
  const cam = {yaw:.6, pitch:.2, roll:-.07, drag:0}, act = new Float32Array(10), out = [0, 0, 0, 0, 0, 0], tmp = [0, 0, 0], zoom = zoomer(L, "hole"); let sp, cp, cr, sr, U = U0;
  // a spot in space -> where it shows up. out = x, y, nearness, and the faint second picture of it on the other side of the hole
  function see(x, y, z) { const d = y * sp + z * cp, Y = y * cp - z * sp, ro = Math.hypot(x, Y) + 1e-6, R = Math.hypot(ro, d), psi = Math.acos(clamp(d / R, -1, 1)) * (NPS - 1) / TAU, rj = clamp(Math.log(R / RA) * LRR, 0, NRR - 1.001), j = rj | 0, v = rj - j; let i = psi | 0, u = psi - i, k = i * NRR + j; const b = (T[k] * (1 - v) + T[k + 1] * v) * (1 - u) + (T[k + NRR] * (1 - v) + T[k + NRR + 1] * v) * u, f = U * DC / (DC - d), X = x / ro, Z = Y / ro, p2 = NPS - 1 - psi; i = Math.min(NPS - 2, p2 | 0); u = p2 - i; k = i * NRR + j; const b2 = ((T[k] * (1 - v) + T[k + 1] * v) * (1 - u) + (T[k + NRR] * (1 - v) + T[k + NRR + 1] * v) * u) * U, rx = X * cr - Z * sr, ry = X * sr + Z * cr; out[0] = cx + rx * b * f; out[1] = cy - ry * b * f; out[2] = d / R; out[3] = cx - rx * b2; out[4] = cy + ry * b2; return out; }
  // the gas: long thin strands of dots. Each strand keeps its own pace, faster near the hole
  const want = L.home ? (api.detail === "lighter" ? 37500 : 67500) : big ? 15000 : mini ? 3000 : 10500, St = [], dr = [], da = [], dh = [], db = [], ds = []; while (dr.length < want) { const t0 = rn(), inner = rn() < .16, fine = !inner && rn() < .5, r0 = inner ? 2.75 + .55 * rn() : 2.9 + 8.1 * Math.pow(t0, 1.25), len = fine ? rr(1.6, 4.2) : rr(.3, 2.1) * (inner ? 1.6 : 1), n = Math.round(len * r0 * (big ? 8.5 : mini ? 3.6 : 5.4) * (inner ? 1.4 : 1)), lum = (.3 + 1.1 * Math.pow(rn(), 2.2)) * (inner ? 1.35 : 1) * Math.pow(3.4 / r0, .42) * (fine ? 1.25 : 2.7), tilt = rr(-.3, .3) * (inner ? .3 : 1), h0 = rr(-1, 1) * .022 * r0, a0 = rn() * TAU, sd = rn() * 90, s = St.length; St.push({r:r0, a:a0}); for (let i = 0; i < n; i++) { const t = (i + rn() * .7) / n, e = Math.pow(Math.sin(Math.PI * Math.min(1, t)), .6), w = noise(t * 5 + sd, sd, 1), k = rn() < (fine ? .008 : .03); dr.push(Math.max(2.6, r0 + tilt * t + w * (fine ? .2 : .11) + rr(-1, 1) * (fine ? .008 : .025))); da.push(t * len); dh.push(h0 + noise(t * 4, sd, 7) * .05 * r0 * .6); db.push((k ? -1 : 1) * lum * e * (k ? 1 : .55 + .9 * rn())); ds.push(s); } }
  const N = dr.length, IR = new Float32Array(N), RJ = new Float32Array(N), R_ = Float32Array.from(dr), A_ = Float32Array.from(da), H_ = Float32Array.from(dh), B_ = Float32Array.from(db), S_ = Uint16Array.from(ds), RC = new Float32Array(St.length), RS = new Float32Array(St.length), CA = A_.map(Math.cos), SA = A_.map(Math.sin), RN = new Float32Array(L.home ? 2430 : big ? 900 : mini ? 190 : 430), C_ = new Float32Array(N * 3); for (let i = 0; i < N; i++) { const a = clamp((R_[i] - 2.9) / 3, 0, 1), b = clamp((R_[i] - 5.4) / 5.5, 0, 1); C_[i * 3] = 1 - .12 * b; C_[i * 3 + 1] = .93 - .17 * a - .24 * b; C_[i * 3 + 2] = .8 - .32 * a - .26 * b; }
  const stars = Array.from({length:L.home ? 4050 : big ? 1500 : mini ? 200 : 700}, () => { const y = rr(-1, 1), a = rn() * TAU, r = Math.sqrt(1 - y * y); return [Math.cos(a) * r * 33, y * 33, Math.sin(a) * r * 33, .12 + .75 * Math.pow(rn(), 5)]; }), GOLD = [1, .8, .52], HOT = [1, .94, .84], PALE = [.86, .8, .72];
  const hubR = L.home ? i => 5 + (i * 7 % 5) * .85 : big ? i => 10.9 + (i * 7 % 3) * .4 : () => mini ? 9 : 9.5, hubH = i => [.9, -.5, 1.5, -.9, .4, 1.2, -.3, .8, -1, .2][i] * (L.home ? 0 : big ? 1.15 : .9), leaf = TOOLS.map(() => Array.from({length:L.home ? 49 : big ? 18 : 9}, () => { const v = nrm([rr(-1, 1), rr(-1, 1) * (L.home ? .06 : 1), rr(-1, 1)]), l = rr(.7, 1.7) * (L.home ? .5 : big ? 1 : .8); return v.map(k => k * l); }));
  let vyaw = 0, vpit = 0, tm = 0, tw = 1, spd = .6, lit = .7, parts = [], jets = [], waves = [], wa = 0, acc = 0, ja = 0, prev = "idle", ptool = "", tc = 0, land = 0, rest = 99, home = .6, tick = 0, first = true; const load = [0, 0];
  // drag to turn the whole thing, from any side. Let go while moving and it keeps gliding, then the slow turn comes back
  L.c.onpointerdown = e => { cam.drag = 1; vyaw = vpit = 0; tm = performance.now(); L.c.setPointerCapture(e.pointerId); }; L.c.onpointerup = L.c.onpointercancel = () => { if (!cam.drag) return; cam.drag = 0; tw = 0; rest = 0; if (performance.now() - tm > 90) vyaw = vpit = 0; };
  L.c.onpointermove = e => { if (!cam.drag) return; const n = performance.now(), d = Math.max(.008, (n - tm) / 1000), a = -e.movementX * .007, b = e.movementY * .005; tm = n; cam.yaw += a; cam.pitch = clamp(cam.pitch + b, -1.45, 1.45); vyaw = clamp(vyaw * .6 + a / d * .4, -7, 7); vpit = clamp(vpit * .6 + b / d * .4, -4, 4); };

  // ---- home only: your pages are small solar systems on two slow spiral arms; Approve hangs fixed at the front
  const PG = [["Inbox", "inbox"], ["Email", "email"], ["People", "people"], ["Chat", "chat"], ["Research", "research"], ["Screen Solve", "solve"], ["Images", "images"]];
  const USE = ["email", "", "research", "inbox", "people", "chat", "chat", "research", "people", "research"];       // tool -> the page it feeds
  const HX = {inbox:"#f0b878", email:"#eba68f", people:"#c0abea", chat:"#f2a7c3", research:"#a9b5ee", solve:"#e6d48a", images:"#8fd0c8", approve:"#ffd9a8"}, RGBH = h => [1, 3, 5].map(k => parseInt(h.slice(k, k + 2), 16) / 255);
  const lite = h => RGBH(h).map(v => v + (1 - v) * .42), css = c => "rgb(" + c.map(v => Math.round(v * 255)).join(",") + ")", LT = {}, LC = {}; for (const k in HX) { LC[k] = lite(HX[k]); LT[k] = css(LC[k]); }
  const NS = {inbox:2, research:3, people:2, images:2}, MATE = [[1, .95, .85], [.8, .87, 1]];
  let pa = .4, pv = 1, over = 0, hov = "", PP = [], fr = 0;
  const ARM = [], SPOT = PG.map((g, i) => { const t = i / PG.length; return [12.3 + 4.2 * t, t * TAU]; });
  if (L.home) for (let k = 0; k < 9360; k++) { const t = rn() * 1.25, w = rr(-1, 1) * rr(0, 1); ARM.push([12.3 + 4.2 * t + w * .55, t * TAU + (k & 1) * Math.PI + w * .05, rr(-.12, .12), (.35 + 1.1 * Math.pow(rn(), 3)) * (1 - Math.abs(w) * .6) * .6, rn() < .3]); }
  const SC = new Float32Array(stars.length * 3), AC = new Float32Array(ARM.length * 2);
  if (L.home) { const od = L.c.onpointerdown, ou = L.c.onpointerup, om = L.c.onpointermove; let px = 0, py = 0;
    const pick = e => { const r = L.c.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top; let b = null, bd = 1e9; for (const p of PP) { const d1 = Math.hypot(p.x - mx, p.y - my), d2 = Math.abs(p.lx - mx) < p.w / 2 + 8 && Math.abs(p.y - my) < 14 ? 0 : 1e9, d = Math.min(d1, d2); if (d < 30 && d < bd) { bd = d; b = p; } } return b; };
    L.c.onpointerdown = e => { px = e.clientX; py = e.clientY; od(e); };
    L.c.onpointerup = L.c.onpointercancel = e => { const still = Math.hypot(e.clientX - px, e.clientY - py) < 6; ou(e); if (still && e.type === "pointerup") { const p = pick(e); if (p) opts.go(p.id); } };
    L.c.onpointermove = e => { om(e); const p = pick(e); hov = p ? p.id : ""; L.c.style.cursor = p ? "pointer" : ""; };
    L.c.onpointerenter = () => { over = 1; }; L.c.onpointerleave = () => { over = 0; hov = ""; }; }
  const hubA = i => i * TAU / 10 + cam.yaw - (L.home ? tc * .05 * Math.pow(6 / hubR(i), 1.5) : 0);
  function draw(dt) {
    const zm = zoom(dt), zg = Math.min(1, Math.pow(zm, 1.3)); U = U0 * zm; const st = S.state, ti = TOOLS.indexOf(S.tool); tc += dt; if (st !== prev || S.tool !== ptool) { if (prev === "write" && st !== "write") waves.push([2.6, 7.5, 2.6]); else if (prev === "tool") waves.push([2.6, 6, 1.3]); prev = st; ptool = S.tool; }
    spd += (({idle:.5, read:1, think:.85, tool:1.15, write:.9 + S.tps / 60, stuck:.04})[st] - spd) * Math.min(1, dt * 1.6); lit += (({idle:.72, stuck:.36})[st] || 1) * Math.min(1, dt * 2) - lit * Math.min(1, dt * 2);
    const turn = dt * .05 * Math.min(1, spd); home -= turn; L.fast = cam.drag || Math.hypot(vyaw, vpit) > .05 || (rest > 4 && Math.abs(cam.pitch - .2) > .01); if (!cam.drag) { rest += dt; tw = Math.min(1, tw + dt * .4); const k = Math.exp(-dt * 1.6), g = clamp((rest - 4) / 2.5, 0, 1), back = 1 - Math.exp(-dt * 1.3 * g * g); cam.pitch += (.2 - cam.pitch) * back; let dy = home - cam.yaw; dy -= TAU * Math.round(dy / TAU); cam.yaw += dy * back; cam.yaw += vyaw * dt - turn * tw; cam.pitch = clamp(cam.pitch + vpit * dt, -1.45, 1.45); vyaw *= k; vpit *= k; } const P = cam.pitch + .02 * Math.sin(tc * .21); sp = Math.sin(P); cp = Math.cos(P); cr = Math.cos(cam.roll); sr = Math.sin(cam.roll);
    for (let i = 0; i < 10; i++) act[i] += ((i === ti ? 1 : 0) - act[i]) * Math.min(1, dt * (i === ti ? 6 : 1.3)); load[0] += (clamp((S.watt[0] - 25) / 45, 0, 1) - load[0]) * dt * 2; load[1] += (clamp((S.watt[1] - 32) / 28, 0, 1) - load[1]) * dt * 2;
    // thinking sends waves through the gas that lift the dots as they pass
    wa -= dt; if (st === "think" && wa < 0) { wa = 1.05; waves.push([2.6, 3.1, 1.7]); } waves = waves.filter(w => (w[0] += dt * w[1]) < 13); land *= Math.exp(-dt * 2);
    const nw = waves.length, gain = L.home ? .62 : big ? 1.3 : mini ? 1.15 : .95; const yc = Math.cos(cam.yaw), ys = Math.sin(cam.yaw); for (let k = 0; k < stars.length; k++) { const s = stars[k], c = k * 3; if (!L.home || (k & 3) === (fr & 3) || fr < 4) { const o = see(s[0] * yc - s[2] * ys, s[1], s[0] * ys + s[2] * yc); SC[c] = o[0]; SC[c + 1] = o[1]; SC[c + 2] = o[2]; } if (SC[c + 2] < -.2) L.dot(SC[c], SC[c + 1], PALE, s[3]); } fr++;
    for (let i = 0; i < St.length; i++) { St[i].a -= dt * spd * 1.55 * Math.pow(3 / St[i].r, 1.5); RC[i] = Math.cos(St[i].a + cam.yaw); RS[i] = Math.sin(St[i].a + cam.yaw); }
    // the gas. Same sums as see() and dot(), written out here: calling them 20,000 times a picture cost most of the time
    if (!IR[0]) for (let i = 0; i < N; i++) { const R = Math.hypot(R_[i], H_[i]); IR[i] = 1 / R; RJ[i] = clamp(Math.log(R / RA) * LRR, 0, NRR - 1.001); }
    const sk = L.home ? 3 : 1, lb = L.b, w3 = L.w * 3, xm = L.w - 2, ym = L.h - 2, TL = L.tl, tw_ = L.tw, g0 = lit * gain * zg, pk = (NPS - 1) / TAU, l0 = .7 * load[0], l1 = .8 * load[1], le = land * 1.5;
    for (let i = 0; i < N; i++) { const r = R_[i], s = S_[i], x = r * (CA[i] * RC[s] - SA[i] * RS[s]), z = r * (SA[i] * RC[s] + CA[i] * RS[s]); let y = H_[i], e = 1; for (let w = 0; w < nw; w++) { const v = waves[w], d = (r - v[0]) * 1.7; if (d > -2.6 && d < 2.6) { const g = Math.exp(-d * d) * (1 - v[0] / 13); e += g * v[2]; y += g * .34; } } const b1 = r - 4.4, b2 = r - 7; if (b1 * b1 < 1) e += l0 * (1 - b1 * b1); if (b2 * b2 < 1.4) e += l1 * (1 - b2 * b2 / 1.4); if (r < 3.4) e += le;
      const d = y * sp + z * cp, Y = y * cp - z * sp, r2 = x * x + Y * Y, ro = Math.sqrt(r2) + 1e-6, near0 = d * IR[i], near = near0 > 1 ? 1 : near0 < -1 ? -1 : near0, at = (near + 1) * 2048, ai = at | 0, psi = (ai < 4096 ? ACOS[ai] + (ACOS[ai + 1] - ACOS[ai]) * (at - ai) : 0), rj = RJ[i], j = rj | 0, v = rj - j, v1 = 1 - v, X = x / ro, Z = Y / ro, rx = X * cr - Z * sr, ry = X * sr + Z * cr, c = i * 3, bv = B_[i], m0 = (bv < 0 ? -bv : bv) * e * g0 * (1 + .42 * x / r);
      for (let side = (i & sk) ? 1 : 0; side < 2; side++) {                      // side 1: the dot itself. side 0: its faint second picture, for every other dot
        const p = side ? psi : NPS - 1 - psi; let n = p | 0; if (n > NPS - 2) n = NPS - 2; const u = p - n, k = n * NRR + j, bb = ((T[k] * v1 + T[k + 1] * v) * (1 - u) + (T[k + NRR] * v1 + T[k + NRR + 1] * v) * u) * U, f = side ? bb * DC / (DC - d) : -bb, sx = cx + rx * f, sy = cy - ry * f;
        if (side && bv < 0) { tmp[0] = C_[c]; tmp[1] = C_[c + 1]; tmp[2] = C_[c + 2]; L.orb(sx, sy, big ? 2.1 : 1.5, tmp, m0 * 1.5 * (.7 + .3 * near)); continue; }
        const m = side ? m0 * (.66 + .2 * near) : m0 * (.3 - .2 * near), qx = sx * q, qy = sy * q, ix = qx | 0, iy = qy | 0; if (ix < 1 || iy < 1 || ix >= xm || iy >= ym) continue;
        const ti = (iy >> 5) * tw_ + (ix >> 5), ex = (ix & 31) === 31, ey = (iy & 31) === 31; TL[ti] = 1; if (ex) TL[ti + 1] = 1; if (ey) { TL[ti + tw_] = 1; if (ex) TL[ti + tw_ + 1] = 1; }
        const fx = qx - ix, fy = qy - iy, k0 = iy * w3 + ix * 3, k2 = k0 + w3, cr_ = C_[c] * m, cg = C_[c + 1] * m, cb = C_[c + 2] * m; let h = (1 - fx) * (1 - fy); lb[k0] += cr_ * h; lb[k0 + 1] += cg * h; lb[k0 + 2] += cb * h; h = fx * (1 - fy); lb[k0 + 3] += cr_ * h; lb[k0 + 4] += cg * h; lb[k0 + 5] += cb * h; h = (1 - fx) * fy; lb[k2] += cr_ * h; lb[k2 + 1] += cg * h; lb[k2 + 2] += cb * h; h = fx * fy; lb[k2 + 3] += cr_ * h; lb[k2 + 4] += cg * h; lb[k2 + 5] += cb * h; } }
    // the thin ring of light right at the edge of the dark
    const nr = RN.length; tick = tick + 1 & 3; for (let i = 0; i < nr; i++) { const a = i / nr * TAU; if ((i & 3) === tick || first) RN[i] = noise(Math.cos(a) * 3, Math.sin(a) * 3, tc * .8 * spd + 5); const b = 2.62 * U * (1 + .004 * Math.sin(i * 7.7)), g = lit * zg * (.5 + .3 * RN[i] + .16 * Math.cos(a)) * (1 + land * .8); L.dot(cx + Math.cos(a) * b, cy + Math.sin(a) * b, HOT, g * (big ? 1.25 : 1)); }
    first = false;
    // what falls in: dots from the tool in use, or from several places while reading
    acc += dt * (st === "tool" ? 300 : st === "read" ? 190 : st === "think" ? 8 : 0) * (big ? 1 : .55); while (acc > 1) { acc--; const k = st === "tool" ? ti : st === "read" ? [0, 5, 6, 8, 1][Math.random() * 5 | 0] : Math.random() * 10 | 0, g = () => Math.random() - Math.random(); parts.push([k, 0, (st === "tool" ? .4 : .33) + Math.random() * .08, g() * .55, g() * .06, g() * .4, Math.random() < .1 ? 1 : 0]); }
    parts = parts.filter(u => { u[1] += dt * u[2] * Math.max(.08, Math.min(1.2, spd)); if (u[1] >= 1) { land = Math.min(1, land + .03); return false; } const e = hubR(u[0]), hh = hubH(u[0]); for (let k = 0; k < 3; k++) { const t = Math.max(0, u[1] - k * .009), s = Math.pow(t, 1.4), r = e - (e - 2.3) * s + u[3] * (1 - s), a = hubA(u[0]) - Math.pow(t, 1.7) * 4 + u[4], o = see(r * Math.cos(a), (hh + u[5]) * (1 - s) * (1 - s), r * Math.sin(a)); if (u[6] && !k) L.orb(o[0], o[1], big ? 2.6 : 1.9, HOT, 1.8); else L.dot(o[0], o[1], GOLD, 1.25 - k * .35); } return true; });
    // writing: text leaves as two twisting jets of dots
    ja += st === "write" ? dt * S.tps * (big ? 17 : mini ? 4 : 8) : 0; while (ja > 1) { ja--; jets.push([0, .34 + Math.random() * .22, Math.random() * TAU, Math.pow(Math.random(), 1.6), Math.random() < .5 ? -1 : 1, Math.random() < .05 ? 1 : 0]); } const jl = big ? 8.6 : 9.2; jets = jets.filter(u => { u[0] += dt * u[1]; if (u[0] > 1) return false; const t = u[0], y = u[4] * (1.05 + jl * t), r = u[3] * (.12 + .95 * Math.pow(t, .75)), a = u[2] - t * 9, o = see(r * Math.cos(a), y, r * Math.sin(a)), f = Math.min(1, t * 8) * Math.pow(1 - t, 1.2); if (u[5]) L.orb(o[0], o[1], big ? 2.4 : 1.7, HOT, 2.2 * f); else L.dot(o[0], o[1], HOT, 1.5 * f); return true; });
    // the tools and the notes, mails and people around them
    const hubs = TOOLS.map((nm, i) => { const a = hubA(i), r = hubR(i), x = r * Math.cos(a), y = hubH(i), z = r * Math.sin(a), o = see(x, y, z), p = [o[0], o[1], o[2]], A = act[i], src = st === "read" && [0, 5, 6, 8, 1].includes(i) ? .35 : 0; if (!mini || A > .05) { const al = (.6 + .3 * p[2]) * Math.max(.5, lit), c = A > .05 || src ? GOLD : PALE; for (const f of leaf[i]) { const e = see(x + f[0], y + f[1], z + f[2]), ex = e[0], ey = e[1]; L.line(p[0], p[1], ex, ey, c, .13 * al + .5 * A + src * .4); L.orb(ex, ey, big ? 2.1 : 1.6, c, (1.5 + 2 * A) * al); } L.orb(p[0], p[1], (big ? 4.6 : 3.5) + A * 2, A > .05 ? HOT : [1, .95, .88], 2.6 * al + 2 * A); if (A > .05) L.orb(p[0], p[1], big ? 42 : 26, GOLD, A * .5); } return {nm, i, p, a:A}; });

    if (L.home) { pv += ((over ? 0 : 1) - pv) * Math.min(1, dt * 3); pa += dt * TAU / 120 * pv; PP = [];
      const put = (g, o, fixed, multi, c) => { const id = g[1], h = hov === id, live = hubs.some(u => u.a > .3 && USE[u.i] === id), al = (.5 + .5 * clamp(o[2] + .45, 0, 1)) * (h ? 1.35 : 1);
        if (!multi) L.orb(o[0], o[1], big ? 3.6 : 2.8, c, (2.4 + (live ? 2.2 : 0) + (h ? 1.6 : 0) + (fixed ? 1 : 0)) * al); if (fixed) for (let k = 0; k < Math.min(6, g[2]); k++) { const b = tc * .8 + k * TAU / Math.min(6, g[2]); L.orb(o[0] + 17 * Math.cos(b), o[1] + 5 * Math.sin(b), big ? 1.7 : 1.4, GOLD, 1.6); } if (live || h || fixed) L.orb(o[0], o[1], big ? 30 : 22, fixed ? GOLD : c, fixed ? (g[2] ? .28 : .12) : .4);
        PP.push({id, x:o[0], y:Math.max(18, o[1]), z:o[2], nm:g[0], n:g[2] || "", live, h, fixed}); };
      const rot = pa + cam.yaw;
      for (let k = 0, f = fr % 3; k < ARM.length; k++) { const d = ARM[k], c = k * 2; if (k % 3 === f || fr < 4) { const a = d[1] + rot, o = see(d[0] * Math.cos(a), d[2], d[0] * Math.sin(a)); AC[c] = o[0]; AC[c + 1] = o[1]; } L.dot(AC[c], AC[c + 1], d[4] ? GOLD : PALE, d[3] * .75 * lit); }
      PG.forEach((g, i) => { const id = g[1], col = LC[id], a = SPOT[i][1] + rot, r = SPOT[i][0], X = r * Math.cos(a), Z = r * Math.sin(a), o = see(X, 0, Z), n = Math.min(6, CNT[id] || 0);
        for (const [mr, on] of [[.85, 1], [1.4, n > 1]]) if (on) for (let k = 0; k < 64; k++) { const b = k / 64 * TAU, q = see(X + mr * Math.cos(b), 0, Z + mr * Math.sin(b)); L.dot(q[0], q[1], col, .42); }
        for (let k = 0; k < Math.max(1, n); k++) { const mr = n ? (k % 2 ? 1.4 : .85) : .85, b = tc * (k % 2 ? .55 : .9) + k * TAU / Math.max(1, n) + i, q = see(X + mr * Math.cos(b), 0, Z + mr * Math.sin(b)); L.orb(q[0], q[1], big ? 2 : 1.6, col, n ? 1.9 : 1); }
        const ns = NS[id] || 1; if (ns > 1) for (let k = 0; k < ns; k++) { const b = tc * (ns === 3 ? 1.1 : 1.5) + k * TAU / ns + i, q = see(X + .46 * Math.cos(b), 0, Z + .46 * Math.sin(b)), c = k ? MATE[k - 1] : col; L.orb(q[0], q[1], big ? (k ? 3.2 : 3.8) : (k ? 2.5 : 3), c, k ? 2.8 : 3.4); L.orb(q[0], q[1], big ? 12 : 9, c, .35); }
        put([g[0], id, CNT[id] || 0], [o[0], o[1], o[2]], false, ns > 1, col); });
      put(["Approve", "approve", CNT.approve || 0], [cx - 7.6 * U, H - 30, 1], true, false, LC.approve);
      for (const u of hubs) if (u.a > .05 && USE[u.i]) { const p = PP.find(q => q.id === USE[u.i]); if (p) L.line(u.p[0], u.p[1], p.x, p.y, GOLD, u.a * .5); } }
    L.show(); label(hubs); }
  function label(hs) { const x = L.x, z = L.home ? 12.5 : big ? 14 : 12.5; x.textBaseline = "middle"; const it = []; for (const u of hs) { const on = u.a > .3; if ((mini || U < U0 * .7) && !on) continue; const r = u.p[0] > cx; it.push({...u, on, r, y:u.p[1], x:u.p[0] + (r ? 10 : -10), al:on ? 1 : .68 + .22 * u.p[2]}); }
    for (const side of [true, false]) { const a = it.filter(o => o.r === side); if (!mini && !L.home) for (const o of a) if (side) o.y = Math.max(o.y, 46); else if (o.x < (big ? 330 : 215) && o.y < (big ? 160 : 124)) o.y = big ? 160 : 124; a.sort((p, t) => p.y - t.y); for (let k = 1; k < a.length; k++) if (a[k].y - a[k - 1].y < z + 3) a[k].y = a[k - 1].y + z + 3; }
    for (const o of it) { x.font = (o.on ? "400 " : "300 ") + z + "px 'Segoe UI Variable Display','Segoe UI',sans-serif"; const w = x.measureText(o.nm).width, X = o.r ? Math.min(o.x, W - w - 8) : Math.max(o.x, w + 8); x.textAlign = o.r ? "left" : "right"; x.globalAlpha = o.al; if (L.home) { x.lineJoin = "round"; x.lineWidth = 4; x.strokeStyle = "rgba(8,9,11,.8)"; x.strokeText(o.nm, X, o.y); } x.fillStyle = o.on ? "#fff0dc" : L.home ? "#c9c1b6" : "#d9d2c8"; x.fillText(o.nm, X, o.y); } x.globalAlpha = 1;
    if (L.home) { const F = n => "px 'Segoe UI Variable Display','Segoe UI',sans-serif", fs = big ? 16 : 14.5; for (const p of PP) { const r = p.x > cx, t = p.nm + (p.n ? "  " + p.n : ""); x.font = (p.h || p.live || p.fixed ? "400 " : "350 ") + fs + F(); const w = x.measureText(t).width, X = r ? Math.min(p.x + 13, W - w - 8) : Math.max(p.x - 13, w + 8);
      x.textAlign = r ? "left" : "right"; x.globalAlpha = p.fixed || p.h ? 1 : .8 + .2 * clamp(p.z + .5, 0, 1); x.lineJoin = "round"; x.lineWidth = 5; x.strokeStyle = "rgba(8,9,11,.82)"; x.strokeText(t, X, p.y); x.fillStyle = LT[p.id]; x.fillText(t, X, p.y);
      const cap = p.h && CAP(p.id); if (cap) { x.font = "400 13.5" + F(); x.globalAlpha = 1; x.strokeText(cap, X, p.y + 22); x.fillStyle = "#c9c1b6"; x.fillText(cap, X, p.y + 22); x.font = "400 " + fs + F(); }
      p.w = w; p.lx = r ? X + w / 2 : X - w / 2; if (p.h) { x.globalAlpha = .8; x.fillStyle = LT[p.id]; x.fillRect(r ? X : X - w, p.y + 11, w, 1); } } x.globalAlpha = 1; }
  }
  return {draw, moving:() => L.fast}; }

// what waits on each page: moons around its planet. Set by the app (Brain.counts)
const CNT = {};
const CAP = id => { const n = CNT[id] || 0, s = (k, one, many) => k + " " + (k === 1 ? one : many);
  return {inbox:n ? s(n, "thing", "things") + " found on your screen" : "Plans, deadlines and promises", email:n ? s(n, "email needs", "emails need") + " you" : "Sorted email and drafts",
    people:n ? s(n, "follow-up", "follow-ups") + " waiting" : "Everyone you've met", chat:"Talk to Qwen4", research:"Deep briefs on anything", solve:"Solve what's on your screen",
    images:"Pauses Qwen4 while it draws", approve:n ? n + " waiting for your Approve" : "Nothing waiting"}[id]; };

/* ================= the panel ================= */
const txt = (e, v) => { if (e._v !== v) { e._v = v; e.textContent = v; } }, htm = (e, v) => { if (e._v !== v) { e._v = v; e.innerHTML = v; } };
const hour = h => (h % 12 || 12) + (h < 12 ? " AM" : " PM");
function mount(size, root, w, h) {
  const m = el("div", "mon"), heroH = size === "panel" ? clamp(h - 418, 230, 462) : h;
  const L = new Light(size === "full" ? Math.min(w, Math.round(h * 1.6)) : w, heroH), hole = true; L.home = size === "home"; const sc = holeScene(L), hero = el("div", "hero"); hero.append(L.c);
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
    const st = S.state, tl = st === "read" || st === "tool" || st === "stuck", A = S.live; if (m._c !== st) { m._c = st; m.style.setProperty("--c", "#ffd9a8"); }
    const off = !A ? "Connecting" : st !== "idle" || A.model === "ready" ? "" : A.model === "loading" ? "Qwen4 is loading" : A.model === "paused" ? "Qwen4 is paused" : A.model === "error" ? "Qwen4 has an error" : "Qwen4 is off";
    txt(now.children[0], (S.replay ? "Replay: " : "") + (off || WORD[st] + (st === "tool" ? " " + (S.tool || "a tool") : "")));
    txt(now.children[1].firstChild, (tl ? S.since : S.tps).toFixed(1)); txt(now.children[1].lastChild, tl ? "seconds" : "tokens/s");
    txt(now.children[2], st === "stuck" ? "nothing new for a while" : S.who && st !== "idle" ? "for " + (S.who === "You" ? "you" : S.who) : off ? "" : "ready when you are"); }
  function rest() {              // everything below it: only when something changed
    const A = S.live; if (!A) return; ap.hidden = !A.approve; txt(ap, A.approve + " waiting for your Approve"); if (CNT.approve == null) CNT.approve = A.approve; if (size === "mini" || size === "home") return;
    const cur = S.replay || S.job || {who:"Ready", s:[]}, s2 = JSON.stringify([A.day, A.gpu, A.ram, A.ctx, A.log, cur]); if (s2 === sig) return; sig = s2;
    const rs = [cur, ...A.log], tot = r => r.s.reduce((a, s) => a + s[1], 0), mx = Math.max(8, ...rs.map(tot));
    [...rows.children].forEach((b, i) => { const r = rs[i], [a, g, e] = b.children; b.style.visibility = r ? "" : "hidden"; if (!r) return; txt(a, r.who); htm(g, r.s.map(s => '<i style="width:' + (s[1] / mx * 100).toFixed(1) + "%;background:" + HEX[s[0]] + (i ? ";opacity:.6" : "") + '"></i>').join("")); txt(e, tot(r) ? tot(r).toFixed(1) + " s" : ""); });
    txt(steps, cur.s.length ? cur.s.slice(-4).map(s => (s[2] || (s[0] === "tool" ? "Tool" : WORD[s[0]])) + " " + s[1].toFixed(1)).join("  ›  ") : "Nothing running");
    const hwRows = A.gpu.slice(0, 2).map(g => [g.name, g.used, g.total, g.temp + "°C, " + g.watt + " W"]); hwRows.push(["PC memory", A.ram[0], A.ram[1], "chat is " + A.ctx + "% full"]);
    hb.forEach((b, i) => { const v = hwRows[i]; b.hidden = !v; if (!v) return; const [n, g, u, t] = b.children; txt(n, v[0]); htm(g, v[1].toFixed(1) + "<small> / " + v[2] + " GB</small>"); const pc = (v[1] / v[2] * 100).toFixed(0) + "%"; if (u._v !== pc) { u._v = pc; u.firstChild.style.width = pc; } txt(t, v[3]); });
    const D = A.day, cost = p => ((D.read * p[0] + D.cached * p[1] + D.wrote * p[2]) / 1e6).toFixed(2), range = p => "$" + cost(p[0]) + "<small> to </small>" + cost(p[1]);
    [k1(D.read), k1(D.cached), k1(D.wrote), range(PRICE.Claude), range(PRICE.GPT), D.best ? D.best.toFixed(1) : "–", D.first != null ? D.first.toFixed(1) + " s" : "–"].forEach((v, i) => htm(fb[i], v));
    const pk = Math.max(...D.hours), at = D.hours.indexOf(pk); txt(recap, pk ? "Busiest at " + hour(at) + (A.top_tool ? ", mostly " + A.top_tool : "") : "Nothing asked yet today"); if (bars._v !== "" + D.hours) { bars._v = "" + D.hours; bars.forEach((b, i) => { b.className = pk && i === at ? "p" : ""; b.style.height = Math.max(4, pk ? D.hours[i] / pk * 100 : 0) + "%"; }); } }
  top(); rest(); return {draw:dt => { sc.draw(dt); if (showC) chart(); }, top, rest, moving:sc.moving}; }

/* ================= showing, hiding, reading the numbers ================= */
let side = "panel"; try { const v = localStorage.getItem("brainside"); if (v != null) side = v; } catch (e) {}     // panel, mini or "" (hidden) on pages other than Today
let onHome = true, host, root, wrap, up = true, opts = {}, size = "", mon = null, raf = 0, last = 0, slow = 0, asleep = false, timer = 0;
const perf = {frames:0, ms:0}; let cost = 0;                                  // average ms one picture takes                                              // for measuring what the panel costs
const room = () => innerWidth >= 1080;                                        // a narrower window has no space for the side panel
const real = () => size === "panel" && !room() ? "mini" : size;
const awake = () => size && !document.hidden && !asleep;
function build() { const s = real(); mon = null; wrap.textContent = ""; wrap.className = s; host.className = "b-" + s + (up ? " up" : ""); host.hidden = !s;
  const slot = s === "home" ? opts.homeSlot : opts.sideSlot; if (slot && host.parentNode !== slot) slot.append(host); if (!s) return;
  mon = mount(s, wrap, s === "panel" ? 419 : s === "mini" ? 230 : host.clientWidth, s === "mini" ? 230 : host.clientHeight); }
function frame(now) { raf = 0; if (!awake() || !mon) return; const calm = S.state === "idle" && !mon.moving(), gap = !api.focused() ? 500 : Math.max(size === "home" ? (calm ? api.homeIdleGap : api.homeBusyGap) : calm ? api.idleGap : api.busyGap, cost / (calm ? api.idleShare : api.busyShare)), a = performance.now(); if (now - last < gap - 1) { raf = 1; requestAnimationFrame(frame); return; } const dt = clamp((now - last) / 1000, 0, .1); last = now;
  step(dt); mon.draw(dt); slow += dt; if (slow > .2) { slow = 0; mon.top(); } const b = performance.now(); perf.frames++; perf.ms += b - a; cost += (b - a - cost) * .1; raf = 1; setTimeout(() => requestAnimationFrame(frame), Math.max(0, gap - (b - now) - 2)); }
async function poll() { clearTimeout(timer); if (!size) return; let wait = 2000;
  if (!document.hidden) { try { const r = await (await fetch("/api/monitor")).json(); S.live = r; asleep = r.minimized; take(); if (mon && !asleep) mon.rest(); wait = asleep ? 2000 : r.state === "idle" ? 1000 : 400; } catch (e) { S.live = null; } }
  if (awake() && !raf) { raf = 1; requestAnimationFrame(frame); } clearTimeout(timer); timer = setTimeout(poll, wait); }
function show(v) { if (v === "back") v = onHome ? "home" : side; if (onHome && !v) v = "home"; if (v !== "home" && v !== "full" && !onHome) { side = v; try { localStorage.setItem("brainside", v); } catch (e) {} }
  size = v; S.replay = null; opts.changed(v); build(); if (v) poll(); else { S.hist = []; clearTimeout(timer); } }
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
addEventListener("focus", () => { last = 0; });     // back in the window: full speed again at once
let rs = 0; addEventListener("resize", () => { clearTimeout(rs); rs = setTimeout(() => { if (size) build(); }, 200); });
let detail = "full"; try { detail = localStorage.getItem("holedetail") || detail; } catch (e) {}
// Measured 2026-12-17: Home at 30 fps (about 60% of one core) left Qwen4's speed unchanged (40 vs 42 tokens/s), so the cap only guards slow PCs
const api = window.Brain = {idleShare:.75, busyShare:.75, focused:() => document.hasFocus(), busyGap:33.3, idleGap:50, homeBusyGap:33.3, homeIdleGap:33.3, detail, perf, show, size:() => size,
  setDetail(v) { api.detail = v; try { localStorage.setItem("holedetail", v); } catch (e) {} if (size === "home" || size === "full") build(); },
  counts(o) { Object.assign(CNT, o); },
  side:() => side,
  setSide(v) { side = v; try { localStorage.setItem("brainside", v); } catch (e) {} if (!onHome && size !== "full") show(v); },
  page(p) { up = p === "chat"; onHome = p === "today"; const want = onHome ? "home" : side; if (size !== want) show(want); else host.classList.toggle("up", up); },   // up: keep the mini one off the message box
  init(h, o) { host = h; opts = o; root = h.attachShadow({mode:"open"}); root.append(el("style", "", CSS)); wrap = el("div"); wrap.style.height = "100%"; root.append(wrap); }};
})();
