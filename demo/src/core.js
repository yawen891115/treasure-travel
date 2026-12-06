// Treasure Travel planning core, shared by the browser page and the serverless agent.
// Places are real Boston landmarks at approximate coordinates; see the catalog for what was checked.

// The catalog lives in app/data/boston_places.json, shared with the website. The page uses only the
// hand-checked places and plans over each one's usual daily window; the website also applies per-day
// exceptions (closed Tuesdays...) and adds the imported outdoor places.
import catalog from "../../app/data/boston_places.json" with { type: "json" };

export const INTERESTS = catalog.interests;
export const ORIGINS = catalog.origins;
// cost = estimated price per person in USD; visit = typical minutes on site.
export const PLACES = catalog.places.filter((p) => !p.overture_id).map((p) => ({
  id: p.id, name: p.name, area: p.area, lat: p.lat, lng: p.lng, tags: p.tags,
  open: p.open, close: p.close, visit: p.visit_minutes, cost: p.cost_per_person, blurb: p.description,
}));

export const PLACE_BY_ID = Object.fromEntries(PLACES.map((p) => [p.id, p]));
export const ORIGIN_BY_ID = Object.fromEntries(ORIGINS.map((o) => [o.id, o]));

export const DEFAULTS = Object.freeze({
  start: "10:00", end: "16:00", budget: 60, group: 2,
  maxWalk: 20, stops: 4, interests: ["history", "food"], origin: "park-street",
});

// ---------------------------------------------------------------- time helpers

export function toMin(hhmm) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm ?? "").trim());
  if (!m) return null;
  const h = Number(m[1]), mi = Number(m[2]);
  if (h > 23 || mi > 59) return null;
  return h * 60 + mi;
}

export function toClock(min) {
  const t = Math.max(0, Math.min(1439, Math.round(min)));
  return String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
}

export function to12h(min) {
  const t = Math.max(0, Math.min(1439, Math.round(min)));
  const h = Math.floor(t / 60), m = t % 60;
  const suffix = h < 12 ? "am" : "pm";
  const h12 = ((h + 11) % 12) + 1;
  return m === 0 ? `${h12} ${suffix}` : `${h12}:${String(m).padStart(2, "0")} ${suffix}`;
}

export function formatDuration(min) {
  const m = Math.max(0, Math.round(min));
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60), r = m % 60;
  return r ? `${h} h ${r} min` : `${h} h`;
}

// ---------------------------------------------------------------- walking estimate

const WALK_KMH = 4.5;      // average walking speed
const DETOUR = 1.3;        // street grid vs straight line

export function distanceKm(a, b) {
  const r = Math.PI / 180;
  const dLat = (b.lat - a.lat) * r, dLng = (b.lng - a.lng) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLng / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}

export function walkMinutes(a, b) {
  if (!a || !b) return null;
  return Math.max(1, Math.ceil((distanceKm(a, b) / WALK_KMH) * 60 * DETOUR));
}

export function locationOf(id) {
  return PLACE_BY_ID[id] || ORIGIN_BY_ID[id] || null;
}

// ---------------------------------------------------------------- constraints

function clampInt(v, lo, hi, fallback) {
  const n = Number(v);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(lo, Math.min(hi, Math.round(n)));
}

export function normalizeConstraints(input = {}) {
  const c = { ...DEFAULTS, ...(input || {}) };
  let start = toMin(c.start), end = toMin(c.end);
  if (start === null) start = toMin(DEFAULTS.start);
  if (end === null) end = toMin(DEFAULTS.end);
  if (end <= start) end = Math.min(23 * 60 + 59, start + 60);
  const interests = Array.isArray(c.interests)
    ? [...new Set(c.interests.map((s) => String(s).toLowerCase().trim()).filter((s) => INTERESTS.includes(s)))]
    : [...DEFAULTS.interests];
  return {
    start: toClock(start),
    end: toClock(end),
    budget: clampInt(c.budget, 0, 2000, DEFAULTS.budget),
    group: clampInt(c.group, 1, 12, DEFAULTS.group),
    maxWalk: clampInt(c.maxWalk, 3, 60, DEFAULTS.maxWalk),
    stops: clampInt(c.stops, 1, 6, DEFAULTS.stops),
    interests,
    origin: ORIGIN_BY_ID[c.origin] ? c.origin : DEFAULTS.origin,
  };
}

