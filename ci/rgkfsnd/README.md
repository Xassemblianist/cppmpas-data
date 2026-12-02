# RGKFSND: MPAS's soundings on RGKF's forecast

RGKFSND is RGKF (`ci/rgkf/README.md`: RG's mesh x1.10242 and init with RGSST's generated namelist and streams and
`config_convection_scheme = 'cu_kain_fritsch'`, a 24 h forecast with history every 6 h, diagnostics every 3 h and
restarts at 12:00 and 24:00) with RGSND's soundings (`ci/rgsnd/README.md`):

- `namelist.atmosphere`: `config_sounding_interval = '01:00:00'` (generated: `'none'`), a whole number of the 600 s
  steps, so the alarm rings at the start and every hour to 24:00.
- `sounding_locations.txt`: RGSND's eleven stations (`ci/rgsnd/sounding_locations.txt`), copied into the forecast's
  run directory, where `soundings_setup` reads it (`mpas_soundings.F:120-205`).

The forecast writes `<name>.YYYYMMDDhhmm.snd` for each station at 00:00, 01:00, ..., 24:00 (275 files);
`ci/cases.py` (`SOUNDING_CASES`, `validate`) checks that set exactly. It shows the soundings with a single scheme
change of mesoscale_reference: `soundings_compute` reads the state (theta, qv, pressure, the winds, zgrid), which
the convection scheme changes. No steps phase (RGKF has it), no restart phase. The inputs are RG's.
