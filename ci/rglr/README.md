# RGLR: the restart of a limited-area forecast between two boundary records

RGLR is RGL (ci/rgl/README.md) restarted from a checkpoint that is not a time of the lateral boundary records: the
same regional mesh, init (case 7), lbc phase (case 9, a file every 6 h from 2026-10-12 00 UTC to 2026-10-13 00 UTC)
and 24 h forecast, then a restart phase from the forecast's 09:00 checkpoint to 24:00.

## Package

RGL's files, with one change:

- `streams.atmosphere`: the `restart` stream writes every 9 h, `output_interval="9:00:00"` (RGL: `1_00:00:00`), so the
  forecast writes checkpoints at 09:00 and 18:00.

## Phases

`init`, `lbc` and `forecast` as RGL's (no 10-step phase: RGL has it), then `restart`: `config_do_restart = true`,
`config_start_time = '2026-10-12_09:00:00'`, `config_run_duration = '0_15:00:00'`, reading
`restart.2026-10-12_09.00.00.nc`, with history and diagnostics every 3 h after the restart (12:00 ... 24:00) and the
checkpoint at 24:00.

The restart phase's `lbc_in` stream has `reference_time="2026-10-12_00:00:00"`, the forecast's start time. MPAS
anchors a stream's input alarm and its file names (`filename_interval="input_interval"`) at the stream's reference
time, which by default is the clock's start time (`xml_stream_parser.c:1291-1296`, `mpas_stream_manager.F:385-392`,
`6254-6280`, `mpas_build_stream_filename` `:4136-4199`). On a restart that is the restart time, so without the
attribute the first boundary read at 09:00 (`MPAS_STREAM_LATEST_BEFORE`, `mpas_atm_boundaries.F:144-151`) would look
for `lbc.2026-10-12_09.00.00.nc`, which the lbc phase does not write. With it, the alarm rings at 09:00 (the ring
time 06:00 has passed) and every 6 h from 12:00; the first read takes the 06:00 file, the second (the alarm still
rings at the first step) the 12:00 one, and the tendencies are those of the uninterrupted forecast's 06:00-12:00
interval. The restart stream holds no `lbc` field (`Registry.xml` restart stream): the boundary state is read again
from the lbc files.
