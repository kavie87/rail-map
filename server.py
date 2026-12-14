"""Sydney rail map server.

Serves the coloured line map and, when a Transport for NSW API key is
configured, proxies the live vehicle-position feeds.
"""

import csv
import io
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from google.transit import gtfs_realtime_pb2

from colours import colour_of

ROOT = Path(__file__).parent
PUBLIC = (ROOT / "public").resolve()
LINES_PATH = ROOT / "data" / "lines.geojson"
STOPS_PATH = ROOT / "data" / "stops.json"
GTFS_DIR = ROOT / "data" / "gtfs"
TIMETABLE_DB = GTFS_DIR / "timetable.sqlite"
CONFIG_PATH = Path(os.environ.get("CONFIG_PATH", ROOT / "config.json"))
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8787"))

# Sydney Trains v2 covers the electrified network, including intercity trains
# as far as Kiama, Newcastle and Lithgow. NSW TrainLink v1 is the dataset at
# opendata.transport.nsw.gov.au/data/dataset/public-transport-realtime-vehicle-positions
# and carries GPS positions for intercity and regional trains.
FEEDS = [
    ("Sydney Trains", [
        "https://api.transport.nsw.gov.au/v2/gtfs/vehiclepos/sydneytrains",
    ]),
    ("NSW TrainLink", [
        "https://api.transport.nsw.gov.au/v1/gtfs/vehiclepos/nswtrains",
    ]),
    ("Sydney Metro", [
        "https://api.transport.nsw.gov.au/v2/gtfs/vehiclepos/metro",
        "https://api.transport.nsw.gov.au/v1/gtfs/vehiclepos/metro",
    ]),
    # Each light rail network is its own feed. The first successful response
    # is kept, so they cannot share one list or Inner West would hide the rest.
    ("Inner West Light Rail", [
        "https://api.transport.nsw.gov.au/v2/gtfs/vehiclepos/lightrail/innerwest",
    ]),
    ("CBD and South East Light Rail", [
        "https://api.transport.nsw.gov.au/v1/gtfs/vehiclepos/lightrail/cbdandsoutheast",
    ]),
    ("Parramatta Light Rail", [
        "https://api.transport.nsw.gov.au/v1/gtfs/vehiclepos/lightrail/parramatta",
    ]),
    ("Newcastle Light Rail", [
        "https://api.transport.nsw.gov.au/v1/gtfs/vehiclepos/lightrail/newcastle",
    ]),
]

# Realtime feeds carry the trip's upcoming stops. Sydney Trains publishes
# them on the v2 realtime endpoint rather than the older tripupdates URL.
TRIP_FEEDS = [
    ("Sydney Trains", [
        "https://api.transport.nsw.gov.au/v2/gtfs/realtime/sydneytrains",
    ]),
    ("NSW TrainLink", [
        "https://api.transport.nsw.gov.au/v1/gtfs/realtime/nswtrains",
    ]),
    ("Sydney Metro", [
        "https://api.transport.nsw.gov.au/v2/gtfs/realtime/metro",
    ]),
    ("Light rail", [
        "https://api.transport.nsw.gov.au/v1/gtfs/realtime/lightrail",
    ]),
]

# Static timetables. Realtime trip updates often carry only a delay, so the
# clock times come from these GTFS schedules.
SCHEDULES = [
    ("sydneytrains", "https://api.transport.nsw.gov.au/v1/gtfs/schedule/sydneytrains"),
    ("nswtrains", "https://api.transport.nsw.gov.au/v1/gtfs/schedule/nswtrains"),
    ("metro", "https://api.transport.nsw.gov.au/v1/gtfs/schedule/metro"),
    ("lightrail", "https://api.transport.nsw.gov.au/v1/gtfs/schedule/lightrail"),
]

