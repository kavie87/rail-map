# Railway geometry audit

This map draws passenger services on shared corridor centrelines.
Where a cached OpenStreetMap railway extract is available, each route is moved onto the track it follows before the colours are seated.
A nearby track is only a candidate. It is used when the path can follow connected ways of the right kind.
Passenger routes ignore a freight track when a passenger track is also in range. Freight routes do not move onto the passenger railway.
Metro and light rail are not matched to heavy rail. Up and down passenger tracks fold together only when they are within 12 metres and are the same kind of railway, including tunnel, bridge and layer.
OpenFreeMap draws its railways from the same OpenStreetMap source, via OpenMapTiles.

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
| T1 | 569.7 | 118.9 |
| T2 | 719.0 | 90.9 |
| T3 | 225.1 | 44.1 |
| T4 | 218.6 | 62.2 |
| T5 | 282.2 | 81.0 |
| T6 | 16.2 | 8.0 |
| T7 | 3.7 | 3.7 |
| T8 | 514.9 | 72.1 |
| T9 | 241.7 | 73.6 |
| BMT | 364.5 | 192.5 |
| CCN | 584.6 | 168.2 |
| SCO | 321.8 | 138.5 |
| SHL | 340.7 | 173.2 |
| HUN | 473.2 | 217.2 |
| REG | 3662.4 | 3310.9 |
| M | 131.7 | 110.7 |
| FR | 58.0 | 58.0 |
| L1 | 12.4 | 12.4 |
| L2 | 4.8 | 4.8 |
| L3 | 4.8 | 4.8 |
| L4 | 21.6 | 10.6 |
| NLR | 2.6 | 2.6 |

Shared corridor pieces: 703.
Route shapes moved onto an OpenStreetMap track: 3585.
Share of each shape that found a track of the right kind: REG 100%, T1 99%, T9 100%, T5 99%, T2 99%, T8 99%, T4 99%, T3 99%, FR 100%, SHL 100%, L1 100%, BMT 100%, HUN 100%, T6 100%, M 100%, CCN 100%, L3 99%, L2 99%, SCO 100%, T7 100%, NLR 100%, L4 100%.
Sections matched further than 16 m from the centreline: 0.

## What the extract showed

- The railway graph is the 14 December 2026 Geofabrik Australia extract, cached locally. It is not fetched again when the map runs.
- Sydney Metro ways in that extract are `railway=subway` (operator Metro Trains Sydney), usually in tunnel or on a bridge. They stay a separate kind from heavy rail.
- Freight follows a named freight track when one is within 32 m. Where the saved freight shape is sitting on a track that is not tagged freight, that track is used too. The Sefton–Chullora goods line is one of those: OpenStreetMap names it a goods line, tags the operator as ARTC, and the saved shape is within a metre of it. A Sydney Trains or RailCorp main line is not used as the freight track.
- The ARTC network-configuration page names the Southern Sydney Freight Line, the Sydney Metropolitan Freight Network, and the interstate main line through Macarthur, Moss Vale, Unanderra and Newcastle. It also publishes a Hunter Valley network map. It does not list suburban Sydney Trains corridors, and those are not labelled ARTC. An OSM operator tag is recorded as a tag, not turned into a second colour.
- At Glenfield the freight line sits further from the station than the passenger mains. At Epping the metro is a tunnel on layer -4 beside surface heavy rail. At Chatswood both are on the bridge and the metro is still tagged subway. At Strathfield the passenger formation is wider than 12 m, so only the near up and down tracks fold. Outer roads keep their own centreline.
- The Olympic Park balloon is seven branch ways east of longitude 151.0725. It is stored for the diagnostic view and is not part of the T7 passenger line.
- A route that changes between bridge, tunnel and open track is split at that change, so each piece keeps the profile of the track it is on.

## Checked on the local map

Strathfield stays parallel and the western branch leaves the main corridor cleanly. Lidcombe keeps the through colours together, with the grey Olympic spur leaving south and the Liverpool line leaving the other way. Glenfield keeps T2, T5 and T8 together, with the charcoal freight line on its own track to the east. The Olympic Park grey line stops at the station platforms. At Epping the teal metro stays off the red northern line through the station. Where a colour joins or leaves, the remaining lanes shift by a fraction of a slot. Those junctions did not open a gap. South Coast and Central Coast pieces stop where T4 and T9 already draw that colour. Regional, the Hunter and the rest of the freight network were matched in the build and were not walked kilometre by kilometre on screen.

