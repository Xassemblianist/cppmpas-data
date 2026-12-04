# RGXT: RG past one day with a time step whose radiation times are not whole minutes

RGXT is RG (`ci/rg/README.md`) with two changes, so that the forecast reaches shortwave radiation steps after the
first 24 hours whose time in minutes is not exact:

- `namelist.atmosphere`: `config_dt = 588.0` (RG: 600). 588 s is 196 s per dynamics split step and 49 s per acoustic
  step (3 split steps, 4 acoustic steps each: exact). The 30 min radiation interval is not a whole number of 588 s
  steps, so its alarm rings at the first step past each 30 minutes.
- `streams.atmosphere`: the history (`output`) stream writes every `1_00:10:24` (87024 s, 148 steps); `ci/cases.py`
  runs the forecast for exactly that long (`LONG_CASES`), so the history is written at the start and at 24:10:24.
  The checkpoint is one step after the midpoint (44100 s, 12:15:00). The diagnostics stream is RG's (3 h).

Why: `atm_do_timestep` passes the physics `xtime_s`, the seconds since the start of the run
(`mpas_atm_core.F:1027-1029`, `currTime - startTime` through `mpas_get_timeInterval(S=, S_n=, S_d=)`). The ESMF
time interval returns its seconds modulo one day whenever the days are asked for (`ESMF_TimeIntervalMod.F90:501-504`),
and `mpas_get_timeInterval` always asks for them (`mpas_timekeeping.F:1633`) and adds them back only for `DD`, `H` and
`M`. So `xtime_s` is the seconds since the start modulo 86400. The shortwave scheme's hour angle uses
`xt24 = mod(xtime + radt*0.5, 1440.)` with `xtime = xtime_s/60.` (`module_ra_rrtmg_sw.F:10202`,
`mpas_atmphys_driver_radiation_sw.F:874`): the same number either way, but rounded differently when `xtime_s/60` is
not exact. With 588 s steps the first radiation step after one day is at 86436 s (step 148), where
`86436/60 + 15` and `36/60 + 15` give different `xt24`; the history at 87024 s holds its effect.

The inputs and the init are RG's.