# GTFS route prefixes that are not the public line code.
ALIASES = {
    "NSN": "T1",
    "WST": "T1",
    "IWL": "T2",
    "ESI": "T4",
    "CMB": "T5",
    "OLY": "T7",
    "APS": "T8",
    "NTH": "T9",
    "M1": "M",
    "SMNW": "M",
    "METRO": "M",
    "IWLR": "L1",
    # NSW TrainLink country trains. Both directions share the one regional line.
    "31": "REG",
    "32": "REG",
    "33": "REG",
    "34": "REG",
    "35": "REG",
    "36": "REG",
    "223": "REG",
    "224": "REG",
    "243": "REG",
    "244": "REG",
    "427": "REG",
    "428": "REG",
    "445": "REG",
    "446": "REG",
    "621": "REG",
    "622": "REG",
    "623": "REG",
    "624": "REG",
    "631": "REG",
    "632": "REG",
    "633": "REG",
    "634": "REG",
    "635": "REG",
    "636": "REG",
    "641": "REG",
    "642": "REG",
}

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".geojson": "application/geo+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}

_lock = threading.Lock()
_fetch_lock = threading.Lock()
# Transport for NSW allows about 5 calls a second. A refresh asks for every
# feed, so the later light-rail calls were the ones that came back as HTTP 429.
_pace_lock = threading.Lock()
_last_call = 0.0
_cache = {"at": 0.0, "key": "", "payload": None}
_feed_vehicles = {}
_trips = {"at": 0.0, "key": "", "by_id": {}}
_lines = {"by_route": {}, "by_line": {}}
_place = {"names": {}, "stations": []}


def load_lines():
    if not LINES_PATH.exists():
        return
    data = json.loads(LINES_PATH.read_text(encoding="utf-8"))
    by_route = {}
    by_line = {}
    for feature in data.get("features", []):
        props = feature.get("properties") or {}
        info = {
            "line": props.get("line") or "",
            "name": props.get("name") or "",
            "color": props.get("color") or "#E6B325",
            "group": props.get("group") or "",
        }
        if not info["line"]:
            continue
        by_line[info["line"]] = info
        route_id = props.get("route_id")
        if route_id:
            by_route[route_id] = info
    _lines["by_route"] = by_route
    _lines["by_line"] = by_line


# Country XPT and Xplorer runs, such as NT33 and ST23. Not the intercity 4T.T.BMT coaches.
REGIONAL_SERVICE = re.compile(r"^(?:NP|NT|ST|WT|SP)\d+$")


def match_line(route_id, label=""):
    if route_id:
        known = _lines["by_route"].get(route_id)
        if known:
            return known
        parts = re.split(r"[-_.]", route_id.upper())
        for part in parts:
            code = ALIASES.get(part, part)
            info = _lines["by_line"].get(code)
            if info:
                return info
            if REGIONAL_SERVICE.match(part):
                info = _lines["by_line"].get("REG")
                if info:
                    return info
        if route_id.upper().startswith("CTY"):
            info = _lines["by_line"].get("REG")
            if info:
                return info
    found = re.search(r"\((\d+)\)", label or "")
    if found:
        number = str(int(found.group(1)))
        info = _lines["by_line"].get(ALIASES.get(number, number))
        if info:
            return info
    return None


def read_config():
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def key_is_real(value):
    value = (value or "").strip()
    return len(value) >= 16 and not value.startswith("$")


def env_file_path():
    return CONFIG_PATH.parent / ".env"


def read_env_key():
    path = env_file_path()
    if not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != "TFNSW_API_KEY":
            continue
        value = value.strip().strip('"').strip("'")
        if key_is_real(value):
            return value
    return ""


def read_config_key():
    return str(read_config().get("tfnswApiKey") or "").strip()


def effective_key():
    """Environment, then the config-folder .env, then config.json.

    An empty stack variable is ignored. Portainer clears that variable
    when a stack is updated, and it must not hide the saved key.
    """
    env_key = os.environ.get("TFNSW_API_KEY", "").strip()
    if key_is_real(env_key):
        return env_key
    file_key = read_env_key()
    if key_is_real(file_key):
        return file_key
    config_key = read_config_key()
    if key_is_real(config_key):
        return config_key
    return ""


def write_env_key(key):
    path = env_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(f"TFNSW_API_KEY={key}\n", encoding="utf-8")
    temporary.replace(path)


def write_config_key(key):
    config = read_config()
    config["tfnswApiKey"] = key
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    temporary.replace(CONFIG_PATH)


