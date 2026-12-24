# RG*F: the fields outside MPAS's default streams with other call intervals, dynamics options and vertical levels

RGPO?P4 (`ci/rgpop4`), RGPOC, RGPOT, RGPOR and RGDG write these fields with the default call intervals, dynamics options and 55 levels.
What they hold depends on those options, so each case here takes another case's package and init and writes them:

| Case | Package | What the fields then hold |
| --- | --- | --- |
| RGIVBF | RGIVB | the last radiation call: SW at every step, LW at every ninth, so `cldfrac` and the SW fields are renewed without the LW ones; the last convection call (every 13.5 steps): `rucuten_Edge`, `tend_u_phys`; `config_pbl_interval` as the PBL's time step: `kzh`, `kzm`, `kzq`, `exch_h`, `rublten_Edge` |
| RGCPIVAF | RGCPIVA | the same with `convection_permitting`: LW and SW every sixth step, convection every 2.5 |
| RGDYAF | RGDYA | the mixing of the last dynamics step with other coefficients and step counts: `dtheta_dt_mix`, `tend_u_phys` |
| RGCPDYAF | RGCPDYA | the same with `convection_permitting`, the PV budget in the `bini` and `bfin` streams only |
| RGNL41F, RGCPNL41F | RGNL41, RGCPNL41 | `refl10cm`: the last `log10` over the levels takes the vector function in lanes, the scalar one for the rest; 41 leaves 1 by 2 and by 4 |
| RGNL54F, RGCPNL54F | RGNL54, RGCPNL54 | 54 leaves 0 by 2 and 2 by 4 |

`streams`: a cold start of 24 steps. `pool`: `ci/rgpop4`'s fields and the UPP cloud fractions every fourth step; `pv`: `dtheta_dt_mp`, whose
writing runs the PV budget, with the two fields the budget changes, every seventh step (not RGCPDYAF); `bini`, `bfin`: the same three at
`initial_only` and `final_only` (no other stream runs the budget at the end); `fin`: all of `diag_physics` at the end; history,
diagnostics and restart every 12 steps. `restart`: 24 steps from the checkpoint of step 12, inside the running intervals.

Releases: `mpas842-dbl-` and `mpas842-sgl-` `rgivf` (RGIVBF, RGCPIVAF), `rgdyf` (RGDYAF, RGCPDYAF) and `rgnlf` (the four level cases), `-001`
made on an Intel and `-002` on an AMD runner, compared with `refcompare`.