A later pass also looked at Central and the city loop, the Harbour Bridge and North Sydney, Chatswood, Hornsby, Granville, Harris Park, Parramatta, Regents Park, Sefton, Bankstown, the southwest from Liverpool through Glenfield to Leppington, Campbelltown and Macarthur, Sydenham, Wolli Creek, the airport, and Hurstville. The colours stay on their own corridors.

Clarendon was a short step because one saved sample sat between two connected Richmond line ways and was drawn as the old point. The matcher now stays on a shared-node connection out to the same 45 m already used to stay on the current way. T1 and T5 share that centreline. The saved shape is still about 35–42 m north of the railway there, and that offset is kept because the OpenStreetMap track is the railway.

Milsons Point was a second T9 centreline on the Harbour Bridge. The return working faced the other way, so it did not join the corridor, and a bridge-tagged piece had been given the profile of the rest of the shape. Return workings now share the centreline, and a bridge or tunnel change splits the piece. T1 and T9 stay one pair across the bridge. The long chord on the bridge is the OpenStreetMap way, not a point added by the map.

The freight gap was 5.5 km on tracks the saved shape was already touching. The Sefton–Chullora goods line is named as a goods line with an ARTC operator tag, so the old rule skipped it. It is now drawn on that track. A Sydney Trains or RailCorp main is still refused as a freight track. The ARTC network-configuration page names the Southern Sydney Freight Line, the Sydney Metropolitan Freight Network, and the interstate line through Macarthur, Moss Vale, Unanderra and Newcastle, plus a Hunter Valley map. Suburban corridors are not labelled ARTC from that page. Per-line deviation is in `docs/route-match-report.md`.

## Freight classes

The charcoal line is only the dedicated freight overlay. A Sydney Trains or RailCorp operator tag does not mean a freight train cannot use that railway. It does mean that railway is not a second charcoal copy of a passenger line.

- Dedicated ARTC, from the ARTC network-configuration page (maps dated 28 December 2024) and from an OSM `operator=ARTC` tag: Southern Sydney Freight Line, Sydney Metropolitan Freight Network, the Sefton–Chullora goods line, and the interstate main line through Macarthur, Moss Vale, Unanderra and Newcastle. The Hunter Valley has its own ARTC network map. Those names are the verified boundary. Suburban Sydney Trains corridors are not on that page and are not labelled ARTC.
- Dedicated freight that is not labelled ARTC: the short RailCorp branch at Flemington that the goods shape already sits on. It is drawn as freight. It is not called ARTC.
- Shared passenger and freight: the passenger colour already on that corridor. No second charcoal line.
- Passenger-only, for this overlay: a RailCorp or Sydney Trains `usage=main` way is not a freight-overlay candidate. Shared access stays on the passenger colour.
- Private sidings: used only when the saved freight shape is within 8 m of a siding or spur. They are not guessed from a nearby freight name.
- Unknown: a way with no operator stays unknown. An OSM operator tag is recorded as a tag. It is not turned into a colour and it is not filled in where the tag is missing.

Freight shape coverage in this build is 100%. The earlier sample report still has 0.1 km unmatched inside those shapes, in 3 gaps, with no sample further than 24.5 m. Nothing in that remainder is over 25 m.

## Stations

Official stop coordinates were compared with the drawn corridors. They were not moved. This map does not draw its own station dots. The coordinates are used for search, the "at station" label, and timetable paths. Basemap station names come from OpenStreetMap.

Of 385 stops whose name contains "Station", none in the matched network is more than 150 m from a drawn corridor. The furthest Sydney one is Cronulla, 66 m south of the end of the T4 track. Blacktown is 29 m from the T1/T5/CCN corridor. Central is 16 m. Clarendon is 5 m and Milsons Point is 6 m. Newcastle Interchange, Bomaderry, and the other watched stations are within 9 m. Two coach stops share a coordinate with a bus stop. They are not rail stations. No display anchor was added.