def remember_key():
    """Keep the API key in the config folder, which image updates do not replace.

    A key seen in the environment is copied into that folder. An empty
    environment variable does not erase either copy.
    """
    env_key = os.environ.get("TFNSW_API_KEY", "").strip()
    file_key = read_env_key()
    config_key = read_config_key()
    if key_is_real(env_key):
        chosen = env_key
    elif key_is_real(file_key):
        chosen = file_key
    elif key_is_real(config_key):
        chosen = config_key
    else:
        return
    try:
        if file_key != chosen:
            write_env_key(chosen)
        if config_key != chosen:
            write_config_key(chosen)
    except OSError:
        print("Could not write the TfNSW key into the config folder.")
        return
    print("TfNSW key is stored in the config folder.")


def load_stops():
    if not STOPS_PATH.is_file():
        return
    try:
        data = json.loads(STOPS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    _place["names"] = data.get("names") or {}
    _place["stations"] = data.get("stations") or []


def station_points():
    points = {}
    for station in _place["stations"]:
        points[station["name"]] = (float(station["lon"]), float(station["lat"]))
    return points


def stop_point(stop_id, names, points):
    name = names.get(stop_id) or ""
    station = name.split(" Platform ")[0].strip()
    return points.get(station)


def leg_distance(lon, lat, start, end):
    """Meters from a point to a segment, and how far along it (0 at the start)."""
    ax = (start[0] - lon) * 93000
    ay = (start[1] - lat) * 111000
    bx = (end[0] - lon) * 93000
    by = (end[1] - lat) * 111000
    dx = bx - ax
    dy = by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 1:
        return (ax * ax + ay * ay) ** 0.5, 0
    along = max(0, min(1, -(ax * dx + ay * dy) / length2))
    px = ax + dx * along
    py = ay + dy * along
    return (px * px + py * py) ** 0.5, along


def aim_for_path(lon, lat, path):
    """The next station ahead of a train on its stop-to-stop path."""
    if len(path) < 2:
        return None
    best_i = 0
    best_d = None
    best_t = 0
    for index in range(len(path) - 1):
        distance, along = leg_distance(lon, lat, path[index], path[index + 1])
        if best_d is None or distance < best_d:
            best_i, best_d, best_t = index, distance, along
    if best_d is None or best_d > 6000:
        return None
    # At a station the closest leg is the one just finished. Aim at the one ahead.
    ahead = best_i + 2 if best_t > 0.8 and best_i + 2 < len(path) else best_i + 1
    return [round(path[ahead][0], 5), round(path[ahead][1], 5)]


def paths_for_trips(trip_ids):
    if not trip_ids or not TIMETABLE_DB.exists() or not _place["names"]:
        return {}
    names = _place["names"]
    points = station_points()
    conn = None
    try:
        uri = "file:///" + TIMETABLE_DB.resolve().as_posix() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        marks = ",".join("?" for _ in trip_ids)
        rows = conn.execute(
            f"SELECT trip, stop FROM stop_time WHERE trip IN ({marks}) ORDER BY trip, seq",
            tuple(trip_ids),
        )
        paths = {}
        current = None
        path = []

        def finish():
            if current and len(path) >= 2:
                paths[current] = path

        for trip, stop in rows:
            if trip != current:
                finish()
                current = trip
                path = []
            point = stop_point(stop, names, points)
            if point and (not path or path[-1] != point):
                path.append(point)
        finish()
        return paths
    except sqlite3.Error:
        return {}
    finally:
        if conn is not None:
            conn.close()


def fill_aims(vehicles):
    """Sydney Trains omits the compass bearing. Aim each of those at its next station."""
    needing = [
        vehicle for vehicle in vehicles
        if vehicle.get("bearing") is None and vehicle.get("tripId")
    ]
    paths = paths_for_trips(list({vehicle["tripId"] for vehicle in needing}))
    for vehicle in needing:
        path = paths.get(vehicle["tripId"])
        if not path:
            continue
        aim = aim_for_path(vehicle["lon"], vehicle["lat"], path)
        if aim:
            vehicle["aim"] = aim


def nearest_station(lat, lon):
    best = None
    best_d = None
    for station in _place["stations"]:
        dy = (station["lat"] - lat) * 111000
        dx = (station["lon"] - lon) * 93000
        distance = (dy * dy + dx * dx) ** 0.5
        if best_d is None or distance < best_d:
            best_d = distance
            best = station
    if not best or best_d is None or best_d > 2500:
        return ""
    where = "at" if best_d < 350 else "near"
    return f"{where} {best['name']}"


# The letter in a Sydney Trains trip, and in the realtime vehicle model, is the
# fleet that is rostered. TfNSW publishes these names for passenger trains.
SET_NAMES = {
    "A": "Waratah",
    "B": "Waratah Series 2",
    "C": "C Set",
    "D": "Mariyung",
    "H": "Oscar",
    "J": "Hunter Railcar",
    "K": "K Set",
    "M": "Millennium",
    "N": "Endeavour",
    "P": "Xplorer",
    "S": "S Set",
    "T": "Tangara",
    "V": "V Set",
    "X": "XPT",
    "Z": "Heritage",
    "G": "Freight",
    "I": "Track inspection",
    "L": "Light locomotive",
    "O": "Other",
    "Q": "Track machine",
    "U": "Bus",
    "W": "Fast freight",
    "Y": "Other",
}


def _proto_fields(buf):
    """Yield (field number, value) for a protobuf message. Values are ints or bytes."""
    index = 0
    size = len(buf)
    while index < size:
        key, index = _varint(buf, index)
        if index > size:
            return
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, index = _varint(buf, index)
            yield number, value
        elif wire == 2:
            length, index = _varint(buf, index)
            end = index + length
            if end > size:
                return
            yield number, buf[index:end]
            index = end
        elif wire == 5:
            index += 4
        elif wire == 1:
            index += 8
        else:
            return


def _varint(buf, index):
    number = 0
    shift = 0
    size = len(buf)
    while index < size and shift < 70:
        byte = buf[index]
        index += 1
        number |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return number, index
        shift += 7
    return number, index + 1


def _vehicle_model(vehicle_bytes):
    """Fleet code from the TfNSW vehicle descriptor (extension 1007, field 3)."""
    for field, value in _proto_fields(vehicle_bytes):
        if field != 8 or not isinstance(value, (bytes, bytearray)):
            continue
        for descriptor_field, descriptor in _proto_fields(value):
            if descriptor_field != 1007 or not isinstance(descriptor, (bytes, bytearray)):
                continue
            for model_field, model in _proto_fields(descriptor):
                if model_field == 3 and isinstance(model, (bytes, bytearray)):
                    return model.decode("utf-8", "replace").strip()
    return ""


def raw_vehicle_models(raw):
    """Entity id to the fleet model actually running. Empty if the feed has none."""
    found = {}
    try:
        for number, entity in _proto_fields(raw):
            if number != 2 or not isinstance(entity, (bytes, bytearray)):
                continue
            entity_id = ""
            model = ""
            for field, value in _proto_fields(entity):
                if field == 1 and isinstance(value, (bytes, bytearray)):
                    entity_id = value.decode("utf-8", "replace")
                elif field == 4 and isinstance(value, (bytes, bytearray)):
                    model = _vehicle_model(value)
            if entity_id and model:
                found[entity_id] = model
    except Exception:
        return found
    return found


def trip_set(trip_id):
    """Scheduled set letter and car count from a Sydney Trains trip id."""
    parts = (trip_id or "").split(".")
    code = ""
    cars = None
    for index in range(len(parts) - 1):
        letter = parts[index]
        count = parts[index + 1]
        if len(letter) == 1 and letter in SET_NAMES and count.isdigit():
            code = letter
            cars = int(count)
    return code, cars


def fleet_name(code):
    text = (code or "").strip()
    if not text:
        return ""
    named = SET_NAMES.get(text)
    if named:
        return named
    # NSW TrainLink and Metro send the name itself ("Endeavour", "XPT").
    if len(text) == 1:
        return ""
    if text == "USet-Urbos3":
        return "Urbos 3"
    return text


def consist_fields(vehicle_id):
    text = (vehicle_id or "").strip()
    parts = [part for part in text.split(".") if part]
    if len(parts) >= 2 and all(part.isdigit() for part in parts):
        return text, len(parts)
    if text.lower().endswith(" loc"):
        text = text[:-4].strip()
    return text, None


def run_number(trip_id, label):
    text = trip_id or ""
    lowered = text.lower()
    if lowered.startswith("nontimetabled."):
        return text.split(".", 1)[1] or label or "—"
    if "." in text:
        return text.split(".", 1)[0]
    return text or label or "—"


def decode_feed(raw):
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(raw)
    models = raw_vehicle_models(raw)
    found = []
    for entity in feed.entity:
        if not entity.HasField("vehicle"):
            continue
        vehicle = entity.vehicle
        if not vehicle.HasField("position"):
            continue
        position = vehicle.position
        lat = float(position.latitude)
        lon = float(position.longitude)
        if not (-45 <= lat <= -10 and 140 <= lon <= 160):
            continue
        trip = vehicle.trip
        route_id = trip.route_id or ""
        # 4T.C is a NSW TrainLink coach on the road. Keep the trains (4T.T and CTY).
        if route_id.upper().startswith("4T.C"):
            continue
        trip_id = trip.trip_id or ""
        descriptor = vehicle.vehicle
        label = descriptor.label or descriptor.id or entity.id or ""
        vid = descriptor.id or entity.id or label
        bearing = float(position.bearing) if position.HasField("bearing") else None
        speed = round(float(position.speed) * 3.6, 1) if position.HasField("speed") else None
        timestamp = int(vehicle.timestamp) if vehicle.HasField("timestamp") and vehicle.timestamp else None
        info = match_line(route_id, label)
        if info is None and (route_id.upper().startswith("4T") or route_id.upper().startswith("CTY")):
            info = {"line": "", "name": "Regional", "color": colour_of("REG"), "group": "Regional"}
        consist, cars = consist_fields(descriptor.id)
        code, trip_cars = trip_set(trip_id)
        # The vehicle model is the set out on the line. The trip id is the
        # timetable plan, used when a feed does not send the model.
        train = fleet_name(models.get(entity.id, "")) or fleet_name(code)
        if cars is None and trip_cars:
            cars = trip_cars
        found.append({
            "id": vid or f"{trip_id}:{lat:.4f}:{lon:.4f}",
            "run": run_number(trip_id, label),
            "tripId": trip_id,
            "routeId": route_id,
            "line": info["line"] if info else "",
            "name": info["name"] if info else "Other working",
            "color": info["color"] if info else "#E6B325",
            "group": info["group"] if info else "Other",
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "bearing": None if bearing is None else round(bearing),
            "speed": speed,
            "timestamp": timestamp,
            "label": label,
            "headsign": descriptor.label or "",
            "consist": consist,
            "cars": cars,
            "train": train,
        })
    return found


def stop_time(event):
    when = int(event.time) if event.HasField("time") else None
    delay = int(event.delay) if event.HasField("delay") else None
    return when, delay


def decode_trips(raw):
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(raw)
    found = {}
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        update = entity.trip_update
        trip_id = update.trip.trip_id
        if not trip_id:
            continue
        stops = []
        for stop in update.stop_time_update:
            when = delay = None
            if stop.HasField("departure"):
                when, delay = stop_time(stop.departure)
            if when is None and stop.HasField("arrival"):
                when, delay = stop_time(stop.arrival)
            elif delay is None and stop.HasField("arrival"):
                _, delay = stop_time(stop.arrival)
            if not stop.stop_id and when is None:
                continue
            stops.append({"stopId": stop.stop_id, "time": when, "delay": delay})
        if stops and len(stops) >= len(found.get(trip_id) or []):
            found[trip_id] = stops
    return found


def ensure_trips(key):
    now = time.time()
    with _lock:
        if _trips["by_id"] and _trips["key"] == key and now - _trips["at"] < 20:
            return
    merged = {}
    for _name, urls in TRIP_FEEDS:
        for url in urls:
            try:
                found = decode_trips(fetch_url(url, key))
            except Exception:
                continue
            if not found:
                continue
            for trip_id, stops in found.items():
                if len(stops) >= len(merged.get(trip_id) or []):
                    merged[trip_id] = stops
            break
    with _lock:
        if merged:
            _trips["by_id"] = merged
            _trips["key"] = key
            _trips["at"] = time.time()


def clock_label(value):
    if not value or ":" not in str(value):
        return ""
    hour, minute, *_rest = str(value).split(":")
    try:
        return f"{int(hour) % 24:02d}:{int(minute):02d}"
    except ValueError:
        return ""


def timetable_fresh():
    try:
        age = time.time() - TIMETABLE_DB.stat().st_mtime
    except OSError:
        return False
    return age < 18 * 3600 and TIMETABLE_DB.stat().st_size > 0


def ingest_stop_times(conn, raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if "stop_times.txt" not in archive.namelist():
            return 0
        with archive.open("stop_times.txt") as handle:
            reader = csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8", newline=""))
            batch = []
            count = 0
            for row in reader:
                trip = row.get("trip_id") or ""
                if not trip:
                    continue
                arrival = row.get("arrival_time") or row.get("departure_time") or ""
                try:
                    seq = int(row.get("stop_sequence") or 0)
                except ValueError:
                    seq = 0
                batch.append((trip, seq, row.get("stop_id") or "", arrival))
                if len(batch) >= 8000:
                    conn.executemany("INSERT INTO stop_time VALUES (?,?,?,?)", batch)
                    count += len(batch)
                    batch.clear()
            if batch:
                conn.executemany("INSERT INTO stop_time VALUES (?,?,?,?)", batch)
                count += len(batch)
            return count


def build_timetable():
    key = effective_key()
    if not key or timetable_fresh():
        return
    GTFS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = GTFS_DIR / "timetable.building.sqlite"
    if tmp.exists():
        tmp.unlink()
    conn = sqlite3.connect(tmp)
    total = 0
    ready = False
    try:
        conn.execute("PRAGMA journal_mode=OFF")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("CREATE TABLE stop_time (trip TEXT, seq INTEGER, stop TEXT, arrival TEXT)")
        for name, url in SCHEDULES:
            try:
                raw = fetch_url(url, key, timeout=120)
                added = ingest_stop_times(conn, raw)
            except Exception as exc:
                print(f"Timetable {name}: {exc.__class__.__name__}")
                continue
            total += added
            print(f"Timetable {name}: {added} stop times")
        conn.execute("CREATE INDEX idx_trip ON stop_time(trip)")
        conn.commit()
        ready = True
    finally:
        conn.close()
    if ready and total:
        tmp.replace(TIMETABLE_DB)
        print(f"Timetable index ready ({total} stop times)")
    elif tmp.exists():
        tmp.unlink()


def scheduled_stops(trip_id):
    if not trip_id or not TIMETABLE_DB.exists():
        return []
    conn = None
    try:
        uri = "file:///" + TIMETABLE_DB.resolve().as_posix() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        rows = conn.execute(
            "SELECT stop, arrival FROM stop_time WHERE trip = ? ORDER BY seq",
            (trip_id,),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            conn.close()
    return [
        {"stopId": stop, "clock": clock_label(arrival)}
        for stop, arrival in rows
        if stop
    ]


def trip_payload(trip_id, lat, lon):
    if not _place["names"]:
        load_stops()
    key = effective_key()
    live = []
    if key and trip_id:
        ensure_trips(key)
        live = _trips["by_id"].get(trip_id) or []
    planned = scheduled_stops(trip_id) if trip_id else []
    live_by_stop = {stop["stopId"]: stop for stop in live}
    source = planned or live
    named = []
    for stop in source:
        extra = live_by_stop.get(stop.get("stopId")) or stop
        named.append({
            "stopId": stop.get("stopId") or "",
            "name": _place["names"].get(stop.get("stopId")) or stop.get("stopId") or "Stop",
            "time": extra.get("time"),
            "delay": extra.get("delay"),
            "clock": stop.get("clock") or "",
        })
    near = ""
    if lat is not None and lon is not None:
        near = nearest_station(lat, lon)
    return {"ok": True, "stops": named, "near": near, "indexing": not TIMETABLE_DB.exists()}


def fetch_url(url, key, timeout=25):
    global _last_call
    with _pace_lock:
        wait = 0.25 - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"apikey {key}",
            "Accept": "application/x-protobuf",
            "User-Agent": "sydney-rail-map/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_feed(name, urls, key):
    errors = []
    for url in urls:
        try:
            return decode_feed(fetch_url(url, key)), None
        except urllib.error.HTTPError as exc:
            errors.append(f"{name}: HTTP {exc.code}")
        except Exception as exc:  # noqa: BLE001 - surface any feed failure to the UI
            errors.append(f"{name}: {exc.__class__.__name__}")
    return [], errors[-1] if errors else f"{name}: no response"


def prefer_vehicle(new, old):
    new_link = new.get("source") == "NSW TrainLink"
    old_link = old.get("source") == "NSW TrainLink"
    if new_link != old_link:
        return new_link
    return (new.get("timestamp") or 0) >= (old.get("timestamp") or 0)


def fetch_vehicles(key):
    merged = {}
    errors = []
    for name, urls in FEEDS:
        vehicles, error = fetch_feed(name, urls, key)
        if vehicles:
            _feed_vehicles[name] = vehicles
        elif _feed_vehicles.get(name) and error and "HTTP 429" in error:
            # A brief rate limit. Keep the trams from the previous refresh
            # and don't flash the warning while the trains are still there.
            vehicles = _feed_vehicles[name]
            error = None
        if error and not vehicles:
            errors.append(error)
        for vehicle in vehicles:
            vehicle["source"] = name
            # Sydney Trains and NSW TrainLink publish the same intercity run.
            # Metro and light rail must not share that key or a tram can replace a train.
            if name in ("Sydney Trains", "NSW TrainLink"):
                dedup = vehicle["run"] if vehicle["run"] not in ("", "—") else vehicle["id"]
            else:
                dedup = f"{name}:{vehicle['id']}"
            previous = merged.get(dedup)
            if previous is None or prefer_vehicle(vehicle, previous):
                merged[dedup] = vehicle
    vehicles = sorted(merged.values(), key=lambda item: (item["line"] or "zzz", item["run"]))
    fill_aims(vehicles)
    return {
        "ok": bool(vehicles) or not errors,
        "hasKey": True,
        "fetchedAt": int(time.time() * 1000),
        "vehicles": vehicles,
        "feedErrors": errors,
        "message": "" if vehicles or not errors else "The vehicle feeds did not respond.",
    }


def vehicle_payload():
    key = effective_key()
    if not key:
        return {
            "ok": False,
            "hasKey": False,
            "fetchedAt": None,
            "vehicles": [],
            "feedErrors": [],
            "message": "Set TFNSW_API_KEY on the server to show live trains.",
        }
    now = time.time()
    with _lock:
        if _cache["payload"] and _cache["key"] == key and now - _cache["at"] < 15:
            return _cache["payload"]
    # One refresh at a time. Overlapping visitors were doubling the calls.
    with _fetch_lock:
        with _lock:
            if _cache["payload"] and _cache["key"] == key and time.time() - _cache["at"] < 15:
                return _cache["payload"]
        payload = fetch_vehicles(key)
        with _lock:
            _cache["payload"] = payload
            _cache["key"] = key
            _cache["at"] = time.time()
        return payload


def status_payload():
    cached = _cache["payload"] or {}
    return {
        "ok": True,
        "hasKey": bool(effective_key()),
        "lines": len(_lines["by_line"]),
        "vehicles": len(cached.get("vehicles") or []),
        "fetchedAt": cached.get("fetchedAt"),
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/vehicles":
            self.send_json(vehicle_payload())
            return
        if path == "/api/trip":
            query = parse_qs(urlparse(self.path).query)
            trip_id = (query.get("trip") or [""])[0]
            lat = lon = None
            try:
                if query.get("lat") and query.get("lon"):
                    lat = float(query["lat"][0])
                    lon = float(query["lon"][0])
            except ValueError:
                lat = lon = None
            self.send_json(trip_payload(trip_id, lat, lon))
            return
        if path == "/api/status":
            self.send_json(status_payload())
            return
        if path == "/lines.geojson":
            if not LINES_PATH.is_file():
                self.send_error(404)
                return
            self.send_bytes(LINES_PATH.read_bytes(), "application/geo+json; charset=utf-8")
            return
        if path == "/":
            path = "/index.html"
        rel = path.lstrip("/")
        file = (PUBLIC / rel).resolve()
        if not file.is_relative_to(PUBLIC) or not file.is_file():
            self.send_error(404)
            return
        mime = MIME.get(file.suffix, "application/octet-stream")
        self.send_bytes(file.read_bytes(), mime, cache="vendor" in file.parts)

    def send_json(self, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_bytes(body, "application/json; charset=utf-8", cache=False)

    def send_bytes(self, body, content_type, cache=False):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    remember_key()
    load_lines()
    load_stops()
    threading.Thread(target=build_timetable, name="timetable", daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Sydney rail map at http://127.0.0.1:{PORT}")
    if not effective_key():
        print("No TfNSW API key yet. The coloured lines still load. Set TFNSW_API_KEY.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
