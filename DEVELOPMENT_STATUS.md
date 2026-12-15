# Stable v1.1.0

T9 and CCN use one #D21F2F stroke on the shared Inner West corridor from
the surveyed Newtown crossover to the existing common alignment at
Strathfield. The display overlay follows the surveyed route through the
junction and preserves both route identifiers and filters. The Central
approaches and the Hornsby terminating and through roads remain separate.
The change applies to display geometry. Live routing inputs are unchanged.

The full-network audit inspected 1,682 generated features across 22 service
identifiers. It reported zero shared-edge lane reversals, zero short lateral
jumps, and 18 proximity candidates compared with 32 before the correction.
Six red pairs remain on the separate Central and Hornsby approaches. The
other 12 are existing turnout, loop, legacy source and variant candidates.
The audit retains 101 raw offset transitions, 15 separate service components
and nine terminal-reference findings for inspection. The gold T1/BMT and
Olympic Park balloon retain all 576 and 196 respective edges from RC.8.

The Regents Park freight link follows the Southern Sydney Freight Line and
the ARTC crossover onto the Sefton–Chullora Goods Line. Its two obsolete
ends were removed using surveyed tie-ins. The resulting freight graph has
three components. Near Marrickville the two short-gap endpoints are on
different surveyed roads with a separate crossover farther east.

The live badge displays a normal space after Live and retains its original
count source. Browser checks verified a single red stroke on the shared
corridor, the Newtown and Hornsby approaches, and the Stanmore stroke with
either service enabled, both enabled, and both disabled. Focused checks
also covered Burwood, Regents Park and the T1/BMT filter. All 66 automated
tests passed. The image build runs a packaged-server smoke test before
publishing. That test also passed against the local server. No TfNSW key was
available for a real feed test.

The rollback reference is `rollback/pre-v1.1.0`, at RC.8 main commit
`dd9dfcec3e441b54e5ff00c372559f797321283c`. The previous main image is
`ghcr.io/kavie87/rail-map@sha256:4394ec7c9020ba592d9e25efa169ab8cdd5337c158f07b3c09dcf60726154793`.
The existing `v1.1.0-rc.8` image also provides a versioned rollback.

# RC.8 railway lane and junction validation

## Geometry

- The two colours on a shared through route now keep the same direction at
  unambiguous junctions, including Town Hall's L2/L3 pair. The surveyed L1
  crossing remains visible.
- At Redfern, the previous display splice connected the CCN Main road to the
  T9 Suburban road through a synthetic diagonal. The approach-angle check
  now keeps both surveyed roads. Through bundles retain their direction
  across a surveyed layer boundary, and BMT keeps its side of the bundle
  where the shared T1/BMT stroke ends.
- At a same-colour fork, the browser can ease the diverging stroke to the
  established trunk's slot when the route identity and heading establish
  continuity. The trunk stays in its existing lane.
- Legacy regional geometry can use a surveyed edge when the endpoints and
  all intermediate vertices identify a unique edge to within 65 centimetres.
  That resolves alternating BMT/REG overlap around Bathurst caused by
  rounding and segmentation, without touching the surveyed BMT track.
  Ambiguous matches and connected diverging branches retain their geometry.
- Burwood uses the surveyed approaches. All 576 RC.7 shared T1/BMT edges and
  all 196 Olympic Park loop edges were verified against RC.7. The T1 and BMT
  legend and filter identities remain separate. The changes are in the
  display overlay and renderer.

## Audit results

The generator produced 1,703 features across 22 service identifiers.
The audit reports zero shared-edge lane-order reversals and zero short
lateral-jump candidates. Of the original 117 raw offset steps, 42 are absent
and 75 meet with an eased browser offset. The final audit reports 103 raw
steps, including 28 at newly segmented joins. All 103 were checked against
the renderer and meet within 0.05 lane slots. The final raw steps comprise
54 bundle-width changes, 48 infrastructure-profile boundaries and one
same-colour junction split.

There are 32 proximity candidates. Twenty are the surveyed CCN Main and T9
Suburban roads restored after removing the forced splice. Four identify
opposing Olympic Park loop legs. The remaining eight concern T1 and T2
branch/approach pairs, HUN and SCO route variants, the T4/SCO approach and
one legacy regional pair without surveyed confirmation. Proximity alone is
insufficient to replace those alignments. The audit also lists 16 separate
service components and nine terminal reference checks. These are carried as
source coverage and reference findings.

## Browser and tests

The neutral-basemap Chrome walkthrough covered the entire overlay at zooms
10 and 12 in 766 overlapping views. The transition and proximity findings
were captured in 216 separate views at zooms 15 and 18. Seventeen short
features omitted from zoom-12 readback were recovered at zooms 16 and 18.
MapLibre returned all 1,703 features across the acceptance captures. Burwood, Redfern and the
Town Hall light-rail junction were also checked at each zoom from 15 to 18.
This acceptance applies to the rail overlay and uses a neutral map style to
make close strokes visible. Live feed behavior was outside this validation.

All 63 regression tests pass, including coverage for sharp approach
rejection, a shared-edge reversal, a surveyed layer transition and
differently segmented regional geometry. Browser checks covered the shared
gold filter and eased trunk and fork joins. RC.8 remains unpublished.

# RC.7 shared T1 and BMT display

The shared T1/BMT stroke uses `#F99D1C` and retains both service identifiers
and surveyed route IDs. It appears with either filter enabled. The solo BMT
branch retains `#F6A81B`. Neither service's legend entry, live feed colour,
routing geometry or branch coverage changes.

An edge-level comparison with RC.6 verified the original 2,496 T1 and
5,426 BMT edges, including all 576 shared edges covering 28.467 km.
Every shared edge is grouped. The emitter counts the shared stroke once
when packing adjacent service colours.

All 56 tests passed. Chrome confirmed separate legend entries, each separate
filter and the combined filter. The shared corridor was captured and reviewed
in 51 overlapping neutral-basemap views at zooms 13 and 15. All 39 shared
features appeared in the browser readback. Streets views were checked
separately at Strathfield at zooms 13, 16 and 18. The footprint of the
grouping is the shared alignment in the current surveyed overlay.
