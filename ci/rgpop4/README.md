# RGPO?P4: the fields outside MPAS's default streams on 4 ranks

RGPOC, RGPOT and RGPOR (`ci/rgpo`) write these fields on one rank, RGSTRP4 and RGDGP4 on 4 ranks with
`mesoscale_reference`'s schemes only. Here every scheme that computes one of them runs on 4 ranks: the one-rank case's
package, its init on one rank and the longitude-sector partition of the other 4-rank cases.

| Case | Package | What the fields come from |
| --- | --- | --- |
| RGPOCP4 | RGCAM | `cam_lw`, `cam_sw`: the fluxes, `m_hybi`, `m_ps`, `aerosols` |
| RGPORP4 | RGRE | `config_microp_re`: `rre_*` |
| RGPOKP4, RGPODP4 | RGKF, RGTDK | `cu_kain_fritsch`, `cu_tiedtke`: `rucuten_Edge` |
| RGPOFP4 | RGCFT | `cld_fraction_thompson`: `cldfrac` |
| RGPOXP4, RGPOYP4 | RGOFF, RGCPOFF | convection, gravity wave drag and cloud fraction off with either suite |
| RGPOHP4, RGPOTP4 | RGTHA, RGCPTHA | the aerosol-aware Thompson scheme with either suite: `taod*`, `refl10cm` |
| RGPOPP4 | RGCPN | `convection_permitting`: MYNN's `kzh`, `kzm`, `kzq`, Grell-Freitas, Thompson |
| RGPOQP4 | RGCPRE | `convection_permitting` with `config_microp_re` |

`streams`: a cold start of 24 steps; `ci/rgpo`'s fields, `dtheta_dt_mix` and `tend_u_phys` every fourth step (`pool`), the UPP cloud
fractions and `dtheta_dt_mp`, whose writing runs the PV budget, every eighth (`pv`), all of `diag_physics` at the end, history,
diagnostics and restart every 12 steps. `restart` (not RGPOCP4 and RGPOQP4): 24 steps from the checkpoint of step 12.
