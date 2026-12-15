const STYLES = {
  streets: "https://tiles.openfreemap.org/styles/liberty",
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
};

const FLEET_NAMES = [
  ["working", "Working"],
  ["intercity", "Intercity"],
  ["regional", "Regional"],
  ["other", "Other working"],
  ["heritage", "Heritage"],
  ["unknown", "Unknown"],
];
const FLEET_IDS = new Set(FLEET_NAMES.map(([id]) => id));
// Fleet choices that have their own coloured lines. Coaches are not in this list.
const FLEET_GROUPS = {
  working: "Sydney Trains",
  intercity: "Intercity",
  regional: "Regional",
  metro: "Metro",
  lightrail: "Light rail",
};
const ORDER = ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "BMT", "CCN", "SCO", "SHL", "HUN", "REG", "M", "FR", "L1", "L2", "L3", "L4", "LX", "NLR"];
const GROUP_ORDER = ["Sydney Trains", "Intercity", "Regional", "Metro", "Freight", "Light rail"];
const COLOUR_KEY = "sydney-rail-colours";
const VISIBLE_KEY = "sydney-rail-visible";
const PREFS_KEY = "sydney-rail-prefs";

const state = {
  spread: false,
  other: true,
  hideStale: false,
  basemap: "streets",
  query: "",
  lines: new Set(),
  vehicles: [],
  hasKey: false,
  message: "",
  feedErrors: [],
  fetchedAt: null,
  selectedId: null,
  fleets: new Set(),
};

let lineFeatures = [];
let infrastructure = [];
const DIAG = new URLSearchParams(location.search).has("diag");
let catalog = [];
let map;
let mapReady = false;
let popup;
let eventsBound = false;

const $ = (id) => document.getElementById(id);

function loadPrefs() {
  try {
    const prefs = JSON.parse(localStorage.getItem(PREFS_KEY) || "{}");
    if (typeof prefs.other === "boolean") state.other = prefs.other;
    if (typeof prefs.hideStale === "boolean") state.hideStale = prefs.hideStale;
    if ((prefs.mapv === 2 || prefs.mapv === 3 || prefs.mapv === 4) && STYLES[prefs.basemap]) state.basemap = prefs.basemap;
    const savedFleets = Array.isArray(prefs.fleets) ? prefs.fleets : (prefs.fleet ? [prefs.fleet] : []);
    for (const id of savedFleets) if (FLEET_IDS.has(id)) state.fleets.add(id);
  } catch {
    /* keep defaults */
  }
}

function savePrefs() {
  localStorage.setItem(PREFS_KEY, JSON.stringify({
    spread: state.spread,
    other: state.other,
    hideStale: state.hideStale,
    basemap: state.basemap,
    fleets: [...state.fleets],
    mapv: 4,
  }));
}

function colourOverrides() {
  try {
    return JSON.parse(localStorage.getItem(COLOUR_KEY) || "{}");
  } catch {
    return {};
  }
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

function validColour(value) {
  return /^#[0-9a-fA-F]{6}$/.test(value || "");
}

function ago(unixSeconds) {
  if (!unixSeconds) return "time unknown";
  const seconds = Math.max(0, Math.round(Date.now() / 1000 - unixSeconds));
  if (seconds < 15) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  return `${Math.round(minutes / 60)}h ago`;
}

function isStale(vehicle) {
  if (!vehicle.timestamp) return false;
  return Date.now() / 1000 - vehicle.timestamp > 30 * 60;
}

// These intercity lines continue a suburban colour. They sit on that
// suburban line instead of being spread beside it.
const SAME_SLOT = { SCO: "T4", CCN: "T9", SHL: "T8" };
// Half a slot either side of the real track. Two colours sit against each
// other on the map railway instead of leaving the tracks visible between them.
const PACKED_SLOT = {
  T1: -0.5, BMT: -0.5, T6: -0.5, L2: -0.5,
  T2: 0, T4: 0, T7: 0, T8: 0, SCO: 0, SHL: 0, HUN: 0, REG: 0, M: 0, L1: 0, L4: 0, NLR: 0,
  T5: 0.5, T9: 0.5, CCN: 0.5, T3: 0.5, L3: 0.5,
};

function lineParts(geometry) {
  if (!geometry) return [];
  if (geometry.type === "LineString") return [geometry.coordinates];
  if (geometry.type === "MultiLineString") return geometry.coordinates;
  return [];
}

// MapLibre offsets to the right of the drawn direction, so a return trip
// lands on the other side of the same track and one colour looks like two.
// North-south lines point north. East-west lines point east. A tiny bend
// must not flip one colour and leave a gap between the pair.
function orientNorth(coords) {
  const start = coords[0];
  const end = coords[coords.length - 1];
  const dLon = end[0] - start[0];
  const dLat = end[1] - start[1];
  const eastWest = Math.abs(dLon) * 0.83 > Math.abs(dLat);
  if (eastWest ? dLon < 0 : dLat < 0) return coords.slice().reverse();
  return coords;
}

function coordKey(coords) {
  let key = "";
  for (let i = 0; i < coords.length; i++) {
    key += coords[i][0].toFixed(4) + "," + coords[i][1].toFixed(4) + ";";
  }
  return key;
}

function extremeLat(features, code, which) {
  let value = null;
  for (const feature of features) {
    if (feature.properties.line !== code) continue;
    for (const part of lineParts(feature.geometry)) {
      for (const coord of part) {
        const lat = coord[1];
        if (value == null || (which === "min" ? lat < value : lat > value)) value = lat;
      }
    }
  }
  return value;
}

function clipLat(coords, keep) {
  const parts = [];
  let current = [];
  for (const coord of coords) {
    if (keep(coord[1])) current.push(coord);
    else if (current.length >= 2) {
      parts.push(current);
      current = [];
    } else {
      current = [];
    }
  }
  if (current.length >= 2) parts.push(current);
  return parts;
}

function displayLines(features) {
  const slots = {};
  const colour = {};
  for (const feature of features) {
    const code = feature.properties.line;
    if (slots[code] == null) slots[code] = feature.properties.slot;
    if (colour[code] == null) colour[code] = feature.properties.color;
  }
  const t4South = extremeLat(features, "T4", "min");
  const t9North = extremeLat(features, "T9", "max");
  const t8South = extremeLat(features, "T8", "min");
  const seen = new Set();
  const out = [];
  for (const feature of features) {
    const props = { ...feature.properties };
    const alongside = SAME_SLOT[props.line];
    const packedCode = alongside || props.line;
    let slot = PACKED_SLOT[packedCode];
    if (slot == null) slot = alongside != null && slots[alongside] != null ? slots[alongside] : props.slot;
    let parts = stitchParts(lineParts(feature.geometry));
    // The intercity line continues the suburban colour. Drop the copy that
    // sits beside the suburban line so the shared corridor is one stroke.
    if (props.line === "SCO" && t4South != null) {
      props.color = colour.T4 || props.color;
      parts = parts.flatMap((part) => clipLat(part, (lat) => lat <= t4South + 0.004));
    } else if (props.line === "CCN" && t9North != null) {
      parts = parts.flatMap((part) => clipLat(part, (lat) => lat >= t9North - 0.004));
    } else if (props.line === "SHL" && t8South != null) {
      parts = parts.flatMap((part) => clipLat(part, (lat) => lat <= t8South + 0.004));
    }
    if (props.line === "T7") {
      const variant = `${props.variant || ""} ${props.route_id || ""}`;
      if (/Blacktown/i.test(variant)) continue;
      // The shuttle runs from Lidcombe through Olympic Park station. The balloon
      // loop past the eastern end of the platforms is not drawn.
      parts = [[
        [151.04602, -33.86414], [151.04642, -33.86424], [151.04697, -33.86433],
        [151.04718, -33.86435], [151.04834, -33.86438], [151.04948, -33.86443],
        [151.0501, -33.86444], [151.05054, -33.86445], [151.05073, -33.86446],
        [151.05112, -33.86442], [151.05147, -33.86435], [151.0518, -33.86426],
        [151.05211, -33.86411], [151.05263, -33.86377], [151.05348, -33.86327],
        [151.05391, -33.86307], [151.05428, -33.86294], [151.05519, -33.86271],
        [151.05609, -33.8625], [151.05821, -33.86191], [151.05846, -33.86188],
        [151.05925, -33.86161], [151.05949, -33.86153], [151.06, -33.8612],
        [151.06078, -33.86025], [151.06163, -33.85892], [151.06279, -33.85768],
        [151.06381, -33.85639], [151.06457, -33.85543], [151.06532, -33.85453],
        [151.06555, -33.85425], [151.06587, -33.85397], [151.06613, -33.85378],
        [151.06661, -33.85352], [151.06715, -33.85317], [151.0683, -33.85243],
        [151.06858, -33.85207], [151.06877, -33.85171], [151.06878, -33.85137],
        [151.06874, -33.85098], [151.06866, -33.85066], [151.06813, -33.84977],
        [151.06778, -33.8493], [151.06737, -33.84879], [151.06724, -33.84821],
        [151.06726, -33.84782], [151.06733, -33.84751], [151.06763, -33.84718],
        [151.06804, -33.84697], [151.0683, -33.84688], [151.06869, -33.84685],
        [151.0694, -33.8466], [151.07074, -33.84599], [151.0712, -33.84592],
        [151.07163, -33.84593], [151.07206, -33.846],
      ]];
      slot = 0;
    }
    for (const part of parts) {
      if (!part || part.length < 2) continue;
      const coords = orientNorth(part);
      const key = props.line + "|" + coordKey(coords);
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        type: "Feature",
        properties: { ...props, slot },
        geometry: { type: "LineString", coordinates: coords },
      });
    }
  }
  return seatLines(collapseColours(out));
}

