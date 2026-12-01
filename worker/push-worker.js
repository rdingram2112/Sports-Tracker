/*
 * Sports Tracker alerts: a Cloudflare Worker that sends web push notifications about favorite teams' games.
 *
 * Every minute (cron trigger) it looks up each followed team's current or next game on ESPN and, while a game is
 * on, sends the alerts each subscriber asked for: game start, end of each quarter/half, final score.
 *
 * Bindings: a KV namespace bound as KV. Nothing else: the signing keys (VAPID) are created on first use and kept
 * in KV, so there are no secrets to paste anywhere.
 *
 * Endpoints (called by the website):
 *   GET  /vapid        -> { publicKey }           the key the browser subscribes with
 *   POST /subscribe    { subscription, favs }     save or update a device and what it wants alerts for
 *   POST /unsubscribe  { endpoint }               forget a device
 *   POST /test         { endpoint }               send that device a test notification now
 * favs: [{ lg: "nfl"|"cfb"|"ncaab"|"nba", id: ESPN team id, abbr, name, alerts: { start, period, final } }]
 */

const SPORT_PATH = {
  nfl: "football/nfl", cfb: "football/college-football",
  ncaab: "basketball/mens-college-basketball", nba: "basketball/nba",
};
const ESPN = "https://site.api.espn.com/apis/site/v2/sports";
const SITE = "https://rdingram2112.github.io/Sports-Tracker/";
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };

const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...CORS } });

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    try {
      if (url.pathname === "/vapid") return json({ publicKey: (await vapidKeys(env)).publicKey });
      if (url.pathname === "/subscribe" && req.method === "POST") {
        const { subscription, favs } = await req.json();
        if (!subscription?.endpoint || !subscription?.keys?.p256dh || !subscription?.keys?.auth) return json({ error: "bad subscription" }, 400);
        const subs = await getJSON(env, "subs", {});
        subs[await hashKey(subscription.endpoint)] = { subscription, favs: cleanFavs(favs), updated: new Date().toISOString() };
        await env.KV.put("subs", JSON.stringify(subs));
        return json({ ok: true, devices: Object.keys(subs).length });
      }
      if (url.pathname === "/unsubscribe" && req.method === "POST") {
        const { endpoint } = await req.json();
        const subs = await getJSON(env, "subs", {});
        delete subs[await hashKey(endpoint || "")];
        await env.KV.put("subs", JSON.stringify(subs));
        return json({ ok: true });
      }
      if (url.pathname === "/test" && req.method === "POST") {
        const { endpoint } = await req.json();
        const subs = await getJSON(env, "subs", {});
        const sub = subs[await hashKey(endpoint || "")];
        if (!sub) return json({ error: "not subscribed" }, 404);
        const r = await sendPush(env, sub.subscription, { title: "Sports Tracker", body: "Notifications are working. You'll get alerts for your favorite teams' games.", tag: "test" });
        return json({ ok: r.ok, status: r.status });
      }
      if (url.pathname === "/status") {
        // When the every-minute check last ran (saved about every 30 minutes), what it's watching, and devices
        const [last, games, subs, sched] = await Promise.all([getJSON(env, "lastRun", null), getJSON(env, "games", {}), getJSON(env, "subs", {}), getJSON(env, "sched", {})]);
        return json({
          version: 2, lastCheck: last ? new Date(last.at).toISOString() : "never (is the every-minute cron trigger set?)",
          devices: Object.keys(subs).length, teamsFollowed: Object.keys(sched),
          games: Object.fromEntries(Object.entries(games).map(([k, g]) => [k, { state: g.state, period: g.period, started: g.started, final: g.final }])),
        });
      }
      if (url.pathname === "/" ) return new Response("Sports Tracker alerts are running.", { headers: CORS });
      return json({ error: "not found" }, 404);
    } catch (e) {
      return json({ error: String(e?.message || e) }, 500);
    }
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(checkGames(env));
  },
};

function cleanFavs(favs) {
  return (Array.isArray(favs) ? favs : []).filter(f => SPORT_PATH[f?.lg] && f.id).slice(0, 40).map(f => ({
    lg: f.lg, id: String(f.id), abbr: String(f.abbr || ""), name: String(f.name || ""),
    alerts: { start: !!f.alerts?.start, period: !!f.alerts?.period, final: !!f.alerts?.final },
  }));
}

async function getJSON(env, key, fallback) {
  const v = await env.KV.get(key);
  return v ? JSON.parse(v) : fallback;
}

/* ---------------- game watching ---------------- */

