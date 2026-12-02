# RGMYL, RGMYP, RGMYM, RGMYB, RGMYC, RGMYD, RGMYT: the config_mynn_* options of the MYNN PBL scheme

Each case is RGCP24's package (`ci/rgcp/README.md`: RG's mesh, init and namelists with
`config_physics_suite = 'convection_permitting'`, `CP_NAMELIST`, and the Thompson tables phase) with options of
MPAS's MYNN PBL scheme added after `config_physics_suite` (`ci/cases.py` `MYNN_CASES`). Phases: tables, init,
steps 0-10, a 6 h forecast with history and diagnostics every 3 h and one restart at 03:10 (RGMYL: a 2 h forecast,
history every hour, the restart at 01:10); RGMYT also the restart
phase from `restart.2026-10-12_03.10.00.nc` to 06:00 (17 steps; history, diagnostics and the checkpoint at 06:00).

The history stream of these cases also writes the MYNN fields of `diag_physics` (`MYNN_HISTORY_FIELDS`: qke,
qke_adv, tsq, qsq, cov, el_pbl, sh3d, sm3d, cldfrac_bl, qc_bl, qi_bl, the edmf_* fields, sub_thl, sub_qv, det_thl,
det_qv, and the TKE budget dqke, qwt, qshear, qbuoy, qdiss, which no default stream writes).

## How MPAS uses the options (v8.4.2)

`mpas_atmphys_driver_pbl.F:854-871` reads them; `physics_wrf/module_bl_mynn.F:309-337` turns the integer switches
into logicals (`== 1`); `physics_mmm/bl_mynn.F90` (BM) and `bl_mynn_subroutines.F90` (BS) use them:

| Option | Where | Effect |
| --- | --- | --- |
| tkeadvect | BM:766-770 | qke taken from qke_adv at every call; qke_adv is never written (BM:538, 1141), so it keeps its initial value (0) and the restart's |
| tkebudget | BM:772-777, 1150-1184; BS:2044-2062, 2327-2349 | the budget dqke, qwt, qshear, qbuoy, qdiss (diagnostics only) |
| closure | BS:1857 (>= 3), 2353 (> 2.5), 2402 (>= 3) | level 3: gamt, gamq, gamv and prognostic tsq, qsq, cov; no other use, so 2.0 runs as 2.5 |
| cloudpdf | BS:2647-2957 | CASE 0, (1, -1), (2, -2) |
| mixlength | BS:878-1192 (mym_length, also from mym_initialize) | CASE 0, 1 (boulac_length), 2 |
| stfunc | BM:823-841 | 0: Kansas functions; any other value: phim / phih |
| topdown | BM:862-875, BS:6446-6560 | the top-down cloud-radiation TKE source |
| scaleaware | BM:739-745, 789-794 | 0: psig_bl = psig_shcu = 1 |
| dheat_opt | BM:972-984 | 0: no dissipative heating |
| edmf | BM:878-933 | 0: no mass flux (DMP_mf not called) |
| edmf_dd | BM:919-932, BS:5892-6269 | the downdrafts (DDMF_JPL; RGMYD alone, below) |
| edmf_mom, edmf_tke | BS:5383-5398, 5448-5454, 3088, 2200 | mass-flux transport of momentum and TKE |
| edmf_output | BM:1187-1212 | the edmf_*, sub_*, det_* fields written (else zero) |
| mixscalars | BS:5410-5420, 3612-3814; BM:1097-1121 | mixing of the number concentrations |
| mixclouds | BS:3393, 3526, 3612-3814, 3896-3965; BM:1082-1121 | mixing of the cloud species and their tendencies |
| mixqt | BS:3323-3388, 3858-3878 | total water mixed and split |

## Why the options of one case can run together

The options of a case each switch code that no other option of the case switches, and none of them turns off the
code of another (so none masks another): RGMYL's closure (mym_turbulence, mym_predict) alone; RGMYP's cloud PDF (mym_condensation), scale awareness (the psig factors), dissipative heating and
number-concentration mixing (DMP_mf's scalar fluxes, mynn_tendencies' qni); RGMYM's mixing length (mym_length) and
stability functions (bl_mynn_run) are separate statements; RGMYB's cloud PDF, mixing length, top-down source (a TKE
production term), momentum / TKE transport (s_awu, s_awv, s_awqke), EDMF output
(copies) and total-water mixing likewise, with EDMF on (the default), which all of its EDMF options need. The
options that would mask others go to their own cases: RGMYC turns EDMF and cloud mixing off (and with them every
EDMF option and the number-concentration mixing); RGMYT resets the TKE at every call.

RGMYD runs the downdrafts (`config_mynn_edmf_dd = 1`) alone. When DDMF_JPL finds a stratocumulus top
(`cloudflg`, BS:6005-6010) it calls condensation_edmf with QCn as the inout first guess before QCn is set
(BS:6166): the reference executable reads a stack slot that DDMF_JPL never writes (0x240(%rsp), whose last
value comes from the caller's previous calls). That branch prints `qstar=`, `F0=` and `entrainment velocity=`
(BS:6087-6089) to the model's standard output, so the log shows whether it ran.

RGMYL, RGMYP and RGMYM were first one case (RGMYA); MPAS's own forecast with all of its options did not survive
(run 46809292760: `MPAS_to_phys` found pressure(1) < pressure(2) near 03:00, then a segmentation fault in
sf_mynn), so it has no reference.

RGMYL first also had the TKE budget and a 6 h forecast; MPAS's own forecast with closure 3.0 failed in the same way
near 03:00 (run 46811315016), so RGMYL has the closure alone and a 2 h forecast; the budget is RGMYB's.
