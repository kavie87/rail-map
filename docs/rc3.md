# Building and reviewing RC.3

The review branch is `service-corridor-prototype`. RC.2 is commit
`c38e1466fd3ba757ff5cbb946d64a2bd5c603b6e`. Use it as the browser comparison baseline.

## Build the service overlay

Install the server dependencies and the separate OSM extractor dependency.

```sh
python -m pip install -r requirements.txt
python -m pip install osmium
```

The checked-in candidate uses the
[Geofabrik NSW snapshot dated 13 December 2026](https://download.geofabrik.de/australia-oceania/australia/new-south-wales/new-south-wales-261213.osm.pbf).
Its SHA-256 is `0b5056f59753bdcb85b92052b33a77964b92107c09eabfa7141f9ce5a5223f9f`.
Save it as `data/osm/nsw.osm.pbf`. This snapshot covers the mandatory comparison
locations. The rebuild reuses the RC.2 regional geometry, including interstate
routes outside the NSW extract. A full Australia extract can omit the regional
fallback when rebuilding those services.

```sh
python extract_railways.py --pbf data/osm/nsw.osm.pbf --keep-olympic-asset
python build_service_corridors.py --regional-fallback public/corridors.geojson
python -m unittest discover -s tests
```

Use Chrome and the Playwright Python package for the map comparisons. Start the
local server, then run the capture script for each version. It uses the
repository's RC.2 JavaScript and geometry for the baseline.

```sh
python -m pip install playwright
python tests/browser_compare.py before screenshots/before --url http://127.0.0.1:8787/
python tests/browser_compare.py after screenshots/after --url http://127.0.0.1:8787/
```

The application first loads `public/service-corridors.geojson` and falls back to
the tracked RC.2 file if the candidate has not been generated. The Dockerfile
copies the generated public asset into the image. Confirm it is present before
building an RC.3 image.

```sh
docker build -t rail-map:rc3-local .
docker run --rm --name rail-map-rc3-local -e TZ=Australia/Sydney \
  -e CONFIG_PATH=/app/config/config.json -p 127.0.0.1:18789:8787 rail-map:rc3-local
```

Open `http://127.0.0.1:18789/` and check the service overlay and the
`/api/status`, `/api/vehicles` and `/lines.geojson` responses. A second run with
an isolated test configuration can exercise the real TfNSW live feed.

## Geometry and routing

The candidate applies the normal service exclusions to the display source.
Reviewed OSM route relations supply regular suburban, intercity, Metro and
light rail routes. Some use surveyed ways directly. The others run through the
existing track matcher with a reference-based preference for one running road
within a recognised formation. The builder falls back to the committed service
shape if an entire reviewed relation cannot be built. It indexes undirected edges and keeps the service and
source route IDs on each edge. Exact overlaps include collinear intervals with
different segment boundaries. A parallel alternative can reuse an alignment
when both paths share a terminal pair or have a supplied, reviewed formation
identifier, their profiles agree, and their full lengths agree in direction and
position. A path with an external turnout needs a node mapping before it can be
replaced. The builder also looks for split-and-rejoin alternatives in the
assembled graph. The reviewed Illawarra formation rule joins the separate
SCO approach to the T4 alignment via an OSM running road at Eveleigh and uses
that alignment through the Hurstville junction. Both service identities and
their source route relation IDs remain on the common blue stroke. The rule
checks that both the original route and the replacement link connect through
railway nodes. It fails the generation when those anchors become invalid.

Each unbranched chain has one physical orientation and one ordered set of
colour slots. Sections with matching service identities and infrastructure
profiles are emitted together. A colour keeps its lane through membership
changes within a chain. Separate chains at a junction can assign different
offsets. Parallel tracks with neither common terminals nor an explicit formation
mapping are retained. The generation preserves the track classification available
through the matcher. Ownership must be established separately from operator
tags or route proximity.

Reviewed Olympic Park geometry uses both physical balloon legs, the inner
platform road and the connection to Lidcombe in a protected partition. The
tracked Olympic asset is the fallback for the circulation around the station. The route source, timetable, vehicle decoding and live
position calculations continue to use their original inputs. Route and freight
references are the official [TfNSW train routes](https://transportnsw.info/routes/train)
the [TfNSW Sydney light rail routes](https://transportnsw.info/travel-info/ways-to-get-around/light-rail/light-rail-services)
and the [ARTC Sydney freight network diagrams](https://www.artc.com.au/customers/maps/system/sydney-craigieburn/).
Railway way and relation geometry is © OpenStreetMap contributors.

## Release and Portainer

Request approval after the visual checks pass. After approval, create
`v1.1.0-rc.3` on the exact reviewed development commit and push that tag.
The existing image workflow publishes the matching GHCR versioned tag on a
`v*` push. A `main` push publishes `latest`, so release the candidate through
the versioned tag from the development commit.

Use `compose.rc3.yaml` for the Portainer test stack after the image succeeds.
It uses the existing RC container name, host port 8789 and configuration mount.
Use it to update the existing RC stack if that name and port are in use.
