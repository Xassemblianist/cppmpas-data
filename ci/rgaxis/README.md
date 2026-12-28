# Dates, aerosol input, analysis update, output forms and idealized meshes no run had (none of these cases has run)

Definitions: the block of this name in `ci/cases.py`. Mesh x1.10242 unless it says otherwise. `RGCP*` is `convection_permitting`.

| Case | What it is | Phases |
| --- | --- | --- |
| RGYC, RGCPYC | RGYE and RGCPYE (`ci/rgye`) from 2025-12-31_00: the end of a common year, day 365 to day 1 | steps 0-10; 26 h (156 steps); restart from 22:00 |
| RGYEV48, RGCPYEV48 | the end of 2024 on x5.30210 (`ci/rgv48`), from 23:00, 240 s | steps 0-10; 2 h (30 steps); restart from 23:48 |
| RGCPLY | RGLY (`ci/rgly`) with the other suite: February 29, the clock's stop time and restart file | RGLY's: 24 h; restart from 06:10 |
| RGIAUS15 | RGIAU (`ci/rgiau`) with `config_dt` 15 s | steps 0-10; 10 min; restart from 00:05:15, inside the window |
| RGIAUDT20 | RGIAU with 1200 s | steps 0-10; 9 h; restart from 06:20, after the 6 h window |
| RGCPTHAGS15, RGCPTHAGDT20 | RGCPTHAG at 15 and 1200 s | those of RGCPTHAS15 and RGCPTHADT20 |
| RGTHAGP2 | RGTHAG on 2 ranks | RGTHAG's |
| RGCPSTR | RGSTR's output forms (`ci/rgstr`) on RGCPNMP, with RGNMP's 720 s, which the streams' intervals are multiples of | 24 steps; restart from step 12, 24 steps |
| JW642, JW642L41 | JW on 642 cells (the first cells of x1.2562, `ci/rg12/icosahedron.py`), 26 and 41 levels, 450 s; the package's length scale | JW's: steps 0-10; 48 h |
| MWNL41 | MW with 41 levels in place of its own number | MW's: steps 0-10; 1 h |

The first guess of the dated cases is RG's analysis under another name, as in `ci/rgye` and `ci/rgly`: a test of what reads the date. RGYEV48 and
RGCPYEV48 take the static file of x5.30210 from RGV48's first release (`ci/rgmesh/README.md`).
