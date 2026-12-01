# RGCPL, RGCPLR: the limited-area cases with the convection_permitting suite

RGCPL is RGL (`ci/rgl/README.md`) and RGCPLR is RGLR (`ci/rglr/README.md`) with MPAS's other physics suite. They use
RGL's and RGLR's packages, inputs, init (case 7), lbc phase (case 9, a file every 6 h from 2026-10-12 00 UTC to
2026-10-13 00 UTC) and phases, plus the tables phase of the convection_permitting cases (`ci/rgcp/README.md`): both
model runs read the trial's Thompson tables.

- RGCPL, like RGL: steps 0-10 with the bisection and initdump streams, then the 24 h forecast with MPAS's generated
  default streams (history every 6 h, diagnostics every 3 h, the restart at 24:00).
- RGCPLR, like RGLR: the 24 h forecast with the restart every 9 h (checkpoints at 09:00 and 18:00), no steps phase,
  then the restart phase from the 09:00 checkpoint to 24:00, with history and diagnostics every 3 h after the restart
  and the checkpoint at 24:00. The restart phase's `lbc_in` stream has `reference_time="2026-10-12_00:00:00"`, as
  RGLR's (`ci/rglr/README.md`): the first boundary read is the 06:00 file, then the 12:00 one at the first step.

## Change from RGL / RGLR

`namelist.atmosphere`: one change, made by `ci/cases.py` (`CP_NAMELIST`) when it stages the package:
`config_physics_suite = 'convection_permitting'` instead of `'mesoscale_reference'` (Thompson, MYNN, Grell-Freitas:
`mpas_atmphys_control.F:145-153`; RGL's namelist sets no scheme option). `config_dt = 720.0` and the unset
`config_len_disp` (MPAS takes the mesh's nominalMinDc) are RGL's.

## The boundary scalars

The lbc phase is RGL's and writes the same files: init_atmosphere's `lbc_scalars` are `lbc_qv`, `lbc_qc` and `lbc_qr`,
plus `lbc_nifa` and `lbc_nwfa` with the `mp_thompson_aers_in` package only (`core_init_atmosphere/Registry.xml:
1201-1218`); the model's physics suite does not enter case 9. The model's `lbc_scalars` (`core_atmosphere/Registry.xml:
2149-2198`) for this suite are qv, qc, qr, qi, qs, qg, ni and nr, the constituents of `scalars` in the same order; the
`lbc_in` stream reads the ones the file holds and warns about lbc_qi, lbc_qs, lbc_qg, lbc_ni and lbc_nr ("Variable ...
not in input file"), whose boundary values stay 0, as RGL's lbc_qi, lbc_qs and lbc_qg do.
