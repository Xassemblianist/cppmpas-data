# RGCD and RGCPCD: RGOV's physics cadences one part at a time

RGOV (`ci/rgov/README.md`) changes eight options of RGSST's generated namelist together. Each case here keeps only
some of them, at RGOV's values, and sets the others back to RGSST's generated namelist (`CADENCE_CASES` in
`ci/cases.py`): `config_radtlw_interval` and `config_radtsw_interval` `'00:30:00'` and `config_bucket_update`
`'none'` are set back; `config_conv_interval`, `config_pbl_interval`, `config_bucket_rainc`, `config_bucket_rainnc`
and `config_bucket_radt` are left out, as the generated namelist leaves them out (Registry defaults `'none'`,
`'none'`, `100.0`, `100.0`, `1.0e9`).

| Case | Kept from RGOV | What MPAS does with it |
| --- | --- | --- |
| RGCDLW | `config_radtlw_interval = '01:00:00'` | the LW alarm every 5 steps, SW every 30 min (`mpas_atmphys_manager.F:467-484`) |
| RGCDSW | `config_radtsw_interval = '00:20:00'` | the SW alarm every 1200 s, off-step with dt 720 s; LW every 30 min |
| RGCDRAD | both radiation intervals | RGOV's radiation cadence alone |
| RGCDCU | `config_conv_interval = '00:30:00'` | the convection alarm, `n_cu = nint(2.5) = 3` (`:701-702`) |
| RGCDPBL | `config_pbl_interval = '00:24:00'` | `dt_pbl = 1440 s` for the PBL, GWDO, Noah and sea ice |
| RGCDBK | `config_bucket_update = '00:50:00'` | the rain and radiation bucket alarms (`:593-613`) with the Registry bucket sizes |
| RGCDBS | `config_bucket_update = '00:50:00'`, `config_bucket_rainc = 2.0`, `config_bucket_rainnc = 2.0`, `config_bucket_radt = 5.0e6` | the alarms with RGOV's bucket sizes: `rainc`, `rainnc` and the 16 radiation accumulators roll over |

RGCPCDLW ... RGCPCDBS are the same seven with `config_physics_suite = 'convection_permitting'` (`CP_NAMELIST`) and the
tables phase, as RGCPOV is to RGOV (`ci/rgcpov/README.md`).

## Phases (`ci/cases.py`)

As RGOV's and RGCPOV's: `tables` (RGCPCD* only), `init` (case 7, RG's namelist and streams), `steps` (10 steps
with the bisection and initdump streams), `forecast` (24 h with the package's streams: history every 6 h,
diagnostics every 3 h, restarts at 12:00 and 24:00) and `restart` (from `restart.2026-10-12_12.00.00.nc` to 24:00,
history and diagnostics every 3 h, the checkpoint at 24:00). On the restart MPAS starts every physics alarm again at
12:00; the 50-min bucket alarm of RGCDBK, RGCDBS and their convection_permitting twins does not keep its phase
(43200 s is not a multiple of 3000 s).

## Releases

Two cases per release, double and single precision, made on an Intel (`-001`) and an AMD (`-002`) runner and compared
with `refcompare`: `rgcda` (RGCDLW, RGCDSW), `rgcdb` (RGCDRAD, RGCDCU), `rgcdc` (RGCDPBL, RGCDBK), `rgcdd` (RGCDBS),
and `rgcpcda` ... `rgcpcdd` with the RGCPCD cases in the same order.
