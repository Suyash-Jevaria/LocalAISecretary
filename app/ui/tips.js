// A few short tips on the real pages, the first time the app opens after Setup.
(() => {
  const TIPS = [
    ["today", "#hole", "This is Home", "Each little planet is a page. Click one to open it."],
    ["today", "#first", "Start here", "The one thing that matters most right now is always on top."],
    ["today", "#apill", "Waiting for your yes", "Anything it wants to change waits behind this button until you approve it."],
    ["inbox", "#p-inbox", "Everything it noticed", "Plans, deadlines and promises it spotted. Say yes or no to each one."],
    ["inbox", "#homeb", "Lost? Click the black hole", "It always takes you back Home. That's all. Have a look around."]];
  const st = document.createElement("style");
  st.textContent = `#tipring{position:fixed;z-index:90;border-radius:16px;box-shadow:0 0 0 200vmax rgba(0,0,0,.72);outline:2px solid #ffd9a8;outline-offset:4px;transition:all .35s;pointer-events:none}
#tipblock{position:fixed;inset:0;z-index:89} #tipbox{position:fixed;z-index:91;width:340px;max-width:calc(100vw - 32px);background:#17181c;border:1px solid #57482f;border-radius:16px;padding:20px;transition:top .35s,left .35s}
#tipbox h2{font:500 20px var(--sans);margin:0 0 6px;color:#f3efe8} #tipbox p{margin:0 0 16px;color:#a9a59d;font-size:16px} #tipbox div{display:flex;align-items:center;gap:10px} #tipbox small{color:#a9a59d;margin-right:auto}`;
  const ring = document.createElement("div"), box = document.createElement("div"), block = document.createElement("div");
  ring.id = "tipring"; box.id = "tipbox"; block.id = "tipblock"; box.setAttribute("role", "dialog"); box.setAttribute("aria-live", "polite");
  let i = 0;
  const end = () => { [ring, box, block, st].forEach(x => x.remove()); removeEventListener("resize", place); document.removeEventListener("keydown", key, true); };
  const key = e => { if (e.key === "Escape") { e.stopPropagation(); end(); } };
  function place() {
    const r = document.querySelector(TIPS[i][1]).getBoundingClientRect(), top = Math.max(8, r.top), left = Math.max(8, r.left), h = Math.min(r.bottom, innerHeight - 8) - top, w = Math.min(r.right, innerWidth - 8) - left;
    Object.assign(ring.style, {top: top + "px", left: left + "px", width: w + "px", height: h + "px"});
    const bh = box.offsetHeight, bw = box.offsetWidth, below = top + h + 18, y = below + bh < innerHeight - 8 ? below : top - bh - 18 > 8 ? top - bh - 18 : innerHeight - bh - 24;
    Object.assign(box.style, {top: y + "px", left: Math.max(16, Math.min(innerWidth - bw - 16, left + w / 2 - bw / 2)) + "px"});
  }
  function show() {
    const [p, , title, text] = TIPS[i], last = i === TIPS.length - 1; go(p); box.textContent = "";
    const h = document.createElement("h2"), t = document.createElement("p"), d = document.createElement("div"), n = document.createElement("small"), b = document.createElement("button");
    h.textContent = title; t.textContent = text; n.textContent = (i + 1) + " of " + TIPS.length; b.className = "main"; b.textContent = last ? "Got it" : "Next";
    b.onclick = () => { if (last) return end(); i++; show(); };
    d.append(n); if (!last) { const s = document.createElement("button"); s.textContent = "Skip"; s.onclick = end; d.append(s); } d.append(b); box.append(h, t, d); place(); setTimeout(place, 400); b.focus();
  }
  document.head.append(st); document.body.append(block, ring, box); addEventListener("resize", place); document.addEventListener("keydown", key, true); show();
})();