// Join short pieces of one route that meet, so a line is not a row of dashes.
function stitchParts(parts) {
  const pool = parts.filter((part) => part && part.length >= 2).map((part) => part.slice());
  const chains = [];
  while (pool.length) {
    let chain = pool.pop();
    let grew = true;
    while (grew) {
      grew = false;
      let best = null;
      for (let i = 0; i < pool.length; i++) {
        const other = pool[i];
        const ends = [
          [chain[chain.length - 1], other[0], "append", false],
          [chain[chain.length - 1], other[other.length - 1], "append", true],
          [chain[0], other[other.length - 1], "prepend", false],
          [chain[0], other[0], "prepend", true],
        ];
        for (const [a, b, how, flip] of ends) {
          const distance = metres(a, b);
          if (distance > 50) continue;
          if (!best || distance < best.distance) best = { i, how, flip, distance };
        }
      }
      if (!best) break;
      let other = pool.splice(best.i, 1)[0];
      if (best.flip) other = other.slice().reverse();
      chain = best.how === "append" ? chain.concat(other.slice(1)) : other.concat(chain.slice(1));
      grew = true;
    }
    if (chain.length >= 2) chains.push(chain);
  }
  return chains;
}

function metres(a, b) {
  const dy = (a[1] - b[1]) * 111320;
  const dx = (a[0] - b[0]) * 93000;
  return Math.hypot(dx, dy);
}

function cellKey(coord) {
  return `${Math.round(coord[0] * 800)}:${Math.round(coord[1] * 800)}`;
}

function remember(cells, coords) {
  for (let i = 1; i < coords.length; i++) {
    const segment = [coords[i - 1], coords[i]];
    for (const point of segment) {
      const key = cellKey(point);
      let bucket = cells.get(key);
      if (!bucket) cells.set(key, bucket = []);
      bucket.push(segment);
    }
  }
}

function besideKept(coord, cells) {
  const cx = Math.round(coord[0] * 800);
  const cy = Math.round(coord[1] * 800);
  for (let dx = -1; dx <= 1; dx++) {
    for (let dy = -1; dy <= 1; dy++) {
      const bucket = cells.get(`${cx + dx}:${cy + dy}`);
      if (!bucket) continue;
      for (const [a, b] of bucket) {
        const vx = b[0] - a[0];
        const vy = b[1] - a[1];
        const len = vx * vx + vy * vy;
        let t = 0;
        if (len > 0) {
          t = ((coord[0] - a[0]) * vx + (coord[1] - a[1]) * vy) / len;
          t = Math.max(0, Math.min(1, t));
        }
        if (metres(coord, [a[0] + vx * t, a[1] + vy * t]) <= 55) return true;
      }
    }
  }
  return false;
}

// Several route variants share one colour. Keep a stroke where it is the only
// one, and drop the stretch where it already lies on a stroke we kept. A
// branch that leaves the shared track stays, and it starts on that track so
// the join is closed.
function collapseColours(features) {
  const groups = new Map();
  for (const feature of features) {
    const color = feature.properties.color;
    if (!groups.has(color)) groups.set(color, []);
    groups.get(color).push(feature);
  }
  const out = [];
  for (const group of groups.values()) {
    group.sort((a, b) => b.geometry.coordinates.length - a.geometry.coordinates.length);
    const cells = new Map();
    for (const feature of group) {
      const coords = feature.geometry.coordinates;
      const parts = cells.size ? trimShared(coords, cells) : [coords];
      for (const part of parts) {
        if (part.length < 2) continue;
        remember(cells, part);
        out.push({
          type: "Feature",
          properties: feature.properties,
          geometry: { type: "LineString", coordinates: part },
        });
      }
    }
  }
  return out;
}

function trimShared(coords, cells) {
  const covered = coords.map((coord) => besideKept(coord, cells));
  const keep = covered.map((flag, index) => {
    if (!flag) return true;
    let from = index;
    while (from > 0 && covered[from - 1]) from -= 1;
    let to = index + 1;
    while (to < covered.length && covered[to]) to += 1;
    let length = 0;
    for (let i = from + 1; i < to; i++) length += metres(coords[i - 1], coords[i]);
    return length < 140;
  });
  const parts = [];
  let current = [];
  for (let i = 0; i < coords.length; i++) {
    if (keep[i]) {
      if (!current.length && i > 0) current.push(coords[i - 1]);
      current.push(coords[i]);
    } else if (current.length) {
      current.push(coords[i]);
      if (current.length >= 2) parts.push(current);
      current = [];
    }
  }
  if (current.length >= 2) parts.push(current);
  return parts;
}

// Colours that share a corridor sit side by side. A line on its own stays
// on the track. Light rail keeps its own alignment.
const SEAT_GROUPS = new Set(["Sydney Trains", "Intercity", "Regional", "Metro", "Freight"]);
const SHARE_NEAR = 70;

function seatLines(features) {
  const index = new Map();
  for (const feature of features) {
    if (!SEAT_GROUPS.has(feature.properties.group)) continue;
    const line = feature.properties.line;
    const seat = SAME_SLOT[line] || line;
    const coords = feature.geometry.coordinates;
    let previous = null;
    for (const coord of coords) {
      if (previous && metres(previous, coord) < 80) continue;
      addSeatPoint(index, seat, coord);
      previous = coord;
    }
  }
  const out = [];
  for (const feature of features) {
    if (!SEAT_GROUPS.has(feature.properties.group)) {
      out.push(feature);
      continue;
    }
    const coords = feature.geometry.coordinates;
    const line = feature.properties.line;
    const seat = SAME_SLOT[line] || line;
    const keys = coords.map((coord) => companyKey(coord, seat, index));
    smoothCompany(keys, coords);
    const desired = keys.map((key) => slotFor(seat, key));
    const ramped = rampSlots(desired, coords);
    const [denseCoords, denseSlots] = densifyRamp(coords, ramped);
    let start = 0;
    for (let i = 1; i <= denseCoords.length; i++) {
      if (i < denseCoords.length && quantSlot(denseSlots[i]) === quantSlot(denseSlots[start])) continue;
      const slice = denseCoords.slice(start, Math.max(start + 1, i));
      if (i < denseCoords.length) slice.push(denseCoords[i]);
      if (slice.length >= 2) {
        out.push({
          type: "Feature",
          properties: { ...feature.properties, slot: quantSlot(denseSlots[start]) },
          geometry: { type: "LineString", coordinates: slice },
        });
      }
      start = i;
    }
  }
  return out;
}

function addSeatPoint(index, line, coord) {
  const key = cellKey(coord);
  let bucket = index.get(key);
  if (!bucket) index.set(key, bucket = []);
  bucket.push({ line, coord });
}

function companyKey(coord, line, index) {
  const lines = new Set([line]);
  const cx = Math.round(coord[0] * 800);
  const cy = Math.round(coord[1] * 800);
  for (let dx = -1; dx <= 1; dx++) {
    for (let dy = -1; dy <= 1; dy++) {
      const bucket = index.get(`${cx + dx}:${cy + dy}`);
      if (!bucket) continue;
      for (const other of bucket) {
        if (other.line === line) continue;
        if (line !== "FR" && other.line === "FR") continue;
        if (metres(coord, other.coord) <= SHARE_NEAR) lines.add(other.line);
      }
    }
  }
  return [...lines].sort().join("|");
}

function smoothCompany(keys, coords) {
  const runs = [];
  let start = 0;
  for (let i = 1; i <= keys.length; i++) {
    if (i < keys.length && keys[i] === keys[start]) continue;
    runs.push([start, i]);
    start = i;
  }
  for (const [from, to] of runs) {
    // The ends are the joins. Keep the real company there so a line arrives
    // in the lane it shares, instead of stepping sideways at the junction.
    if (from === 0 || to === keys.length) continue;
    let length = 0;
    for (let i = from + 1; i < to; i++) length += metres(coords[i - 1], coords[i]);
    if (length >= 180) continue;
    const replacement = keys[from - 1];
    if (!replacement) continue;
    for (let i = from; i < to; i++) keys[i] = replacement;
  }
}

function quantSlot(slot) {
  return Math.round(slot * 2) / 2;
}

function densifyRamp(coords, slots) {
  const outCoords = [coords[0]];
  const outSlots = [slots[0]];
  for (let i = 1; i < coords.length; i++) {
    const dist = Math.max(metres(coords[i - 1], coords[i]), 1);
    const change = Math.abs(slots[i] - slots[i - 1]);
    let steps = change < 0.24 ? 1 : Math.ceil(change / 0.5);
    if (steps > 1 && dist / steps < 50) steps = Math.max(1, Math.floor(dist / 50));
    for (let step = 1; step <= steps; step++) {
      const t = step / steps;
      outCoords.push([
        coords[i - 1][0] + (coords[i][0] - coords[i - 1][0]) * t,
        coords[i - 1][1] + (coords[i][1] - coords[i - 1][1]) * t,
      ]);
      outSlots.push(slots[i - 1] + (slots[i] - slots[i - 1]) * t);
    }
  }
  return [outCoords, outSlots];
}

