# RGIAU: MPAS's incremental analysis update on RG's package

RGIAU is RG (`ci/rg/README.md`: RG's mesh x1.10242, init and namelists) with `config_IAU_option = 'on'` in
`namelist.atmosphere` (generated: `'off'`) and the Registry default window `config_IAU_window_length_s = 21600.`
(6 h, 36 steps of 600 s). MPAS adds `1 / config_IAU_window_length_s` times the increments to the physics
tendencies of every step whose counter `itimestep` is at most `nint(window / config_dt)`
(`src/core_atmosphere/dynamics/mpas_atm_iau.F`, called after `physics_get_tend` in `atm_srk3`,
`mpas_atm_time_integration.F:2166-2174`).

The increment file. MPAS reads the immutable `iau` stream (`packages="iau"`, `input_interval="initial_only"`,
`filename_interval="none"`, template `x1.10242.AmB.$Y-$M-$D_$h.$m.$s.nc`) in `atm_core_init`
(`mpas_atm_core.F:222-233`, whence NEAREST), named after the clock's current time: the start time, and in a restart run
the restart time. Its fields are `xtime` and the `tend_iau` increments `u_amb`, `rho_amb`, `theta_amb`, `qv_amb`,
`qc_amb`, `qr_amb`, `qi_amb`, `qs_amb` and `qg_amb` (`Registry.xml:3972-4009`). The recipe makes it from the
releases' own data, deterministically:

- a fifth phase, `iau`, runs `init_atmosphere_model` (case 7) with RG's `namelist.init_atmosphere` at
  `2026-10-12_06:00:00` on `FILE:2026-10-12_06`, the GFS 6 h file of RGL's inputs (`rg-gfs-20261012T06.wps`);
- `ci/cases.py` `make_increments` then writes `iau/x1.10242.AmB.2026-10-12_00.00.00.nc` (CDF-5, one record with the
  init's `xtime`): for each increment `0.25 * (field at 06 UTC - field at 00 UTC)` in double precision, from `u`,
  `rho`, `theta` and the moisture variables of the two initial files (a variable missing from either file gives a
  zero increment);
- every model run links that file under the name it reads.

The runs: steps 0-10 (all inside the window); a 12 h forecast with history every 3 h and the restart every 3:10
(03:10, 06:20, 09:30); and the restart phase from the 03:10 checkpoint to 12:00 (history and diagnostics at 06:10
and 09:10, the checkpoint at 12:00). The restart run reads the increment file again, under the 03:10 name, and its
step counter starts again at 1 (`mpas_atm_core.F:753`), so MPAS applies the increments for another 36 steps
(03:10-09:10): continuity.txt records that the restart run does not continue the forecast.