// ---------------------------------------------------------------- schedule + validator

export const legKey = (fromId, toId) => `${fromId}>${toId}`;

// Hard violations make a plan invalid; notes are informational.
// opts.legs can override walking minutes per leg, e.g. with live route times.
export function schedule(stopIds, constraints, opts = {}) {
  const c = normalizeConstraints(constraints);
  const start = toMin(c.start), end = toMin(c.end);
  const legs = opts.legs || {};
  const violations = [], notes = [], stops = [];
  const seen = new Set();
  let now = start, here = ORIGIN_BY_ID[c.origin], hereId = c.origin, cost = 0, walkTotal = 0, longestWalk = 0;

  for (const id of Array.isArray(stopIds) ? stopIds : []) {
    const p = PLACE_BY_ID[id];
    if (!p) { violations.push({ type: "unknown_place", id: String(id), message: `"${String(id).slice(0, 40)}" is not in the catalog.` }); continue; }
    if (seen.has(id)) { violations.push({ type: "duplicate", id, message: `${p.name} appears twice.` }); continue; }
    seen.add(id);
    const override = Number(legs[legKey(hereId, id)]);
    const walk = Number.isFinite(override) && override > 0 ? Math.ceil(override) : walkMinutes(here, p);
    const arrive = now + walk;
    const open = toMin(p.open), close = toMin(p.close);
    const begin = Math.max(arrive, open);
    const leave = begin + p.visit;
    const groupCost = p.cost * c.group;
    if (walk > c.maxWalk) violations.push({ type: "leg_too_long", id, message: `${walk} min walk to ${p.name} is over the ${c.maxWalk} min limit.` });
    if (leave > close) violations.push({ type: "closed", id, message: `${p.name} closes at ${to12h(close)}, before a ${p.visit} min visit can finish.` });
    if (leave > end) violations.push({ type: "past_end", id, message: `${p.name} would end at ${to12h(leave)}, after your ${to12h(end)} finish.` });
    if (begin - arrive >= 20) notes.push({ type: "wait", id, message: `You'd wait ${begin - arrive} min for ${p.name} to open.` });
    stops.push({ id, name: p.name, walk, arrive, begin, wait: begin - arrive, leave, cost: groupCost });
    cost += groupCost; walkTotal += walk; longestWalk = Math.max(longestWalk, walk);
    now = leave; here = p; hereId = id;
  }
  if (cost > c.budget) violations.push({ type: "over_budget", message: `Estimated cost $${cost} is over your $${c.budget} budget.` });
  return {
    constraints: c, stops, cost, walkTotal, longestWalk,
    finish: stops.length ? stops[stops.length - 1].leave : start,
    violations, notes, ok: violations.length === 0,
  };
}

// ---------------------------------------------------------------- text relevance (TF-IDF)

const STOPWORDS = new Set("a an and are as at be but by for from have i in is it its like me my of on or our so that the this to us we with want would love some something good great nice really very please day trip afternoon morning want".split(" "));

const SYNONYMS = {
  kid: "family", kids: "family", children: "family", child: "family", toddler: "family",
  park: "nature", parks: "nature", outdoors: "nature", outdoor: "nature", garden: "nature", gardens: "nature", green: "nature", walk: "nature",
  eat: "food", eating: "food", lunch: "food", dinner: "food", snack: "food", pastry: "food", pastries: "food", cannoli: "food", dumplings: "food", bakery: "food",
  cafe: "coffee", cafes: "coffee", espresso: "coffee", latte: "coffee",
  church: "architecture", churches: "architecture", building: "architecture", buildings: "architecture",
  revolution: "history", revolutionary: "history", colonial: "history", freedom: "history", historic: "history", historical: "history",
  harbor: "views", waterfront: "views", water: "views", ocean: "views", sea: "views", skyline: "views", photo: "views", photos: "views",
  painting: "art", paintings: "art", gallery: "art", galleries: "art", museum: "art", museums: "art",
  shop: "shopping", shops: "shopping", boutique: "shopping", boutiques: "shopping",
  baseball: "family", sox: "family",
};

