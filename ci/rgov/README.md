# RGOV: the physics cadences and the bucket rollover of mesoscale_reference

RGOV runs MPAS-Atmosphere 8.4.2 on RG's 240-km x1.10242 with RG's init (case 7) and the package of RGSST
(`ci/rgsst/README.md`: MPAS's generated default namelist and streams, RGDEF's) for 24 h. It changes how often the
physics runs and turns the accumulation buckets on.

## Changes to RGSST's package

`namelist.atmosphere`, `&physics`:

| Option | RGOV | Generated | What MPAS does with it |
| --- | --- | --- | --- |
| `config_radtlw_interval` | `'01:00:00'` | `'00:30:00'` | LW alarm every 5 steps (`mpas_atmphys_manager.F:467-484`) |
| `config_radtsw_interval` | `'00:20:00'` | `'00:30:00'` | SW alarm every 1200 s, so at steps 0, 2, 4, 5, 7, ... (dt 720 s) |
| `config_conv_interval` | `'00:30:00'` | `'none'` | convection alarm every 1800 s; `n_cu = nint(2.5) = 3` (`:701-702`) |
| `config_pbl_interval` | `'00:24:00'` | `'none'` | `dt_pbl = 1440 s` for the PBL, GWDO, Noah and sea ice, which still run every step |
| `config_bucket_update` | `'00:50:00'` | `'none'` | the rain and radiation bucket alarms, first at 00:50 (`:593-613`) |
| `config_bucket_rainc` | `2.0` | `100.0` (Registry) | `rainc` rolls over into `i_rainc` |
| `config_bucket_rainnc` | `2.0` | `100.0` (Registry) | `rainnc` rolls over into `i_rainnc` |
| `config_bucket_radt` | `5.0e6` | `1.0e9` (Registry) | the 16 radiation accumulators roll over (`mpas_atmphys_update.F`) |

The run lasts `'1_00:00:00'`, and `config_sst_update`, `config_sstdiurn_update` and `config_deepsoiltemp_update`
are `false`, as generated. `streams.atmosphere`: the restart is written every `12:00:00` (generated `1_00:00:00`),
and the `surface` stream is `input_interval="none"`, as generated. Its file names are RGSST's (`x1.10242.*`).

## Phases (`ci/cases.py`)

1. `init`: case 7, RG's namelist and streams.
2. `steps`: 10 steps with the bisection and initdump streams.
3. `forecast`: 24 h with the package's streams: history every 6 h, diagnostics every 3 h, restarts at 12:00 and
   24:00.
4. `restart`: from `restart.2026-10-12_12.00.00.nc` to 24:00, history and diagnostics every 3 h, the checkpoint at
   24:00 (`RESTART_CASES`).

On the restart MPAS starts every physics alarm again at 12:00. The 20-min, 30-min and 1-h alarms keep their phase.
The 50-min bucket alarm does not, because 43200 s is not a multiple of 3000 s. `continuity.txt` records the restart
run against the forecast.
