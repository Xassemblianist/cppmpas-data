# Single scheme changes on 4 ranks

The one-rank cases of `ci/rgcpsc`, `ci/rgpbl`, `ci/rgtha`, `ci/rgmy`, `ci/rgos` and `ci/rgsu` with every model run on 4 ranks; the init and the Thompson tables stay
on one rank. Steps 0-10, the 24 h forecast and the restart run from its checkpoint, as the one-rank case.

| Case | One-rank case | Change |
| --- | --- | --- |
| RGCPNMPP4 | RGCPNMP | Noah-MP |
| RGCPKFP4, RGCPTDKP4, RGCPNTKP4 | RGCPKF, RGCPTDK, RGCPNTK | Kain-Fritsch, Tiedtke, New Tiedtke |
| RGCPTHAP4, RGCPTHAGP4 | RGCPTHA, RGCPTHAG | the aerosol-aware Thompson scheme (profiles; NCAR's climatology) |
| RGCPYSUP4, RGCPYSOP4 | RGCPYSU, RGCPYSO | YSU with the revised and with the original MM5 surface layer |
| RGCPCFTP4 | RGCPCFT | `cld_fraction_thompson` |
| RGCPCAMP4 | RGCPCAM | `cam_lw`, `cam_sw` |
| RGMYNNP4 | RGMYNN (`ci/rgpbl`) | the MYNN PBL and surface layer with `mesoscale_reference` |
| RGMYLP4, RGMYPP4, RGMYMP4, RGMYBP4, RGMYCP4, RGMYTP4, RGMY2P4 | RGMYL ... RGMY2 (`ci/rgmy`, `ci/rgoffsw`) | the `config_mynn_*` sets, with the one-rank cases' forecasts (2 h, 6 h) and RGMYT's restart |
| RGOS*P4, RGCPOS*P4 | RGOS*, RGCPOS* (`ci/rgos`) | one of RGOFF's switches, either suite |
| RGSU*P4, RGCPSU*P4 | RGSU*, RGCPSU* (`ci/rgsu`) | one or two of RGSST's surface updates, either suite; 48 h, the restart run from 24:00 |

Partition (`graph_partition`): 2563, 2561, 2560 and 2558 cells, so the owned counts have the remainders 3, 1, 0 and 2 by 4 (the
single-precision loops have four lanes, the double-precision ones two), and every block has land, sea ice and tropics.
RGCPYSOP4: 3401, 3400, 3398 and 43 cells. `driver_sfclayer` sets `dx = sqrt(maxval(areaCell))` from the rank's own block
(`mpas_atmphys_driver_sfclayer.F:883`); on the small block it is 219000 m, on the others 226744 m. No scheme gets this `dx` (all
take `dx_p`), and this run would show it if one did.
