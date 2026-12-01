# RGSND: MPAS's soundings on RG24's forecast

RGSND is RG24 (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists, a 24 h forecast with history every 3 h and
one restart one step after 12 h) with the soundings of `src/core_atmosphere/diagnostics/mpas_soundings.F` on:

- `namelist.atmosphere`: `config_sounding_interval = '01:00:00'` (generated: `'none'`). The interval is a whole
  number of the 600 s steps, so the alarm rings at the start and every hour to 24:00.
- `sounding_locations.txt` (this directory), copied into the forecast's run directory, where `soundings_setup`
  reads it (`mpas_soundings.F:120-205`: list-directed `latitude longitude name` per line). Its eleven stations cover:
  - a point inside a cell (BOULDER);
  - EDGE: the great-circle midpoint of cells 8653 and 8657 (an edge of the Voronoi mesh), and VERTEX: the
    circumcentre of cells 1609, 3537 and 6413 (a vertex), computed in double precision from the static file's
    coordinates and written with 17 digits, so the nearest-cell search meets distances equal to about one ulp;
  - near the poles (NPOLE at 89.99 N, SPOLE at 89.95 S);
  - a name with a blank (`'NEW YORK'`, quoted), a double-quoted name with tab separators (SYDNEY), comma separators
    (SPOLE), `d` and `E` exponents with a 10-character name (ANCHORAGE_, the longest `soundings_compute` writes
    into its 10-character station id), a longitude above 180 with values that round at the second decimal
    (RIO), words after the name, which the read ignores (LONDON), and a latitude of `-0.0` (EQUATOR).

The forecast writes `<name>.YYYYMMDDhhmm.snd` for each station at 00:00, 01:00, ..., 24:00 (275 files);
`ci/cases.py` (`SOUNDING_CASES`, `validate`) checks that set exactly. No steps phase (RG24 has it). The inputs are
RG's.
