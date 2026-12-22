/* The opening: a flight through space to the black hole, then into it, and the first screen fades in.
   Drawn on the processor (the graphics card is busy with the AI). Any click or key skips it. Journey.play(done) */
window.Journey = (() => {
  const TAU = Math.PI * 2, clamp = (v, a, b) => v < a ? a : v > b ? b : v, ease = t => t * t * t * (t * (t * 6 - 15) + 10), ramp = (t, a, b) => ease(clamp((t - a) / (b - a), 0, 1));
  const ARRIVE = 4.6, DIVE = 6.3, END = 7.4, FAR = 70;               // seconds, and how far away the flight starts
  const WARM = ["#6b3416", "#a85a26", "#d98a45", "#ffbe6e", "#ffdcae", "#fff6e4"];     // the disk, dim to bright

  function sprite(size, stops) {
    const c = document.createElement("canvas"); c.width = c.height = size; const x = c.getContext("2d"), g = x.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    stops.forEach(([at, col]) => g.addColorStop(at, col)); x.fillStyle = g; x.fillRect(0, 0, size, size); return c;
  }

  function play(done) {
    const box = document.createElement("div"), cv = document.createElement("canvas"), name = document.createElement("div"), skip = document.createElement("button"), css = document.createElement("style");
    css.textContent = `#journey{position:fixed;inset:0;z-index:50;background:#08090b;cursor:pointer;overflow:hidden}#journey canvas{position:absolute;inset:0;width:100%;height:100%}
#journey .nm{position:absolute;left:0;right:0;top:77%;text-align:center;font:200 clamp(40px,7vmin,76px)/1 var(--sans);color:#f7efe2;opacity:0}#journey .sk{position:absolute;right:24px;top:20px;border:0;color:#a9a59d;font-size:14px;padding:8px}`;
    name.className = "nm"; name.textContent = "Orbitary"; skip.className = "sk"; skip.textContent = "Skip"; box.id = "journey"; box.append(css, cv, name, skip); document.body.append(box);
    const x = cv.getContext("2d", {alpha: false}); let W, H, cx, cy, big;
    const size = () => { W = cv.width = innerWidth; H = cv.height = innerHeight; cx = W / 2; cy = H * .43; big = Math.min(W, H) * .155; }; size();

    // stars and dust clouds in a long tunnel, and the disk: strands of light, each on its own orbit
    let stars = Array.from({length: 620}, () => { const a = Math.random() * TAU, r = .12 + Math.sqrt(Math.random()) * 1.9; return {x: Math.cos(a) * r, y: Math.sin(a) * r, z: .05 + Math.random() * 1.95, w: Math.random(), c: Math.random() < .22 ? "#ffcf98" : Math.random() < .2 ? "#c9c4ff" : "#f4f1ea", px: null, py: 0}; });
    let disk = Array.from({length: 74}, (_, i) => { const r = 1.32 + Math.pow(i / 73, 1.35) * 3.2; return {r, a: Math.random() * TAU, v: 2.9 / Math.pow(r, 1.5), n: Array.from({length: 64}, (_, k) => k)}; });
    for (const o of disk) { const p = [1, 2, 3, 5].map(f => [f, Math.random() * TAU, Math.random()]); o.n = o.n.map(k => clamp(.62 + p.reduce((s, [f, q, w]) => s + Math.sin(k / 64 * TAU * f + q) * w * .3, 0) + (Math.random() - .5) * .3, .05, 1.25)); }     // each strand has brighter and fainter stretches
    const cloud = [["rgba(190,105,45,.30)", "rgba(120,60,25,.10)"], ["rgba(95,80,175,.24)", "rgba(60,50,120,.08)"], ["rgba(205,135,70,.24)", "rgba(110,65,30,.08)"]].map(([a, b]) => sprite(192, [[0, a], [.45, b], [1, "rgba(0,0,0,0)"]]));
    const clouds = Array.from({length: 5}, (_, i) => { const a = i * 2.4 + .7; return {x: Math.cos(a) * .85, y: Math.sin(a) * .55, z: .45 + i * .34, i: cloud[i % 3]}; });
    const glow = sprite(256, [[0, "rgba(255,205,140,.55)"], [.22, "rgba(255,170,90,.26)"], [.55, "rgba(200,100,40,.08)"], [1, "rgba(0,0,0,0)"]]), spark = sprite(64, [[0, "rgba(255,250,238,1)"], [.18, "rgba(255,220,170,.75)"], [1, "rgba(255,170,90,0)"]]);
    const lots = WARM.map(() => []);

    let t = 0, last = performance.now(), raf = 0, over = false, slow = 0, frames = 0;
    const stats = api.stats = {frames: 0, worst: 0, total: 0};
    const away = s => s < DIVE ? Math.exp(Math.log(FAR) * (1 - ease(clamp(s / ARRIVE, 0, 1)))) * (1 - .07 * ramp(s, ARRIVE - .4, DIVE)) : .93 * Math.exp(-4.6 * Math.pow((s - DIVE) / (END - DIVE), 1.7));

    function draw(dt) {
      const far = away(t), R = big / far, roll = .55 - .79 * ramp(t, .4, ARRIVE + .3), cr = Math.cos(roll), sr = Math.sin(roll), fly = Math.sin(Math.PI * clamp(t / ARRIVE, 0, 1)) ** 2 * 1.5 + .05 + (t > DIVE ? (t - DIVE) * 1.6 : 0), dark = 1 - ramp(t, 0, .9), out = t > DIVE ? ramp(t, DIVE + .25, END - .1) : 0;
      x.globalCompositeOperation = "source-over"; x.globalAlpha = 1; x.fillStyle = "#08090b"; x.fillRect(0, 0, W, H); x.globalCompositeOperation = "lighter";
      const F = Math.max(W, H) * .5, bend = (R * 1.5) ** 2;
      for (const c of clouds) { c.z -= fly * dt * .5; if (c.z < .06) c.z += 1.75; const s = F * .8 / c.z, a = clamp((c.z - .06) * 3, 0, 1) * clamp((1.8 - c.z) * 2, 0, 1) * (1 - ramp(t, 3.2, ARRIVE)) * (1 - dark); if (a < .02 || s > F * 5) continue; x.globalAlpha = a; x.drawImage(c.i, cx + c.x / c.z * F * .7 - s / 2, cy + c.y / c.z * F * .7 - s / 2, s, s); }
      // stars: long streaks at full speed; near the black hole their light bends around it
      for (const s of stars) {
        s.z -= fly * dt * .55; if (s.z < .04) { s.z += 1.95; s.px = null; }
        let u = s.x / s.z * F * .62, v = s.y / s.z * F * .62; const q = u * cr - v * sr; v = u * sr + v * cr; u = q;
        const d = Math.hypot(u, v) || 1, k = (d + Math.sqrt(d * d + 4 * bend)) / 2 / d; u = cx + u * k; v = cy + v * k;
        if (s.px !== null && u > -60 && u < W + 60 && v > -60 && v < H + 60) {
          const a = clamp((2 - s.z) * 1.1, .08, 1) * (.35 + .65 * s.w) * (1 - dark) * (1 - out), len = Math.hypot(u - s.px, v - s.py); x.globalAlpha = a;
          if (len < 1.6) { const z = s.w > .85 ? 2 : 1.3; x.fillStyle = s.c; x.fillRect(u, v, z, z); } else { x.strokeStyle = s.c; x.lineWidth = clamp(1.5 / (s.z + .35), .7, 2.4); x.beginPath(); x.moveTo(u + (s.px - u) * 2.2, v + (s.py - v) * 2.2); x.lineTo(u, v); x.stroke(); }
        }
        s.px = u; s.py = v;
      }
      const lit = (1 - dark) * (1 - out);
      if (R < 9) { const s = 16 + R * 7 + Math.sin(t * 9) * 1.5; x.globalAlpha = lit * clamp((9 - R) / 5, 0, 1); x.drawImage(spark, cx - s / 2, cy - s / 2, s, s); }     // the point of light, far away
      if (R > 1.5) {
        const near = clamp((R - 1.5) / 6, 0, 1) * lit, g = R * 9.5; x.globalAlpha = near * .5; if (g < W * 4) x.drawImage(glow, cx - g / 2, cy - g / 2, g, g);
        const step = R < 26 ? 3 : R < 60 ? 2 : 1, skipN = R < 26 ? 2 : 1, thick = .15;     // far away, less detail is enough
        const dots = front => {
          for (const l of lots) l.length = 0;
          const put = (a, b, c, d, h) => { const n = clamp(Math.floor(h * 6), 0, 5); lots[n].push(cx + (a * cr - b * sr) * R, cy + (a * sr + b * cr) * R, cx + (c * cr - d * sr) * R, cy + (c * sr + d * cr) * R); };
          for (let q = 0; q < disk.length; q += skipN) {
            const o = disk[q], fade = 1 - (o.r - 1.32) / 3.6; let ax = 0, ay = 0, bx = 0, by = 0, had = false, had2 = false;
            for (let i = 0; i <= 48; i += step) {                      // half a turn: the near side, or the far side
              const w = i / 24 - 1, th = front ? i / 48 * Math.PI : Math.PI * (1.5 + .5 * (.22 * w + .78 * w * w * w)), sn = Math.sin(th), co = Math.cos(th), k = ((th - o.a) / TAU * 64 % 64 + 64) % 64, heat = fade * o.n[k | 0] * (1 - .45 * co), X = o.r * co, Y = o.r * sn * thick;
              if (front) { const v = Y + .07 * sn; if (had) put(ax, ay, X, v, heat * 1.05); ax = X; ay = v; had = true; continue; }
              const d = Math.hypot(X, Y) || .01, e = (.98 + .15 * o.r) * -sn, m = Math.sqrt(d * d + 4 * e * e), f = (d + m) / 2 / d, g = (d - m) / 2 / d;
              const u = X * f, v = Y * f; if (had) put(ax, ay, u, v, heat * .95); ax = u; ay = v; had = true;                          // light from behind, bent over the top...
              if (-d * g > 1.02) { const u2 = X * g, v2 = Y * g; if (had2) put(bx, by, u2, v2, heat * .5); bx = u2; by = v2; had2 = true; } else had2 = false;     // ...and faintly under it
            }
          }
          lots.forEach((l, n) => { if (!l.length) return; x.strokeStyle = WARM[n]; x.globalAlpha = near * (.3 + n * .11); x.lineWidth = clamp(R / 105, .6, 2.6); x.beginPath(); for (let i = 0; i < l.length; i += 4) { x.moveTo(l[i], l[i + 1]); x.lineTo(l[i + 2], l[i + 3]); } x.stroke(); });
        };
        dots(false);
        x.globalCompositeOperation = "source-over"; x.globalAlpha = clamp((R - 2) / 4, 0, 1); x.fillStyle = "#08090b"; x.beginPath(); x.arc(cx, cy, R, 0, TAU); x.fill(); x.globalCompositeOperation = "lighter";
        for (const [w, a, c] of [[.16, .13, "#ff9a45"], [.075, .34, "#ffc27a"], [.028, .95, "#fff2dc"]]) { x.globalAlpha = a * near; x.strokeStyle = c; x.lineWidth = Math.max(.6, w * R); x.beginPath(); x.arc(cx, cy, R * 1.03, 0, TAU); x.stroke(); }
        dots(true);
        for (const o of disk) o.a += dt * o.v;
      }
      const nm = ramp(t, ARRIVE - .1, ARRIVE + .8) * (1 - ramp(t, DIVE - .15, DIVE + .3)); name.style.opacity = nm; name.style.letterSpacing = (.32 - .2 * ramp(t, ARRIVE - .1, DIVE)) + "em";
    }
    function frame(now) {
      if (over) return; const gap = now - last; last = now; t += Math.min(gap, 70) / 1000; frames++; if (frames > 3) { stats.frames++; stats.total += gap; stats.worst = Math.max(stats.worst, gap); }
      if (t >= END) return end(); draw(Math.min(gap, 70) / 1000);
      slow = slow * .9 + gap * .1; if (frames > 20 && slow > 34 && disk.length > 40) { disk = disk.filter((_, i) => i % 3); stars = stars.filter((_, i) => i % 3); slow = 20; }     // a slow PC gets fewer dots, not a slow film
      raf = requestAnimationFrame(frame);
    }
    function key(e) { if (e.key === "Tab" || e.ctrlKey || e.altKey || e.metaKey) return; e.preventDefault(); end(); }
    function end() {
      if (over) return; over = true; cancelAnimationFrame(raf); removeEventListener("resize", size); document.removeEventListener("keydown", key, true); done();
      box.style.pointerEvents = "none"; box.style.transition = "opacity .7s"; box.style.opacity = 0; setTimeout(() => box.remove(), 750);
    }
    const watch = setInterval(() => { if (over) clearInterval(watch); else if (!document.hidden && !frames) { clearInterval(watch); end(); } }, 3000);     // never leave anyone on a black screen
    api.stop = end; api.at = s => { cancelAnimationFrame(raf); while (t < s) { t += .016; draw(.016); } };     // at(): stop on one moment, to look at it
    addEventListener("resize", size); document.addEventListener("keydown", key, true); box.onclick = end; raf = requestAnimationFrame(n => { last = n; frame(n); });
  }
  const api = {play, stop() {}, at() {}, stats: null}; return api;
})();