// A companion change used to step a colour sideways in one vertex, which
// reads as a broken join. Slide the lane across the change instead.
function rampSlots(slots, coords) {
  const out = slots.slice();
  const runs = [];
  let start = 0;
  for (let i = 1; i <= slots.length; i++) {
    if (i < slots.length && slots[i] === slots[start]) continue;
    runs.push([start, i, slots[start]]);
    start = i;
  }
  for (let run = 0; run < runs.length - 1; run++) {
    const [fromA, toA, slotA] = runs[run];
    const [, toB, slotB] = runs[run + 1];
    if (slotA === slotB) continue;
    const boundary = toA;
    let left = boundary;
    let travelled = 0;
    while (left > fromA && travelled < 70) {
      travelled += metres(coords[left - 1], coords[left]);
      left -= 1;
    }
    let right = boundary;
    travelled = 0;
    while (right < toB - 1 && travelled < 70) {
      travelled += metres(coords[right], coords[right + 1]);
      right += 1;
    }
    const span = right - left;
    if (span < 1) continue;
    for (let i = left; i <= right; i++) {
      out[i] = slotA + (slotB - slotA) * ((i - left) / span);
    }
  }
  return out;
}

function slotFor(line, key) {
  const lines = key.split("|").sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));
  const passengers = lines.filter((code) => code !== "FR");
  if (line === "FR") return passengers.length ? passengers.length : 0;
  const index = passengers.indexOf(line);
  if (index < 0) return 0;
  // The first line stays on the track. Later colours sit beside it, so a
  // line that continues through a junction does not jump across the others.
  return index;
}

function fleetOf(vehicle) {
  if (isCoach(vehicle)) return "other";
  if (vehicle.group === "Sydney Trains") return "working";
  if (vehicle.group === "Intercity") return "intercity";
  if (vehicle.group === "Metro") return "metro";
  if (vehicle.group === "Light rail") return "lightrail";
  if (vehicle.group === "Regional" || vehicle.line === "REG") return "regional";
  const route = (vehicle.routeId || "").toUpperCase();
  if (route.startsWith("CTY") || route.startsWith("4T.T")) return "regional";
  if (isHeritage(vehicle)) return "heritage";
  if (isOtherWorking(vehicle)) return "other";
  return "unknown";
}

function isLocomotiveOrPlant(vehicle) {
  const route = (vehicle.routeId || "").toUpperCase();
  const label = `${vehicle.label || ""} ${vehicle.consist || ""}`;
  if (route.startsWith("RTTA")) return true;
  if (/^(WOLL|PKLA|OTFD|GFCar)/i.test(vehicle.label || "")) return true;
  return /loc/i.test(label);
}

function isHeritage(vehicle) {
  const trip = (vehicle.tripId || "").toLowerCase();
  if (!trip.startsWith("nontimetabled.")) return false;
  if (isLocomotiveOrPlant(vehicle)) return false;
  return (vehicle.headsign || "").trim().length > 0;
}

function isOtherWorking(vehicle) {
  const trip = (vehicle.tripId || "").toLowerCase();
  return trip.startsWith("nontimetabled.") && !isHeritage(vehicle);
}

function popColour(hex) {
  const raw = String(hex || "#E6B325").replace("#", "");
  const value = Number.parseInt(raw, 16);
  if (!Number.isFinite(value) || raw.length !== 6) return "#ffd56a";
  const lift = (channel) => Math.round(channel + (255 - channel) * 0.42);
  const red = lift((value >> 16) & 255);
  const green = lift((value >> 8) & 255);
  const blue = lift(value & 255);
  return `rgb(${red}, ${green}, ${blue})`;
}

function tripTitle(vehicle) {
  const head = String(vehicle.headsign || vehicle.label || "").replace(/\s+/g, " ").trim();
  const cleaned = head
    .replace(/^\d{1,2}:\d{2}\s*(?:am|pm)?\s*/i, "")
    .replace(new RegExp(`^\\(${String(vehicle.run).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\)\\s*`), "")
    .trim();
  return cleaned || head || "Special working";
}

function colourFor(code, fallback) {
  const feature = lineFeatures.find((item) => item.properties.line === code);
  return feature ? feature.properties.color : (fallback || "#E6B325");
}

function eachCoord(geometry, visit) {
  const walk = (coords) => {
    if (!coords) return;
    if (typeof coords[0] === "number") {
      const lon = coords[0];
      const lat = coords[1];
      if (lon < 140 || lon > 154 || lat < -38 || lat > -28) return;
      visit(coords);
      return;
    }
    coords.forEach(walk);
  };
  walk(geometry && geometry.coordinates);
}

function boundsFor(predicate) {
  const bounds = new maplibregl.LngLatBounds();
  let any = false;
  for (const feature of lineFeatures) {
    if (!predicate(feature)) continue;
    eachCoord(feature.geometry, (coord) => {
      bounds.extend(coord);
      any = true;
    });
  }
  return any ? bounds : null;
}

function lineMatchesQuery(line) {
  const query = state.query.trim().toLowerCase();
  if (!query) return true;
  return line.code.toLowerCase().includes(query) || line.name.toLowerCase().includes(query) || line.group.toLowerCase().includes(query);
}

function isCoach(vehicle) {
  return (vehicle.routeId || "").toUpperCase().startsWith("4T.C");
}

function trainMatches(vehicle) {
  if (isCoach(vehicle)) return false;
  if (state.hideStale && isStale(vehicle)) return false;
  if (state.fleets.size) {
    if (!state.fleets.has(fleetOf(vehicle))) return false;
  } else {
    const onLine = vehicle.line ? state.lines.has(vehicle.line) : state.other;
    if (!onLine) return false;
  }
  const query = state.query.trim().toLowerCase();
  if (!query) return true;
  return [vehicle.run, vehicle.line, vehicle.name, vehicle.routeId, vehicle.label]
    .some((part) => String(part || "").toLowerCase().includes(query));
}

function buildCatalog(features, sourceFeatures = []) {
  const overrides = colourOverrides();
  const byCode = new Map();
  for (const feature of features) {
    const props = feature.properties;
    props.official = props.color;
    if (validColour(overrides[props.line])) props.color = overrides[props.line];
    if (!byCode.has(props.line)) {
      byCode.set(props.line, {
        code: props.line,
        name: props.name,
        group: props.group,
        color: props.color,
        official: props.official,
      });
    }
  }
  const membership = new Set(features.flatMap((feature) => feature.properties.service_ids || []));
  for (const {properties: props} of sourceFeatures) {
    if (!membership.has(props.line) || byCode.has(props.line)) continue;
    const official = features.find((feature) => feature.properties.service_ids?.includes(props.line)).properties.official;
    byCode.set(props.line, {
      code: props.line,
      group: props.group,
      name: props.name,
      official,
      color: validColour(overrides[props.line]) ? overrides[props.line] : official,
    });
  }
  return [...byCode.values()].sort((a, b) => {
    const ai = ORDER.indexOf(a.code);
    const bi = ORDER.indexOf(b.code);
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi);
  });
}

function restoreVisible() {
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(VISIBLE_KEY) || "null");
  } catch {
    saved = null;
  }
  state.lines = new Set(catalog.map((line) => line.code));
  if (Array.isArray(saved)) {
    state.lines = new Set(saved.filter((code) => catalog.some((line) => line.code === code)));
    // A saved list from before L4 existed would hide the new line.
    if (!localStorage.getItem("sydney-rail-l4") && catalog.some((line) => line.code === "L4")) {
      state.lines.add("L4");
      saveVisible();
    }
    if (!localStorage.getItem("sydney-rail-reg") && catalog.some((line) => line.code === "REG")) {
      state.lines.add("REG");
      saveVisible();
    }
    if (!localStorage.getItem("sydney-rail-fr") && catalog.some((line) => line.code === "FR")) {
      state.lines.add("FR");
      saveVisible();
    }
  }
  if (catalog.some((line) => line.code === "L4")) localStorage.setItem("sydney-rail-l4", "1");
  if (catalog.some((line) => line.code === "REG")) localStorage.setItem("sydney-rail-reg", "1");
  if (catalog.some((line) => line.code === "FR")) localStorage.setItem("sydney-rail-fr", "1");
}

function saveVisible() {
  localStorage.setItem(VISIBLE_KEY, JSON.stringify([...state.lines]));
}

function lineCounts() {
  const counts = new Map();
  for (const vehicle of state.vehicles) {
    if (!vehicle.line || (state.hideStale && isStale(vehicle))) continue;
    counts.set(vehicle.line, (counts.get(vehicle.line) || 0) + 1);
  }
  return counts;
}

function updateCounts() {
  const counts = lineCounts();
  document.querySelectorAll(".line").forEach((row) => {
    const em = row.querySelector("em");
    if (em) em.textContent = String(counts.get(row.dataset.line) || 0);
  });
}

