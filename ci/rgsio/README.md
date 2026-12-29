# The forms of MPAS's input and output streams

Each case is another case's configuration (`FORM_CASES` in `ci/cases.py`) with other lengths and output intervals and one form of `streams.atmosphere` or of the
namelist's file options that no other case has. The runs are as short as the form allows: long enough for the stream to change
its file or its record. `prepare_forms` changes the streams and namelists, `stage_forms` makes the input files, `validate_forms`
checks the files and, where a file can show it, that the form acted. That a wrong record or time changes the compared files is shown on
CPPMPAS's side, by mutants against these references. References are to MPAS 8.4.2.

| Case | Changes | What MPAS does |
| --- | --- | --- |
| `RGSSTI` | RGSST: one surface file every 6 h, `filename_interval="input_interval"` | the file of the read's interval |
| `RGSSTT` | RGSST: a surface file a day, `filename_interval="none"`, tokens; the `input` stream's template has a token too | the template at the time of the read, the latest record at or before it; the run crosses midnight |
| `RGSSTF` | RGSST: `reference_time` 21:00 of the day before, `filename_interval` 6 h; each file holds the record 3 h after its name | the file of the interval has no earlier record, so the one before it is read (`mpas_stream_manager.F:3803-3965`). Line 3804 compares a string that MPAS has not set when no record was found; it differs from the time unless the stack holds that very time |
| `RGLONE` | RGL: all boundary records in one file, `filename_interval="none"` | the latest record at or before the start, then the earliest after the time (`mpas_atm_boundaries.F:146-155`) |
| `RGLREF` | RGL: `reference_time` of `lbc_in` 6 h before a cold start | names and alarm from that time: the same ones as without it, since the shift is one interval. It shows only that MPAS takes the attribute so |
| `RGIAUN` | RGIAU: records an hour before and after the start, the second with half the increments; restart at 03:10 | the nearest record (`mpas_atm_core.F:227`), the first of two equally near |
| `RGIAUA` | RGIAUN with the first record two hours before the start; no restart | the nearest record where it lies after the start: the latest record before it is another one, with twice the increments |
| `RGRREC` | RGR: one restart file a day; the restart run starts from its second record | the exact record; no checkpoint from the restart run, which would write into the file it has open |
| `RGRSGL` | RGR: `precision="single"` for the restart stream (double precision build only) | real(4) values widened (`mpas_io.F:1933-1964`) |
| `RGFLT` | RGR's cold start from an init file in single precision (double precision build only) | the same |
| `RGDIR` | RGR: `out/history/`, `out/` and `rst/` in the templates | makes the directories (`xml_stream_parser.c:787-912`) |
| `RGREC30` | RGR: `record_interval` of `output` 30 minutes, both output intervals an hour | the diagnostics alarm (`mpas_atmphys_manager.F:615-645`): `refl10cm_1km_max` is the largest over both half hours |
| `RGTSN` | RGR: `config_restart_timestamp_name`; the restart run starts from `'file'` | that name for writing and reading |
| `RGAPX` | RGR: `clobber_mode="append"` to a history file that has one more variable | leaves the variable alone; PnetCDF does not fill its new records |
| `RGRATT` | RGR: other `long_name` attributes in the checkpoint | writes the attributes it read (`mpas_io_streams.F:4315-4363`) |
| `RGRAUX` | RGR: the checkpoint has Noah-MP's `soilcomp` too, -9999 everywhere, and its dimension | does not read a field whose package is off, and does not write it. The restart run must give RGRATT's values: they start from the same state |
| `RGSTRSTAMP` | RGR: one NetCDF output, with the name `restart_timestamp`, no checkpoint and no diagnostics | writes its text file of that name only with a checkpoint (`mpas_atm_core.F:894-903`), so the output stays |
| `RGPIOP4` | RGR24P4: `config_pio_num_iotasks = 2`, `config_pio_stride = 1` on 4 ranks | two ranks write |
| `RGPIOSP4` | the same with 0 and 2 | the count is 4 / 2 (`mpas_framework.F:134-141`) |
| `RGPIODP4` | the same with the default I/O tasks | the control of the two: their files may differ from its files in the two attributes alone |
| `RGSSTH` | RGSST: `reference_time` of `surface` an hour before the start, one file | reads at 05:00 and 11:00, each the latest record before (00:00, 06:00) |
| `RGSSTM` | RGSST: the surface file's template `x1.$M242.sfc_update.nc` | the file's own name in October |
| `RGSSTC` | RGSSTT with a restart at 18:00 | the restart run reads the file of its own day, then the next day's |
| `RGFLT1` | RGR's cold start from an init file with `theta` alone in single precision (double precision build only) | widens that field only |
| `RGAPH` | RGAPX, but the restart run's stream lacks `hfx`, which the file has between its other variables | leaves `hfx` alone |
| `RGWA`, `RGCPWA` | RG, RGCP: the `diagnostics` stream every step, with `relhum` and `refl10cm` | the diagnostics alarm in every step from the first on |
| `MWDIAG`, `JWDIAG` | MW, JW: MPAS's default `diagnostics` stream every 3 steps, 12 steps | calls the diagnostics manager without a physics suite too (`mpas_atm_core.F:692-694, 855-856`) |

`RGSSTF` ends at 10:48, after its reads at 03:00 (the file before) and 09:00. In the made-up surface file cell 4451 has a sea ice
fraction of 1 in the record of 06:00 only, and 0.11 before and after. This case would hold that record from 09:00 to 15:00, and with
720 s steps the cell's lowest layer breaks down after 12:00: in a run of 78 steps the 2 m temperature there fell from 272 to 244 K
between 12:00 and 13:12 in double precision, and the single-precision run had NaN winds before 12:36 and stopped in `taumol16`
(signal 11). `RGSSTI` holds the record from 06:00 to 12:00 and stays healthy.
