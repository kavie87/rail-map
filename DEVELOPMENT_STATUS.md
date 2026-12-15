# Stable release work in progress

The display generator now checks each colour separately for close parallel
alternatives with the same endpoints and infrastructure profile. This handles
cases where the adjacent colours differ between two already-connected paths.
It preserves unverified alternatives and all 576 shared T1/BMT edges.

Regents Park is continuous through the surveyed Southern Sydney Freight Line
and ARTC crossover into the Sefton–Chullora Goods Line. The overlay uses seven
surveyed ways, including the grade-separated section, and removes the two
obsolete ends without reclassifying the passenger fork. The freight graph
went from four components to three. The two residual component findings
remain under review. In particular, the apparent short gap near Marrickville
is between different surveyed roads, and the available ARTC crossover
connects them farther east.

The live badge uses one normal space before the dynamic count. Other visible
mojibake in the banner, train details and corridor popup was also corrected.
All 65 automated tests pass. All 196 Olympic Park loop edges were preserved.
Focused Chrome checks covered Regents Park, Stanmore, Burwood and Olympic
Park. The browser also verified the separate T1 and BMT filters and the live
badge format with a simulated count.

The network audit covers 1,705 features and reports 32 sustained parallel
candidates, zero shared-edge lane reversals and zero short lateral jumps.
Twenty proximity candidates concern T9 and CCN. The previous audit already
flagged them, but RC.8 retained their separate surveyed roads to remove a
synthetic crossing. The two red strokes therefore still appear around
Stanmore. The final colour-aware fold cannot safely replace these routes
because the parallel section lacks two proven shared anchors in the display
graph. This is a release blocker under the one-stroke acceptance criterion.

Docker smoke testing could not run because Docker is unavailable in this
workspace. No live TfNSW credential or local feed configuration was available.
The last published main image remains the RC.8 build. Stable v1.1.0 has not
been published.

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
