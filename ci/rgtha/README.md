# RGTHA: the aerosol-aware Thompson microphysics with mesoscale_reference

RGTHA runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h, with the aerosol-aware
Thompson microphysics (`config_microp_scheme = 'mp_thompson_aerosols'`) in place of the suite's WSM6.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`: `config_microp_scheme = 'mp_thompson_aerosols'` (the suite would resolve
`'suite'` to `'mp_wsm6'`, `mpas_atmphys_control.F:133`). This activates the package `mp_thompson_aers_in`
(`mpas_atmphys_packages.F:92-93`): the scalars `nc`, `nifa` and `nwfa` after `ni` and `nr`, the emissions `nwfa2d`
and `nifa2d`, and the RRTMG shortwave aerosol optics of the water- and ice-friendly aerosols (`aer_opt = 3`,
`mpas_atmphys_driver_radiation_sw.F:531-586`). The suite's PBL is YSU, which does not mix the aerosols.

Against RGSST, as RGOV, RGOFF, RGKF and RGTDK: the run lasts `'1_00:00:00'`, `config_sst_update`,
`config_sstdiurn_update` and `config_deepsoiltemp_update` are `false` (as generated), the restart is written every
`12:00:00` and the `surface` stream is `input_interval="none"` (as generated).

## Initial aerosols

The init runs without `QNWFA_QNIFA_SIGMA_MONTHLY.dat`, so init_atmosphere leaves `mp_thompson_aers_in` off
(`mpas_init_atm_core_interface.F:200-202`) and `x1.10242.init.nc` holds no `nc`, `nifa` or `nwfa`. The model then
finds both aerosols zero everywhere and sets MPAS's exponential profiles and `nwfa2d`
(`init_thompson_aerosols_forMPAS`, `mpas_atmphys_init_microphysics.F:95-253`). The droplet activation table
`CCN_ACTIVATE_DATA` is MPAS-Data's (the build's `tables/`).

## Phases (`ci/cases.py`)

1. `tables`: MPAS's build_tables writes the four Thompson tables (THOMPSON_CASES), which the model runs read.
2. `init`: case 7, RG's namelist and streams.
3. `steps`: 10 steps with the bisection and initdump streams.
4. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
5. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`). The restart reads `nwfa2d`, `nifa2d` and the scalars from the checkpoint
   (`init_thompson_aerosols_forMPAS` returns after the table, `mpas_atmphys_init_microphysics.F:142`).
   `continuity.txt` records the restart run against the forecast.

## RGCPTHA: the aerosol-aware Thompson microphysics with convection_permitting

RGCPTHA is RGCP24 (`ci/rgcp/README.md`: RG's package with `config_physics_suite = 'convection_permitting'`, the
Thompson tables phase, steps 0-10 and a 24 h forecast with history and diagnostics every 3 h and one restart at
12:10) with RGTHA's change, `config_microp_scheme = 'mp_thompson_aerosols'`, added to `&physics` after
`config_physics_suite` (`ci/cases.py` `OPTION_CASES`), and a restart phase from the 12:10 checkpoint to 24:00 (71
steps; history and diagnostics at 15:10, 18:10, 21:10 and the checkpoint at 24:00, `RESTART_CASES`), as RGOML.

The initial aerosols are RGTHA's: RG's init without `QNWFA_QNIFA_SIGMA_MONTHLY.dat`, so the model sets MPAS's
exponential profiles. With the suite's MYNN PBL, `MPAS_to_physics` copies `nc`, `nifa` and `nwfa` into the PBL's
arrays (`mpas_atmphys_interface.F:402-421`), MYNN mixes them (`bl_mynn_mixscalars = 1`, the Registry default;
MMM-physics `bl_mynn_subroutines.F90` mynn_tendencies, the qnc, qnwfa and qnifa solvers), and `physics_get_tend`
adds their tendencies (`mpas_atmphys_todynamics.F:414-422`). Grell-Freitas does not read the aerosols (its `ccn`
is the constant 1500, `module_cu_gf.mpas.F:264`). `continuity.txt` compares the 24:00 checkpoint with the
forecast's 24:00 history in the variables both hold.

## RGTHAG: RGTHA with the GOCART aerosol climatology

RGTHAG is RGTHA (the same package, tables, steps, 24 h forecast and restart phase from 12:00 to 24:00) with NCAR's
monthly GOCART aerosol climatology `QNWFA_QNIFA_SIGMA_MONTHLY.dat` (the MPAS-Atmosphere download page,
`https://www2.mmm.ucar.edu/projects/mpas/QNWFA_QNIFA_SIGMA_MONTHLY.dat`, a WPS intermediate file; input role
`GOCART`) in the init's run directory (`ci/cases.py` `GOCART_CASES`).

