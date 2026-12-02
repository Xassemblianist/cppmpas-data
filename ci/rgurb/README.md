# RGURB: config_urban_physics = true with Noah-MP

RGURB runs MPAS-Atmosphere 8.4.2 on NCAR's 120-km x1.40962 with RG120's init (case 7) and RGDEF's package
(`ci/rgdef/README.md`: MPAS's generated default namelist and streams) for 24 h, with RGNMP's change
(`config_lsm_scheme = 'sf_noahmp'`, `ci/rgnmp/README.md`) and `config_urban_physics = true`.

## What config_urban_physics does in MPAS v8.4.2

MPAS runs no urban canopy model. `physics/physics_wrf/module_sf_urban.F` (SLUCM), `module_sf_bep.F` and
`module_sf_bep_bem.F` are compiled, but only Noah's WRF driver calls them (`module_sf_noahdrv.F:1314-1426, 1595,
1628`), and MPAS passes it `sf_urban_physics = 0`, a parameter (`mpas_atmphys_driver_lsm.F:37-38`; the sea-ice
driver too, `mpas_atmphys_driver_seaice.F:28`). YSU gets `flag_bep = .false.`, `idiff = 0`
(`mpas_atmphys_vars.F:377-382`). No URBPARM.TBL is read, and the Registry has no urban field, so the restart holds
no urban state.

The only reader of the option is Noah-MP's init (`mpas_atmphys_lsm_noahmpinit.F:281-286`):
`mpas_noahmp%sf_urban_physics = 1`. That is set after `NoahmpIOVarInitDefault` (`:68`), so the urban arrays and
`iri_urban` are never allocated or set (`NoahmpIOVarInitMod.F90:329, 716-718`): `iri_urban` keeps the module
variable's 0. With MODIS land use, a cell is urban when `ivgtyp == ISURBAN = 13` or `ivgtyp > URBTYPE_beg = 50`
(`NoahmpTable.TBL:239, 246`). With `sf_urban_physics = 1` an urban cell:
- takes `VegType = NATURAL = 14` (cropland/natural vegetation mosaic) instead of 13 for every vegetation table,
  and `gvfmax = 96 %` for that step (`ConfigVarInTransferMod.F90:129-139`; `FlagUrban` stays true);
- gets the vegetated initial state (`lai >= 0.05`, sai, leaf, stem, root and wood mass from `SLA_TABLE(13)`) on a
  cold start instead of zeros (`NoahmpInitMainMod.F90:154-176`; not on a restart, `mpas_atmphys_lsm_noahmpinit.F:336`);
- would be irrigated in May-September at 21-23 h solar time with `iri_urban == 1` (`NoahmpDriverMainMod.F90:186-197`),
  which never holds.

So the single urban option MPAS supports is this Noah-MP switch (`sf_urban_physics = 1`); neither SLUCM nor
BEP/BEM runs. With Noah (`sf_noah`) the option has no effect.

## Mesh

x1.10242 (RG) has no urban cell: its `ivgtyp` (MODIFIED_IGBP_MODIS_NOAH) has no category 13 or > 50. x1.40962
(NCAR's static file) has six: cells 1792, 15755, 30397, 33662, 37299 and 40191 (1-based; near Nagoya, Los Angeles,
New York, Johannesburg, Hong Kong and Tokyo). It is the cheapest public mesh with urban cells and the mesh of
MPAS's generated defaults (RGDEF).

## Changes to RGDEF's package

`namelist.atmosphere`, `&physics`: `config_lsm_scheme = 'sf_noahmp'` and `config_urban_physics = true` after
`config_physics_suite`; the `&physics_lsm_noahmp` record keeps its generated Registry defaults.
`streams.atmosphere`: the restart every `12:00:00` (generated: `1_00:00:00`). Everything else is RGDEF's
(`config_dt = 720.0`, history every 6 h, diagnostics every 3 h).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG120's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and 24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).
