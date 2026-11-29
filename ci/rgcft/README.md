# RGCFT: the Thompson cloud fraction for radiation with mesoscale_reference

RGCFT runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the Thompson
cloud fraction (`cal_cldfra3`, `physics_wrf/module_mp_thompson_cldfra3.F`) in place of the suite's Xu-Randall
`cld_fraction`.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_radt_cld_scheme = 'cld_fraction_thompson'` (the suite would resolve
`'suite'` to `'cld_fraction'`, `mpas_atmphys_control.F:139`). Nothing else is needed: no package or field depends on
the option (`mpas_atmphys_packages.F` does not test it), MPAS accepts it with any microphysics
(`mpas_atmphys_control.F:246-255`), and `driver_cloudiness` calls `cal_cldfra3` with the radiation's copies of
qv, qc, qi and qs, the hydrostatic pressure, t, rho, xland and the cell size `len_disp / meshDensity**0.25` in km
(`mpas_atmphys_driver_cloudiness.F:115-128, 213-223`). `cal_cldfra3` changes the radiation's qc and qi, not the
model's.

Against RGSST, as RGOV and RGOFF: the run lasts `'1_00:00:00'`, `config_sst_update`, `config_sstdiurn_update` and
`config_deepsoiltemp_update` are `false` (as generated), the restart is written every `12:00:00` and the `surface`
stream is `input_interval="none"` (as generated).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).

The scheme keeps no state between steps; `continuity.txt` records the restart run against the forecast.
