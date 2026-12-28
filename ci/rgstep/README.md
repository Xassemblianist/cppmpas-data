# Time steps between and beyond the references'

Definitions: `NEW_STEPS` in `ci/cases.py`. Each case differs from its base in `config_dt` alone. None has run.

| Case | Base | `config_dt` (s) | Steps | What no reference had |
| --- | --- | --- | --- | --- |
| RG642D10, RGCP642D10 | RG642, RGCP642 | 600 | 12 | the suites' usual step on 838-km cells (the references: 1800) |
| RG162S15, RGCP162S15 | RG162, RGCP162 | 15 | 122 | the shortest step on 1718-km cells |
| RG92S15, RGCP92S15 | RG92, RGCP92 | 15 | 122 | the shortest step on 2233-km cells |
| RG480D25, RGCP480D25 | RG480, RGCP480 | 1500 | 12 | a step between 1200 and 1800 |
| RG120DT20, RGCP120DT20 | RG120, RGCP120 | 1200 | 12 | the longest step on 120-km cells |
| RGS15, RGCPS15 | RGN, RGCPN | 15 | 122 | the shortest step past a second radiation call on 240-km cells |
| RGDT3, RGCPDT6 | RGN, RGCPN | 180, 360 | 12 | steps between 3 and 600 |
| RGDT25, RGCPDT25 | RGN, RGCPN | 1500 | 12 | a step above 1200 |
| RGKFDT3 | RGKF | 180 | 21 | Kain-Fritsch with a short step |
| RGTHADT6, RGTHADT10 | RGTHA | 360, 600 | 12 | 4 and 7 calls of the aerosol-aware Thompson scheme in `mesoscale_reference` (the references: 1, 8 and 13) |
| RGCPTHAS90, RGCPTHADT2 | RGCPTHA | 90, 120 | 22, 17 | one call of 90 s and one of 120 s, the longest that is not above the limit of `module_mp_thompson.F:2558` |
| RGCPTHAS135 | RGCPTHA | 135 | 16 | the shortest step with two calls |
| RGCPTHADT5, RGCPTHADT15 | RGCPTHA | 300, 900 | 12 | 3 and 10 calls |
| RGCPTHAD315, RGCPTHAD585 | RGCPTHA | 315, 585 | 12 | 3.5 and 6.5 times 90 s: NINT gives 4 and 7 |

**Form.** One forecast without a restart. The states after steps 1, 2 and 10 stay, the history and the checkpoint are of its end. The radiation is called every 30 minutes. The second call
is in the first step that starts at or after 00:30, and at least one step follows it. That gives 12 steps from 180 s on, and more below.

**Calls of the microphysics.** `n_microp = max(nint(dt_dyn / 90), 1)` (`mpas_atmphys_manager.F:691`); the model's log has the line `--- n_microp`.

**Checks.** `ci/test_scripts.py` `test_new_steps`: the step is the only difference, and the lengths are as above. RGKFDT3 writes `nca` every 30 minutes, and the job fails if no
column has active convection.

**May fail.** RG120DT20 and RGCP120DT20 have 10 s per km, RGDT25, RGCPDT25 6.25. MPAS may not be stable with them. Then there is no reference, and the case is taken out.
