# RC.4 development status

## Scope

RC.4 continues the RC.3 overlay on `service-corridor-prototype`. The baseline is
`v1.1.0-rc.3`, commit `a01fe325ee8bfa5b4a4b16e0a01aa6257da9edd5`.
RC.3 remains the rollback image. The six referenced screenshots were unavailable
to the development session. The browser comparison uses matching RC.3 and RC.4
views at the named locations.

- **Cronulla.** The selected RC.3 track reached the end of the shorter running
  road. A reviewed four-metre display join at the platform approach uses the
  longer surveyed passenger road through the terminus. It excludes adjacent
  yard roads and leaves the live and scheduled route inputs unchanged.
- **Campbelltown and Macarthur.** Surveyed SHL ways place the light green service
  on the same running road as dark green T8 after the platform approaches. Each
  colour gets one lane. T8 terminates at Macarthur, SHL continues and the
  dedicated freight alignment remains separate.
- **Granville and Harris Park.** The lane generator follows a continuing
  reviewed route through junction nodes. A short display transition brings the
  two T2 approaches into the common lane at their actual merge nodes. The
  Parramatta and Leppington approaches and the T5 Y Link remain present.
- **Homebush West.** The two grey strokes were the Up and Down West Fork T7
  approaches. The overlay now uses one surveyed stem until the physical balloon
  legs separate. The closed balloon and its separately surveyed legs remain.
- **Church Street.** T1 amber and BMT gold are distinct services. The rendered
  view and survey show both, with no confirmed redundant amber stroke there.
- **Town Hall.** A tapered display offset separates the Shore, City Outer and
  Eastern Suburbs bands from the City Inner and the George Street tram lines.
  The maximum visual shift is 10 m. The surveyed geometry and underground
  profiles are kept in the source.
- **Network-wide.** A reviewed Redfern–Strathfield running-road span combines
  T9 and CCN into a common red stroke after their separate Central approaches.
  The Wollongong–Port Kembla visual variant follows the surveyed direction
  shared with the southbound SCO service. Both audits are reproducible from
  the committed files.

## Validation

- `python -m unittest discover -s tests` passed all 47 tests, including the 42
  RC.3 tests and five new regression tests.
- Playwright and Chrome captured paired views at 25 locations, including the 20
  RC.3 acceptance locations. Locations were checked at zooms 13 and 16, with
  eight additional paired zoom 18 views. The filter check selected and hid the
  shared T4/SCO stroke and switched the map to the dark basemap.
- The same-colour audit inspected every feature without filtering out regional,
  freight, Metro or light rail. It reported zero identical edges within the
  same colour, network and infrastructure profile in both builds. Sustained
  parallel candidates fell from 34 to 16. The candidate list is a review queue,
  since proximity and heading alone cannot establish a shared formation.
- The terminal audit checked 43 of 48 route-end references against the committed
  stop centroids. The five unmatched names require a modal stop reference.
  Cronulla's centroid is 4.4 m from the new display line. Larger distances
  included light rail or Metro served from separate platforms near heavy rail
  centroids. No further suburban heavy-rail truncation was confirmed in that
  check.
- This work uses the same pinned Geofabrik NSW snapshot and regional fallback
  as RC.3. No change was made to the live train routing inputs.

## Remaining limitations and release

- Parallel candidates remain, including different physical legs of the
  Olympic Park balloon, the Richmond and western branches after the T1
  turnout, and the Hunter routes after the Main North and North Coast junction.
  Some regional and shared red/blue approaches still need track-level review
  before they can be classed as duplicates.
- The browser run used map-only mode. Docker image build, container smoke test
  and live TfNSW feed verification remain pending.
- RC.4 is prepared for isolated deployment testing. Publishing the
  `v1.1.0-rc.4` tag and versioned image requires approval. No production,
  `main`, or `latest` changes were made.