- init_atmosphere case 7 finds the file and turns on `mp_thompson_aers_in` (with `config_met_interp = true`,
  `mpas_init_atm_core_interface.F:229-231`); `init_atm_thompson_aerosols` interpolates the climatology horizontally
  to the mesh and, to the start date and MPAS's levels, vertically (`mpas_init_atm_thompson_aerosols.F:34-80`). The
  init file then holds `nwfa` and `nifa` (`Registry.xml:602, 1167-1173`); the climatology itself
  (`*_gocart_clim`) is not written.
- The cold-start model runs find both aerosols non-zero and keep them (`init_thompson_aerosols_forMPAS`, "initialize
  nwfa / nifa using the climatological GOCART data", `mpas_atmphys_init_microphysics.F:169-230`); `nwfa2d` is
  computed from the lowest level as in RGTHA. The restart reads everything from the checkpoint.
- `validate` checks that the init read the package's copy of the file, that `nwfa` and `nifa` in the init file are
  finite, non-negative and not all zero, and that the steps and forecast logs report the GOCART branch for both.
- The reference archive leaves the 225 MB file out of `package/`; `provenance.json` records its SHA-256
  (`gocart_sha256`).

## RGCPTHAS15, RGCPTHADT1 and RGCPTHADT20: other time steps

RGCPTHA with `config_dt` 15 s, 60 s and 1200 s on one rank (`ci/cases.py` `AEROSOL_STEP_CASES`): `mpas_atmphys_driver_microphysics.F` calls
the scheme NINT(config_dt / 90 s) times a step, here once, once and 13 times (RGTHA and RGCPTHA: 7 and 8).

| Case | config_dt | Forecast | Checkpoint | Restart run |
| --- | --- | --- | --- | --- |
| RGCPTHAS15 | 15 s | 10 min, history every 5 min, diagnostics at the start | 00:05:15 | 00:05:15 to 00:10 |
| RGCPTHADT1 | 60 s | 30 min, history every 15 min, diagnostics at the start | 00:16 | 00:16 to 00:30 |
| RGCPTHADT20 | 1200 s | 6 h, both every 3 h | 03:20 | 03:20 to 06:00 |

Steps 0-10 as RGCPTHA. Releases, one case each: `mpas842-dbl-` and `mpas842-sgl-` `rgcpthas15`, `rgcpthadt1` and `rgcpthadt20`, `-001` made on an
Intel and `-002` on an AMD runner, compared with `refcompare`.

## RGCPTHAG and RGTHAGP4: the GOCART climatology with convection_permitting and on 4 ranks

RGCPTHAG is RGCPTHA (RGCP24's package with `config_microp_scheme = 'mp_thompson_aerosols'`, the tables phase, steps
0-10, the 24 h forecast and the restart phase from the 12:10 checkpoint to 24:00) with RGTHAG's init: the
climatology in the init's directory (`GOCART_CASES`), so the cold-start model runs keep the init's `nwfa` and `nifa`
and MYNN mixes them. RGTHAGP4 is RGTHAG with every model run (steps, forecast, restart) on 4 ranks
(`PARALLEL_CASES`, rg_partition's sectors): `init_thompson_aerosols_forMPAS` takes the minimum and maximum of each
aerosol over the ranks (`mpas_atmphys_init_microphysics.F:176-177, 207-208`) and keeps the climatology on every rank.
A restart cannot tell from the checkpoint whether its aerosols came from the climatology or from the profiles
(`mpas_atmphys_init_microphysics.F:142` returns first), so these two cases verify the restart runs of both suites
from a GOCART-initialised checkpoint as well as the cold starts.

## RGTHAG and RGCPTHAG in single precision on one rank (not run yet)

The same two cases with `flavour=single`; nothing in `ci/cases.py` changes. One rank, both aerosols from the climatology in a cold start of 24 h, the
checkpoint of that run at 12:00 (RGCPTHAG 12:10), and a restart from it to 24:00.

What single precision has with GOCART's aerosols on one rank:

| Suite | Aerosols from the init file | Cold start | Restart from its checkpoint |
| --- | --- | --- | --- |
| `mesoscale_reference` | `nwfa` alone (RGTHAW), `nifa` alone (RGTHAI) | 6 h | 03:12 to 06:00 |
| `mesoscale_reference` | **both: RGTHAG** | **none** | **none** |
| `convection_permitting` | both (RGPOG) | 24 steps (4 h) | 24 steps from step 12 |
| `convection_permitting` | both: RGCPTHAG | the first 24 h | the first from 12:10 |

RGTHAG is the gap. A checkpoint does not say which of the two aerosols came from the climatology, so a program that restarts from RGTHAW's checkpoint also takes RGTHAG's.
RGCPTHAG closes no gap: it is RGPOG's configuration over a whole day. Tags: `mpas842-sgl-rgthag-001` and `mpas842-sgl-rgcpthag-001` on an Intel runner, `-002` on an AMD one, then `refcompare`.