// What happened in a game since the last check: start, the end of a period, the final.
export async function checkGames(env, now = Date.now()) {
  const subs = await getJSON(env, "subs", {});
  const teams = {};  // "lg|id" -> team
  for (const s of Object.values(subs)) for (const f of s.favs) if (f.alerts.start || f.alerts.period || f.alerts.final) teams[`${f.lg}|${f.id}`] = f;
  if (!Object.keys(teams).length) return { checked: 0, sent: 0 };

  const games = await getJSON(env, "games", {});   // "lg|eventId" -> last seen state
  const before = JSON.stringify(games);
  // Games to look at: any game on a followed team's schedule that starts within 20 minutes or started in the last
  // 7 hours, plus any game still in progress. (ESPN's team "next event" moves on to the following game at tip-off,
  // so the schedule is used instead; it's saved and refreshed every 6 hours.)
  const scheds = await getJSON(env, "sched", {});
  let schedChanged = false;
  await Promise.all(Object.entries(teams).map(async ([tk, f]) => {
    const cur = scheds[tk];
    if (cur && now - cur.at < 6 * 3600e3) return;
    try {
      const j = await espn(`${ESPN}/${SPORT_PATH[f.lg]}/teams/${f.id}/schedule`);
      scheds[tk] = { at: now, events: (j.events || []).map(ev => [ev.id, Date.parse(ev.date)]).filter(([, t]) => t > now - 2 * 86400e3) };
      schedChanged = true;
    } catch (e) { /* ESPN hiccup: try again next minute */ }
  }));
  for (const k of Object.keys(scheds)) if (!teams[k]) { delete scheds[k]; schedChanged = true; }
  if (schedChanged) await env.KV.put("sched", JSON.stringify(scheds));
  const want = new Map();  // "lg|eventId" -> lg
  for (const [tk, sc] of Object.entries(scheds)) {
    const lg = tk.split("|")[0];
    for (const [id, start] of sc.events || []) if (start - now < 20 * 60e3 && now - start < 7 * 3600e3) want.set(`${lg}|${id}`, lg);
  }
  for (const [k, g] of Object.entries(games)) if (!g.final && now - g.seen < 8 * 3600e3) want.set(k, g.lg);

  const alerts = [];
  await Promise.all([...want].map(async ([key, lg]) => {
    const eventId = key.split("|")[1];
    let ev;
    try { ev = await espn(`${ESPN}/${SPORT_PATH[lg]}/scoreboard/${eventId}`); } catch (e) { return; }
    const snap = snapshot(ev, lg);
    if (!snap) return;
    const prev = games[key];
    const g = games[key] = { lg, seen: prev?.seen || now, state: snap.state, period: snap.period, ended: prev?.ended || 0, started: prev?.started || false, final: prev?.final || false };
    // "seen" moves only when the game's state or period changes, so storage is written a handful of times a game
    if (!prev || prev.state !== snap.state || prev.period !== snap.period) g.seen = now;
    // Game start: seen before tip-off/kickoff and now under way, or first seen early in the first period
    if (snap.state === "in" && !g.started) {
      g.started = true;
      if ((prev && prev.state === "pre") || (!prev && snap.period <= 1 && now - snap.start < 15 * 60e3)) alerts.push({ snap, kind: "start" });
    }
    if (snap.state === "pre") return;
    // End of a period: during the break, or caught up from the line score if a break was missed
    const done = snap.state === "post" ? 0 : snap.betweenPeriods ? snap.period : snap.period - 1;
    if (done > g.ended) {
      if (prev && prev.state !== "pre") for (let p = g.ended + 1; p <= done; p++) alerts.push({ snap, kind: "period", period: p });
      g.ended = done;
    }
    if (snap.state === "post" && !g.final) {
      g.final = true;
      if (prev) alerts.push({ snap, kind: "final" });
    }
  }));
  // Forget games more than two days old
  for (const [k, g] of Object.entries(games)) if (now - g.seen > 48 * 3600e3) delete games[k];

  let sent = 0;
  const gone = [];
  for (const a of alerts) {
    const msg = message(a);
    for (const [hk, s] of Object.entries(subs)) {
      const f = s.favs.find(x => x.lg === a.snap.lg && (x.id === a.snap.home.id || x.id === a.snap.away.id));
      if (!f || !f.alerts[a.kind]) continue;
      const r = await sendPush(env, s.subscription, msg);
      if (r.ok) sent++;
      else if (r.status === 404 || r.status === 410) gone.push(hk);
    }
  }
  if (gone.length) {
    for (const hk of gone) delete subs[hk];
    await env.KV.put("subs", JSON.stringify(subs));
  }
  if (JSON.stringify(games) !== before) await env.KV.put("games", JSON.stringify(games));  // only write when something changed
  const last = await getJSON(env, "lastRun", null);
  if (!last || now - last.at > 30 * 60e3) await env.KV.put("lastRun", JSON.stringify({ at: now, watching: want.size }));
  return { checked: want.size, alerts: alerts.length, sent };
}

async function espn(url) {
  const r = await fetch(url, { headers: { "User-Agent": "sports-tracker-alerts" } });
  if (!r.ok) throw new Error(`ESPN ${r.status}`);
  return r.json();
}

