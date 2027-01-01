# RGPD and RGCPPD: the partition file in a directory

On N ranks MPAS reads the file named `config_block_decomp_file_prefix` + N, opened relative to its run directory
(`mpas_block_decomp.F:109-128`: the prefix and N written into one file name; `src/core_atmosphere/Registry.xml:373`: any valid file
name). Every other multi-rank reference has a bare file name there. The cases here change only that option of RG's
package:

    config_block_decomp_file_prefix = 'partitions/x1.10242.graph.info.part.'

| Case | Physics suite | Ranks | Otherwise as |
| --- | --- | --- | --- |
| RGPDP2 | `mesoscale_reference` | 2 | RGP2's steps, RGR24P2 |
| RGPDP4 | `mesoscale_reference` | 4 | RGP4's steps, RGR24P4 |
| RGCPPDP4 | `convection_permitting` | 4 | RGCPP4's steps, RGCPRP4 |
| RGPDAP2 | `mesoscale_reference` | 2 | RGPDP2, with the prefix `/var/tmp/mpas_rgpda_<flavour>/x1.10242.graph.info.part.` |

RGPDAP2 (not run yet) has an absolute path, as somebody writes it who keeps the meshes in one place. The directory is a link to
`package/partitions/`, made before each model run, and no run directory holds a partition file, so MPAS can only have read that one. Whoever
runs the port on it makes the same link and gives `--partition` the absolute path. The prefix is an attribute of every output.

One rank reads no partition file (`mpas_block_decomp.F:304`), so the one-rank bases RGPD and RGCPPD are not references.

The partition file is `rg_partition`'s, the same bytes as the other multi-rank cases' (2 runs of 5121 cells, or 2561,
2561, 2560 and 2560). It is kept in `package/partitions/` and linked in `partitions/` of each model run directory. No run
directory holds a file of the bare name (`ci/cases.py` checks it), so MPAS can only have read the one in the directory.

Phases (`PARTITION_DIR_CASES` in `ci/cases.py`): `tables` (RGCPPDP4 only) and `init` on one rank; `steps` (10 steps with
the bisection and initdump streams), `forecast` (24 h, history and diagnostics every 3 h, the checkpoint at 12:10) and
`restart` (from 12:10 to 24:00) on N ranks.

Releases: `mpas842-dbl-` and `mpas842-sgl-` `rgpdp2`, `rgpdp4` and `rgcppdp4`, `-001` made on an Intel and `-002` on an
AMD runner, compared with `refcompare`.
