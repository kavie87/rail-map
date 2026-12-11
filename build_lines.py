"""Build data/lines.geojson from TfNSW open route geometries.

Sydney Trains T1–T9 come from the detailed Sydney Train Routes GeoJSON.
Intercity, Metro, and light rail come from the public GTFS routes feature service.
"""

import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "data" / "lines.geojson"
SOURCE = Path(r"C:\Users\Kurt\AppData\Local\Temp\sydneytrains.geojson")
SYDNEY_URL = (
    "https://opendata.transport.nsw.gov.au/data/dataset/"
    "3e349c1c-9ac0-4f70-8a3f-b1d3e4cb1042/resource/"
    "14e612f4-a20a-412a-8c10-558bb0de9553/download/sydneytrains.geojson"
)

# code -> name, group, draw slot (shared colours share a slot so they sit on one path)
CATALOG = {
    "T1": ("North Shore & Western", "Sydney Trains", -3),
    "T2": ("Leppington & Inner West", "Sydney Trains", -1),
    "T3": ("Liverpool & Inner West", "Sydney Trains", 0),
    "T4": ("Eastern Suburbs & Illawarra", "Sydney Trains", 2),
    "T5": ("Cumberland", "Sydney Trains", 3),
    "T6": ("Lidcombe & Bankstown", "Sydney Trains", 4),
    "T7": ("Olympic Park", "Sydney Trains", 5),
    "T8": ("Airport & South", "Sydney Trains", 1),
    "T9": ("Northern", "Sydney Trains", -2),
    "BMT": ("Blue Mountains", "Intercity", -3),
    "CCN": ("Central Coast & Newcastle", "Intercity", 6),
    "SCO": ("South Coast", "Intercity", -6),
    "SHL": ("Southern Highlands", "Intercity", 7),
    "HUN": ("Hunter", "Intercity", 0),
    "REG": ("Regional", "Regional", 0),
    "M": ("Metro North West & Bankstown", "Metro", 0),
    "FR": ("Freight", "Freight", 0),
    "L1": ("Dulwich Hill", "Light rail", 0),
    "L2": ("Randwick", "Light rail", -1),
    "L3": ("Kingsford", "Light rail", 1),
    "L4": ("Westmead & Carlingford", "Light rail", 0),
    "NLR": ("Newcastle Light Rail", "Light rail", 0),
    "LX": ("Special events", "Light rail", 2),
}

EXTRA_CODES = ("BMT", "CCN", "SCO", "SHL", "HUN", "M", "L1", "L2", "L3", "L4", "NLR", "LX")
# Colours sampled from the Intercity Trains Network poster, not the suburban line colours.
OFFICIAL_COLOUR = {
    "BMT": "#F6A81B",
    "CCN": "#D21F2F",
    "SCO": "#0083BF",
    "SHL": "#4F9F45",
    "HUN": "#833135",
    "REG": "#312E81",
    "M": "#00959B",
    "L1": "#BE1622",
    "L2": "#DD1E25",
    "L3": "#781140",
    "L4": "#BB2043",
    "NLR": "#EE343F",
    "LX": "#EE343F",
}
ARCGIS = (
    "https://portal.data.nsw.gov.au/arcgis/rest/services/"
    "Hosted/TfNSW_GTFS_Routes_Public/FeatureServer/0/query"
)


def colour(value):
    raw = str(value or "").strip().lstrip("#")
    if len(raw) != 6:
        return "#8B97A3"
    return "#" + raw.upper()


def round_coords(coords, places=5):
    if not coords:
        return coords
    if isinstance(coords[0], (int, float)):
        return [round(float(coords[0]), places), round(float(coords[1]), places)]
    return [round_coords(c, places) for c in coords]


# Colours sampled from the Sydney rail network map.
SYDNEY_COLOUR = {
    "T1": "#F99D1C",
    "T2": "#0098CD",
    "T3": "#F26521",
    "T4": "#005BA4",
    "T5": "#C42490",
    "T7": "#6F818E",
    "T8": "#00964C",
    "T9": "#D21F2F",
    "M": "#00959B",
    "FR": "#3A3F46",
}


