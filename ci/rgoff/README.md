# RGOFF: single schemes off and the albedo switches under mesoscale_reference

RGOFF runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h. It switches single schemes
of the suite off, and switches the albedo options and the YSU top-down mixing.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`:

| Option | RGOFF | Generated | What MPAS does with it |
| --- | --- | --- | --- |
| `config_convection_scheme` | `'off'` | (`suite`: `cu_ntiedtke`) | no convection; its package `cu_ntiedtke_in` is off |
| `config_gwdo_scheme` | `'off'` | (`suite`: `bl_ysu_gwdo`) | no gravity-wave drag over orography |
| `config_radt_cld_scheme` | `'off'` | (`suite`: `cld_fraction`) | `physics_namelist_check` sets `cld_incidence` for the radiation (`mpas_atmphys_control.F:279-289`) |
| `config_sfc_albedo` | `false` | `true` (Registry) | the background albedo from `LANDUSE.TBL`, Noah's `USEMONALB = .false.` |
| `config_sfc_snowalbedo` | `false` | `true` (Registry) | Noah's snow albedo from `VEGPARM.TBL` (`maxalb`) |
| `config_ysu_pblmix` | `true` | `false` (Registry) | YSU's top-down mixing in cloudy PBL tops |

The run lasts `'1_00:00:00'`, and `config_sst_update`, `config_sstdiurn_update` and `config_deepsoiltemp_update`
are `false`, as generated. `streams.atmosphere`: the restart is written every `12:00:00` (generated `1_00:00:00`),
and the `surface` stream is `input_interval="none"`, as generated. Its file names are RGSST's (`x1.10242.*`).

`config_frac_seaice = false` is not in RGOFF: MPAS 8.4.2 stops with a segmentation fault in the first step with it
on this mesh. `seaice_to_MPAS` (`mpas_atmphys_driver_seaice.F:387-405`) blends every cell with `0.5 <= xice <= 1`
with the surface layer's open-water arrays (`cpm_sea`, `chs_sea`, ...). `allocate_sfclayer` allocates those only
when `config_frac_seaice` is true (`mpas_atmphys_driver_sfclayer.F:150-185`).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).
