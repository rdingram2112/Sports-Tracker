/* Sleek theme extras.
   - Team colors (data/team_colors.json, from scripts/fetch_team_colors.py) show as a slim stripe down the left edge of team rows.
   - window.pxColor(hex, forDark) gives other code a team color; with forDark, very light shades are deepened so they show on the
     white background (chips, bars, the live drive tracker). The name is kept from the 8-bit theme, which the page calls.
   Everything here only decorates: if this file is missing, the page works as before. */
(() => {
  const rgb = h => { const n = parseInt(h.replace("#", "").padEnd(6, "0").slice(0, 6), 16); return [n >> 16, n >> 8 & 255, n & 255]; };
  const hex = c => "#" + c.map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
  const norm = h => { h = "#" + String(h || "").replace("#", "").toLowerCase(); return /^#[0-9a-f]{6}$/.test(h) ? h : ""; };
  // relative luminance (WCAG)
  const lum = c => { const [r, g, b] = c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const cache = new Map();
  const onLight = h => {
    h = norm(h);
    if (!h) return "";
    if (cache.has(h)) return cache.get(h);
    let c = rgb(h);
    // mix toward black until it reads on white (luminance under about 0.45: whites, yellows and pale blues get deeper)
    for (let i = 0; i < 12 && lum(c) > 0.45; i++) c = c.map(v => v * 0.86);
    const out = hex(c);
    cache.set(h, out);
    return out;
  };
  window.pxColor = (h, forDark) => (forDark ? onLight(h) : norm(h));   // the page is light, so "forDark" chips get the same readable shade

  /* ---------- Team colors by logo ---------- */
  let colors = null;
  const keyOf = src => {
    let m = /assets\/logos\/nba\/([A-Za-z]+?)(?:-dark)?\.png/.exec(src);
    if (m) return ["nba", m[1].toLowerCase()];
    m = /teamlogos\/(nba|nfl|mlb|ncaa|soccer)\/500(?:-dark)?\/([\w-]+)\.png/i.exec(src);
    return m ? [m[1].toLowerCase(), m[2].toLowerCase()] : null;
  };
  const colorOf = src => { const k = colors && keyOf(src); return k && colors[k[0]]?.[k[1]]?.[0]; };

  const tag = root => {
    for (const img of root.querySelectorAll(".logo img")) {
      if (img.classList.contains("logo-dark")) continue;   // the theme always shows the light-background logos
      const src = img.currentSrc || img.src;
      if (/teamlogos\/soccer\//i.test(src)) continue;   // soccer tables keep only their own European and relegation markers
      const col = colorOf(src);
      if (!col) continue;
      const td = img.closest("td");
      const tr = td?.parentElement;
      // the team's own row: its logo sits in the first cell, or the second after a rank
      if (tr && (td === tr.firstElementChild || td === tr.children[1]) && !tr.classList.contains("sl-row")) {
        tr.style.setProperty("--tc", onLight(col));
        tr.classList.add("sl-row");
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