export function tokenize(text) {
  const out = [];
  for (const raw of String(text || "").toLowerCase().match(/[a-z0-9]+/g) || []) {
    if (STOPWORDS.has(raw) || raw.length < 2) continue;
    let t = raw;
    if (t.length > 4 && t.endsWith("ies")) t = t.slice(0, -3) + "y";
    else if (t.length > 3 && t.endsWith("s") && !t.endsWith("ss")) t = t.slice(0, -1);
    out.push(t);
    if (SYNONYMS[raw]) out.push(SYNONYMS[raw]);
  }
  return out;
}

function placeDoc(p) {
  return [p.name, p.area, p.blurb, p.tags.join(" "), p.tags.join(" ")].join(" ");
}

const TFIDF = (() => {
  const docs = PLACES.map((p) => tokenize(placeDoc(p)));
  const df = new Map();
  for (const d of docs) for (const t of new Set(d)) df.set(t, (df.get(t) || 0) + 1);
  const n = docs.length;
  const idf = (t) => Math.log((1 + n) / (1 + (df.get(t) || 0))) + 1;
  const vec = (toks) => {
    const tf = new Map();
    for (const t of toks) tf.set(t, (tf.get(t) || 0) + 1);
    const v = new Map();
    let norm = 0;
    for (const [t, f] of tf) { const w = (1 + Math.log(f)) * idf(t); v.set(t, w); norm += w * w; }
    norm = Math.sqrt(norm) || 1;
    for (const [t, w] of v) v.set(t, w / norm);
    return v;
  };
  return { idf, vec, placeVecs: Object.fromEntries(PLACES.map((p, i) => [p.id, vec(docs[i])])) };
})();

export function textSimilarity(query) {
  const q = TFIDF.vec(tokenize(query));
  const out = {};
  for (const p of PLACES) {
    let s = 0;
    for (const [t, w] of q) s += w * (TFIDF.placeVecs[p.id].get(t) || 0);
    out[p.id] = s;
  }
  return out;
}

// Relevance of each place to the constraints and the free-text request.
export function relevance(constraints, query = "") {
  const c = normalizeConstraints(constraints);
  const sim = query ? textSimilarity(query) : {};
  const out = {};
  for (const p of PLACES) {
    const matched = p.tags.filter((t) => c.interests.includes(t));
    const s = 3 * matched.length + 4 * (sim[p.id] || 0) + (p.icon ? 0.6 : 0);
    out[p.id] = { score: s, matched, text: sim[p.id] || 0 };
  }
  return out;
}

// ---------------------------------------------------------------- planner (beam search)

const BEAM_WIDTH = 80;

export function explainStop(p, info, walk, c) {
  const why = [];
  if (info?.matched?.length) why.push(`matches ${info.matched.join(" and ")}`);
  else if ((info?.text || 0) > 0.12) why.push("matches your request");
  why.push(walk <= 1 ? "right where you are" : `${walk} min walk from the last stop`);
  if (p.cost === 0) why.push("free");
  return why.join(", ");
}

