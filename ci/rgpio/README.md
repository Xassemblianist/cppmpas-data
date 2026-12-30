# The I/O tasks: `config_pio_num_iotasks` and `config_pio_stride`

MPAS reads and writes its files on some of the ranks only. A value of 0 is derived from the other one (`mpas_framework.F:134-141`), both 0 stop the
run, and so do a count or a stride outside 1 to the number of ranks and a product above it (`mpas_io.F:174-196`). The Registry's defaults are 0 and 1:
every rank. A user who sets the count alone therefore has the stride 1.

A case is `RG`, `RGCP` or `RGL`, then `PIO<tasks>S<stride>P<ranks>` with the values as the namelist has them (`IO_TASKS` in `ci/cases.py`). Each runs 12
steps with a checkpoint after 6 and 6 steps from it, so that the input, the boundary, the history, the diagnostics and the restart files all pass
through the tasks. `validate_forms` compares the count and the stride in MPAS's log with those rules and the history file's attributes with the namelist.

| Ranks | Base | tasks/stride |
| --- | --- | --- |
| 2 | RGR24P2 | 1/0, 1/1, 1/2, 2/0, 2/1, 0/2 |
| 4 | RGR24P4 | 1/0, 1/1, 1/4, 2/0, 2/2, 4/0, 4/1, 0/3; `ci/rgsio`: 2/1 (`RGPIOP4`), 0/2 (`RGPIOSP4`) |
| 8 | RGNP8 | 1/0, 1/1, 1/8, 2/0, 2/1, 2/4, 4/0, 4/1, 4/2, 8/0, 8/1, 0/2, 0/4 |
| 16 | RGNP16 | 1/0, 1/1, 1/16, 2/0, 2/1, 2/8, 4/0, 4/1, 4/4, 8/0, 8/1, 8/2, 16/0, 16/1, 0/4 |
| 4 | RGCPRP4 | 1/0, 1/1, 1/4, 2/0, 2/1, 2/2, 4/0, 4/1, 0/2 |
| 8 | RGCPNP8 | 2/3: ranks 6 and 7 are in no full group |
| 4 | RGLRP4 | 2/2: the limited area's boundary files |

One case for each kind of setting: `RGPIO1S1P4` (one task), `RGPIO2S2P4` (both given, apart), `RGPIO2S0P4` (stride derived), `RGPIO0S3P4` (one task from a stride
that does not divide the ranks), `RGPIO4S0P4` (every rank), `RGCPPIO0S2P4` (the other suite), `RGLPIO2S2P4` (limited area), `RGCPPIO2S3P8` (ranks left over).
