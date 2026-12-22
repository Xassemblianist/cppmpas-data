# RGNMOA ... RGNMOH, RGNMOU: Noah-MP's output_noahmp in an output stream

`output_noahmp` (Registry_noahmp.xml, 90 fields) is in none of MPAS's default streams. RGSTR (`ci/rgstr`) writes it for the Registry defaults of
the `config_noahmp_iopt_*` options, where the photosynthesis and carbon fields (`gppxy`, `nppxy`, `neexy`) are never computed. Here it is written
with every option set of `ci/rgnm`: RGNMOA has RGNMA's namelist, ..., RGNMOH RGNMH's; RGNMOU has RGURB's (`config_urban_physics` on `x1.40962`).

- `streams`: a cold start of 24 steps of 720 s; `output_noahmp` every second step in one file, history, diagnostics and restart at 02:24 and 04:48.
- `restart`: the same from the 02:24 checkpoint for 24 steps (to 07:12).

The validation prints the fields that hold only 0 or -9999 in both runs.