function snapshot(ev, lg) {
  const c = ev.competitions?.[0];
  const st = ev.status || c?.status;
  if (!c || !st) return null;
  const side = x => ({
    id: String(x.team?.id || x.id || ""), abbr: x.team?.abbreviation || "", name: x.team?.shortDisplayName || x.team?.displayName || "",
    score: Number(x.score?.value ?? x.score ?? 0) || 0, lines: (x.linescores || []).map(l => Number(l.value ?? l.displayValue) || 0),
  });
  const home = side(c.competitors.find(x => x.homeAway === "home") || c.competitors[0]);
  const away = side(c.competitors.find(x => x.homeAway === "away") || c.competitors[1]);
  const name = st.type?.name || "";
  return {
    lg, id: ev.id, home, away, state: st.type?.state || "pre", period: Number(st.period) || 0, start: Date.parse(ev.date) || 0,
    betweenPeriods: /END_PERIOD|HALFTIME/.test(name), detail: st.type?.shortDetail || "",
  };
}

const LEAGUE_NAME = { nfl: "NFL", cfb: "College football", ncaab: "College basketball", nba: "NBA" };
function periodName(lg, p) {
  if (lg === "ncaab") return p === 1 ? "Halftime" : p === 2 ? "End of regulation" : `End of OT${p > 3 ? p - 2 : ""}`;
  if (p === 2) return "Halftime";
  return p <= 4 ? `End of Q${p}` : `End of OT${p > 5 ? p - 4 : ""}`;
}
function message({ snap, kind, period }) {
  const { home, away, lg } = snap;
  // score after a period: the line score added up, so a late alert still shows that moment's score
  const upTo = (t, p) => t.lines.length >= p ? t.lines.slice(0, p).reduce((a, b) => a + b, 0) : t.score;
  const line = (a, h) => `${away.abbr} ${a} – ${home.abbr} ${h}`;
  const url = SITE + "#favs";
  if (kind === "start") return { title: `${away.abbr} at ${home.abbr} is under way`, body: `${LEAGUE_NAME[lg]}: ${away.name} at ${home.name} has started.`, tag: `${snap.id}-start`, url };
  if (kind === "period") return { title: `${periodName(lg, period)}: ${line(upTo(away, period), upTo(home, period))}`, body: `${away.name} at ${home.name}`, tag: `${snap.id}-p${period}`, url };
  return { title: `Final: ${line(away.score, home.score)}`, body: `${away.name} at ${home.name}`, tag: `${snap.id}-final`, url };
}

/* ---------------- web push (RFC 8291 encryption, RFC 8292 VAPID) ---------------- */

const enc = new TextEncoder();
const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), c => c.charCodeAt(0));
const concat = (...parts) => { const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0)); let o = 0; for (const p of parts) { out.set(p, o); o += p.length; } return out; };

async function hashKey(s) {
  return b64u(await crypto.subtle.digest("SHA-256", enc.encode(s))).slice(0, 22);
}

// The Worker's signing key pair, made once and kept in KV
export async function vapidKeys(env) {
  const saved = await getJSON(env, "vapid", null);
  if (saved) return saved;
  const kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  const keys = {
    privateJwk: await crypto.subtle.exportKey("jwk", kp.privateKey),
    publicKey: b64u(await crypto.subtle.exportKey("raw", kp.publicKey)),
  };
  await env.KV.put("vapid", JSON.stringify(keys));
  return keys;
}

async function vapidHeader(env, endpoint) {
  const keys = await vapidKeys(env);
  const key = await crypto.subtle.importKey("jwk", keys.privateJwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64u(enc.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const body = b64u(enc.encode(JSON.stringify({ aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: SITE })));
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, enc.encode(`${head}.${body}`));
  return `vapid t=${head}.${body}.${b64u(sig)}, k=${keys.publicKey}`;
}

async function hkdf(salt, ikm, info, bytes) {
  const key = await crypto.subtle.importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info }, key, bytes * 8));
}

// Encrypt a payload for one browser subscription (aes128gcm content coding)
export async function encryptPayload(subscription, payload) {
  const uaPublic = unb64u(subscription.keys.p256dh);
  const authSecret = unb64u(subscription.keys.auth);
  const local = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
  const asPublic = new Uint8Array(await crypto.subtle.exportKey("raw", local.publicKey));
  const uaKey = await crypto.subtle.importKey("raw", uaPublic, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: uaKey }, local.privateKey, 256));
  const ikm = await hkdf(authSecret, shared, concat(enc.encode("WebPush: info\0"), uaPublic, asPublic), 32);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const cek = await hkdf(salt, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, enc.encode("Content-Encoding: nonce\0"), 12);
  const aes = await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]);
  const data = concat(enc.encode(payload), new Uint8Array([2]));  // 0x02: last (and only) record
  const cipher = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce }, aes, data));
  const header = new Uint8Array(21);
  header.set(salt, 0);
  new DataView(header.buffer).setUint32(16, 4096);
  header[20] = asPublic.length;
  return concat(header, asPublic, cipher);
}

export async function sendPush(env, subscription, msg) {
  const body = await encryptPayload(subscription, JSON.stringify(msg));
  return fetch(subscription.endpoint, {
    method: "POST",
    headers: {
      Authorization: await vapidHeader(env, subscription.endpoint),
      "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
      TTL: "3600", Urgency: "high",
    },
    body,
  });
}
