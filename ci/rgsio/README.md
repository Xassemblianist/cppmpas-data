# The forms of MPAS's input and output streams

Each case is another case's configuration (`FORM_CASES` in `ci/cases.py`) with one form of `streams.atmosphere` or of the
namelist's file options that no other case has. The runs are as short as the form allows: long enough for the stream to change
its file or its record. `prepare_forms` changes the streams and namelists, `stage_forms` makes the input files, `validate_forms`
checks that the form acted. References are to MPAS 8.4.2.

| Case | Changes | What MPAS does |
| --- | --- | --- |
| `RGSSTI` | RGSST: one surface file every 6 h, `filename_interval="input_interval"` | the file of the read's interval |
| `RGSSTT` | RGSST: a surface file a day, `filename_interval="none"`, tokens; the `input` stream's template has a token too | the template at the time of the read, the latest record at or before it; the run crosses midnight |
| `RGSSTF` | RGSST: `reference_time` 21:00 of the day before, `filename_interval` 6 h; each file holds the record 3 h after its name | the file of the interval has no earlier record, so the one before it is read (`mpas_stream_manager.F:3570-4008`) |
| `RGLONE` | RGL: all boundary records in one file, `filename_interval="none"` | the exact record |
| `RGLREF` | RGL: `reference_time` of `lbc_in` 6 h before a cold start | names and alarm from that time |
| `RGIAUN` | RGIAU: records an hour before and after the start, the second with half the increments; restart at 03:10 | the nearest record (`mpas_atm_core.F:227`), the first of two equally near |
| `RGRREC` | RGR: one restart file a day; the restart run starts from its second record | the exact record; no checkpoint from the restart run, which would write into the file it has open |
| `RGRSGL` | RGR: `precision="single"` for the restart stream (double precision build only) | real(4) values widened (`mpas_io.F:1933-1964`) |
| `RGFLT` | RGR's cold start from an init file in single precision (double precision build only) | the same |
| `RGDIR` | RGR: `out/history/`, `out/` and `rst/` in the templates | makes the directories (`xml_stream_parser.c:787-912`) |
| `RGREC30` | RGR: `record_interval` of `output` two steps, both output intervals six | the diagnostics alarm (`mpas_atmphys_manager.F:615-645`) |
| `RGTSN` | RGR: `config_restart_timestamp_name`; the restart run starts from `'file'` | that name for writing and reading |
| `RGAPX` | RGR: `clobber_mode="append"` to a history file that has one more variable | leaves the variable alone; PnetCDF does not fill its new records |
| `RGRATT` | RGR: other `long_name` attributes in the checkpoint | writes the attributes it read (`mpas_io_streams.F:4315-4363`) |
| `RGPIOP4` | RGR24P4: `config_pio_num_iotasks = 2`, `config_pio_stride = 2` on 4 ranks | two ranks write; only the two global attributes change |
