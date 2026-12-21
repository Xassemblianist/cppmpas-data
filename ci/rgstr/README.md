# RGSTR: the output forms of streams.atmosphere

RGNMP's configuration (`ci/rgnmp`: `mesoscale_reference` with Noah-MP on `x1.10242`, dt 720 s) with a `streams.atmosphere` that holds
the output forms MPAS 8.4.2 accepts: `precision`, `io_type`, `clobber_mode`, `filename_interval`, `reference_time`,
`initial_only` / `final_only`, an interval taken from another stream, `var_struct`, `var_array`, `file` lists with several names
in a line, streams in a stream, packages on a field, unknown attributes, a stream without an active field.

- `streams`: a cold start of 24 steps (00:00 to 04:48).
- `restart`: the same `streams.atmosphere` from the 02:24 checkpoint for 24 steps (to 07:12), in a directory that holds copies of
  every file the first run wrote, as when a user restarts in the same directory: `append`, `overwrite`, `truncate` and
  `never_modify` meet existing files.

MPAS reports the files and records it does not modify, and attributes PnetCDF refuses, in `log.atmosphere.0000.err` and goes on; the error
logs are part of the reference. `RGSTRP4` is the same on 4 ranks (RGNMPP4's partition).
