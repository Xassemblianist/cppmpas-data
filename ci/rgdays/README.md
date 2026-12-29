# Two days of other weather: a storm in September, the cold of January

RG60L's and RGL60's set-ups (`mesoscale_reference`, 60 km, 360 s) on other GFS analyses than RG's of 2026-10-12. 12 steps; `WEATHER_CASES` in `ci/cases.py`. **None has run yet.**

| Case | Runs like | Start | What it is for |
| --- | --- | --- | --- |
| RG60STM | RG60L | 2023-09-10 12 UTC | rain in two storms: Daniel at the coast of Libya (32.0 N, 21.5 E, 996 hPa) and Lee in the Atlantic (21.75 N, 61.0 W, 970 hPa) |
| RGL60STM | RGL60 | the same | both storms lie in the region; boundaries at 12 and 18 UTC |
| RG60WIN | RG60L | 2025-01-25 00 UTC | snow, sea ice, ground below -30 C at the start and at the end, ice clouds at the end |
| RGL60WINR | RGL60 | the same | boundaries at 00 and 06 UTC; restarted after step 6, with `reference_time` of `lbc_in` = the forecast's start |

The job fails (`validate_weather`) if no cell within 300 km of a storm's centre gets 0.1 mm of rain in the 72 minutes, or if one of the winter's five fields is nowhere there at the end of a run (snow, sea ice and cold ground also at the start).
The centres are the lowest sea-level pressures of the analysis.

The four first-guess files (`rg-gfs-20230910T12.wps`, `rg-gfs-20230910T18.wps`, `rg-gfs-20250125T00.wps`, `rg-gfs-20250125T06.wps`, 818 MB each) are WPS 4.6.0 ungrib with `Vtable.GFS` of
`gfs.<day>/<hour>/atmos/gfs.t<hour>z.pgrb2.0p25.f000` and `.f006` from `noaa-gfs-bdp-pds`. They have the 197 fields, levels, grid and order of RG's file. They must be in the `inputs` release before a job starts.