export function plan(constraints, opts = {}) {
  const c = normalizeConstraints(constraints);
  const locked = (opts.locked || []).filter((id) => PLACE_BY_ID[id]);
  const excluded = new Set((opts.excluded || []).filter((id) => !locked.includes(id)));
  const rel = relevance(c, opts.query || "");
  const start = toMin(c.start), end = toMin(c.end);
  const origin = ORIGIN_BY_ID[c.origin];
  const candidates = PLACES.filter((p) => !excluded.has(p.id));
  const lockedSet = new Set(locked);

  let beam = [{ seq: [], time: start, here: origin, cost: 0, score: 0, kinds: {} }];
  const finished = [];
  for (let depth = 0; depth < c.stops; depth++) {
    const next = [];
    for (const st of beam) {
      for (const p of candidates) {
        if (st.seq.includes(p.id)) continue;
        const walk = walkMinutes(st.here, p);
        if (walk > c.maxWalk) continue;
        const arrive = st.time + walk;
        const begin = Math.max(arrive, toMin(p.open));
        const leave = begin + p.visit;
        if (leave > toMin(p.close) || leave > end) continue;
        const cost = st.cost + p.cost * c.group;
        if (cost > c.budget) continue;
        const kind = p.tags[0];
        const repeat = st.kinds[kind] || 0;
        const gain = rel[p.id].score
          + (lockedSet.has(p.id) ? 50 : 0)
          - (c.interests.includes(kind) ? 0.4 : 1.2) * repeat
          - 0.1 * walk
          - 0.03 * (begin - arrive);
        next.push({
          seq: [...st.seq, p.id], time: leave, here: p, cost,
          score: st.score + gain, kinds: { ...st.kinds, [kind]: repeat + 1 },
        });
      }
    }
    if (!next.length) break;
    next.sort((a, b) => b.score - a.score || a.seq.join().localeCompare(b.seq.join()));
    beam = next.slice(0, BEAM_WIDTH);
    finished.push(...beam);
  }

  const covers = (s) => locked.every((id) => s.seq.includes(id));
  let pool = finished.filter(covers);
  const missingLocked = pool.length ? [] : locked;
  if (!pool.length) pool = finished;
  pool.sort((a, b) => b.seq.length - a.seq.length || b.score - a.score || a.seq.join().localeCompare(b.seq.join()));
  const best = pool[0] || { seq: [] };
  const sched = schedule(best.seq, c);

  let prev = origin;
  const reasons = {};
  for (const s of sched.stops) {
    const p = PLACE_BY_ID[s.id];
    reasons[s.id] = explainStop(p, rel[s.id], walkMinutes(prev, p), c);
    prev = p;
  }
  const notes = [];
  if (sched.stops.length < c.stops) notes.push(`Only ${sched.stops.length} of ${c.stops} stops fit your time, budget and walking limit.`);
  for (const id of missingLocked) notes.push(`${PLACE_BY_ID[id].name} could not fit with your other limits.`);
  return { stopIds: best.seq, schedule: sched, reasons, notes, constraints: c };
}

// ---------------------------------------------------------------- offline request parser

const WORD_NUM = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
const num = (s) => (WORD_NUM[s] ?? Number(s));

const INTEREST_WORDS = {
  history: ["history", "historic", "historical", "revolution", "revolutionary", "colonial", "freedom trail"],
  art: ["art", "arts", "museum", "museums", "gallery", "galleries", "painting", "paintings"],
  nature: ["nature", "park", "parks", "outdoor", "outdoors", "garden", "gardens", "green"],
  food: ["food", "eat", "lunch", "dinner", "snack", "pastry", "pastries", "cannoli", "dim sum", "foodie"],
  coffee: ["coffee", "cafe", "cafes", "café", "cafés", "espresso"],
  views: ["view", "views", "harbor", "waterfront", "skyline", "photos", "scenic"],
  architecture: ["architecture", "church", "churches", "buildings", "brownstone", "brownstones"],
  family: ["kids", "kid", "children", "family", "families", "toddler"],
  science: ["science", "aquarium", "planetarium"],
  shopping: ["shopping", "shop", "shops", "boutique", "boutiques", "market"],
};

function parseClock(h, m, ap, fallbackPm) {
  let hour = Number(h);
  const min = m ? Number(m) : 0;
  if (hour > 23 || min > 59) return null;
  if (ap) {
    ap = ap.toLowerCase();
    if (ap.startsWith("p") && hour < 12) hour += 12;
    if (ap.startsWith("a") && hour === 12) hour = 0;
  } else if (fallbackPm && hour >= 1 && hour <= 7) hour += 12; // "back by 5" means 5 pm
  return hour * 60 + min;
}

function hasWord(text, w) {
  return new RegExp(`(^|[^a-z])${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^a-z]|$)`).test(text);
}

