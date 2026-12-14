# Railway geometry audit

This map draws passenger services on shared corridor centrelines.
The centreline is an existing route shape from this repository, not a new survey.
A second route joins that centreline only when it stays within 24 metres and heads the same way.
Otherwise its own shape is kept. Metro, the Olympic Park shuttle, freight and light rail are never moved onto the suburban tracks.

## What was wrong

Each GTFS route was drawn from its own shape, then pushed sideways in the browser based on whichever colours happened to be nearby.
Shapes of the same railway do not share vertices, so the coloured lines crossed, gapped or swapped sides at junctions.

## What this build does

- One centreline wherever verified shapes already describe the same corridor.
- One lane per route family. Opposite directions and short workings of the same line are not extra lanes.
- Lane position is `(index - (count - 1) / 2) × pitch`, so the bundle stays centred on the centreline.
- The lane is chosen for the full set of routes on that segment. Hiding a line in the filter does not move the others.
- South Coast, Central Coast and Southern Highlands keep the suburban colour and do not draw a second copy where that suburban line is already on the segment.
- Freight stays on the dedicated freight shapes in `data/freight.geojson`. Ownership is not guessed.

## Manual overrides

- Olympic Park is the Lidcombe spur as far as the station platforms. The balloon loop past the platforms is not drawn, because that is the shuttle that should appear on this map.
- Regional trains stay indigo `#312E81`. The orange regional value matches T1 and Blue Mountains, which this map keeps apart.
- Suburban and intercity colours stay on the poster values already in the app. They are a few digits off some published swatches and were chosen from the posters on purpose.
- Freight is one charcoal `#3A3F46` for the dedicated corridors already mapped: Southern Sydney Freight Line, Metropolitan Freight, Sefton–Chullora goods and Port Botany. A full ARTC ownership layer is not invented from proximity.

Source kilometres count every service variant, including the opposite direction of the same railway. Drawn kilometres are the corridor after those copies are folded together.

## Route kilometres

| Line | Source km | Drawn km |
| --- | ---: | ---: |
| T1 | 569.7 | 119.0 |
| T2 | 719.0 | 96.5 |
| T3 | 225.1 | 48.1 |
| T4 | 218.6 | 65.4 |
| T5 | 282.2 | 81.8 |
| T6 | 16.2 | 8.0 |
| T7 | 3.7 | 3.7 |
| T8 | 514.9 | 83.3 |
| T9 | 241.7 | 139.1 |
| BMT | 364.5 | 184.1 |
| CCN | 584.6 | 149.5 |
| SCO | 321.8 | 120.1 |
| SHL | 340.7 | 170.0 |
| HUN | 473.2 | 208.8 |
| REG | 3662.4 | 3310.2 |
| M | 131.7 | 69.4 |
| FR | 58.0 | 58.0 |
| L1 | 12.4 | 12.4 |
| L2 | 4.8 | 4.8 |
| L3 | 4.8 | 4.8 |
| L4 | 21.6 | 10.4 |
| NLR | 2.6 | 2.6 |

Shared corridor pieces: 432.
Sections matched further than 16 m from the centreline: 21.

## Not done in this build

- No new OpenStreetMap extract was downloaded. The public Overpass servers used earlier are not a reliable build dependency, and a fresh statewide snap can join the wrong railway at a bridge or a station.
- Stations stay on their GTFS coordinates. They were not moved.
- Live trains still use the reported position. They are not pulled onto a coloured lane.
- The Docker image was not published. This machine has no Docker engine, and this change is not a production deploy.

## Sources already in the line file

- Transport for NSW Sydney Trains route GeoJSON, CC BY 4.0.
- Transport for NSW GTFS route shapes for regional services.
- OpenStreetMap route relations previously saved for intercity, metro and light rail. © OpenStreetMap contributors, ODbL.
- Dedicated freight centrelines saved in `data/freight.geojson`.

Basemap tiles are © OpenStreetMap contributors, via OpenFreeMap.

## Low-confidence samples

| Line | Mean offset m | Longitude | Latitude |
| --- | ---: | ---: | ---: |
| CCN | 17.1 | 150.9272 | -33.7743 |
| CCN | 18.5 | 150.9861 | -33.8081 |
| CCN | 18.5 | 150.9869 | -33.8082 |
| CCN | 21.3 | 151.006 | -33.8182 |
| CCN | 23.5 | 151.0145 | -33.8346 |
| CCN | 23.5 | 151.0149 | -33.8349 |
| CCN | 19.2 | 151.0154 | -33.8351 |
| SCO | 16.9 | 151.1933 | -33.8941 |
| T8 | 19.0 | 151.2035 | -33.8875 |
| T8 | 19.0 | 151.2038 | -33.8872 |
| T8 | 19.0 | 151.2046 | -33.8865 |
| CCN | 18.5 | 151.0072 | -33.827 |
| CCN | 18.2 | 151.0071 | -33.8194 |
| CCN | 18.2 | 151.0066 | -33.8188 |
| CCN | 16.3 | 151.1935 | -33.8945 |
| CCN | 16.2 | 151.1937 | -33.8944 |
| CCN | 16.2 | 151.1942 | -33.8943 |
| CCN | 16.2 | 151.1947 | -33.8941 |
| CCN | 16.2 | 151.1954 | -33.8938 |
| SCO | 20.4 | 151.2018 | -33.8885 |
| SCO | 17.3 | 151.2048 | -33.8853 |
