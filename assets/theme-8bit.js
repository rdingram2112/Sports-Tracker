/* 8-bit theme extras.
   - Team logos are redrawn as small sprites (shrunk to a 16-32 pixel grid and blown back up without smoothing).
   - Team colors (data/team_colors.json, from scripts/fetch_team_colors.py) are snapped to an old-console palette
     and shown under each logo and down the left edge of team rows.
   - window.pxColor(hex) gives other code the snapped color, e.g. for the live drive tracker.
   Everything here only decorates: if this file is missing, the page works as before. */
(() => {
  /* ---------- Palette ---------- */
  // The NES palette, plus four dark team shades (navy, purple, forest, maroon) it has no match for
  const PAL = ["#7c7c7c", "#0000fc", "#0000bc", "#4428bc", "#940084", "#a80020", "#a81000", "#881400", "#503000", "#007800",
    "#006800", "#005800", "#004058", "#000000", "#bcbcbc", "#0078f8", "#0058f8", "#6844fc", "#d800cc", "#e40058", "#f83800",
    "#e45c10", "#ac7c00", "#00b800", "#00a800", "#00a844", "#008888", "#3cbcfc", "#6888fc", "#9878f8", "#f878f8", "#f85898",
    "#f87858", "#fca044", "#f8b800", "#b8f818", "#58d854", "#58f898", "#00e8d8", "#fcfcfc", "#a4e4fc", "#b8b8f8", "#f8d878",
    "#102868", "#3a1870", "#0c4a28", "#5a0e1e"];
  const rgb = h => { const n = parseInt(h.replace("#", "").padEnd(6, "0").slice(0, 6), 16); return [n >> 16, n >> 8 & 255, n & 255]; };
  const cache = new Map();
  const snap = hex => {
    hex = "#" + String(hex || "").replace("#", "").toLowerCase();
    if (!/^#[0-9a-f]{6}$/.test(hex)) return "";
    if (cache.has(hex)) return cache.get(hex);
    const [r, g, b] = rgb(hex);
    let best = PAL[0], bd = Infinity;
    for (const p of PAL) {
      // "redmean" color distance: close to how different two colors look
      const [R, G, B] = rgb(p), rm = (r + R) / 2;
      const d = (2 + rm / 256) * (r - R) ** 2 + 4 * (g - G) ** 2 + (2 + (255 - rm) / 256) * (b - B) ** 2;
      if (d < bd) { bd = d; best = p; }
    }
    cache.set(hex, best);
    return best;
  };
  // A version that shows up on the dark navy background (chips and bars): each dark shade has a brighter twin
  const LIFT = { "#102868": "#0058f8", "#3a1870": "#6844fc", "#0c4a28": "#00a800", "#5a0e1e": "#e40058", "#004058": "#008888",
    "#000000": "#bcbcbc", "#7c7c7c": "#bcbcbc", "#503000": "#ac7c00", "#007800": "#00b800", "#006800": "#00a800", "#005800": "#00a800" };
  const onDark = hex => { const s0 = snap(hex); return LIFT[s0] || s0; };
  window.pxColor = (hex, forDark) => (forDark ? onDark : snap)(hex) || "";

  /* ---------- Team colors by logo ---------- */
  let colors = null;
  const keyOf = src => {
    let m = /assets\/logos\/nba\/([A-Za-z]+?)(?:-dark)?\.png/.exec(src);
    if (m) return ["nba", m[1].toLowerCase()];
    m = /teamlogos\/(nba|nfl|mlb|ncaa)\/500(?:-dark)?\/([\w-]+)\.png/i.exec(src);
    return m ? [m[1].toLowerCase(), m[2].toLowerCase()] : null;
  };
  const colorOf = src => { const k = colors && keyOf(src); return k && colors[k[0]]?.[k[1]]?.[0]; };

  /* ---------- Sprites ---------- */
  const draw = (img, canvas) => {
    if (!img.naturalWidth) return;
    const box = canvas.parentElement.getBoundingClientRect();
    const size = Math.max(box.width, box.height) || 28;
    const grid = size > 72 ? 32 : size > 40 ? 24 : 16;        // pixels across the sprite
    const w = grid, h = Math.max(1, Math.round(grid * (box.height || size) / (box.width || size)));
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = true;
    const k = Math.min(w / img.naturalWidth, h / img.naturalHeight);   // fit, like object-fit: contain
    const dw = img.naturalWidth * k, dh = img.naturalHeight * k;
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
    canvas.parentElement.classList.add("px-on");
  };
  const spriteFor = img => {
    if (img.dataset.px) return;
    img.dataset.px = "1";
    const holder = img.closest(".logo");
    if (!holder) return;
    const c = document.createElement("canvas");
    c.className = "px-sprite";
    c.setAttribute("aria-hidden", "true");
    img.after(c);
    const go = () => draw(img, c);
    if (img.complete) go(); else img.addEventListener("load", go, { once: true });
    img.addEventListener("error", () => c.remove(), { once: true });
  };

  const tag = root => {
    for (const img of root.querySelectorAll(".logo img")) {
      if (img.classList.contains("logo-light")) continue;   // the theme always shows the dark logos
      spriteFor(img);
      const col = colorOf(img.currentSrc || img.src);
      if (!col) continue;
      const holder = img.closest(".logo");
      holder.style.setProperty("--tc", onDark(col));
      holder.classList.add("px-tc");
      const td = img.closest("td");
      const tr = td?.parentElement;
      if (tr && td === tr.firstElementChild && !tr.classList.contains("px-row")) {
        tr.style.setProperty("--tc", onDark(col));
        tr.classList.add("px-row");
      }
    }
  };

  let queued = false;
  const run = () => { queued = false; tag(document.body); };
  const later = () => { if (!queued) { queued = true; requestAnimationFrame(run); } };
  new MutationObserver(later).observe(document.body, { childList: true, subtree: true });
  fetch("data/team_colors.json").then(r => r.ok ? r.json() : null).then(d => {
    colors = d;
    later();   // logos already on the page get their colors too
  }).catch(later);
  later();
})();
