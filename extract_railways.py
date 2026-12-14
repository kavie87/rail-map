"""Cache the railway ways that cover this map from a local OpenStreetMap extract.

The extract is the Geofabrik Australia file in data/osm/. Nothing is requested
from Overpass while the map is running. Ways outside the drawn network are
dropped. Abandoned, proposed and construction tracks are not part of the
operational graph.
"""

import json
from pathlib import Path

import osmium

ROOT = Path(__file__).parent
PBF = ROOT / "data" / "osm" / "australia-latest.osm.pbf"
OUT = ROOT / "data" / "osm" / "railways.geojson"
LINES = ROOT / "data" / "lines.geojson"

KEEP = {"rail", "light_rail", "subway", "tram", "narrow_gauge"}
DROP = {"abandoned", "disused", "razed", "proposed", "dismantled", "demolished", "construction", "collapsed"}
TAGS = ("railway", "usage", "service", "tunnel", "bridge", "layer", "electrified", "operator", "owner", "name", "ref", "gauge")


def network_box():
    data = json.loads(LINES.read_text(encoding="utf-8"))
    lon0 = lat0 = lon1 = lat1 = None
    for feature in data["features"]:
        geometry = feature["geometry"]
        parts = geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]
        for part in parts:
            for lon, lat in part:
                lon0 = lon if lon0 is None or lon < lon0 else lon0
                lon1 = lon if lon1 is None or lon > lon1 else lon1
                lat0 = lat if lat0 is None or lat < lat0 else lat0
                lat1 = lat if lat1 is None or lat > lat1 else lat1
    pad = 0.15
    return (lon0 - pad, lat0 - pad, lon1 + pad, lat1 + pad)


def wanted_way(tags):
    railway = tags.get("railway")
    if railway not in KEEP:
        return False
    if railway in DROP or tags.get("disused") == "yes" or tags.get("abandoned") == "yes":
        return False
    return True


class CollectWays(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.ways = []
        self.nodes = set()
        self.seen = 0

    def way(self, way):
        self.seen += 1
        if self.seen % 2000000 == 0:
            print(f"scanned {self.seen} ways, kept {len(self.ways)}", flush=True)
        tags = {key: way.tags[key] for key in TAGS if key in way.tags}
        if not wanted_way(tags):
            return
        refs = [node.ref for node in way.nodes]
        if len(refs) < 2:
            return
        self.ways.append((way.id, tags, refs))
        self.nodes.update(refs)


class CollectNodes(osmium.SimpleHandler):
    def __init__(self, wanted):
        super().__init__()
        self.wanted = wanted
        self.locations = {}
        self.seen = 0

    def node(self, node):
        self.seen += 1
        if self.seen % 5000000 == 0:
            print(f"scanned {self.seen} nodes, kept {len(self.locations)}", flush=True)
        if node.id in self.wanted and node.location.valid():
            self.locations[node.id] = (node.location.lon, node.location.lat)


def inside(coords, box):
    lon0, lat0, lon1, lat1 = box
    for lon, lat in coords:
        if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
            return True
    return False


def main():
    if not PBF.is_file():
        raise SystemExit(f"Missing {PBF}")
    box = network_box()
    print("reading railway ways...", flush=True)
    ways = CollectWays()
    ways.apply_file(str(PBF))
    print(f"railway ways {len(ways.ways)} nodes {len(ways.nodes)}", flush=True)
    print("reading node locations...", flush=True)
    nodes = CollectNodes(ways.nodes)
    nodes.apply_file(str(PBF))
    features = []
    skipped = 0
    for way_id, tags, refs in ways.ways:
        coords = []
        missing = False
        for ref in refs:
            point = nodes.locations.get(ref)
            if point is None:
                missing = True
                break
            coords.append([round(point[0], 6), round(point[1], 6)])
        if missing or len(coords) < 2 or not inside(coords, box):
            skipped += 1
            continue
        features.append({
            "type": "Feature",
            "properties": {"id": way_id, "from": refs[0], "to": refs[-1], **tags},
            "geometry": {"type": "LineString", "coordinates": coords},
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT} features={len(features)} skipped={skipped} bytes={OUT.stat().st_size}")
    loop = []
    for feature in features:
        coords = feature["geometry"]["coordinates"]
        if any(151.0725 < lon < 151.082 and -33.854 < lat < -33.843 for lon, lat in coords):
            if feature["properties"].get("railway") == "rail":
                loop.append(feature)
    loop_path = ROOT / "data" / "osm" / "olympic-loop.geojson"
    loop_path.write_text(json.dumps({"type": "FeatureCollection", "features": loop}, separators=(",", ":")), encoding="utf-8")
    public_loop = ROOT / "public" / "olympic-loop.geojson"
    public_loop.write_text(loop_path.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"olympic loop ways {len(loop)}")


if __name__ == "__main__":
    main()