## Colours

The poster palette is unchanged. Regional stays indigo `#312E81`. Southern Highlands stays `#4F9F45`. South Coast is drawn in the T4 blue `#005BA4` where it continues that line. Central Coast stays `#D21F2F`, the same red as T9, and is not drawn again on a segment T9 already covers.

No change is warranted:

- T1 `#F99D1C` and BMT `#F6A81B` are the closest pair. They are the western family on purpose.
- T1 `#F99D1C` and T3 `#F26521` stay distinct.
- T9 and CCN sharing `#D21F2F` is the same-colour rule, not a clash to recolour.
- T4 and SCO sharing `#005BA4` on the map is the same rule. The South Coast source value `#0083BF` is not shown as a second blue.
- T8 `#00964C` and SHL `#4F9F45` stay different greens.
- T7 `#6F818E` and freight `#3A3F46` stay different greys.
- Regional `#312E81` stays clear of T4 blue and T5 `#C42490`.

The legend swatches, the line features, the train dots and the route badges read these same values. The Official colours control restores them. It does not load a second Transport for NSW palette.

## What was looked at, and what was measured

Measured across the whole network: match distance to the OpenStreetMap track, station distance to the drawn corridor, Olympic Park longitude (the spur still ends at 151.07206), and the unit tests.

Looked at on the local map, with the corridors file this build wrote: Clarendon, the Harbour Bridge at Milsons Point, Blacktown and the Richmond branch, Cronulla, Newcastle, Wollongong, Moss Vale, and the Sydney basin at zoom 9. The same session had already looked at Strathfield, Lidcombe, Glenfield, Olympic Park, Epping, the city, Chatswood, Hornsby, Parramatta, Granville, Sefton, Bankstown, Liverpool, the airport, Hurstville and Macarthur.

Not walked kilometre by kilometre, because the match report already puts Blue Mountains, Central Coast, South Coast, Southern Highlands and Hunter medians at 0.2 m: Penrith and Emu Plains, Lithgow, Woy Woy, Gosford, Maitland, Scone, Dungog, Sutherland, Waterfall, Helensburgh, Port Kembla, Kiama, Bomaderry and Goulburn. Their station points sit within 9 m of the corridor, apart from the deviations called out below.

The map stayed responsive with 316 to 321 live trains. The corridor file is 6,130 features and 3.2 MB. The previous corridor file was 3,776 features and 2.5 MB. The extra pieces are the bridge and tunnel splits. The container serves that file from disk. It does not download or rebuild the OpenStreetMap extract at startup.

## Deviations kept on purpose

A large distance from the saved GTFS shape is not treated as a wrong match when the OpenStreetMap track is the railway.

- Clarendon, about 35–42 m: the saved Richmond shape runs north of the rails. The step is gone. The offset remains.
- Town Hall, Central and Circular Quay, about 30–40 m: the saved shape sits off the viaduct and the city tunnels. The drawn lines follow the OpenStreetMap track.
- T7, 30.1 m and 27.6 m on the spur: both are west of longitude 151.0722. The balloon loop is not part of the passenger line.
- Regional samples out to 49 m, including Victoria, Queensland and the west: the matched track is the one the shape is nearest to. They were not pulled back onto the saved shape.
- Freight remainder, 0.1 km in 3 gaps, maximum 24.5 m: under the 25 m line. The freight strokes themselves all found a track.

## Not done in this build

- Stations stay on their GTFS coordinates. They were not moved.
- Live trains still use the reported position. They are not pulled onto a coloured lane.
- This document's release candidate is a version tag. It does not replace `ghcr.io/kavie87/rail-map:latest` or the live site.

## Sources already in the line file

- Transport for NSW Sydney Trains route GeoJSON, CC BY 4.0.
- Transport for NSW GTFS route shapes for regional services.
- OpenStreetMap route relations previously saved for intercity, metro and light rail. © OpenStreetMap contributors, ODbL.
- Dedicated freight centrelines saved in `data/freight.geojson`.

Basemap tiles are © OpenStreetMap contributors, via OpenFreeMap.
