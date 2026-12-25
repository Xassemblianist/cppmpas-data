# RGIV and RGCPIV: the physics call intervals

RGOV, RGCPOV and RGCD* change MPAS's physics intervals and buckets to one set of values at `config_dt` 720 s. These cases take
other values, chosen by how an interval meets the time step (`INTERVAL_CASES` in `ci/cases.py`). The package is RG's
(RGCPF10's mesh and set-up for RGCPIVF) with only these options changed; an option the package's namelist lacks is added after
`config_bucket_update`.

| Option | default | RGIVA | RGIVB | RGIVC | RGCPIVA | RGCPIVB | RGCPIVF |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `config_dt` (s) | 600 (RG) | | 400 | | | | 60 |
| `config_radtlw_interval` | 00:30:00 | 00:15:00 | 01:00:00 | 00:05:00 | 01:00:00 | 00:17:20 | 00:15:00 |
| `config_radtsw_interval` | 00:30:00 | 00:15:00 | 00:06:40 | 00:02:30 | 01:00:00 | none | 00:15:00 |
| `config_conv_interval` | none | | 01:30:00 | 00:04:00 | 00:25:00 | 00:05:00 | 00:05:00 |
| `config_pbl_interval` | none | | 01:00:00 | 00:07:10 | 01:00:00 | 00:07:10 | |
| `config_bucket_update` | none | | 00:50:00 | 00:03:20 | 00:35:00 | 01:00:00 | |
| `config_bucket_radt` (J m-2) | 1.0e9 | | 1.234e6 | 3.21e5 | 1.234e6 | 0.0 | |
| `config_bucket_rainc` (mm) | 100.0 | | 1.3 | 0.37 | 0.37 | 0.0 | |
| `config_bucket_rainnc` (mm) | 100.0 | | 0.7 | 0.53 | 0.53 | 0.41 | |

- An alarm rings at the first step at or past its time and is then set to the next multiple of the interval after the clock's
  start (`mpas_timekeeping.F:876-990`). RGIVA: the radiation at 0, 20, 30, 50, 60 min. RGIVB: the SW interval equals the
  step, the convection rings every 13.5 steps, which `nint` turns into `n_cu` = 14 (`mpas_atmphys_manager.F:701-702`). RGIVC:
  every interval is shorter than the step, so every alarm rings at every step, `n_cu` is 1 and `dt_pbl` is below `config_dt`.
- `config_pbl_interval` never decides when the PBL runs (MPAS has no `l_pbl`): it is the time step of the PBL, GWDO, land
  surface and sea ice schemes, which run every step.
- The bucket sizes are small enough to fill several times in 6 h. In RGCPIVB two of them are 0, which turns these buckets off
  (`mpas_atmphys_driver.F:251`, `mpas_atmphys_driver_convection.F:1089-1097`).
- Every LW step is an SW step in all of them: MPAS 8.4.2 stops with a segmentation fault at an LW step without an SW step
  (ci/rgcd/README.md).
- RGIVBP4 is RGIVB on 4 ranks (`rg_partition`).

Phases: `tables` (RGCPIV* only), `static` and `lbc` (RGCPIVF), `init`, `steps` (10 steps with the bisection and initdump streams),
`forecast` (6 h; one checkpoint at 03:10, RGIVB 03:06:40, RGCPIVF 03:06, each inside the running intervals) and `restart` (from that
checkpoint to 06:00: the alarms start again at the restart time).

Releases, one case each: `mpas842-dbl-` and `mpas842-sgl-` `rgiva`, `rgivb`, `rgivc`, `rgcpiva`, `rgcpivb`, `rgcpivf` and `rgivbp4`, `-001`
made on an Intel and `-002` on an AMD runner, compared with `refcompare`.

## Hourly radiation on 8 and 16 ranks, and with dynamics options

NCAR's tutorial runs x1.10242 with `config_dt` 1200 s and both radiation intervals at `01:00:00`. RG's package with only these changes
(`HOURLY_CASES`, `DYN_CASES` and `INTERVAL_CASES` in `ci/cases.py`):

| Case | Suite | `config_dt` (s) | Ranks | Other changes |
| --- | --- | --- | --- | --- |
| RGIVP8 | mesoscale_reference | 1200 | 8, RGNP8's blocks | |
| RGIVP16 | mesoscale_reference | 1200 | 16, RGNP16's blocks (41 to 4007 cells) | |
| RGCPIVP8 | convection_permitting | 600 | 8, RGCPNP8's blocks | |
| RGCPIVP16 | convection_permitting | 600 | 16, RGCPNP16's blocks (41 to 4007 cells) | |
| RGIVDY | mesoscale_reference | 600 | 1 | RGDYA's dynamics coefficients |
| RGCPIVDY | convection_permitting | 600 | 1 | RGCPDYA's dynamics coefficients and step counts |

Steps 0-10 (RGIVP8, RGIVP16: 03:20, the radiation at steps 0, 3, 6 and 9). The cases on several ranks: a 24 h forecast with history and
diagnostics every 3 h and the checkpoint at 12:00, and the restart run from it to 24:00. RGIVDY and RGCPIVDY: 6 h, the checkpoint at 03:10, inside
the interval, and the restart run from it to 06:00. Releases as above: `rgivp8`, `rgivp16`, `rgcpivp8`, `rgcpivp16`, `rgivdy`, `rgcpivdy`.

## The longest step: RGIVN, RGCPDT20, RGKFDT20

RG's package with `config_dt` 1200 s on one rank (`LONG_STEP_CASES`), steps 0-10, a 6 h forecast with one checkpoint at 03:20 and the restart
from it to 06:00.

| Case | Suite | Other changes |
| --- | --- | --- |
| RGIVN | mesoscale_reference | SW `none` (every step), LW at the default `00:30:00` (1.5 steps), `config_bucket_update` `01:00:00` with the default bucket sizes |
| RGCPDT20 | convection_permitting | |
| RGKFDT20 | mesoscale_reference | `config_convection_scheme` `cu_kain_fritsch`: its closure time of 1800 to 3600 s is 2 or 3 steps |

Releases, one case each: `mpas842-dbl-` and `mpas842-sgl-` `rgivn`, `rgcpdt20`, `rgkfdt20`, `-001` made on an Intel and `-002` on an AMD
runner, compared with `refcompare`.