function renderLines() {
  const query = state.query.trim().toLowerCase();
  const matched = query ? catalog.filter(lineMatchesQuery) : null;
  const dimming = !!(matched && matched.length);
  const counts = lineCounts();

  const groups = [];
  for (const name of GROUP_ORDER) {
    const lines = catalog.filter((line) => line.group === name);
    if (lines.length) groups.push([name, lines]);
  }
  const known = new Set(GROUP_ORDER);
  const extra = catalog.filter((line) => !known.has(line.group));
  if (extra.length) groups.push(["Other", extra]);

  $("lines").innerHTML = groups.map(([name, lines]) => {
    const rows = lines.map((line) => {
      const hidden = dimming && !matched.some((item) => item.code === line.code);
      const checked = state.lines.has(line.code) ? "checked" : "";
      return `<div class="line${hidden ? " dim" : ""}" data-line="${esc(line.code)}">
        <input type="checkbox" data-line="${esc(line.code)}" ${checked} aria-label="Show ${esc(line.code)}">
        <input class="swatch" type="color" value="${esc(line.color)}" data-colour="${esc(line.code)}" title="Colour for ${esc(line.code)}" aria-label="${esc(line.code)} colour">
        <button type="button" class="line-name" data-fit="${esc(line.code)}">
          <b>${esc(line.code)}</b>
          <span>${esc(line.name)}</span>
        </button>
        <em>${counts.get(line.code) || 0}</em>
      </div>`;
    }).join("");
    return `<button type="button" class="group-btn" data-group="${esc(name)}">${esc(name)}</button>${rows}`;
  }).join("");
}

function renderTrains() {
  const visible = state.vehicles.filter((vehicle) => {
    if (state.fleets.size && !state.fleets.has(fleetOf(vehicle))) return false;
    if (state.hideStale && isStale(vehicle)) return false;
    const query = state.query.trim().toLowerCase();
    if (query && ![vehicle.run, vehicle.line, vehicle.name, vehicle.routeId, vehicle.label]
      .some((part) => String(part || "").toLowerCase().includes(query))) return false;
    // Chosen groups list every matching train. Line checkboxes only
    // narrow the list when no group is selected.
    if (!state.fleets.size) {
      const onLine = vehicle.line ? state.lines.has(vehicle.line) : state.other;
      if (!onLine) return false;
    }
    return true;
  });
  const shown = visible.slice(0, 150);
  const count = $("train-count");
  count.textContent = state.hasKey ? `${visible.length}` : "";
  if (!state.hasKey) {
    $("trains").innerHTML = `<p class="empty">The coloured lines are on the map. Live trains need TFNSW_API_KEY on the server.</p>`;
    return;
  }
  if (!shown.length) {
    $("trains").innerHTML = `<p class="empty">${esc(state.message || "No trains match this view.")}</p>`;
    return;
  }
  const rows = shown.map((vehicle) => {
    const colour = colourFor(vehicle.line, vehicle.color);
    const selected = vehicle.id === state.selectedId ? " selected" : "";
    const when = esc(ago(vehicle.timestamp));
    if (!vehicle.line) {
      return `<button type="button" class="train plain${selected}" data-id="${esc(vehicle.id)}">
        <i class="badge run">${esc(vehicle.run)}</i>
        <span>${esc(tripTitle(vehicle))}</span>
        <small>${when}</small>
      </button>`;
    }
    return `<button type="button" class="train${selected}" data-id="${esc(vehicle.id)}">
      <i class="badge" style="background:${esc(colour)}">${esc(vehicle.line)}</i>
      <b>${esc(vehicle.run)}</b>
      <span>${esc(vehicle.line)} ${esc(vehicle.name)}</span>
      <small>${when}</small>
    </button>`;
  }).join("");
  const more = visible.length > shown.length
    ? `<p class="more">Showing ${shown.length} of ${visible.length}. Search to narrow the list.</p>`
    : "";
  $("trains").innerHTML = rows + more;
}

function setStatus() {
  const button = $("status");
  button.className = "status";
  if (!state.hasKey) {
    button.textContent = "Map only";
    button.classList.add("wait");
    return;
  }
  if (state.feedErrors.length && !state.vehicles.length) {
    button.textContent = "Feed problem";
    button.classList.add("bad");
    return;
  }
  button.textContent = `Live Â· ${state.vehicles.length}`;
  button.classList.add("live");
}

function setBanner() {
  const banner = $("banner");
  const parts = [];
  if (state.message && state.hasKey && !state.vehicles.length) parts.push(state.message);
  if (state.feedErrors.length) parts.push(state.feedErrors.join(" Â· "));
  banner.hidden = parts.length === 0;
  banner.textContent = parts.join(" ");
}

function spreadTownHallTunnels(feature) {
  const p = feature.properties;
  // Separate the rendered tunnel bands from each other and from the George
  // Street tram rails. The surveyed alignment remains in the source file.
  const shift = {T2: -10, T8: -10, T1: -5, T9: -5, T4: 6}[p.line];
  const points = feature.geometry.coordinates;
  const south = -33.878, north = -33.868;
  const nearTownHall = ([lon, lat]) => lon >= 151.204 && lon <= 151.211 && lat >= south && lat <= north;
  if (!shift || p.rail_tunnel !== "yes" || feature.geometry.type !== "LineString" ||
      !points.some(nearTownHall)) return feature;

  const displaced = [];
  const move = ([lon, lat]) => {
    if (!nearTownHall([lon, lat])) return [lon, lat];
    const progress = Math.min(1, (lat - south) / 0.0025, (north - lat) / 0.0025);
    return [lon + shift * (1 - Math.cos(Math.PI * progress)) / (2 * 92500), lat];
  };
  displaced.push(move(points[0]));
  for (let i = 1; i < points.length; i++) {
    const [x, y] = points[i - 1];
    const [lon, lat] = points[i];
    const touchesBand = Math.max(y, lat) >= south && Math.min(y, lat) <= north;
    const count = touchesBand ? Math.max(1, Math.ceil(Math.hypot((lon - x) * 92500, (lat - y) * 110900) / 12)) : 1;
    for (let j = 1; j <= count; j++) {
      const t = j / count;
      displaced.push(move([x + t * (lon - x), y + t * (lat - y)]));
    }
  }
  return {...feature, geometry: {...feature.geometry, coordinates: displaced}};
}

function smoothServiceJoins(features) {
  const junctions = new Map();
  const ramps = new Map();
  const vector = ([x, y], [lon, lat]) =>
    [(lon - x) * 111320 * Math.cos(y * Math.PI / 180), (lat - y) * 110900];
  const length = (a, b) => Math.hypot(...vector(a, b));
  for (const feature of features) {
    const {properties, geometry} = feature;
    if (geometry.type !== "LineString" || geometry.coordinates.length < 2 || !Number.isFinite(properties.slot)) continue;
    const coords = geometry.coordinates;
    for (const end of [0, 1]) {
      const index = end ? coords.length - 1 : 0;
      const origin = coords[index];
      const adjacent = coords[index + (end ? -1 : 1)];
      const direction = vector(origin, adjacent);
      const distance = Math.hypot(...direction);
      if (!distance) continue;
      const key = JSON.stringify([properties.color, Boolean(properties.loop), origin]);
      if (!junctions.has(key)) junctions.set(key, []);
      junctions.get(key).push({feature, end, direction: direction.map(axis => axis / distance),
        signedSlot: properties.slot * (end ? -1 : 1)});
    }
  }
  const dot = (a, b) => a.direction[0] * b.direction[0] + a.direction[1] * b.direction[1];
  const services = item => item.feature.properties.service_ids || [item.feature.properties.line];
  const routes = item => item.feature.properties.route_ids || [];
  const shares = (a, b, values) => values(a).some(value => values(b).includes(value));
  const connect = (item, signed) => {
    if (!ramps.has(item.feature)) ramps.set(item.feature, []);
    ramps.get(item.feature)[item.end] = signed * (item.end ? -1 : 1);
  };
  for (const junction of junctions.values()) {
    if (junction.length === 2) {
      const [a, b] = junction;
      if (a.feature === b.feature || dot(a, b) > -0.9 || !shares(a, b, services)
          || Math.abs(a.signedSlot + b.signedSlot) < 0.24) continue;
      const target = (a.signedSlot - b.signedSlot) / 2;
      connect(a, target);
      connect(b, -target);
      continue;
    }
    // Keep the established trunk in place when another route diverges from it.
    const trunks = junction.flatMap((a, i) => junction.slice(i + 1)
      .filter(b => a.feature !== b.feature && dot(a, b) <= -0.9
        && Math.abs(a.signedSlot + b.signedSlot) < 0.01 && shares(a, b, routes))
      .map(b => [a, b]));
    if (trunks.length !== 1) continue;
    const [a, b] = trunks[0];
    for (const branch of junction) {
      if (branch === a || branch === b) continue;
      const matches = [a, b].filter(trunk => dot(trunk, branch) <= -0.9
        && shares(trunk, branch, routes)
        && Math.abs(trunk.signedSlot + branch.signedSlot) >= 0.24);
      if (matches.length === 1) connect(branch, -matches[0].signedSlot);
    }
  }
  return features.flatMap(feature => {
    const ramp = ramps.get(feature);
    if (!ramp) return [feature];
    const coords = feature.geometry.coordinates;
    const slot = feature.properties.slot;
    const distances = [0];
    for (let i = 1; i < coords.length; i++) distances.push(distances[i - 1] + length(coords[i - 1], coords[i]));
    const total = distances[distances.length - 1];
    const transition = Math.min(42, total / 2);
    if (!transition) return [feature];
    const breaks = [...distances];
    for (let i = 1; i <= 12; i++) {
      if (ramp[0] !== undefined) breaks.push(transition * i / 12);
      if (ramp[1] !== undefined) breaks.push(total - transition * i / 12);
    }
    const cuts = [...new Set(breaks)].sort((a, b) => a - b);
    let segment = 1;
    const pieces = [];
    let points = [coords[0]];
    let previous;
    for (let i = 1; i < cuts.length; i++) {
      const end = cuts[i];
      const middle = (cuts[i - 1] + end) / 2;
      const startRamp = ramp[0] !== undefined && middle < transition;
      const endRamp = ramp[1] !== undefined && total - middle < transition;
      const distance = startRamp ? middle : total - middle;
      const phase = Math.min(1, distance / transition);
      const from = startRamp ? ramp[0] : endRamp ? ramp[1] : slot;
      const current = Math.round(32 * (from + (slot - from) * (1 - Math.cos(Math.PI * phase)) / 2)) / 32;
      if (previous !== undefined && current !== previous) {
        pieces.push({...feature, properties: {...feature.properties, slot: previous},
          geometry: {...feature.geometry, coordinates: points}});
        points = [points[points.length - 1]];
      }
      while (distances[segment] < end) segment++;
      const fromCoord = coords[segment - 1];
      const toCoord = coords[segment];
      const width = distances[segment] - distances[segment - 1];
      const t = width ? (end - distances[segment - 1]) / width : 1;
      points.push(end === distances[segment] ? toCoord :
        fromCoord.map((value, axis) => value + (toCoord[axis] - value) * t));
      previous = current;
    }
    pieces.push({...feature, properties: {...feature.properties, slot: previous},
      geometry: {...feature.geometry, coordinates: points}});
    return pieces;
  });
}