def feature(geom, code, route_id, variant, color):
    name, group, slot = CATALOG[code]
    color = SYDNEY_COLOUR.get(code, color)
    return {
        "type": "Feature",
        "properties": {
            "line": code,
            "name": name,
            "group": group,
            "slot": slot,
            "color": color,
            "route_id": route_id,
            "variant": variant,
            "dash": 1 if code == "HUN" and "Dungog" in (variant or "") else 0,
        },
        "geometry": {"type": geom["type"], "coordinates": round_coords(geom["coordinates"])},
    }


def from_sydney(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for item in data["features"]:
        props = item["properties"]
        code = props["ROUTE_SHORT_NAME"]
        if code not in CATALOG:
            continue
        geom = item["geometry"]
        if not geom or geom["type"] not in ("LineString", "MultiLineString"):
            continue
        out.append(
            feature(
                geom,
                code,
                props.get("ROUTE_ID") or code,
                props.get("ROUTE_LONG_NAME") or props.get("ROUTE_DESC") or "",
                colour(props.get("ROUTE_COLOR")),
            )
        )
    return out


OSM_QUERY = """
[out:json][timeout:180];
(
  relation["route"="train"]["network"="NSW TrainLink"]["ref"~"^(BMT|CCN|SCO|SHL|HUN)$"];
  relation["route"="subway"]["network"="Sydney Metro"];
  relation["route"="tram"]["ref"~"^(L1|L2|L3|NLR|LX)$"](-35.2,148.8,-32.4,152.2);
  relation["route"="light_rail"]["ref"="L4"](-33.95,150.85,-33.70,151.15);
);
out geom;
"""

OSM_CODE = {
    "BMT": "BMT",
    "CCN": "CCN",
    "SCO": "SCO",
    "SHL": "SHL",
    "HUN": "HUN",
    "M": "M",
    "M1": "M",
    "L1": "L1",
    "L2": "L2",
    "L3": "L3",
    "L4": "L4",
    "NLR": "NLR",
}

# T1 yellow ends at Emu Plains. The Blue Mountains colour continues west of here.
EMU_PLAINS_LON = 150.674
# Olympic Park's Blacktown trips are not the Main Western line.
BLACKTOWN_LON = 150.905


def from_osm():
    request = urllib.request.Request(
        "https://overpass-api.de/api/interpreter",
        data=OSM_QUERY.encode(),
        headers={"User-Agent": "sydney-rail-map/1.0"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        data = json.load(response)
    out = []
    for element in data.get("elements", []):
        if element.get("type") != "relation":
            continue
        tags = element.get("tags") or {}
        ref = (tags.get("ref") or "").split(";")[0].strip()
        code = OSM_CODE.get(ref)
        if code is None and "Metro" in (tags.get("name") or ""):
            code = "M"
        if code not in CATALOG:
            continue
        lines = []
        for member in element.get("members") or []:
            geom = member.get("geometry")
            if not geom or len(geom) < 2:
                continue
            coords = [[p["lon"], p["lat"]] for p in geom]
            if any(lon < 140 or lon > 154 or lat < -38 or lat > -28 for lon, lat in coords):
                continue
            lines.append(coords)
        if not lines:
            continue
        out.append(
            feature(
                {"type": "MultiLineString", "coordinates": lines},
                code,
                f"osm-{element['id']}",
                tags.get("name") or code,
                OFFICIAL_COLOUR[code],
            )
        )
    return out


def from_arcgis(codes):
    quoted = ",".join(f"'{code}'" for code in codes)
    params = {
        "where": f"route_short_name IN ({quoted})",
        "outFields": "route_id,route_short_name,route_long_name,route_desc,route_color",
        "returnGeometry": "true",
        "outSR": "4326",
        "f": "geojson",
    }
    url = ARCGIS + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=120) as response:
        data = json.load(response)
    out = []
    for item in data.get("features", []):
        props = item.get("properties") or {}
        code = props.get("route_short_name")
        if code not in CATALOG:
            continue
        geom = item.get("geometry")
        if not geom or geom.get("type") not in ("LineString", "MultiLineString"):
            continue
        variant = props.get("route_long_name") or props.get("route_desc") or ""
        out.append(feature(geom, code, props.get("route_id") or code, variant, colour(props.get("route_color"))))
    return out


def _cross(a, b, lon):
    if a[0] == b[0]:
        return [round(lon, 5), round(a[1], 5)]
    t = (lon - a[0]) / (b[0] - a[0])
    return [round(lon, 5), round(a[1] + t * (b[1] - a[1]), 5)]


def _clip_run(coords, boundary, keep_west):
    """Keep one side of a longitude, splitting the line where it crosses."""
    runs = []
    current = []
    previous = None

    def inside(lon):
        return lon <= boundary if keep_west else lon >= boundary

    for point in coords:
        lon, lat = point[0], point[1]
        on_side = inside(lon)
        if previous is not None and on_side != inside(previous[0]):
            hit = _cross(previous, point, boundary)
            if on_side:
                current = [hit]
            else:
                current.append(hit)
                if len(current) >= 2:
                    runs.append(current)
                current = []
        if on_side:
            current.append([round(lon, 5), round(lat, 5)])
        previous = point
    if len(current) >= 2:
        runs.append(current)
    return runs


def clip_geometry(geom, boundary, keep_west):
    parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
    kept = []
    for part in parts:
        kept.extend(_clip_run(part, boundary, keep_west))
    if not kept:
        return None
    if len(kept) == 1:
        return {"type": "LineString", "coordinates": kept[0]}
    return {"type": "MultiLineString", "coordinates": kept}


def polish(features):
    """Penrith and Richmond stay T1 yellow. Mountains orange starts at Emu Plains."""
    out = []
    for item in features:
        props = item["properties"]
        code = props["line"]
        variant = props.get("variant") or ""
        if code == "T5" and "Emu Plains" in variant:
            continue
        if code == "BMT":
            geom = clip_geometry(item["geometry"], EMU_PLAINS_LON, True)
            if geom is None:
                continue
            item["geometry"] = geom
            props["slot"] = CATALOG["BMT"][2]
        elif code == "T7" and props.get("route_id") == "OLY_2b":
            geom = clip_geometry(item["geometry"], BLACKTOWN_LON, False)
            if geom is None:
                continue
            item["geometry"] = geom
        out.append(item)
    return out


# Country trains beyond the intercity terminals. One indigo for every corridor.
# Each entry is the TfNSW route number, the label, and where the intercity colour ends.
# lat/lon clips keep the shared Sydney and intercity tracks in their own colours.
REGIONAL_ROUTES = (
    ("31", "Newcastle to Brisbane", ("lat", -32.46, True)),
    ("223", "Scone to Armidale", ("lat", -32.15, True)),
    ("243", "Werris Creek to Moree", None),
    ("427", "Bathurst to Dubbo", ("lon", 149.62, True)),
    ("445", "Bathurst to Broken Hill", ("lon", 149.62, True)),
    # Drop only the Sydney side of Goulburn. The line to Melbourne runs
    # north of that latitude again at Cootamundra, so a flat latitude cut gaps it.
    ("621", "Goulburn to Melbourne", ("ne", 149.73, -34.77)),
    ("631", "Goulburn to Canberra", ("ne", 149.73, -34.77)),
    ("641", "Goulburn to Griffith", None),
)


def _cross_lat(a, b, lat):
    if a[1] == b[1]:
        return [round(a[0], 5), round(lat, 5)]
    t = (lat - a[1]) / (b[1] - a[1])
    return [round(a[0] + t * (b[0] - a[0]), 5), round(lat, 5)]


def _clip_lat_run(coords, boundary, keep_north):
    """Keep one side of a latitude, splitting the line where it crosses."""
    runs = []
    current = []
    previous = None

    def inside(lat):
        return lat >= boundary if keep_north else lat <= boundary

    for point in coords:
        lon, lat = point[0], point[1]
        on_side = inside(lat)
        if previous is not None and on_side != inside(previous[1]):
            hit = _cross_lat(previous, point, boundary)
            if on_side:
                current = [hit]
            else:
                current.append(hit)
                if len(current) >= 2:
                    runs.append(current)
                current = []
        if on_side:
            current.append([round(lon, 5), round(lat, 5)])
        previous = point
    if len(current) >= 2:
        runs.append(current)
    return runs


def clip_latitude(geom, boundary, keep_north):
    parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
    kept = []
    for part in parts:
        kept.extend(_clip_lat_run(part, boundary, keep_north))
    if not kept:
        return None
    if len(kept) == 1:
        return {"type": "LineString", "coordinates": kept[0]}
    return {"type": "MultiLineString", "coordinates": kept}


def _box_hit(a, b, lon_edge, lat_edge):
    """Where a segment crosses into the northeast corner past both edges."""
    hits = []
    if (a[0] - lon_edge) * (b[0] - lon_edge) < 0:
        t = (lon_edge - a[0]) / (b[0] - a[0])
        lat = a[1] + t * (b[1] - a[1])
        if lat > lat_edge:
            hits.append((t, [round(lon_edge, 5), round(lat, 5)]))
    if (a[1] - lat_edge) * (b[1] - lat_edge) < 0:
        t = (lat_edge - a[1]) / (b[1] - a[1])
        lon = a[0] + t * (b[0] - a[0])
        if lon > lon_edge:
            hits.append((t, [round(lon, 5), round(lat_edge, 5)]))
    if not hits:
        return None
    hits.sort()
    return hits[0][1]


def _clip_northeast_run(coords, lon_edge, lat_edge):
    """Drop the corner northeast of a station. The country line continues past it."""
    runs = []
    current = []
    previous = None

    def outside(point):
        return point[0] > lon_edge and point[1] > lat_edge

    for point in coords:
        dropped = outside(point)
        if previous is not None and dropped != outside(previous):
            hit = _box_hit(previous, point, lon_edge, lat_edge)
            if hit is None:
                hit = [round(point[0], 5), round(point[1], 5)]
            if dropped:
                current.append(hit)
                if len(current) >= 2:
                    runs.append(current)
                current = []
            else:
                current = [hit]
        if not dropped:
            current.append([round(point[0], 5), round(point[1], 5)])
        previous = point
    if len(current) >= 2:
        runs.append(current)
    return runs


def clip_northeast(geom, lon_edge, lat_edge):
    parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
    kept = []
    for part in parts:
        kept.extend(_clip_northeast_run(part, lon_edge, lat_edge))
    if not kept:
        return None
    if len(kept) == 1:
        return {"type": "LineString", "coordinates": kept[0]}
    return {"type": "MultiLineString", "coordinates": kept}


def _thin(coords, step=0.0008):
    """Drop points that sit on top of the previous one. Country lines are long."""
    if len(coords) < 3:
        return coords
    kept = [coords[0]]
    for point in coords[1:-1]:
        previous = kept[-1]
        if abs(point[0] - previous[0]) + abs(point[1] - previous[1]) >= step:
            kept.append(point)
    kept.append(coords[-1])
    return kept


def _thin_geom(geom):
    parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
    kept = [_thin(part) for part in parts if len(part) >= 2]
    kept = [part for part in kept if len(part) >= 2]
    if not kept:
        return None
    if len(kept) == 1:
        return {"type": "LineString", "coordinates": kept[0]}
    return {"type": "MultiLineString", "coordinates": kept}


def from_regional():
    """NSW TrainLink country shapes, clipped so they start where intercity colour ends."""
    wanted = {code: (label, clip) for code, label, clip in REGIONAL_ROUTES}
    quoted = ",".join(f"'{code}'" for code in wanted)
    params = {
        "where": (
            "agency_id = '711' AND route_desc = 'Regional Trains and Coaches Network' "
            f"AND route_short_name IN ({quoted})"
        ),
        "outFields": "route_id,route_short_name,route_long_name,route_desc",
        "returnGeometry": "true",
        "outSR": "4326",
        "f": "geojson",
    }
    url = ARCGIS + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=180) as response:
        data = json.load(response)
    best = {}
    for item in data.get("features", []):
        props = item.get("properties") or {}
        code = str(props.get("route_short_name") or "")
        if code not in wanted:
            continue
        geom = item.get("geometry")
        if not geom or geom.get("type") not in ("LineString", "MultiLineString"):
            continue
        size = len(json.dumps(geom["coordinates"]))
        current = best.get(code)
        if current is None or size > current[0]:
            best[code] = (size, props, geom)
    out = []
    for code, label, clip in REGIONAL_ROUTES:
        found = best.get(code)
        if not found:
            print("missing regional route", code)
            continue
        _, props, geom = found
        if clip:
            kind, boundary, keep = clip
            if kind == "lat":
                geom = clip_latitude(geom, boundary, keep)
            elif kind == "ne":
                geom = clip_northeast(geom, boundary, keep)
            else:
                geom = clip_geometry(geom, boundary, keep)
        else:
            geom = {
                "type": geom["type"],
                "coordinates": round_coords(geom["coordinates"]),
            }
        geom = _thin_geom(geom) if geom else None
        if geom is None:
            print("regional route clipped away", code)
            continue
        made = feature(geom, "REG", props.get("route_id") or f"76-{code}", label, OFFICIAL_COLOUR["REG"])
        made["properties"]["ref"] = code
        out.append(made)
        print("regional", code, label, geom["type"])
    return out


def sydney_file():
    if SOURCE.exists():
        return SOURCE
    dest = ROOT / "data" / "_sydneytrains.geojson"
    if not dest.exists():
        print("downloading Sydney Trains routes...")
        urllib.request.urlretrieve(SYDNEY_URL, dest)
    return dest


FREIGHT = ROOT / "data" / "freight.geojson"


def from_freight():
    """Dedicated freight corridors. The file is committed so a rebuild keeps them."""
    if not FREIGHT.is_file():
        return []
    data = json.loads(FREIGHT.read_text(encoding="utf-8"))
    out = []
    for item in data.get("features") or []:
        geom = item.get("geometry") or {}
        if geom.get("type") != "LineString" or len(geom.get("coordinates") or []) < 2:
            continue
        props = item.get("properties") or {}
        out.append(
            feature(
                geom,
                "FR",
                props.get("route_id") or "FR",
                props.get("variant") or "Freight",
                SYDNEY_COLOUR["FR"],
            )
        )
    print(f"freight features={len(out)}")
    return out


def main():
    features = from_sydney(sydney_file())
    print("downloading full intercity, metro, and light rail routes...")
    try:
        osm = from_osm()
    except Exception as exc:  # noqa: BLE001 - keep the map buildable if Overpass is down
        print(f"OpenStreetMap routes unavailable ({exc}). Using the shorter TfNSW shapes.")
        osm = []
    features.extend(osm)
    have = {item["properties"]["line"] for item in osm}
    missing = [code for code in EXTRA_CODES if code not in have and code != "LX"]
    if missing:
        print("filling from TfNSW feature service:", ", ".join(missing))
        features.extend(from_arcgis(missing))
    try:
        features.extend(from_regional())
    except Exception as exc:  # noqa: BLE001 - keep the suburban map if the regional shapes fail
        print(f"Regional routes unavailable ({exc}).")
    features = polish(features)
    features.extend(from_freight())
    # Stable draw order: smaller slots underneath, then line code.
    features.sort(key=lambda f: (f["properties"]["slot"], f["properties"]["line"], f["properties"]["route_id"]))
    collection = {
        "type": "FeatureCollection",
        "name": "nsw-rail-lines",
        "features": features,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")
    codes = sorted({f["properties"]["line"] for f in features})
    print(f"wrote {OUT} features={len(features)} bytes={OUT.stat().st_size} lines={','.join(codes)}")


if __name__ == "__main__":
    main()
