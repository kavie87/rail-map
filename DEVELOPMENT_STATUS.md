# RC.6 shared display centreline

RC.6 builds on `v1.1.0-rc.5`. At Homebush–Strathfield the RC.5 T1 and BMT
strokes already used the same surveyed Down Main points. Their displayed
slots were −1.5 and +1.5, leaving two empty slots. T2 and T3 ran on separate
surveyed local/suburban roads, with the T2 offset reducing their visible gap.

RC.6 draws T1, T2, T3 and BMT on a single display centreline through the
reviewed Homebush–Strathfield formation. Their four palette colours and route
IDs remain distinct. The rule keeps the approach geometry beyond both ends,
checks that the surveyed roads follow the same corridor, and rejects tunnels
or unsupported grade profiles. Live train routing and the survey inputs do
not change.

The general allocator packs each edge's active colours with one lane step of
separation. The general geometry pass also combines compatible surveyed
Up/Down running roads when operating references, operator, railway type,
grade, two corresponding ends and continuous coverage agree. A displayed
turnout inside a proposed replacement blocks it.

All 55 geometry and regression tests passed. Tests check three cross sections
through the reviewed formation for an identical centreline and four adjacent
slots. Broader end-to-end visual acceptance remains open. RC.5 remains
available for rollback.

Rebuild the GeoJSON with
`python build_service_corridors.py --regional-fallback public/corridors.geojson`.
Use `python tests/browser_spacing.py <output> --neutral` for rendered
cross-sections at zooms 15–18, with the local map server running.
