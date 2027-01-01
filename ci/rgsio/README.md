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
| `RGRAUXF`, `RGCPRAUXF` | RGR and RGCPR, 12 steps, restart after 6: the checkpoint has every field of the restart stream whose package is off (`package_fields.tsv`), -9999 everywhere. Not run yet | the same for all of them |
| `RGSTRSTAMP` | RGR: one NetCDF output, with the name `restart_timestamp`, no checkpoint and no diagnostics | writes its text file of that name only with a checkpoint (`mpas_atm_core.F:894-903`), so the output stays |
| `RGPIOP4` | RGR24P4: `config_pio_num_iotasks = 2`, `config_pio_stride = 1` on 4 ranks | two ranks write |
| `RGPIOSP4` | the same with 0 and 2 | the count is 4 / 2 (`mpas_framework.F:134-141`) |
| `RGPIODP4` | the same with the default I/O tasks | the control of the two: their files may differ from its files in the two attributes alone |
| `RGSSTH` | RGSST: `reference_time` of `surface` an hour before the start, one file | reads at 05:00 and 11:00, each the latest record before (00:00, 06:00) |
| `RGSSTM` | RGSST: the surface file's template `x1.$M242.sfc_update.nc` | the file's own name in October |
| `RGSSTC` | RGSSTT with a restart at 18:00 | the restart run reads the file of its own day, then the next day's |
| `RGFLT1` | RGR's cold start from an init file with `theta` alone in single precision (double precision build only) | widens that field only |
| `RGAPH` | RGAPX, but the restart run's stream lacks `hfx`, which the file has between its other variables | leaves `hfx` alone |
| `RGOVW` | RGR: `clobber_mode="overwrite"` for `output`, `"truncate"` for `diagnostics`; the restart run's first files exist, with zeros | writes over them (`mpas_stream_manager.F:3209-3227`), as NCAR's tutorial advises for a run among old files |
| `RGUSRP3` | RGR24 on three equal blocks: `output` in single precision, a file a day from a `reference_time`, `clobber_mode="overwrite"`; `diagnostics` in double precision, a file of two hours, `"truncate"`; streams at `initial_only` and `final_only` with a field of an inactive package; the restart run finds the forecast's files with zeros | as on one rank: one rank writes each file (`mpas_stream_manager.F:3150-3437`) |
| `RGABS` | RGR: `output` and `diagnostics` under `/var/tmp/mpas_rgabs_<flavour>_<phase>/`, a link to `absolute/` in the run's directory | makes `out/history/` there and writes to the absolute path (`xml_stream_parser.c:787-912`) |
| `RGMON` | RGR: the User's Guide's 5.3.3 as the `diagnostics` stream (`filename_interval="01-00_00:00:00"`, a `reference_time` in 2014, single precision, `append`), and `output` with a file a year whose year turns an hour after the start | names a file after the start of its month or year (`mpas_stream_manager.F:4136-4199`, `mpas_timekeeping.F:1849-1932`); the restart run appends to the month's file |
| `RGWA`, `RGCPWA` | RG, RGCP: the `diagnostics` stream every step, with `relhum` and `refl10cm` | the diagnostics alarm in every step from the first on |
| `MWDIAG`, `JWDIAG` | MW, JW: MPAS's default `diagnostics` stream every 3 steps, 12 steps | calls the diagnostics manager without a physics suite too (`mpas_atm_core.F:692-694, 855-856`) |
| `RGINTOK` | RG, 12 steps: the `input` stream's template `x1.$M242.init.nc` | expands it for the mesh and for the state (`mpas_atm_core.F:129-151`); only October's name exists |
| `RGINREC` | RGR, 12 steps: an init file with two records, an hour before the start (`theta`, `skintemp` and `tslb` 2 K warmer) and the start's own | reads the start's record for the state and for the physics' fields (`mpas_atm_core.F:129-137`, `mpas_io_streams.F:264-281`) |
| `RGSSTPKG` | RGSST, 36 steps: `packages` on the `surface` stream (on), on `sst` (on) and on `xice` (off); `xice` is 1 minus itself in the file | reads `sst` alone and keeps the ice (`mpas_stream_manager.F:3666, 4330-4342`) |
| `RGNGWTOK` | RGNGW, 12 steps: `ugwp_oro.$Y.nc` and `ugwp_limb.$Y.nc`, with the files of the year before beside them, half as large | reads the files of the start's year (`mpas_atmphys_init.F:456-461`, `mpas_stream_manager.F:3697`) |
| `RGBOOT` | RGR, 12 steps: `input` from `ic.$Y-$M-$D.nc` with `filename_interval="none"` and a `reference_time` a day before the start; two files with one mesh, the earlier with another state and another `fEdge` | the bootstrap opens the file of the reference time (`mpas_subdriver.F:343-356`), the stream reads all of its fields from the start's (`mpas_stream_manager.F:3692-3698`) |
| `RGINVAR` | RGR, 12 steps, a checkpoint at 6 and 12 steps from it: a stream `invariant` with `input_interval="initial_only"`; the init file in two, without a field in both | reads the mesh from `invariant.nc` (`mpas_atm_core_interface.F:196-201`, 384-404), then the state; the checkpoint has none of the invariant fields (`Registry.xml:657`) |
| `RGRECSFC` | RGSUSREF's file and `reference_time`, 33 steps of 600 s, `record_interval="01:00:00"` | the stream reads at the start and at 05:00, and the physics takes the new ice at 05:00, not at 06:00: its alarm has the record interval (`mpas_atmphys_manager.F:556-565`) |
| `RGRECLBC` | RGL, 6 steps: `record_interval="03:00:00"` of `lbc_in` | asks for it and uses the times of the records (`mpas_atm_boundaries.F:850-868`): RGL's fields |
| `RGSFCZERO` | RGSUS, 6 steps of 600 s: `input_interval="00:00:00"`, `record_interval="00:20:00"`, the first three records of RGSST's file with times 20 minutes apart | reads in every step (`mpas_timekeeping.F:899-904`, 950-965), the physics every 20 minutes |
| `MWPER` | MW, 10 steps: `is_periodic = YES` with the periods of the mesh, which is joined at its four sides; the stream `geometry` with an interval longer than the run, so at the start alone | takes the nearest image of the other cell in the edge normals, the reconstruction and the deformation weights (`mpas_vector_operations.F:715-745, 861-889`, `mpas_vector_reconstruction.F:141-144`, `mpas_atm_core.F:1785-1792`) |
| `RGRQUOTE` | RGR, 12 steps, restart at step 6 for 6 steps with `config_start_time = 'file'`: `restart_timestamp` is an empty record, then the time in apostrophes, both with CR LF | a list-directed READ takes the time (`mpas_atm_core.F:329-334`); the restart run writes no checkpoint, so that the file stays |
| `RGRCR` | `RGRQUOTE` with the time as MPAS writes it, without apostrophes or an empty record, and CR LF | the CR ends no value: the same time |
| `RGSNDCR` | RGSND, 12 steps: `sounding_locations.txt` with CR LF | both passes of the READ take the same places (`mpas_soundings.F:149-196`) |
| `RGDATE`, `RGDATE2` | RGR24 from 8 September, 144 steps to `config_stop_time`: `'2026-09-08'` to `'2026-9-9_0:0:0'`, and `'2026-9-8_0:0:0'` to `'2026-09-09'` | a date alone is its midnight, the integers may be short (`mpas_timekeeping.F:1197-1247`) |
| `RGSTRAEX` | RGSTR; the restart run's stream `app` lacks `hfx`, which the file has | appends the other fields and leaves `hfx` alone |
| `RGR24MULT` | RGR24, 73 steps: one restart file with the records 06:00 and 12:10; 71 steps from 12:10 | reads the record of the start time, the second |
| `RGR24TS` | RGR24: `config_restart_timestamp_name = 'last_restart'`, the restart run starts from `'file'` | reads that file and writes it again with the checkpoint at midnight (`mpas_atm_core.F:329-334, 893-903`) |
| `MWSTR` | MW, 10 steps, restart at 30 s: an `initial_only` and a `final_only` stream, history every 12 s, restart every 30 s | a restart run writes no first history, but the `initial_only` stream (`mpas_atm_core.F:666-673`); its history alarm counts from 30 s |
| `RGSUSROT`, `RGSSTROT` | RGSUS, 38 steps of 600 s and 65 of 720 s: a surface file every 6 h | `filename_interval` from `input_interval`, or 6 h with the hour alone in the name; RGSSTROT opens three files |
| `RGSUSDATE` | RGSUS, 38 steps of 600 s, restart at 03:20: one surface file a day | the restart run has `reference_time` 00:00: it reads the record of 00:00 at 03:20 and the next at 06:00 (`mpas_timekeeping.F:988-1052`) |
| `RGSSTTOK` | RGSUS, 12 steps: the surface template `x1.$M242.sfc_update.nc` | the file's own name in October |
| `RGSUSREF`, `RGSSTREF` | RGSUS, 38 steps of 600 s and 35 of 720 s: `reference_time` an hour before the start | the stream reads at the start and at 05:00, the physics takes the new ice at 06:00: its alarm counts from the start (`mpas_atmphys_manager.F:556-565`) |

The surface file of `RGSUSREF` and `RGSSTREF` is made up: the first three records of RGSST's file, each with a time one hour earlier (23:00, 05:00,
11:00). It shows which record MPAS reads and when, not the weather of those hours.

`RGSSTF` ends at 10:48, after its reads at 03:00 (the file before) and 09:00. In the made-up surface file cell 4451 has a sea ice
fraction of 1 in the record of 06:00 only, and 0.11 before and after. This case would hold that record from 09:00 to 15:00, and with
720 s steps the cell's lowest layer breaks down after 12:00: in a run of 78 steps the 2 m temperature there fell from 272 to 244 K
between 12:00 and 13:12 in double precision, and the single-precision run had NaN winds before 12:36 and stopped in `taumol16`
(signal 11). `RGSSTI` holds the record from 06:00 to 12:00 and stays healthy.
