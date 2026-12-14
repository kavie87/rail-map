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
