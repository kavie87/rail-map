# RC.3 development status

## Candidate

- Branch `service-corridor-prototype`, developed from `1c2c696`.
- RC.2 comparison commit `c38e1466fd3ba757ff5cbb946d64a2bd5c603b6e`.
- The replacement generator, reviewed route and formation data, generated
  overlay, MapLibre integration, regression tests, and RC-specific Portainer
  configuration are in the development checkout.
- The packaged candidate has 1,792 features. Its SHA-256 is
  `def20fe16210ddf1c8cfa3456291db90dae79fc7486cc1eef0b3fbd3796aab79`.
- The original corridor generator and RC.2 comparison geometry are retained.
  The application still uses the original train tracking inputs and server.

## Tests executed

| Check | Result |
| --- | --- |
| `python -m unittest discover -s tests` | 42 passed, including 25 pre-existing tests |
| Python bytecode compilation and `git diff --check` | Passed |
| NSW overlay regeneration using a different Python hash seed | Byte-for-byte identical |
| Local application smoke test | Served the map, overlay, status, vehicle and trip endpoints |
| Playwright with Chrome and the OpenFreeMap Streets style | 41 before and 41 after screenshots over 20 locations |
| Browser service filtering | T4 alone, SCO alone and both together each displayed the shared stroke. Deselecting both hid it. Dark basemap reload restored the service and train sources. |
| Browser layer order and numeric expressions | Railway rendered above bridge and building geometry and line-following labels. No null-number warning in the final run |

The displayed Illawarra corridor has one blue T4/SCO stroke at Sydenham,
Wolli Creek, Arncliffe and Hurstville. The airport tunnel has one T8 stroke.
Richmond, Clarendon and Windsor show parallel T1 and T5. The Leppington
branch carries T2 and T5, with T8 continuing separately through Glenfield
towards Macarthur and freight visible on dedicated geometry. The Olympic Park
balloon shows a closed T7 circuit and the approach to Lidcombe. Milsons Point
and the Harbour Bridge show one stroke per colour. Cronulla shows blue on the
mapped terminal approach. The Epping Metro and Randwick L2 routes were
inspected separately from suburban services.

## Limits and remaining validation

- Some platform approaches and junctions at Central and Redfern still bring
  separate strokes very close together. Lane positions are stable through
  each unbranched chain and can change when a route moves onto another chain.
  Ambiguous track pairs elsewhere stay in the overlay until their shared
  formation can be verified.
- The candidate uses a pinned NSW extract and retains RC.2 long-distance
  regional geometry outside that scope. The cross-state routes were not freshly
  matched street by street.
- The local HTTP smoke test and synthetic GTFS-Realtime decode passed. Live
  TfNSW network requests and scheduled timetable ingestion need a separate
  test API key.
- Docker and Podman were unavailable. WSL returned `E_ACCESSDENIED`.
  The existing GitHub Actions image workflow and the Portainer configuration
  were reviewed. Image build and container smoke tests remain pending.
- RC.3 publication requires approval. Production, `main`, the `latest`
  image and the existing containers were untouched.
