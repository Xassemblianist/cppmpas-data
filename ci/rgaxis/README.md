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
| RGCPLP2 | RGCPL (`ci/rgcpl`, 3,621 cells, 120 km, 720 s) on RGLRP2's two blocks of 1,811 and 1,810 cells: `convection_permitting` on a limited area on 2 ranks | RGCPL's: steps 0-10; 24 h; no restart run |
| RGCPLRP2 | RGCPLR (RGCPL with a restart) on the same two blocks: the restart of `convection_permitting` on a limited area on 2 ranks | 24 h; a restart run from 09:00, 15 h; two trials |
| RGCPSTR | RGSTR's output forms (`ci/rgstr`) on RGCPNMP, with RGNMP's 720 s, which the streams' intervals are multiples of | 24 steps; restart from step 12, 24 steps |
| JW642, JW642L41 | JW on 642 cells (the first cells of x1.2562, `ci/rg12/icosahedron.py`), 26 and 41 levels, 450 s; the package's length scale | JW's: steps 0-10; 48 h |
| MWNL41 | MW with 41 levels in place of its own number | MW's: steps 0-10; 1 h |

The first guess of the dated cases is RG's analysis under another name, as in `ci/rgye` and `ci/rgly`: a test of what reads the date. RGYEV48 and
RGCPYEV48 take the static file of x5.30210 from RGV48's first release (`ci/rgmesh/README.md`).

## Second set: more meshes, dates, restarts and planes