function offsetExpr() {
  // Centre-to-centre gap stays just wider than the stroke, at every zoom.
  return [
    "interpolate", ["linear"], ["zoom"],
    8, ["*", ["to-number", ["get", "slot"], 0], 1.8],
    10, ["*", ["to-number", ["get", "slot"], 0], 2.2],
    12, ["*", ["to-number", ["get", "slot"], 0], 2.8],
    14, ["*", ["to-number", ["get", "slot"], 0], 3.6],
    16, ["*", ["to-number", ["get", "slot"], 0], 4.4],
    18, ["*", ["to-number", ["get", "slot"], 0], 5.2],
  ];
}

function hasService(code) {
  return ["case", ["has", "service_ids"],
    ["in", "," + code + ",", ["concat", ",", ["to-string", ["get", "routes"]], ","]],
    ["==", ["get", "line"], code],
  ];
}

function includesService(codes) {
  return codes.length ? ["any", ...codes.map(hasService)] : ["==", ["get", "line"], ""];
}

function lineFilter() {
  const visible = [...state.lines];
  return ["all", includesService(visible),
    ["any", ["has", "service_ids"],
      ["!", ["in", ["coalesce", ["get", "cover"], ""], ["literal", visible]]],
    ],
  ];
}

function serviceColour() {
  const preferred = catalog.filter(({code}) => state.lines.has(code));
  if (!preferred.length) return ["get", "color"];
  return ["case", ["==", ["get", "shared_gold"], true], "#F99D1C",
    ...preferred.flatMap(({code, color}) => [hasService(code), color]), ["get", "color"]];
}

function lineOpacity() {
  const groups = [...state.fleets].map((id) => FLEET_GROUPS[id]).filter(Boolean);
  if (groups.length) {
    return ["case", ["in", ["get", "group"], ["literal", groups]], 1, 0.12];
  }
  const query = state.query.trim().toLowerCase();
  if (!query) return 1;
  const matched = catalog.filter(lineMatchesQuery).map((line) => line.code);
  if (!matched.length) return 0.94;
  return ["case", includesService(matched), 1, 0.14];
}

function labelFont() {
  const layers = (map.getStyle() && map.getStyle().layers) || [];
  for (const layer of layers) {
    const font = layer.layout && layer.layout["text-font"];
    if (Array.isArray(font) && typeof font[0] === "string") return font;
  }
  return ["Noto Sans Regular"];
}

function ensureTrainArrow() {
  if (map.hasImage("train-arrow")) return;
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const cx = size / 2;
  ctx.beginPath();
  ctx.moveTo(cx, 1);
  ctx.lineTo(cx + 9, 18);
  ctx.lineTo(cx - 9, 18);
  ctx.closePath();
  ctx.lineJoin = "round";
  ctx.lineWidth = 4;
  ctx.strokeStyle = "#10161c";
  ctx.stroke();
  ctx.fillStyle = "#ffffff";
  ctx.fill();
  map.addImage("train-arrow", ctx.getImageData(0, 0, size, size), { pixelRatio: 2 });
}

function emptyCollection() {
  return { type: "FeatureCollection", features: [] };
}

const lastPlace = new Map();

function bearingBetween(lon1, lat1, lon2, lat2) {
  const start = lat1 * Math.PI / 180;
  const end = lat2 * Math.PI / 180;
  const turn = (lon2 - lon1) * Math.PI / 180;
  const y = Math.sin(turn) * Math.cos(end);
  const x = Math.cos(start) * Math.sin(end) - Math.sin(start) * Math.cos(end) * Math.cos(turn);
  return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
}

function metersBetween(lon1, lat1, lon2, lat2) {
  const dx = (lon2 - lon1) * 93000;
  const dy = (lat2 - lat1) * 111000;
  return Math.hypot(dx, dy);
}

function segmentDistance2(lon, lat, start, end) {
  const ax = (start[0] - lon) * 93000;
  const ay = (start[1] - lat) * 111000;
  const bx = (end[0] - lon) * 93000;
  const by = (end[1] - lat) * 111000;
  const dx = bx - ax;
  const dy = by - ay;
  const length2 = dx * dx + dy * dy;
  if (length2 <= 1) return ax * ax + ay * ay;
  let along = -(ax * dx + ay * dy) / length2;
  if (along < 0) along = 0;
  else if (along > 1) along = 1;
  const px = ax + dx * along;
  const py = ay + dy * along;
  return px * px + py * py;
}

function lineRings(feature) {
  const geometry = feature.geometry;
  if (!geometry) return [];
  if (geometry.type === "LineString") return [geometry.coordinates];
  if (geometry.type === "MultiLineString") return geometry.coordinates;
  return [];
}

function bearingAlongLine(line, lon, lat, aimLon, aimLat) {
  if (!line) return null;
  let best = null;
  let bestDistance = 250 * 250;
  for (const feature of lineFeatures) {
    if (feature.properties.line !== line) continue;
    for (const ring of lineRings(feature)) {
      for (let index = 1; index < ring.length; index++) {
        const distance = segmentDistance2(lon, lat, ring[index - 1], ring[index]);
        if (distance < bestDistance) {
          bestDistance = distance;
          best = [ring[index - 1], ring[index]];
        }
      }
    }
  }
  if (!best) return null;
  const forward = bearingBetween(best[0][0], best[0][1], best[1][0], best[1][1]);
  const target = bearingBetween(lon, lat, aimLon, aimLat);
  const gap = Math.abs(((forward - target + 540) % 360) - 180);
  return gap > 90 ? (forward + 180) % 360 : forward;
}

function directionFromAim(vehicle) {
  const aim = vehicle.aim;
  if (!aim || aim.length < 2) return null;
  const along = bearingAlongLine(vehicle.line, vehicle.lon, vehicle.lat, aim[0], aim[1]);
  const bearing = along == null
    ? bearingBetween(vehicle.lon, vehicle.lat, aim[0], aim[1])
    : along;
  return Math.round(bearing);
}

function applyDirection(vehicles) {
  for (const vehicle of vehicles) {
    let bearing = vehicle.bearing;
    if (bearing == null) bearing = directionFromAim(vehicle);
    if (bearing == null) {
      const prior = lastPlace.get(vehicle.id);
      if (prior) {
        const moved = metersBetween(prior.lon, prior.lat, vehicle.lon, vehicle.lat);
        if (moved > 80 && moved < 5000) {
          bearing = Math.round(bearingBetween(prior.lon, prior.lat, vehicle.lon, vehicle.lat));
        } else if (moved <= 80 && prior.bearing != null) {
          bearing = prior.bearing;
        }
      }
    }
    vehicle.bearing = bearing;
    lastPlace.set(vehicle.id, {
      lon: vehicle.lon,
      lat: vehicle.lat,
      bearing: bearing == null ? null : bearing,
    });
  }
}

