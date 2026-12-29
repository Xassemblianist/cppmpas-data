# The paths that only a fine mesh reaches, run small (has not run on GitHub)

Workflow `forced`. MPAS is built again from the pinned sources; the job stops unless its three executables are the published ones byte for byte,
so its libraries hold the same objects. Small drivers call those objects, and CPPMPAS's `tests/forced`, compiled from the commit given, reads and
writes the same data. No mesh is needed: a value follows from its global number (`pattern.h`), so a value in the wrong place is wrong; no value comes twice in a field (`pattern_test.c`). Nothing is
published; each job leaves `result.tsv` (status, seconds, peak GiB of all processes) and `log.txt` as an artifact.

| Group | What runs in MPAS 8.4.2 | Compared with |
| --- | --- | --- |
| `u`, `zb`, `zb12` | `MPAS_io_put_var` / `get_var` (`mpas_io.F`) through SMIOL, one I/O task, on 1, 4 and 48 ranks: u (55 levels) and zb (56 x 2) of 3,072,000, 7,864,320 and 12,288,000 edges (24, 15, 12 km) | the pattern; each file with NetCDF-C (`verify.c`); CPPMPAS reads MPAS's files and MPAS reads CPPMPAS's |
| `limits` | the same with L-1, L, L+1 and 2L+1 edges, L the most that one piece of INT_MAX bytes holds (`smiol.c`, `write_chunk_pnetcdf`, `read_chunk_pnetcdf`) | the pattern |
| `tasks` | zb at 15 and 12 km with every rank an I/O task, MPAS's default | the pattern. Where a task's part does not fit an `int` (`smiol_utils.c:212-222, 239-263`) the outcome is recorded, not judged |
| `smiol_fix` | the counts of I/O tasks with which stock MPAS stops or writes wrong values, with `transfer_field` corrected (`smiol_fix.patch`) | the pattern; the unchanged SMIOL is the control |
| `small` | `atm_advance_scalars_work` (`mpas_atm_time_integration.F:4671-4939`) with 6 and 8 scalars at 15 and 12 km; fields around SMIOL's 128 MiB buffer; 140 records of 64 MiB | the same case at low edges, and CPPMPAS's routine bit for bit; the pattern |
| `decomp` | `mpas_block_decomp.F`, `mpas_block_creator.F` as `mpas_bootstrapping.F:165-283` calls them: the lists of owned and halo cells, edges and vertices of every rank, on the meshes of 240, 60 and 15 km (longitude sectors) and a synthetic plane of hexagons with the 12,288,000 edges of 12 km (48 ragged blocks, all numbers at random); IDs that share one bucket of `mpas_hash.F` | CPPMPAS's lists entry by entry, order included |
| `decomp`, D3 | on the same blocks (not at 2 million cells) the model's halo exchange groups, `mpas_halo.F` and CPPMPAS's `halo_exchange`: every owned, exchanged and untouched value | a layer sent in the opposite order |
| `levels` | `interp_tofixed_pressure`, `compute_slp` (`mpas_isobaric_diagnostics.F:1027-1243`, private: their names are made global in a copy of the object) and `vinterp_ozn` (`module_ra_rrtmg_vinterp.F`): levels met exactly, equal, swinging or never met; the count of all columns reached or passed early; a column without a sea-level pressure; blocks of 1, 2, 4 and single columns | CPPMPAS's routines bit for bit |
| `clouds` | R1: MPAS and CPPMPAS restart from MPAS's 12:10 checkpoints of RGR24 and RGCPR for one step; cloud fraction, heating rates, all-sky and clear-sky fluxes and the state, every value; clear, water, ice, mixed, partly and fully covered columns by day and night must be there and change the fluxes | CPPMPAS from the checkpoint without qc, qi, qs |
| `atm-absnxt`, or one size: `atm-absnxt-4096` (in the workflow's list `init_groups`) | IO1 and A2: the published `atmosphere_model`, one step of RG with `camdim1` so large that `absnxt` has up to 11.5 GB or, in single precision, 2.3 billion elements; read and written by two streams added to its own | the pattern; one changed bit must be seen |
| `init-CASE-CASE` | the published `init_atmosphere_model` with the case's inputs on 1, 4 and 48 ranks: the initial file and, where the case has them, the boundary and surface files | one rank's files, every variable bit for bit; not the attributes |

**Broken on purpose.** `limits`: SMIOL that does not move on in the buffer between pieces must be right with L and wrong with L+1, reading and
writing. `decomp`: IDs told apart by their bucket only (lists) and halo cells left unsorted (blocks) must differ. `levels`: three mutants, one a routine, must differ. `small`: CPPMPAS with 32-bit array offsets must fail. `init-*`: one changed bit must be seen.

**Not covered.** `u`, `zb`: the order of the elements is made up (every n-th edge, or equal ranges), not a mesh partition; one compute node.
`decomp`: the 15- and 12-km sizes on fewer than 48 ranks (hours in MPAS's hash table and sort), and the exchange of values. `small`: 60 edges at each place, not all, and not the monotonic transport. `levels`: `vinterp_ozn` with many columns and pressures out of order (CPPMPAS refuses them). `init-*`: the static phase, and other cases than those named.

Inputs: `cppmpas_commit`; for a commit that is not on CPPMPAS's main also `bundle` and `bundle_sha256`, as `ci/large/submit.sh` makes them.
`SCALE=200 LAUNCH="mpirun --oversubscribe" python3 ci/forced/run.py u DRIVERS WORK` tries a group small, with drivers made by `drivers.sh`.