function matchPlaces(fragment) {
  const f = String(fragment || "").toLowerCase().replace(/[^a-z0-9' ]+/g, " ").trim();
  if (f.length < 3) return [];
  const words = f.split(/\s+/).filter((w) => w.length > 2 && !STOPWORDS.has(w) && !["stop", "the"].includes(w));
  if (!words.length) return [];
  const scored = PLACES.map((p) => {
    const name = p.name.toLowerCase();
    const hits = words.filter((w) => name.includes(w)).length;
    return { p, hits, ratio: hits / words.length };
  }).filter((x) => x.hits > 0 && x.ratio >= 0.5);
  scored.sort((a, b) => b.hits - a.hits || b.ratio - a.ratio);
  if (!scored.length) return [];
  return scored.filter((x) => x.hits === scored[0].hits).map((x) => x.p.id);
}

// Returns the updated constraints plus a list of human-readable changes.
// This is a rule-based parser for the offline mode, not a language model.
export function parseRequest(text, current) {
  const c = normalizeConstraints(current);
  const t = ` ${String(text || "").toLowerCase().replace(/\s+/g, " ")} `;
  const changes = [];
  const include = [], exclude = [];
  let reset = false;

  if (/\b(reset|start over|clear everything)\b/.test(t)) {
    reset = true;
    return { constraints: normalizeConstraints(DEFAULTS), changes: ["reset to the default day"], include, exclude, reset, query: "" };
  }

  // budget
  if (/\b(free|no cost|zero budget|no money|\$0)\b/.test(t) || /\$0\b/.test(t)) {
    c.budget = 0; changes.push("budget $0");
  } else {
    const b = /(?:under|below|less than|max(?:imum)?|budget(?: of| is)?|up to|spend(?: up to)?|around)\s*\$?\s*(\d{1,4})\b/.exec(t) || /\$\s*(\d{1,4})\b/.exec(t);
    if (b) { c.budget = Number(b[1]); changes.push(`budget $${c.budget}`); }
    else if (/\b(cheaper|less expensive|lower budget|save money)\b/.test(t)) { c.budget = Math.floor(c.budget / 2); changes.push(`budget $${c.budget}`); }
  }

  // group size
  const g = /\b(\d{1,2}|one|two|three|four|five|six|seven|eight)\s+(people|persons|adults|friends|of us|travelers|travellers)\b/.exec(t)
    || /\bfamily of (\d{1,2}|three|four|five|six)\b/.exec(t) || /\bgroup of (\d{1,2}|two|three|four|five|six)\b/.exec(t);
  if (g) { c.group = Math.max(1, Math.min(12, num(g[1]))); changes.push(`${c.group} people`); }
  else if (/\b(solo|just me|by myself|alone)\b/.test(t)) { c.group = 1; changes.push("1 person"); }
  else if (/\b(couple|my partner|the two of us|two of us)\b/.test(t)) { c.group = 2; changes.push("2 people"); }

  // stop count
  const s = /\b(\d|one|two|three|four|five|six)\s+(stops|places|sights|spots|stop)\b/.exec(t);
  if (s) { c.stops = Math.max(1, Math.min(6, num(s[1]))); changes.push(`${c.stops} stops`); }
  else if (/\b(fewer|less) stops\b/.test(t)) { c.stops = Math.max(1, c.stops - 1); changes.push(`${c.stops} stops`); }
  else if (/\badd (?:a|an|one|another) [a-z]+ (?:stop|break)\b/.test(t)) { c.stops = Math.min(6, c.stops + 1); changes.push(`${c.stops} stops`); }
  else if (/\bmore stops\b/.test(t)) { c.stops = Math.min(6, c.stops + 1); changes.push(`${c.stops} stops`); }

  // times
  let start = toMin(c.start), end = toMin(c.end);
  const st = /\b(?:start|starting|begin|leave|from|after)\s*(?:at|around|by)?\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?/.exec(t);
  const en = /\b(?:back by|done by|finish(?:ed)? by|end(?:ing)? (?:at|by)|until|till|by)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?/.exec(t);
  if (/\bmorning\b/.test(t) && !st) { start = 9 * 60; end = Math.min(end, 13 * 60); changes.push("morning"); }
  if (/\bafternoon\b/.test(t) && !st) { start = 13 * 60; end = Math.max(end, 17 * 60 + 30); changes.push("afternoon"); }
  if (/\bevening\b/.test(t) && !st) { start = 17 * 60; end = 21 * 60 + 30; changes.push("evening"); }
  if (st) { const v = parseClock(st[1], st[2], st[3], true); if (v !== null) { start = v; changes.push(`start ${to12h(v)}`); } }
  if (en) { const v = parseClock(en[1], en[2], en[3], true); if (v !== null) { end = v; changes.push(`finish by ${to12h(v)}`); } }
  if (/\bstart (an hour |one hour )?later\b/.test(t)) { start += 60; changes.push(`start ${to12h(start)}`); }
  if (/\bstart (an hour |one hour )?earlier\b/.test(t)) { start = Math.max(6 * 60, start - 60); changes.push(`start ${to12h(start)}`); }
  if (end <= start) end = Math.min(23 * 60 + 59, start + 180);
  c.start = toClock(start); c.end = toClock(end);

  // walking
  const w = /\b(?:walk(?:ing)?|legs?)\s*(?:of\s*)?(?:up to|max(?:imum)?|under|less than|no more than)?\s*(\d{1,2})\s*(?:min|minutes)\b/.exec(t)
    || /\b(\d{1,2})\s*(?:min|minutes)\s*(?:max\s*)?(?:walk|walking)\b/.exec(t);
  if (w) { c.maxWalk = Math.max(3, Math.min(60, Number(w[1]))); changes.push(`walks up to ${c.maxWalk} min`); }
  else if (/\b(less walking|shorter walks|walk less|tired|short walks)\b/.test(t)) { c.maxWalk = Math.max(5, c.maxWalk - 5); changes.push(`walks up to ${c.maxWalk} min`); }

  // remove / add specific places
  const rm = /\b(?:remove|skip|drop|no more|without|replace|swap(?: out)?)\s+(?:the\s+)?([a-z0-9' ]{3,40}?)(?=\s+(?:and|for|with|then)\b|[,.!?]|$)/.exec(t.trim());
  if (rm) for (const id of matchPlaces(rm[1])) { exclude.push(id); changes.push(`skip ${PLACE_BY_ID[id].name}`); }
  const add = /\b(?:add|include|visit|see|go to|stop at)\s+(?:the\s+|a\s+)?([a-z0-9' ]{3,40}?)(?=\s+(?:and|for|with|then)\b|[,.!?]|$)/.exec(t.trim());
  if (add) for (const id of matchPlaces(add[1])) { if (!exclude.includes(id)) { include.push(id); changes.push(`include ${PLACE_BY_ID[id].name}`); } }

  // start point
  for (const o of ORIGINS) {
    const key = o.name.toLowerCase().split(" (")[0];
    if (t.includes(`from ${key}`) || t.includes(`at ${key}`) || t.includes(`near ${key}`)) {
      if (c.origin !== o.id) { c.origin = o.id; changes.push(`start at ${o.name}`); }
      break;
    }
  }

  // interests
  const found = INTERESTS.filter((k) => INTEREST_WORDS[k].some((w2) => hasWord(t, w2)));
  const negated = INTERESTS.filter((k) => INTEREST_WORDS[k].some((w2) => new RegExp(`\\b(no|not|without|skip|less)\\s+(?:more\\s+)?${w2}\\b`).test(t)));
  const positive = found.filter((k) => !negated.includes(k));
  if (positive.length) {
    const additive = /\b(more|add|also|plus|another|extra)\b/.test(t);
    const before = c.interests.join(",");
    c.interests = additive ? [...new Set([...c.interests, ...positive])] : positive;
    if (c.interests.join(",") !== before) changes.push(`interests: ${c.interests.join(", ")}`);
  }
  if (negated.length) {
    const before = c.interests.length;
    c.interests = c.interests.filter((k) => !negated.includes(k));
    if (c.interests.length !== before) changes.push(`dropped ${negated.join(", ")}`);
  }

  return { constraints: normalizeConstraints(c), changes, include, exclude, reset, query: String(text || "") };
}

// Short summary of a plan for chat replies.
export function describePlan(result) {
  const s = result.schedule;
  if (!s.stops.length) return "Nothing fits those limits yet. Try a longer day, a bigger budget or a longer walking limit.";
  const total = s.finish - toMin(s.constraints.start);
  const parts = [
    `${s.stops.length} stop${s.stops.length > 1 ? "s" : ""} from ${to12h(toMin(s.constraints.start))} to ${to12h(s.finish)}`,
    `${s.walkTotal} min of walking`,
    s.cost === 0 ? "all free" : `about $${s.cost} for ${s.constraints.group}`,
  ];
  return `Planned ${parts.join(", ")} (${formatDuration(total)} in total).`;
}