function trainCollection() {
  return {
    type: "FeatureCollection",
    features: state.vehicles.filter(trainMatches).map((vehicle) => ({
      type: "Feature",
      properties: {
        id: vehicle.id,
        run: vehicle.run,
        line: vehicle.line,
        name: vehicle.name,
        routeId: vehicle.routeId || "",
        label: vehicle.label || "",
        color: colourFor(vehicle.line, vehicle.color),
        scheduled: vehicle.line ? 1 : 0,
        fleet: fleetOf(vehicle),
        bearing: vehicle.bearing == null ? -1 : vehicle.bearing,
        timestamp: vehicle.timestamp || 0,
        stale: isStale(vehicle) ? 1 : 0,
      },
      geometry: { type: "Point", coordinates: [vehicle.lon, vehicle.lat] },
    })),
  };
}

function onLightMap() {
  return state.basemap !== "dark";
}

function clock(unix) {
  if (!unix) return "â€”";
  return new Date(unix * 1000).toLocaleTimeString("en-AU", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "Australia/Sydney",
  });
}

function seenAt(unix) {
  if (!unix) return "â€”";
  return new Date(unix * 1000).toLocaleString("en-AU", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour12: false,
    timeZone: "Australia/Sydney",
  });
}

function delayLabel(seconds) {
  if (seconds == null || Math.abs(seconds) < 45) return "";
  const minutes = Math.round(seconds / 60);
  if (!minutes) return "";
  return minutes > 0 ? `+${minutes} min` : `${minutes} min`;
}

function fillFacts(vehicle) {
  $("fact-head").textContent = tripTitle(vehicle);
  $("fact-run").textContent = vehicle.run || "â€”";
  $("fact-run").style.color = popColour(colourFor(vehicle.line, vehicle.color));
  $("fact-train").textContent = vehicle.train || "â€”";
  const consist = vehicle.consist || "";
  $("fact-consist").textContent = consist.includes(".")
    ? consist.split(".").join(" Â· ")
    : (consist || "â€”");
  $("fact-cars").textContent = vehicle.cars ? `${vehicle.cars} cars` : "â€”";
  const route = vehicle.line
    ? [vehicle.line, vehicle.routeId].filter(Boolean).join(" Â· ")
    : (vehicle.name || vehicle.routeId || "â€”");
  $("fact-route").textContent = route;
  $("fact-position").textContent = `${Number(vehicle.lat).toFixed(5)}, ${Number(vehicle.lon).toFixed(5)}`;
  const bearing = vehicle.bearing == null ? "â€”" : `${Math.round(vehicle.bearing)}Â°`;
  const speed = vehicle.speed == null ? "" : `${vehicle.speed} km/h`;
  $("fact-move").textContent = speed ? `${bearing} / ${speed}` : bearing;
  $("fact-seen").textContent = seenAt(vehicle.timestamp);
}

