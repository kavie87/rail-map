# RC.5 network audit candidate

Baseline `v1.1.0-rc.4` on `service-corridor-prototype`. The current work adds a
network-wide audit and rendering changes. The release acceptance gate is open.

- Validated all 1,742 candidate features across 22 service codes in the GeoJSON
  audit. The report includes per-service findings, coordinates, network
  components, surveyed terminal checks and a disposition for each of the 16
  RC.4 proximity candidates. The candidate still has 16 proximity findings.
- T1 and BMT each form one connected component in the selected geometry.
  The surveyed BMT, HUN and T6 route ways replace visual rematching across
  their reviewed relations. The system keeps T1 and BMT in their distinct
  palette colours. Matching parallel bubbles may now cross an infrastructure
  transition when both roads have the same ordered profiles and matching
  transitions. The Olympic Park loop stays protected.
- At unambiguous through joins, display geometry tapers from the original
  signed lane slot to a shared endpoint slot. This applies network-wide.
  It retains route IDs, grade metadata and the underlying surveyed vertices.
- The audit reported 118 source lane steps in RC.4 and 95 in the candidate.
  These counts precede the browser taper. Four possible lane-order changes,
  24 additional service components across the network and nine unmatched or
  distant terminal references still need contextual review. Some components
  are separate freight corridors, and some terminal distances measure to
  a heavy-rail reference for a light rail or Metro platform.
- Playwright captured 766 overlapping browser views at zooms 10 and 12 and
  13 targeted detail views at zoom 18. Across the three zooms MapLibre
  returned all 1,742 audited feature IDs. The systematic walkthrough uses a
  neutral basemap. The separate OpenFreeMap gallery covers the screenshot
  locations and Blacktown. Manual inspection covered targeted views and is
  not an end-to-end acceptance sign-off.
- All 51 Python tests passed, including the 47 existing tests. A rebuild
  reproduced the packaged GeoJSON byte for byte. The existing RC.4 image,
  live routing inputs, `main`, `latest` and production remain untouched.
- Publication is pending. Area-specific evidence is still needed for
  unresolved regional and platform-approach candidates. A browser screenshot
  inventory alone does not clear the visual acceptance gate.

## Reproduce

```sh
python build_service_corridors.py --regional-fallback public/corridors.geojson
python -m unittest discover -s tests
python audit_network.py public/service-corridors.geojson
python tests/network_walkthrough.py public/service-corridors.geojson walkthrough --zoom 10 --zoom 12
```
