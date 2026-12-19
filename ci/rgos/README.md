# RGOS and RGCPOS: RGOFF's switches one at a time

RGOFF (`ci/rgoff/README.md`) adds six options to RGSST's generated namelist together, and RGCPOFF
(`ci/rgcpoff/README.md`) five of them with `convection_permitting`. Each case here keeps one of them and leaves the
other lines out, as RGSST's generated namelist leaves them out (`SWITCH_CASES` in `ci/cases.py`): the schemes are
then the suite's (`suite`), `config_sfc_albedo` and `config_sfc_snowalbedo` their Registry default `true` and
`config_ysu_pblmix` its Registry default `false`.

| Case | Kept from RGOFF | What MPAS does with it |
| --- | --- | --- |
| RGOSCU | `config_convection_scheme = 'off'` | no convection; its package is off (`mpas_atmphys_driver.F:343-370`) |
| RGOSGW | `config_gwdo_scheme = 'off'` | no gravity-wave drag over orography (`mpas_atmphys_driver.F:333-342`) |
| RGOSCLD | `config_radt_cld_scheme = 'off'` | `physics_namelist_check` sets `cld_incidence` for the radiation (`mpas_atmphys_control.F:279-289`) |
| RGOSALB | `config_sfc_albedo = false` | the background albedo from `LANDUSE.TBL`, Noah's `USEMONALB = .false.` |
| RGOSSNO | `config_sfc_snowalbedo = false` | Noah's snow albedo from `VEGPARM.TBL` (`maxalb`) |
| RGOSYSU | `config_ysu_pblmix = true` | YSU's top-down mixing in cloudy PBL tops (`mpas_atmphys_driver_pbl.F:381-393`) |

RGCPOSCU, RGCPOSGW, RGCPOSCLD, RGCPOSALB and RGCPOSSNO are the first five on RGCPOFF's package
(`config_physics_suite = 'convection_permitting'`, the tables phase). There is no RGCPOSYSU: MPAS reads
`config_ysu_pblmix` only with YSU, and RGCPOFF has no such option.

## Phases (`ci/cases.py`)

As RGOFF's and RGCPOFF's: `tables` (RGCPOS* only), `init` (case 7, RG's namelist and streams), `steps` (10 steps
with the bisection and initdump streams), `forecast` (24 h with the package's streams: history every 6 h,
diagnostics every 3 h, restarts at 12:00 and 24:00) and `restart` (from `restart.2026-10-12_12.00.00.nc` to 24:00,
history and diagnostics every 3 h, the checkpoint at 24:00).

## Releases

Double and single precision, made on an Intel (`-001`) and an AMD (`-002`) runner and compared with `refcompare`:
`rgosa` (RGOSCU, RGOSGW), `rgosb` (RGOSCLD, RGOSALB), `rgosc` (RGOSSNO, RGOSYSU), and `rgcposa` (RGCPOSCU,
RGCPOSGW), `rgcposb` (RGCPOSCLD, RGCPOSALB), `rgcposc` (RGCPOSSNO).