function sydneyMinutes() {
  const parts = new Intl.DateTimeFormat("en-AU", {
    timeZone: "Australia/Sydney",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(new Date());
  const hour = Number(parts.find((part) => part.type === "hour").value) % 24;
  const minute = Number(parts.find((part) => part.type === "minute").value);
  return hour * 60 + minute;
}

function stopMinutes(stop) {
  if (stop.time) {
    const parts = new Intl.DateTimeFormat("en-AU", {
      timeZone: "Australia/Sydney",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(new Date(stop.time * 1000));
    const hour = Number(parts.find((part) => part.type === "hour").value) % 24;
    const minute = Number(parts.find((part) => part.type === "minute").value);
    return hour * 60 + minute;
  }
  if (!stop.clock || !stop.clock.includes(":")) return null;
  const [hour, minute] = stop.clock.split(":");
  return (Number(hour) % 24) * 60 + Number(minute);
}

function renderTimetable(stops, indexing) {
  const list = $("timetable");
  if (!stops.length) {
    list.innerHTML = `<li class="muted">${indexing ? "Timetable is still downloading." : "No timetable for this working."}</li>`;
    return;
  }
  const now = sydneyMinutes();
  let nextMarked = false;
  list.innerHTML = stops.map((stop) => {
    let minutes = stopMinutes(stop);
    if (minutes != null && minutes < now - 180) minutes += 24 * 60;
    const upcoming = !nextMarked && minutes != null && minutes >= now - 1;
    if (upcoming) nextMarked = true;
    const late = delayLabel(stop.delay);
    const when = stop.clock || clock(stop.time);
    return `<li class="${upcoming ? "next" : ""}">
      <b>${esc(when)}</b>
      <span>${esc(stop.name || "Stop")}</span>
      <span class="delay">${esc(late)}</span>
    </li>`;
  }).join("");
  const next = list.querySelector(".next");
  if (next) next.scrollIntoView({ block: "nearest" });
}

async function loadTimetable(vehicle) {
  const list = $("timetable");
  if (!vehicle.tripId) {
    $("fact-near").textContent = "â€”";
    list.innerHTML = `<li class="muted">No timetable for this working.</li>`;
    return;
  }
  list.innerHTML = `<li class="muted">Loading timetableâ€¦</li>`;
  try {
    const params = new URLSearchParams({
      trip: vehicle.tripId,
      lat: String(vehicle.lat),
      lon: String(vehicle.lon),
    });
    const response = await fetch(`/api/trip?${params}`, { cache: "no-store" });
    const payload = await response.json();
    if (state.selectedId !== vehicle.id) return;
    $("fact-near").textContent = payload.near || "â€”";
    renderTimetable(payload.stops || [], payload.indexing);
  } catch {
    if (state.selectedId !== vehicle.id) return;
    list.innerHTML = `<li class="muted">The timetable did not load.</li>`;
  }
}

function showDetail(vehicle) {
  $("detail").hidden = false;
  $("fact-near").textContent = "â€”";
  fillFacts(vehicle);
  loadTimetable(vehicle);
  if (mapReady) map.resize();
}

function closeDetail() {
  state.selectedId = null;
  $("detail").hidden = true;
  if (popup) popup.remove();
  renderTrains();
  applyMap();
  if (mapReady) map.resize();
}

function shownOpacity(sharp) {
  if (!state.fleets.size) return sharp;
  return ["case", ["in", ["get", "fleet"], ["literal", [...state.fleets]]], sharp, 0.14];
}

function fleetLabel() {
  if (!state.fleets.size) return "All trains";
  return FLEET_NAMES.filter(([id]) => state.fleets.has(id)).map(([, name]) => name).join(", ");
}

function syncFleetMenu() {
  for (const box of document.querySelectorAll("#fleet-options input")) {
    box.checked = state.fleets.has(box.value);
  }
  $("fleet-label").textContent = fleetLabel();
}

function applyMap() {
  if (!mapReady) return;
  const filter = lineFilter();
  const opacity = lineOpacity();
  const offset = offsetExpr();
  const solid = ["all", filter, ["!=", ["get", "dash"], 1]];
  const dashed = ["all", filter, ["==", ["get", "dash"], 1]];
  for (const id of ["lines-casing", "lines-color", "lines-dash"]) {
    if (!map.getLayer(id)) return;
    map.setFilter(id, id === "lines-dash" ? dashed : solid);
    map.setPaintProperty(id, "line-opacity", id === "lines-casing" ? ["*", 0.28, opacity] : opacity);
    map.setPaintProperty(id, "line-offset", offset);
    if (id !== "lines-casing") map.setPaintProperty(id, "line-color", serviceColour());
  }
  const data = trainCollection();
  if (map.getSource("trains")) map.getSource("trains").setData(data);
  const light = onLightMap();
  if (map.getLayer("trains-dot")) {
    map.setPaintProperty("trains-dot", "circle-stroke-color", [
      "case",
      ["==", ["get", "scheduled"], 1], "#ffffff",
      light ? "#ffffff" : "#d5dde4",
    ]);
    map.setPaintProperty("trains-dot", "circle-stroke-width", [
      "case",
      ["==", ["get", "id"], state.selectedId || ""],
      3,
      1.5,
    ]);
    map.setPaintProperty("trains-dot", "circle-opacity", shownOpacity(
      ["case", ["==", ["get", "stale"], 1], 0.45, 1],
    ));
    map.setPaintProperty("trains-dot", "circle-stroke-opacity", shownOpacity(1));
  }
  if (map.getLayer("trains-arrow")) {
    map.setPaintProperty("trains-arrow", "icon-opacity", shownOpacity(
      ["case", ["==", ["get", "stale"], 1], 0.45, 1],
    ));
  }
  for (const id of ["trains-code", "trains-run"]) {
    if (!map.getLayer(id)) continue;
    map.setPaintProperty(id, "text-opacity", shownOpacity(1));
  }
  if (map.getLayer("trains-label")) {
    map.setPaintProperty("trains-label", "text-color", light ? "#1c2430" : "#f4f7fb");
    map.setPaintProperty("trains-label", "text-halo-color", light ? "#ffffff" : "#10161c");
    map.setPaintProperty("trains-label", "text-opacity", shownOpacity(1));
  }
}

function overlayLabelId() {
  const layers = map.getStyle().layers || [];
  let index = layers.length;
  while (index > 0 && layers[index - 1].type === "symbol") index -= 1;
  return layers[index]?.id;
}

function hideBasemapRail() {
  // Keep yards, sidings and uncovered track visible, without a second black railway.
  for (const layer of map.getStyle().layers || []) {
    if (layer.type !== "line" || !/rail/.test(layer.id)) continue;
    if (layer.id.endsWith("_rail_hatching")) {
      map.setLayoutProperty(layer.id, "visibility", "none");
      continue;
    }
    try {
      map.setPaintProperty(layer.id, "line-color", "#94a3b8");
      map.setPaintProperty(layer.id, "line-opacity", 0.35);
    } catch (error) {
      map.setLayoutProperty(layer.id, "visibility", "none");
    }
  }
}

function addLayers() {
  if (map.getSource("lines")) return;
  hideBasemapRail();
  const before = overlayLabelId();
  if (infrastructure.length) {
    map.addSource("infrastructure", {
      type: "geojson",
      data: { type: "FeatureCollection", features: infrastructure },
    });
    map.addLayer({
      id: "infrastructure",
      type: "line",
      source: "infrastructure",
      paint: {
        "line-color": "#64748b",
        "line-width": 2,
        "line-dasharray": [1, 1],
        "line-opacity": 0.9,
      },
    }, before);
  }
  map.addSource("lines", {
    type: "geojson",
    data: { type: "FeatureCollection", features: lineFeatures },
  });
  map.addSource("trains", { type: "geojson", data: emptyCollection() });

  const layout = {
    "line-cap": "round",
    "line-join": "round",
    "line-sort-key": [
      "case",
      ["==", ["get", "line"], "T7"], 4,
      ["==", ["get", "line"], "T1"], 3,
      ["==", ["get", "group"], "Intercity"], 1,
      ["==", ["get", "line"], "FR"], 0,
      2,
    ],
  };
  map.addLayer({
    id: "lines-casing",
    type: "line",
    source: "lines",
    layout,
    paint: {
      "line-color": "#070b10",
      "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1.8, 12, 2.7, 16, 3.9, 18, 4.6],
      "line-opacity": 0.8,
      "line-offset": offsetExpr(),
    },
  }, before);
  map.addLayer({
    id: "lines-color",
    type: "line",
    source: "lines",
    layout,
    paint: {
      "line-color": ["get", "color"],
      "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1.6, 12, 2.4, 16, 3.4, 18, 4.0],
      "line-opacity": 1,
      "line-offset": offsetExpr(),
    },
  }, before);
  map.addLayer({
    id: "lines-dash",
    type: "line",
    source: "lines",
    filter: ["==", ["get", "dash"], 1],
    layout,
    paint: {
      "line-color": ["get", "color"],
      "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1.6, 12, 2.4, 16, 3.4, 18, 4.0],
      "line-opacity": 1,
      "line-offset": offsetExpr(),
      "line-dasharray": [2, 1.6],
    },
  }, before);

  // Road names following a line can cover a whole rail stroke on bridges.
  // Keep point labels, including stations, above the service overlay.
  for (const layer of map.getStyle().layers) {
    const placement = layer.layout?.["symbol-placement"];
    if (layer.type === "symbol" && (placement === "line" || placement === "line-center")) {
      map.moveLayer(layer.id, "lines-casing");
    }
  }

  ensureTrainArrow();
  map.addLayer({
    id: "trains-dot",
    type: "circle",
    source: "trains",
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 8, 12, 11, 15, 13],
      "circle-color": ["case", ["==", ["get", "scheduled"], 1], ["get", "color"], "#161616"],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 1.5,
      "circle-opacity": ["case", ["==", ["get", "stale"], 1], 0.45, 1],
    },
  });
  map.addLayer({
    id: "trains-arrow",
    type: "symbol",
    source: "trains",
    filter: [">=", ["number", ["get", "bearing"], -1], 0],
    layout: {
      "icon-image": "train-arrow",
      "icon-size": ["interpolate", ["linear"], ["zoom"], 9, 0.85, 12, 1.05, 15, 1.2],
      "icon-rotate": ["number", ["get", "bearing"], 0],
      "icon-rotation-alignment": "map",
      "icon-pitch-alignment": "map",
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
    },
    paint: {
      "icon-opacity": ["case", ["==", ["get", "stale"], 1], 0.45, 1],
    },
  });
  map.addLayer({
    id: "trains-code",
    type: "symbol",
    source: "trains",
    minzoom: 5,
    layout: {
      "text-field": ["case", ["==", ["get", "scheduled"], 1], ["get", "line"], ""],
      "text-font": labelFont(),
      "text-size": ["interpolate", ["linear"], ["zoom"], 10, 8, 13, 11],
      "text-anchor": "center",
      "text-allow-overlap": true,
      "text-ignore-placement": true,
    },
    paint: {
      "text-color": "#ffffff",
    },
  });
  map.addLayer({
    id: "trains-run",
    type: "symbol",
    source: "trains",
    minzoom: 12,
    filter: ["!=", ["get", "scheduled"], 1],
    layout: {
      "text-field": ["get", "run"],
      "text-font": labelFont(),
      "text-size": ["interpolate", ["linear"], ["zoom"], 12, 7, 15, 8.5],
      "text-letter-spacing": -0.04,
      "text-anchor": "center",
      "text-max-width": 6,
      "text-allow-overlap": true,
      "text-ignore-placement": true,
    },
    paint: {
      "text-color": "#ffffff",
    },
  });
  map.addLayer({
    id: "trains-label",
    type: "symbol",
    source: "trains",
    minzoom: 13,
    filter: ["==", ["get", "scheduled"], 1],
    layout: {
      "text-field": ["get", "run"],
      "text-font": labelFont(),
      "text-size": 11,
      "text-offset": [0, 1.15],
      "text-anchor": "top",
      "text-allow-overlap": false,
    },
    paint: {
      "text-color": "#f4f7fb",
      "text-halo-color": "#10161c",
      "text-halo-width": 1.2,
    },
  });
  applyMap();
  bindMapEvents();
}

function vehicleFromFeature(feature) {
  return state.vehicles.find((item) => item.id === feature.properties.id);
}

function showTrainPopup(feature, lngLat) {
  const vehicle = vehicleFromFeature(feature) || {
    run: feature.properties.run,
    line: feature.properties.line,
    name: feature.properties.name,
    routeId: feature.properties.routeId,
    label: feature.properties.label,
    timestamp: feature.properties.timestamp,
    color: feature.properties.color,
  };
  const colour = colourFor(vehicle.line, vehicle.color);
  const title = vehicle.line ? `${vehicle.line} ${vehicle.name}` : tripTitle(vehicle);
  popup.setLngLat(lngLat).setHTML(
    `<div class="pop">
      <div class="pop-run" style="color:${esc(colour)}">${esc(vehicle.run)}</div>
      <div>${esc(title)}</div>
      <div class="muted">${esc(vehicle.train || vehicle.routeId || "no route id")}</div>
      <div class="muted">${esc(ago(vehicle.timestamp))}</div>
    </div>`
  ).addTo(map);
}

function bindMapEvents() {
  if (eventsBound) return;
  eventsBound = true;
  const trainLayers = ["trains-dot", "trains-arrow", "trains-code", "trains-run", "trains-label"];
  map.on("click", (event) => {
    const present = trainLayers.filter((id) => map.getLayer(id));
    const hits = present.length
      ? map.queryRenderedFeatures(event.point, { layers: present })
      : [];
    if (hits.length) {
      const vehicle = vehicleFromFeature(hits[0]);
      if (vehicle) {
        state.selectedId = vehicle.id;
        renderTrains();
        showDetail(vehicle);
        applyMap();
      }
      return;
    }
    if (state.selectedId) closeDetail();
    const lineLayers = ["lines-dash", "lines-color"].filter((id) => map.getLayer(id));
    if (!lineLayers.length) return;
    const lines = map.queryRenderedFeatures(event.point, { layers: lineLayers });
    if (!lines.length) return;
    const props = lines[0].properties;
    const diag = new URLSearchParams(location.search).has("diag");
    const detail = diag
      ? `<div class="muted">Corridor ${esc(props.corridor)} Â· lane ${esc(props.lane)} of ${esc(props.lanes)} Â· ${esc(props.match || "")}</div>
         <div class="muted">${esc(props.routes || "")}</div>`
      : "";
    popup.setLngLat(event.lngLat).setHTML(
      `<div class="pop">
        <div class="pop-run" style="color:${esc(props.color)}">${esc(props.service_ids ? props.routes.replaceAll(",", " / ") : props.line)}</div>
        <div>${esc(props.name)}</div>
        <div class="muted">${esc(props.variant || "")}</div>
        ${detail}
      </div>`
    ).addTo(map);
  });
  map.on("mousemove", (event) => {
    const present = ["lines-dash", "lines-color", "trains-dot", "trains-arrow", "trains-code", "trains-run", "trains-label"].filter((id) => map.getLayer(id));
    const hits = present.length ? map.queryRenderedFeatures(event.point, { layers: present }) : [];
    map.getCanvas().style.cursor = hits.length ? "pointer" : "";
  });
}

function fit(bounds, maxZoom) {
  if (!bounds || !mapReady) return;
  const size = Math.min(map.getCanvas().clientWidth, map.getCanvas().clientHeight);
  const padding = Math.max(12, Math.min(48, Math.round(size * 0.08)));
  map.fitBounds(bounds, { padding, maxZoom, duration: 700 });
}

function guardNumericComparisons(expression) {
  if (!Array.isArray(expression)) return expression;
  const [operator, value, limit] = expression;
  if (["<", "<=", ">", ">="].includes(operator) && value?.[0] === "get" && typeof limit === "number") {
    return [operator, ["number", value, operator.startsWith("<") ? Number.MAX_SAFE_INTEGER : -Number.MAX_SAFE_INTEGER], limit];
  }
  if (["all", "any"].includes(operator)) {
    return [operator, ...expression.slice(1).map(guardNumericComparisons)];
  }
  return expression;
}

function prepareBasemap(_previous, style) {
  // OpenFreeMap tiles can omit numeric fields used by its style expressions.
  const layers = style.layers.map((layer) => {
    const filter = guardNumericComparisons(layer.filter);
    const updated = filter === layer.filter ? layer : {...layer, filter};
    if (layer.type !== "fill-extrusion") return updated;
    const paint = {...layer.paint};
    for (const key of ["fill-extrusion-base", "fill-extrusion-height"]) {
      if (paint[key]?.[0] === "get") paint[key] = ["number", paint[key], 0];
    }
    return {...updated, paint};
  });
  return {...style, layers};
}

function initMap() {
  map = new maplibregl.Map({
    container: "map",
    center: [151.05, -33.87],
    zoom: 10,
    hash: true,
    attributionControl: true,
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  popup = new maplibregl.Popup({ closeButton: true, maxWidth: "260px" });
  map.on("load", () => {
    mapReady = true;
    addLayers();
    const sydney = boundsFor((feature) => feature.properties.group === "Sydney Trains" || feature.properties.group === "Metro");
    if (!location.hash) fit(sydney, 11);
  });
  map.on("error", (event) => {
    const message = event && event.error ? event.error.message : "";
    if (message) console.warn(message);
  });
  map.setStyle(STYLES[state.basemap], {diff: false, transformStyle: prepareBasemap});
}

function setBasemap(name) {
  state.basemap = name;
  savePrefs();
  if (!mapReady) return;
  map.setStyle(STYLES[name], {diff: false, transformStyle: prepareBasemap});
  map.once("style.load", () => {
    addLayers();
  });
}

function focusTrain(vehicle) {
  state.selectedId = vehicle.id;
  renderTrains();
  showDetail(vehicle);
  applyMap();
  if (!mapReady) return;
  map.flyTo({ center: [vehicle.lon, vehicle.lat], zoom: Math.max(map.getZoom(), 13), duration: 700 });
}

async function poll() {
  try {
    const response = await fetch("/api/vehicles", { cache: "no-store" });
    const payload = await response.json();
    state.hasKey = !!payload.hasKey;
    state.vehicles = (payload.vehicles || []).filter((vehicle) => !isCoach(vehicle));
    applyDirection(state.vehicles);
    state.message = payload.message || "";
    state.feedErrors = payload.feedErrors || [];
    state.fetchedAt = payload.fetchedAt;
  } catch {
    state.message = "The map server did not respond.";
    state.feedErrors = [];
  }
  setStatus();
  setBanner();
  updateCounts();
  renderTrains();
  const selected = state.vehicles.find((item) => item.id === state.selectedId);
  if (state.selectedId && !selected) closeDetail();
  else if (selected && !$("detail").hidden) fillFacts(selected);
  applyMap();
}

function setColour(code, colour) {
  if (!validColour(colour)) return;
  for (const feature of lineFeatures) {
    if (feature.properties.line === code) feature.properties.color = colour;
  }
  const line = catalog.find((item) => item.code === code);
  if (line) line.color = colour;
  const overrides = colourOverrides();
  overrides[code] = colour;
  localStorage.setItem(COLOUR_KEY, JSON.stringify(overrides));
  if (mapReady && map.getSource("lines")) {
    map.getSource("lines").setData({ type: "FeatureCollection", features: lineFeatures });
  }
  applyMap();
  renderTrains();
}

function resetColours() {
  localStorage.removeItem(COLOUR_KEY);
  for (const feature of lineFeatures) feature.properties.color = feature.properties.official;
  for (const line of catalog) line.color = line.official;
  if (mapReady && map.getSource("lines")) {
    map.getSource("lines").setData({ type: "FeatureCollection", features: lineFeatures });
  }
  renderLines();
  applyMap();
  renderTrains();
}

function wire() {
  $("show-other").checked = state.other;
  $("hide-stale").checked = state.hideStale;
  $("basemap").value = state.basemap;
  syncFleetMenu();

  $("search").addEventListener("input", (event) => {
    state.query = event.target.value;
    renderLines();
    renderTrains();
    applyMap();
  });
  $("view-sydney").addEventListener("click", () => {
    fit(boundsFor((feature) => feature.properties.group === "Sydney Trains" || feature.properties.group === "Metro"), 11);
  });
  $("view-network").addEventListener("click", () => {
    fit(boundsFor(() => true), 8);
  });
  $("basemap").addEventListener("change", (event) => setBasemap(event.target.value));
  $("fleet-options").addEventListener("change", (event) => {
    const box = event.target;
    if (!box || box.type !== "checkbox" || !FLEET_IDS.has(box.value)) return;
    if (box.checked) state.fleets.add(box.value);
    else state.fleets.delete(box.value);
    $("fleet-label").textContent = fleetLabel();
    savePrefs();
    if (box.checked && box.value === "regional") {
      state.lines.add("REG");
      saveVisible();
      renderLines();
      fit(boundsFor((feature) => feature.properties.group === "Regional"), 6);
    }
    renderTrains();
    applyMap();
  });
  document.addEventListener("click", (event) => {
    const menu = $("fleet-menu");
    if (menu && !menu.contains(event.target)) menu.open = false;
  });
  $("detail-close").addEventListener("click", closeDetail);
  $("show-other").addEventListener("change", (event) => {
    state.other = event.target.checked;
    savePrefs();
    renderTrains();
    applyMap();
  });
  $("hide-stale").addEventListener("change", (event) => {
    state.hideStale = event.target.checked;
    savePrefs();
    renderLines();
    renderTrains();
    applyMap();
  });
  $("lines").addEventListener("change", (event) => {
    const box = event.target;
    if (box.dataset.line && box.type === "checkbox") {
      if (box.checked) state.lines.add(box.dataset.line);
      else state.lines.delete(box.dataset.line);
      saveVisible();
      renderTrains();
      applyMap();
    }
  });
  $("lines").addEventListener("input", (event) => {
    const input = event.target;
    if (input.dataset.colour) setColour(input.dataset.colour, input.value);
  });
  $("lines").addEventListener("click", (event) => {
    const fitButton = event.target.closest("[data-fit]");
    if (fitButton) {
      const code = fitButton.dataset.fit;
      fit(boundsFor((feature) => feature.properties.line === code), 13);
      return;
    }
    const group = event.target.closest(".group-btn");
    if (!group) return;
    const codes = catalog.filter((line) => line.group === group.dataset.group).map((line) => line.code);
    if (group.dataset.group === "Regional") {
      for (const code of codes) state.lines.add(code);
      saveVisible();
      renderLines();
      renderTrains();
      applyMap();
      fit(boundsFor((feature) => feature.properties.group === "Regional"), 6);
      return;
    }
    const allOn = codes.every((code) => state.lines.has(code));
    for (const code of codes) {
      if (allOn) state.lines.delete(code);
      else state.lines.add(code);
    }
    saveVisible();
    renderLines();
    renderTrains();
    applyMap();
  });
  $("trains").addEventListener("click", (event) => {
    const button = event.target.closest(".train");
    if (!button) return;
    const vehicle = state.vehicles.find((item) => item.id === button.dataset.id);
    if (vehicle) focusTrain(vehicle);
  });
  $("colours-reset").addEventListener("click", resetColours);
}

async function main() {
  loadPrefs();
  wire();
  const response = await fetch("/lines.geojson");
  if (!response.ok) {
    $("lines").innerHTML = `<p class="empty">Line geometry is missing. Run build_lines.py.</p>`;
    return;
  }
  const collection = await response.json();
  for (const path of ["/service-corridors.geojson", "/corridors.geojson"]) {
    const corridorResponse = await fetch(path);
    if (!corridorResponse.ok) continue;
    const corridors = await corridorResponse.json();
    if (corridors.features?.length) {
      const packed = corridors.features.map(feature => {
        const {display_slot: slot} = feature.properties;
        return Number.isFinite(slot) ? {...feature, properties: {...feature.properties, slot}} : feature;
      });
      lineFeatures = smoothServiceJoins(packed.map(spreadTownHallTunnels));
      break;
    }
  }
  if (!lineFeatures.length) lineFeatures = displayLines(collection.features || []);
  try {
    const paletteResponse = await fetch("/colours.json");
    if (paletteResponse.ok) {
      const palette = await paletteResponse.json();
      for (const feature of lineFeatures) {
        const hex = palette[feature.properties.line];
        if (hex) feature.properties.color = hex;
      }
    }
  } catch (error) {
    // The feature colours already came from the same table.
  }
  if (DIAG) {
    const infra = await fetch("/olympic-loop.geojson");
    if (infra.ok) {
      const data = await infra.json();
      infrastructure = data.features || [];
    }
  }
  catalog = buildCatalog(lineFeatures, collection.features || []);
  restoreVisible();
  renderLines();
  initMap();
  await poll();
  setInterval(poll, 20000);
}

main();