| Case | What it is | Phases |
| --- | --- | --- |
| RGPOM480, RGPOP480 | RGPOMP2's and RGPOPP2's streams (`ci/rgpop4`: the pool fields, and RGDG's) on RG480's and RGCP480's 2,562 cells, 1800 s | 24 steps; restart from step 12, 24 steps |
| RGPOMV48, RGPOPV48 | the same on x5.30210 (RGV48R's and RGCPV48's package), 240 s | the same |
| RGLSTR, RGCPLSTR | RGSTR's output forms on RGL's and RGCPL's limited area, 720 s; the package's `lbc_in` added to the streams | boundary files; the same |
| RGCAMYEM60, RGSSTYEM60 | the year end of RGCAMYE and RGSSTYE on 60 km, 360 and 350 s | 12 steps from 23:00 |
| RGCAMYEM120, RGCPNMPYEM120 | the year end of RGCAMYE and RGCPNMPYE on 120 km, 720 s | 12 steps from 23:00 |
| RGSSTYEM120 | RGSSTYE's on 120 km, 700 s | steps 0-10; 126 steps from 2024-12-31_00 |
| RGCAMYEMV, RGCPNMPYEMV | the two on x5.30210, 240 s. RGCPNMPYEMV: CPPMPAS refuses Noah-MP with `convection_permitting` on this kind of mesh today; the run lifts that | 20 steps from 23:00 |
| RGSSTYEMV | RGSSTYE's on x5.30210, 236 s | steps 0-10; 370 steps from 2024-12-31_00 |
| RGOVLELYEM60, RGOVLELYEM120, RGOVLELYEMV | **January, not the crossing:** RGOVLELYE's cloud overlap, whose correlation length reads the day of the year, on the three meshes | 12, 12 and 20 steps from 2025-01-01_00 |
| RGFEB, RGCPFEB | RGYC and RGCPYC from 2025-02-28_00: February 28 to March 1 of a common year | RGYC's |
| RGJUL, RGCPJUL | from 2025-06-30_00: June 30 to July 1 | RGYC's |
| RG60R | RG60L's package on 60 km with a restart | 12 steps; restart from step 6, 6 steps |
| RGVRHR, RGCPVRHR | RGVRH and RGCPVRH (x4.163842, 150 s) with a restart | 14 steps; restart from step 7, 7 steps |
| MWY2, SCY2 | MW and SC with the plane twice as long in y: 3,200 and 56,160 cells | steps 0-10; MW's 1 h; SC 15 min |
| MWD2, SCD2 | MW and SC with every distance of the mesh and `config_len_disp` times 2 (1,155 and 1,078 m), same time step | the same |
| JW642DT | JW642 with 720 s | JW's |

**The year ends of the option sets** start at 23:00 on 2024-12-31. RGOVLELYE* start at 2025-01-01_00, as their correlation length reads the day of the year
and CPPMPAS accepts January only: they show day 1, not the change.

**RGSSTYE\*, the year of the deep-soil temperature.** MPAS ends a day at a step less than half a step from midnight, and the year at the last such step
before 1 January, where `tyear_mean = tyear_accum / ndays_accum` (`mpas_atmphys_update_surface.F`, `physics_update_deepsoiltemp`). A cold start has no day
yet, so a run from 23:00 divides 0 by 0. RGSSTYEM120 and RGSSTYEMV therefore start at 2024-12-31_00:00, whose first step ends a day, and run past the next
midnight with 700 and 236 s, so that a step lies less than half a step before it. The job checks that `tyear_mean` is finite and new and that the days are
counted from 0 again. At 60 km that day is about 247 steps of up to 6 minutes and does not fit into a job: **RGSSTYEM60 starts at 23:00 and records what MPAS does**.
By the source, `tyear_mean` becomes NaN in every column and `tmn` would take it at the next midnight, after the run; the job checks that
each is the NaN x86-64 gives for 0 / 0 (sign bit set, no payload: 0xfff8000000000000, 0xffc00000 in single precision) and that nothing else has one. CPPMPAS refuses such a run today.

**Doubled planes** are made in `prepare` (`double_plane`): the periodic mesh is put beside itself in y and the links across the seam go to the other copy.
MW and SC start from fields that depend on x (MW) or on the bubble's place (SC).

**One trial a job:** the cases `*YEM60`, RGSSTYEM120, RGSSTYEMV, RG60R, RGVRHR and RGCPVRHR. The rule is in `ci/ulift/README.md`: a run on each CPU vendor, `refcompare`, an acceptance record.

## Expected minutes and archive size

Estimates from measured jobs of the published cases (RGSTR 30 min, RGPOMP2 14, RGPOPP2 24, RG480 9, RGCP480 17, RGVRH 112-179, RGCPVRH 130-219, RGTHAG in single 77,
JWDT 25, MWDT3 12) and, for the option sets, from the formula of `ci/rgmesh`, which was above the first two measured jobs (RGREMV 13 min, expected 21;
RGOMLML 6, expected 10). The slower CPU is meant. Sizes: from published archives, scaled by cells and files.

| Cases | Minutes FP64 / FP32 | Archive GB FP64 / FP32 |
| --- | --- | --- |
| RGYC, RGFEB, RGJUL | 105 / 75 | 2.6 / 1.4 |
| RGCPYC, RGCPFEB, RGCPJUL | 115 / 85 | 2.9 / 1.6 |
| RGYEV48, RGCPYEV48 | 95 / 65 | 7.5 / 3.7 |
| RGCPLY | 95 / 70 | 2.9 / 1.6 |
| RGIAUS15, RGIAUDT20 | 30 / 25 | 2.6 / 1.4 |
| RGCPTHAGS15, RGCPTHAGDT20 (double only) | 30 | 2.9 |
| RGTHAGP2 (double only) | 75 | 2.6 |
| RGCPLP2 (RGCPL on one rank: 24 and 29 in FP64) | 30 / 25 | 0.9 / 0.6 |
| RGCPLRP2 | 40 / 35 | 1.0 / 0.7 |
| RGCPSTR | 40 / 35 | 4.9 / 3.4 |
| RGLSTR, RGCPLSTR | 15, 25 / 15, 25 | 1.8 / 1.3 |
| RGPOM480, RGPOP480 | 10, 20 / 10, 15 | 0.8 / 0.5 |
| RGPOMV48, RGPOPV48 | 50, 60 / 35, 45 | 7.3, 8.4 / 3.8, 4.7 |
| the three \*YEM60 | 87 / 43 | 12 / 5.5 |
| \*YEM120 but RGSSTYEM120 | 48 / 27 | 3.0 / 1.4 |
| \*YEMV but RGSSTYEMV | 45 / 30 | 2.6 / 1.3 |
| RGSSTYEM120, RGSSTYEMV (one trial) | 85, 140 / 75, 120 | 2.5, 2.2 / 1.3, 1.1 |
| RG60R | 125 / 60 | 13 / 6 |
| RGVRHR, RGCPVRHR | 215, 260 / 125, 145 | 11 / 5 |
| SCY2, SCD2 | 70, 35 / 45, 25 | 0.8, 0.4 / 0.5, 0.25 |
| MWNL41, MWY2, MWD2, JW642, JW642L41, JW642DT | 15 / 15 | 0.1 / 0.1 |
