# The single schemes switched off, and MYNN closure 2.0

Each case is RG24's package (`ci/rg/README.md`: mesoscale_reference) or RGCP24's (`ci/rgcp/README.md`:
`config_physics_suite = 'convection_permitting'` and the Thompson tables phase) with one scheme option set to `'off'`
on a new line after `config_physics_suite` (`ci/cases.py` `OPTION_CASES`). An option set in the namelist overrides the
suite's choice (`mpas_atmphys_control.F:131-153` resolves only `'suite'`). Phases: init, steps 0-10 and a 6 h forecast
with history and diagnostics every 3 h and one restart one step after 03:00; no restart phase. The inputs are RG's.

| Case | Suite | Option |
| --- | --- | --- |
| RGXLW | mesoscale_reference | `config_radt_lw_scheme = 'off'` |
| RGXSW | mesoscale_reference | `config_radt_sw_scheme = 'off'` |
| RGXPBL | mesoscale_reference | `config_pbl_scheme = 'off'` |
| RGXMP | mesoscale_reference | `config_microp_scheme = 'off'` |
| RGXLSM | mesoscale_reference | `config_lsm_scheme = 'off'` |
| RGCPXLW | convection_permitting | `config_radt_lw_scheme = 'off'` |
| RGCPXSW | convection_permitting | `config_radt_sw_scheme = 'off'` |
| RGCPXPBL | convection_permitting | `config_pbl_scheme = 'off'` |
| RGCPXMP | convection_permitting | `config_microp_scheme = 'off'` |
| RGCPXLSM | convection_permitting | `config_lsm_scheme = 'off'` |
| RGCPXSFC | convection_permitting | `config_sfclayer_scheme = 'off'` |
| RGMY2 | convection_permitting | `config_mynn_closure = 2.0` (`MYNN_CASES`, with the MYNN history fields as RGMYL) |

What `physics_namelist_check` (`mpas_atmphys_control.F:176-310`) does with them:
- Every `'off'` above is in its scheme's list of values. With one radiation scheme off and the other on, the cloud
  fraction stays the suite's `cld_fraction` (`:256-268` changes it only when it is `'off'`).
- The surface layer: with `bl_mynn` MPAS sets `config_sfclayer_scheme = 'sf_mynn'` whatever the namelist says
  (`:280-282`), so RGCPXSFC runs the MYNN surface layer as RGCP24 does. With `bl_ysu` an `'off'` surface layer stops
  MPAS ("wrong choice for surface layer scheme with YSU PBL", `:283-288`): no mesoscale_reference case.
- With the PBL off the surface layer stays the suite's (`sf_monin_obukhov_rev`, `sf_mynn`); the PBL driver runs only
  with both on (`mpas_atmphys_driver.F:297-305`).
- The land surface off is allowed with either surface layer (`:294-297` stops only an LSM without a surface layer).
- The Registry packages follow the schemes (`Registry.xml:1702-1743`): with the microphysics off qr, qs, qg (and nr)
  are not allocated unless the PBL or convection scheme's package keeps them (YSU and the New Tiedtke keep qc, qi;
  MYNN keeps qc, qi, qs, ni).

RGMY2: `config_mynn_closure = 2.0`. MPAS passes the value to the MYNN scheme unchanged (`mpas_atmphys_driver_pbl.F`,
`module_bl_mynn.F:309-337`), and the scheme compares it only with 2.5 and 3.0 (physics_mmm `bl_mynn_subroutines.F90:1857`
`closure .GE. 3.0`, `:2353` `closure > 2.5`, `:2402` `closure .GE. 3.0`): 2.0 takes every branch 2.5 takes, so the run
should equal RGCP24's 6 h; it records what MPAS does with it.
