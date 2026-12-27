# Larger, coarser and variable meshes, longer and shorter steps

Defined and staged with stand-in inputs; **none of these cases has run yet**. Definitions: the block of this name in `ci/cases.py`.

| Case | What it is | Steps |
| --- | --- | --- |
| RG30, RG30P4 | RG60's package on NCAR's 30-km x1.655362 (655,362 cells), `config_dt` 180 s; on 4 ranks (longitude sectors). FP32 only | 11 |
| RGL30 | RGL60's circle cut out of the 30-km static file, `config_dt` 180 s | 11 |
| RGVRH, RGCPVRH | `ci/rgvr`'s package on x4.163842 (92-25 km), either suite, `config_dt` 150 s | 13 |
| RG480, RGCP480 | RG60's package on x1.2562 (480 km), either suite, `config_dt` 1800 s: steps 0-10, 6 h, a restart from 03:30 | 10, 12, 5 |
| RGDT20P4, RGCPDT20P4 | `config_dt` 1200 s on 4 ranks of x1.10242; RGCPDT20's phases | 10, 18, 8 |
| RGLTKF15 | RGLT15 (a limited area of 15 km, 90 s) with Kain-Fritsch | as RGLT15 |
| RGPOMP2, RGPOPP2, RGPOMP4 | `ci/rgpop4`'s streams with the suites' defaults on 2 ranks, with `mesoscale_reference`'s also on 4 | 24, 24 |
| JWDT5, JWDTP4 | JW with 300 s; with 720 s on 4 ranks | as JW |
| MWDT3 | MW with 3 s | as MW |

**The short runs.** RG30, RGL30, RGVRH and RGCPVRH end one step after the second radiation call (00:30): steps with and without radiation
have run, and the checkpoint at the end holds the whole state. They show the port on that many cells; the weather's branches are the
other cases' business. They do not show a later hour of such a mesh.

**One trial a job: the rule.** RG30, RG30P4, RGL30, RGVRH and RGCPVRH run one trial a job, not two: two do not fit in 355 minutes or on the disk
(`ONE_TRIAL_CASES`). No check of CPPMPAS is lifted on such a case, in the precision concerned, before all of this holds:

1. the release of the Intel run (`-001`) and the release of the AMD run (`-002`) both exist, each with its CPU model in the provenance;
2. a `refcompare` run of the two has ended with 0 differences, and its run number is in this file;
3. CPPMPAS matches the reference bit for bit.

One release alone, two of the same CPU vendor, or a pair with a difference is no reference. Every other case keeps two trials a job.

**Before the first run.** After 1.3.0 is out, the manager uploads the two static files to the `inputs` release. Sources: `ci/upstream.tsv`;
SHA-256: `ci/upstream.sha256`. In an empty directory, with this repository's root in `$DATA`:

```bash
set -euo pipefail
base=https://www2.mmm.ucar.edu/projects/mpas/atmosphere_meshes
for f in x1.2562_static.tar.gz x1.655362_static.tar.gz; do    # 1,387,702 and 387,133,129 bytes
  curl -fL --retry 20 --retry-all-errors -C - --speed-limit 20000 --speed-time 30 -O "$base/$f"
  grep "  $f\$" "$DATA/ci/upstream.sha256" | sha256sum -c -
done
gh release upload inputs x1.2562_static.tar.gz x1.655362_static.tar.gz --repo Xassemblianist/cppmpas-data
gh release view inputs --repo Xassemblianist/cppmpas-data --json assets \
  -q '.assets[] | select(.name | test("x1.(2562|655362)_static")) | [.name, .size, .digest] | @tsv'
```

The digests of the last command are the two SHA-256. NCAR's server is slow and stalls; the download resumes. RGL30's first start stops with the
SHA-256 of its two files, which then replace the two `None` in `REGION_CASES`.

**Memory (derived, not measured).** RG60L used 20.7 to 21.4 GiB in FP32 and RG60 36.5 to 37.7 GiB in FP64 on 163,842 cells; four times the
cells need about 80 and 145 GiB. A runner has 13 GiB for the model and room for 76 GiB of swap: 30 km fits in FP32 only. FP64 at 30 km
stays refused: it needs a machine with 192 GB, and there is none now.
