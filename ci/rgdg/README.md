# RGDG, RGCPDG, RGDGP4 and RGPV: diagnostic fields outside MPAS's default streams

RG's package (`CP_NAMELIST` and the tables phase for RGCPDG) with seven fields added to its streams
(`DIAG_CASES` in `ci/cases.py`); the namelist is unchanged.

| Stream | interval | fields added |
| --- | --- | --- |
| `output` (history) | 1 h | `cldfrac_low_UPP`, `cldfrac_high_UPP`, `cldfrac_tot_UPP`, `dtheta_dt_mix`, `tend_u_phys` |
| `diagnostics` | 3 h | `cldfrac_mid_UPP`, `dtheta_dt_mp` |

- `cldfrac_*_UPP`: `mpas_cloud_diagnostics.F:99-134`, the largest `cldfrac` of the levels in each pressure class.
- `dtheta_dt_mp` is set by the microphysics interface (`mpas_atmphys_interface.F:910, 920`). Writing it makes MPAS run the PV
  diagnostics and the PV budget (`mpas_pv_diagnostics.F:123-125, 143-149`), here at 00, 03 and 06 UTC only.
- The budget sets `dtheta_dt_mix` (`:1613-1619`) and adds `u_euler / rho_edge` to `tend_u_phys` in place (`:1512-1516`). The hourly
  files hold both with the budget (00, 03, 06) and without it.
- Not written: `ertel_pv`, `u_pv`, `v_pv`, `theta_pv`, `vort_pv`, `iLev_DT`, `inTropo` and the `depv_dt_*` fields. At the
  top level `calc_gradxu_cell` reads `velCellp`, which it sets only below the top (`:1007-1011, 1032`), so MPAS computes
  them from memory it never set.

RGPV is RGDG with these fields, too, all seventeen of `Registry_pv.xml` that RGDG leaves out, in both streams (`PV_FIELDS`). Its
two trials, and an Intel and an AMD runner, show whether the never-set wind gives the same number each time. If it does,
that number is MPAS's; if not, only the top level (and the fields derived from it) has no value to compare with.

Phases: `tables` (RGCPDG only), `init`, `steps` (steps 0-10 with the bisection and initdump streams, none of these fields),
`forecast` (6 h, one checkpoint at 03:10) and `restart` (from it to 06:00, output at the end). RGDGP4: RGDG on 4 ranks.

Releases, one case each: `mpas842-dbl-` and `mpas842-sgl-` `rgdg`, `rgcpdg` and `rgdgp4`, `-001` made on an Intel and `-002`
on an AMD runner, compared with `refcompare`.
