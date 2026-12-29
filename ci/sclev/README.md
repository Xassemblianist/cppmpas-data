# The supercell with 40 thin or uneven layers (has not run)

`init_atmosphere_model`'s case 5 always makes even layers of 20 km / levels (`mpas_init_atm_cases.F:1594-1619`). These cases need 40 layers of other
thicknesses. Their initial file is input data: a patched `init_atmosphere_model` writes it, **every model run is the published `atmosphere_model`**.

**The patch** (`levels.patch`) replaces one line of the squall-line and supercell case. The interface heights `zc` come from `init_levels.txt` in the run directory
(41 numbers in m, from the surface up) instead of `zt*(real(k-1)*dz/zt)**str`. The metrics, the sounding, the wind, the warm bubble and the hydrostatic balance follow
in MPAS's own code. The heights are in the reference: `init/init_levels.txt`, and `layers` in `plan.json`.

**The build** (`levels.py`). The job builds the patched program from the pinned sources of the `inputs` release with the commands of `ci/build.sh`.
The make command, its options and the link command must be the published build's. Nothing of it is uploaded, and no workflow or build asset changes.

**The proof, in every job, before the first run of the case.** On the case's own mesh and namelist both programs write an initial file, the patched one from 40 even layers of 500 m.
Format, dimensions, attributes and the bytes of every variable must be the same (`ci/nc_same.py`), or the job stops. The result and the hashes of the patch and the program are
in `provenance.json` (`level_init`). After the real init, `zgrid` must be the list in every column, and `rdzw` and `rdzu` must belong to it.

| Case | Base | Layers in m, from the surface up | Rain at the start | Steps of the forecast | For |
| --- | --- | --- | --- | --- | --- |
| SCDZ20 | SC | 20, 980, 38 of 500 | yes, split | 300 of 3 s | a layer of 20 m |
| SCLESDZ250, SCTKEDZ250 | SCLES, SCTKE | 250, 750, 38 of 500 | yes, not split | 300 of 3 s | the LES models with a thin layer |
| SCY2DZ250P4 | SCY2 | 250, 750, 38 of 500 | yes, not split | 300 of 3 s | the same without LES on 56,160 cells, 4 ranks of 14,040 |
| SCDZP4 | SC | 19 of 500, 250, 750, 19 of 500 | yes, not split | 300 of 3 s | the thin layer in the middle, 4 ranks |
| SCSEDU | SCSED | 400 and 600 in turn | yes, split | 15 of 60 s | split sedimentation through uneven layers |
| SCDZ450P4 | SC | 450, 550, 38 of 500 | no | 300 of 3 s | 450 m on 4 ranks |
| SCM2DZ450 | SC | 450, 550, 38 of 500 | no | 300 of 3 s | a plane of 28,598 cells (4 n + 2) |
| SCSEDDZ450 | SCSED | 450, 550, 38 of 500 | yes, split | 15 of 60 s | 450 m with 60 s |

SCY2DZ250, SCDZ and SCDZ450 are the one-rank set-ups of the cases on 4 ranks.

**Rain.** On SC's own mesh it is SCSED's rain (15 g/kg up to 12 km) inside 15 km, 20 times less than SCSED's radius, as the mesh is 20 times finer. **With 3 s and 250 m it is not split, and
no rain would be:** Kessler splits when the rain falls through more than 0.75 of a layer in a step, here faster than 62.5 m/s. 15 g/kg falls 8 m/s at the surface and 21 m/s at 20 km, enough only for layers
thinner than 33 m and 82 m. 62.5 m/s would need 52 kg of rain in a kg of air at 20 km and far more below (calculated from `module_mp_kessler.F:113-118` with rounded densities). SCDZ20 is the split at 3 s;
SCLESSED, SCTKESED and SCSEDP4 (`ci/rgideal`) are the splits with the LES models and on 4 ranks.
The 0.75 limit is checked in the job for every case with rain (`check_rain`): split where the table says so, not split in the others, and rain there in all of them. A case that says "not split" must also have
falling rain: at the start in the thin layer and the one above it, and on the ground more at every record of the history (`validate_fall`). Every SCDZ case must have cloud water at some time after the start
(`validate_cloud`). SCSEDU does not show that a split count is changed within a step: that needs `ci/kcount`.

**SCM2DZ450's mesh** (`tile_plane`): 158 columns of 181 cells, made from an inner cell of either kind of column of NCAR's mesh. Made again with NCAR's own 180 columns of 156 cells, every index, weight and
length is the file's, and the coordinates agree to 3e-11 m.

**May fail.** None has run. MPAS may be unstable with the 20 m layer; then there is no reference and the case is taken out.
