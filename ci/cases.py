#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare one trial of a reference case and validate the files that trial wrote.

A trial has three run directories: init (init_atmosphere_model), steps (atmosphere_model for ten
timesteps, writing the bisection stream after every step) and forecast (atmosphere_model for two
package history intervals, writing the package history and one restart checkpoint). The
convection_permitting cases and RGTHA have a fourth, tables, run first: MPAS's build_tables writes the Thompson
microphysics tables there, and both atmosphere runs read them. Only config_run_duration and the stream
intervals are changed; everything else is the case package.
"""
import argparse
from datetime import datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent / "rgcpf"))
import make_mesh
sys.path.insert(0, str(Path(__file__).resolve().parent / "sclev"))
import levels

# ID: (config_init_case, package tarball, mesh file in the package)
CASES = {
    "JW": (2, "jw_baroclinic_wave.tar.gz", "x1.40962.grid.nc"),
    "SC": (5, "supercell.tar.gz", "supercell_grid.nc"),
    "MW": (6, "mountain_wave.tar.gz", "mtn_wave_grid.nc"),
    # SCLES and SCTKE: SC's package with an LES dissipation model of mpas_atm_dissipation_models.F (LES_CASES,
    # ci/scles/README.md): SCLES '3d_smagorinsky', SCTKE 'prognostic_1.5_order' with the prognostic tke scalar, the
    # specified surface fluxes and the scalar mixing. The same init, steps and forecast as SC's.
    "SCLES": (5, "supercell.tar.gz", "supercell_grid.nc"),
    "SCTKE": (5, "supercell.tar.gz", "supercell_grid.nc"),
    # Real data: NCAR's published 240-km static file (static fields precomputed, so no geographic data set) and one
    # GFS analysis as a WPS intermediate file; the namelists and streams are MPAS v8.4.2's generated defaults with
    # the changes in ci/rg/README.md.
    "RG": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RG24: the same case and inputs, with a 24 h forecast (LONG_CASES: history every 3 h, one restart one step
    # after 12 h). RG's own forecast is two history intervals (2 h).
    "RG24": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGR: RG's forecast (the same init and 2 h forecast with its restart one step after 1 h), then a fourth phase,
    # restart: atmosphere_model restarted from that forecast's checkpoint (config_do_restart = true), with history,
    # diagnostics and one more restart (RESTART_CASES). It has no steps phase (RG has it).
    "RGR": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGR24: RG24's 24 h forecast (the same init, namelists and streams, so the same 12:10 checkpoint), then the
    # restart phase from that checkpoint to 24:00 (RESTART_CASES). No steps phase (RG24 has it).
    "RGR24": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCP and RGCP24: RG and RG24 with config_physics_suite = 'convection_permitting' (ci/rgcp/README.md). A
    # fourth phase, tables, runs MPAS's build_tables before the init, and both model runs read its Thompson tables.
    "RGCP": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    "RGCP24": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCPR: RGCP24's tables, init and 24 h forecast (the same namelists and streams, so the same 12:10 checkpoint),
    # then the restart phase from that checkpoint to 24:00 (RESTART_CASES), as RGR24 is to RG24. No steps phase (RGCP
    # and RGCP24 have it).
    "RGCPR": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RG60 and RG60L: RG's recipe on NCAR's 60-km quasi-uniform mesh x1.163842, from NCAR's published static file
    # (ci/rg60/README.md). RG60 is RG's short case; RG60L the long forecast.
    "RG60": (7, "x1.163842_static.tar.gz", "x1.163842.static.nc"),
    "RG60L": (7, "x1.163842_static.tar.gz", "x1.163842.static.nc"),
    # RGVR and RGVRL: RG's recipe on NCAR's 92-25 km variable-resolution mesh x4.163842 (ci/rgvr/README.md). NCAR
    # publishes no static file for it, so a fifth phase, static, runs init_atmosphere's static and GWDO stages on the
    # grid file with WPS geographic data first, and the init reads that trial's static file.
    # Its two trials do not fit in one standard runner job (8.4 h estimated from measured steps; ci/rgvr/README.md).
    "RGVR": (7, "x4.163842.tar.gz", "x4.163842.grid.nc"),
    "RGVRL": (7, "x4.163842.tar.gz", "x4.163842.grid.nc"),
    # RG120 and RG120L: RG's recipe on NCAR's 120-km quasi-uniform mesh x1.40962 (ci/rg120/README.md); RGV48 and
    # RGV48L: on NCAR's 240-48 km variable-resolution mesh x5.30210, with the static phase of RGVR (ci/rgv48/README.md).
    "RG120": (7, "x1.40962_static.tar.gz", "x1.40962.static.nc"),
    "RG120L": (7, "x1.40962_static.tar.gz", "x1.40962.static.nc"),
    # RGCP120: RG120's package with RGCP's change (config_physics_suite = 'convection_permitting', CP_NAMELIST) and
    # the tables phase, a 24 h forecast as RGCP24's (ci/rgcp/README.md).
    "RGCP120": (7, "x1.40962_static.tar.gz", "x1.40962.static.nc"),
    "RGV48": (7, "x5.30210.tar.gz", "x5.30210.grid.nc"),
    "RGV48L": (7, "x5.30210.tar.gz", "x5.30210.grid.nc"),
    # RGDEF: MPAS's own generated default namelist.atmosphere and streams (namelist_gen and streams_gen, as the core
    # Makefile's core_input_gen makes them) on x1.40962, the mesh of the default config_dt = 720 s, changed only in
    # the start time (the GFS analysis) and a 24 h run (ci/rgdef/README.md): config_len_disp left out (0.0: MPAS
    # takes the mesh's nominalMinDc), history every 6 h, diagnostics every 3 h and the restart at 1 day, all as
    # generated. RGDT: the same with config_dt = 480 s and a 09 UTC start, a 6 h forecast (ci/rgdt/README.md).
    "RGDEF": (7, "x1.40962_static.tar.gz", "x1.40962.static.nc"),
    "RGDT": (7, "x1.40962_static.tar.gz", "x1.40962.static.nc"),
    # RGL: a limited-area forecast (ci/rgl/README.md). The regional static file rgl.static.nc was cut from NCAR's
    # x1.40962.static.nc by MPAS-Limited-Area v2.2 (a circle of 3000 km around 40 N, 20 E, 3621 cells). The init reads
    # it (case 7); a fifth phase, lbc, runs init_atmosphere case 9 on the trial's init file and the GFS first guess every
    # 6 h (LBC_CASES); the forecast runs MPAS's generated default namelist and streams with config_apply_lbcs = true and
    # the lbc_in stream reading the lbc phase's files.
    "RGL": (7, "rgl_static.tar.gz", "rgl.static.nc"),
    # RGLR: RGL's package with the restart every 9 h (ci/rglr/README.md), no steps phase, and a restart phase from the
    # 09:00 checkpoint, between the 06:00 and 12:00 boundary records, to 24:00 (RESTART_CASES).
    "RGLR": (7, "rgl_static.tar.gz", "rgl.static.nc"),
    # RGCPL and RGCPLR: RGL and RGLR with config_physics_suite = 'convection_permitting' (CP_NAMELIST) and the tables
    # phase (ci/rgcpl/README.md): the same region, init, lbc phase and 24 h forecast (RGCPL with steps 0-10), and
    # RGCPLR's restart phase from the 09:00 checkpoint to 24:00 with the lbc_in stream anchored at the forecast's start.
    # init_atmosphere case 9 writes lbc_qv, lbc_qc and lbc_qr only (core_init_atmosphere/Registry.xml:1201-1218; lbc_nifa
    # and lbc_nwfa with mp_thompson_aers_in), whatever the model's physics suite, so the lbc phase is RGL's.
    "RGCPL": (7, "rgl_static.tar.gz", "rgl.static.nc"),
    "RGCPLR": (7, "rgl_static.tar.gz", "rgl.static.nc"),
    # RGSST: the periodic SST and sea-ice update, the diurnal SST cycle and the deep-soil temperature update
    # (config_sst_update, config_sstdiurn_update, config_deepsoiltemp_update = true) on RG's mesh x1.10242, with MPAS's
    # generated default namelist and streams (RGDEF's) for a 48 h forecast (ci/rgsst/README.md). A fifth phase, sfc,
    # runs init_atmosphere case 8 on the static file and the GFS SST, sea-ice and land-sea fields every 6 h (SFC_CASES),
    # writing x1.10242.sfc_update.nc; the model runs read it through the 'surface' stream every 6 h. A restart phase
    # continues the forecast from its 24:00 checkpoint to 48:00 (RESTART_CASES).
    "RGSST": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGOV and RGOFF: RG's mesh and init with RGSST's package (MPAS's generated default namelist and streams, RGDEF's)
    # for 24 h, with overrides of the mesoscale_reference suite (ci/rgov/README.md, ci/rgoff/README.md). RGOV: the
    # radiation, convection and PBL intervals changed and the accumulated rain and radiation buckets on; RGOFF: the
    # convection, the GWDO and the cloud fraction off (cld_incidence), the table background and snow albedo, and the
    # YSU top-down mixing. Both write the restart every 12 h and continue from 12:00 to 24:00 in a restart phase
    # (RESTART_CASES).
    "RGOV": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    "RGOFF": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGKF: RG's mesh and init with RGSST's package for 24 h and config_convection_scheme = 'cu_kain_fritsch'
    # (ci/rgkf/README.md); the restart every 12 h and a restart phase from 12:00 to 24:00 (RESTART_CASES), as RGOV.
    "RGKF": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGNMP: RG's mesh and init with RGSST's package for 24 h and config_lsm_scheme = 'sf_noahmp' (ci/rgnmp/README.md);
    # the restart every 12 h and a restart phase from 12:00 to 24:00 (RESTART_CASES), as RGOV.
    "RGNMP": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCFT: RG's mesh and init with RGSST's package for 24 h and config_radt_cld_scheme = 'cld_fraction_thompson'
    # (ci/rgcft/README.md); RGSFC: the same with config_sfclayer_scheme = 'sf_monin_obukhov' (ci/rgsfc/README.md);
    # the restart every 12 h and a restart phase from 12:00 to 24:00 (RESTART_CASES), as RGOV.
    "RGCFT": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    "RGSFC": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGTDK: RG's mesh and init with RGSST's package for 24 h and config_convection_scheme = 'cu_tiedtke'
    # (ci/rgtdk/README.md); the restart every 12 h and a restart phase from 12:00 to 24:00 (RESTART_CASES), as RGOV.
    "RGTDK": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGTHA: RG's mesh and init with RGSST's package for 24 h and config_microp_scheme = 'mp_thompson_aerosols'
    # (ci/rgtha/README.md); the tables phase (THOMPSON_CASES), the restart every 12 h and a restart phase from 12:00
    # to 24:00 (RESTART_CASES), as RGOV.
    "RGTHA": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGTHAG: RGTHA with NCAR's GOCART aerosol climatology QNWFA_QNIFA_SIGMA_MONTHLY.dat in the init's directory
    # (GOCART_CASES, ci/rgtha/README.md): init_atmosphere's package mp_thompson_aers_in interpolates it into nwfa and
    # nifa of the init file, which the model keeps ("climatological GOCART data") instead of its exponential profiles.
    "RGTHAG": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGRE: RG's mesh and init with RGSST's package for 24 h and config_microp_re = true (ci/rgre/README.md: WSM6's
    # effective radii in RRTMG); the restart every 12 h and a restart phase from 12:00 to 24:00 (RESTART_CASES), as RGOV.
    "RGRE": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCPRE: RGCP24 (RG's package with CP_NAMELIST, the tables phase, steps 0-10 and the 24 h forecast) with
    # config_microp_re = true in its package (ci/rgcpre/README.md: Thompson's effective radii in RRTMG).
    "RGCPRE": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCPRRE: RGCPRE's package (config_microp_re = true with CP_NAMELIST) as RGCPR runs RGCP24's: the tables phase,
    # the init and the 24 h forecast, then the restart phase from its 12:10 checkpoint to 24:00 (RESTART_CASES), with
    # config_microp_re = true in both model runs (ci/rgcpre/README.md). No steps phase (RGCPRE has it).
    "RGCPRRE": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCPTHA: RGCP24 (RG's package with CP_NAMELIST, the tables phase, steps 0-10 and the 24 h forecast with history
    # every 3 h and one restart at 12:10) with config_microp_scheme = 'mp_thompson_aerosols' (OPTION_CASES; RGTHA's
    # change, ci/rgtha/README.md), then the restart phase from the 12:10 checkpoint to 24:00 (RESTART_CASES), as RGOML.
    # The MYNN PBL mixes the aerosol scalars nc, nifa and nwfa.
    "RGCPTHA": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCPTHAG: RGCPTHA with RGTHAG's init (NCAR's GOCART aerosol climatology in the init's directory, GOCART_CASES):
    # the convection_permitting runs keep the init's nwfa and nifa, then the restart phase from the 12:10 checkpoint
    # to 24:00, as RGCPTHA (ci/rgtha/README.md).
    "RGCPTHAG": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGXT: RG with config_dt = 588 s and a forecast of 24:10:24 with history at its start and end (ci/rgxt/README.md):
    # the first radiation step after one day (86436 s) is at a time whose minutes are not exact, where MPAS's
    # xtime_s (the seconds since the start modulo one day, mpas_atm_core.F:1027-1029) matters.
    "RGXT": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # The single scheme changes with convection_permitting (ci/rgcpsc/README.md): RGCP24 (RG's package with
    # CP_NAMELIST, the tables phase, steps 0-10 and the 24 h forecast with history every 3 h) with one scheme option
    # added to &physics after config_physics_suite, then the restart phase to 24:00, as RGCPTHA. RGCPKF: Kain-Fritsch,
    # RGCPTDK: the original Tiedtke, RGCPNTK: the New Tiedtke convection in place of Grell-Freitas (OPTION_CASES);
    # RGCPNMP: Noah-MP in place of Noah; RGCPCFT: the Thompson cloud fraction in place of cld_fraction; RGCPCAM: the
    # CAM longwave and shortwave radiation in place of RRTMG (CAM_CASES), with RGCAM's restart at 12:00.
    **{case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc")
       for case in ("RGCPKF", "RGCPTDK", "RGCPNTK", "RGCPNMP", "RGCPCFT", "RGCPCAM")},
    # The PBL / surface-layer pairs not run by a suite (ci/rgpbl/README.md): RGCPYSU and RGCPYSO are RGCP24 with the
    # YSU PBL and an MM5 surface layer (mpas_atmphys_control.F:300-307 refuses YSU with any other one): RGCPYSU the
    # revised one (sf_monin_obukhov_rev), RGCPYSO the original one (sf_monin_obukhov); RGMYNN is RG24 (mesoscale_reference)
    # with the MYNN PBL, which takes the MYNN surface layer whatever config_sfclayer_scheme says (:298-299). Each with
    # steps 0-10, the 24 h forecast and the restart phase from the 12:10 checkpoint to 24:00 (OPTION_CASES).
    **{case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc") for case in ("RGCPYSU", "RGCPYSO", "RGMYNN")},
    # RGCPSST, RGCPOV and RGCPOFF: RGSST, RGOV and RGOFF with config_physics_suite = 'convection_permitting' (CP_NAMELIST)
    # and the tables phase; RGCPOFF leaves out config_ysu_pblmix, which only YSU reads (mpas_atmphys_driver_pbl.F:
    # 382-393), so it switches off the convection, the GWDO and the cloud fraction and the two albedo options
    # (ci/rgcpsst/README.md, ci/rgcpov/README.md, ci/rgcpoff/README.md). The same phases and restart runs as theirs.
    "RGCPSST": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    "RGCPOV": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    "RGCPOFF": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGLY: MPAS's clock in a leap year (ci/rgly/README.md): RG's package and mesh started at 2024-02-28_18:00:00 from
    # RG's analysis staged under that time (as RGDT's), a 24 h forecast that ends by config_stop_time
    # (config_run_duration = 'none') across February 29, then a restart phase whose start time is read from the
    # forecast's restart_timestamp file (config_start_time = 'file') from 2024-02-29_06:10:00 into March 1
    # (CLOCK_CASES, RESTART_CASES). No steps phase.
    "RGLY": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGSND: MPAS's soundings (mpas_soundings.F) on RG24's package (RG's mesh, init and namelists, the 24 h forecast
    # with history every 3 h and one restart one step after 12 h), with config_sounding_interval = '01:00:00' and the
    # stations of ci/rgsnd/sounding_locations.txt in the forecast's run directory (SOUNDING_CASES, ci/rgsnd/README.md).
    # No steps phase (RG24 has it).
    "RGSND": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCPSND: RGSND with config_physics_suite = 'convection_permitting' (CP_NAMELIST), as RGCP24 is to RG24: the
    # tables phase, the init and the 24 h forecast with RGSND's interval and stations (ci/rgsnd/sounding_locations.txt).
    # No steps phase (RGCP24 has it).
    "RGCPSND": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGKFSND: RGSND's soundings with a single scheme change, RGKF's package (RGSST's generated namelist and streams
    # with config_convection_scheme = 'cu_kain_fritsch') for its 24 h forecast, with RGSND's interval and stations
    # (ci/rgsnd/sounding_locations.txt, ci/rgkfsnd/README.md). No steps phase (RGKF has it) and no restart phase.
    "RGKFSND": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGOML: MPAS's 1-d ocean mixed layer (config_oml1d = true, OML_CASES; ci/rgoml/README.md) on RG24's package (RG's
    # mesh, init and namelists, the 24 h forecast with history every 3 h and one restart one step after 12 h), with
    # its steps phase, then the restart phase from that 12:10 checkpoint to 24:00, as RGR24 is to RG24, so the mixed
    # layer's state (t_oml, h_oml, hu_oml, hv_oml and the initial fields) goes through the restart file.
    "RGOML": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGCAM: the CAM longwave and shortwave radiation (config_radt_lw_scheme = 'cam_lw', config_radt_sw_scheme =
    # 'cam_sw', CAM_CASES; ci/rgcam/README.md) on RG24's package (RG's mesh, init and namelists, radiation every 30 min,
    # the 24 h forecast with history every 3 h), with its steps phase, the restart written at 12:00 and 24:00
    # (FORECAST_RESTART_SECONDS) and the restart phase from the 12:00 checkpoint to 24:00.
    "RGCAM": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGIAU: MPAS's incremental analysis update (config_IAU_option = 'on', IAU_CASES; ci/rgiau/README.md) on RG's package
    # (RG's mesh, init and namelists) with the default 6 h window: a fifth phase, iau, runs init_atmosphere on the GFS
    # analysis of 06 UTC, and the increment file is a fixed fraction of the difference of the two initial states
    # (make_increments). Steps 0-10, a 12 h forecast with history every 3 h and the restart every 3:10 (the first one
    # inside the window, FORECAST_RESTART_SECONDS), and the restart phase from the 03:10 checkpoint to 12:00.
    "RGIAU": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # RGUGWP and RGNGW: the NOAA-GSL unified gravity wave drag (config_gwdo_scheme = 'bl_ugwp_gwdo', UGWP_CASES;
    # ci/rgugwp/README.md) on RG24's package (RG's mesh, init and namelists, the 24 h forecast with history every 3 h and
    # one restart one step after 12 h), with steps 0-10 and the restart phase from the 12:10 checkpoint to 24:00. The
    # init (init_atmosphere case 7 with config_native_gwd_gsl_static = true) also computes the orographic statistics
    # from NCAR's topo_ugwp data set and writes x1.10242.ugwp_oro_data.nc, which every model run reads. RGUGWP: the
    # orographic drag only; RGNGW: with the non-stationary drag (config_ngw_scheme = true, NCAR's ugwp_limb_tau.nc) and
    # the diag_ugwp stream (config_ugwp_diags = true).
    "RGUGWP": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    "RGNGW": (7, "x1.10242_static.tar.gz", "x1.10242.static.nc"),
    # Single-option cases (OPTION_CASES; ci/rgovl/README.md, ci/rgmpg/README.md): RG24's package (RG's mesh, init and
    # namelists, history every 3 h, one restart one step after the midpoint) with one physics option of
    # namelist.atmosphere changed, each a case of its own because a run takes one value. The cloud overlap of the
    # RRTMG longwave and shortwave McICA subcolumns: RGOVLN 'none', RGOVLR 'random', RGOVLM 'maximum', RGOVLE
    # 'exponential', RGOVLX 'exponential_random', and the two exponential overlaps with the latitude-varying
    # decorrelation length (RGOVLEL, RGOVLXL): steps 0-10 and a 6 h forecast (the overlap has no state). RGMPT:
    # config_microphysics_top = 15000. and RGNMIC: config_n_microp = 3, steps 0-10 and a 6 h forecast. RGGRN:
    # config_greeness_update = '05:00:00', a 30 h forecast (the update at 25:00 reads the next day's monthly
    # interpolation) and the restart phase from its 15:10 checkpoint to 30:00 (the alarm anchored at the restart time).
    **{case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc")
       for case in ("RGOVLN", "RGOVLR", "RGOVLM", "RGOVLE", "RGOVLX", "RGOVLEL", "RGOVLXL", "RGMPT", "RGNMIC",
                    "RGGRN")},
    # MYNN option cases (MYNN_CASES; ci/rgmy/README.md): RGCP24's package (RG's mesh, init and namelists with
    # CP_NAMELIST, the tables phase) with config_mynn_* options of the MYNN PBL scheme changed, steps 0-10 and a 6 h
    # forecast; RGMYT also with the restart phase from its 03:10 checkpoint to 06:00.
    **{case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc")
       for case in ("RGMYL", "RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYD", "RGMYT")},
    # Noah-MP option cases (NOAHMP_CASES; ci/rgnm/README.md): RGNMP's package (RG's mesh and init, RGSST's generated
    # namelist and streams with config_lsm_scheme = 'sf_noahmp', 24 h, the restart every 12 h) with config_noahmp_iopt_*
    # values changed, several options per case where their code is independent, and RGNMP's restart phase from 12:00
    # to 24:00.
    **{case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc")
       for case in ("RGNMA", "RGNMB", "RGNMC", "RGNMD", "RGNME", "RGNMF", "RGNMG", "RGNMH")},
    # RGURB: Noah-MP with config_urban_physics = true (ci/rgurb/README.md). RGNMP's change on RGDEF's package (MPAS's
    # generated default namelist and streams on x1.40962, RG120's init), because x1.10242 has no urban cell (MODIS
    # category 13) and x1.40962 has six; 24 h, the restart every 12 h and a restart phase from 12:00 to 24:00.
    "RGURB": (7, "x1.40962_static.tar.gz", "x1.40962.static.nc"),
    # The single schemes switched off (OPTION_CASES; ci/rgoffsw/README.md): one scheme option set to 'off' on RG24's
    # package (mesoscale_reference: RGXLW the longwave radiation, RGXSW the shortwave radiation, RGXPBL the PBL, RGXMP
    # the microphysics, RGXLSM the land surface) or on RGCP24's (convection_permitting with the tables phase: the same
    # five as RGCPXLW ... RGCPXLSM, and RGCPXSFC the surface layer, which physics_namelist_check sets back to 'sf_mynn'
    # with bl_mynn, mpas_atmphys_control.F:280-282). Steps 0-10 and a 6 h forecast with history every 3 h. The
    # surface layer 'off' with mesoscale_reference has no case: MPAS stops (YSU needs an MM5 surface layer, :283-288).
    # RGMY2: config_mynn_closure = 2.0 on RGCP24's package (MYNN_CASES), as RGMYL's 3.0.
    **{case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc")
       for case in ("RGXLW", "RGXSW", "RGXPBL", "RGXMP", "RGXLSM", "RGCPXLW", "RGCPXSW", "RGCPXPBL", "RGCPXMP", "RGCPXLSM", "RGCPXSFC", "RGMY2")},
}
# Multi-rank cases: (the one-rank case whose package, init and run directories they reproduce, the number of MPI ranks
# of its atmosphere_model runs). Only the model phases (steps, forecast, restart) run on that many ranks; the init (init_atmosphere)
# stays on one rank, so its file is the one-rank case's, and every difference to the one-rank reference comes from the
# model runs. MPAS reads the partition config_block_decomp_file_prefix + N (mpas_block_decomp.F:107-250; the package
# namelists name it): for MW, JW and SC NCAR's own file from the case archive (graph.info.part.N); x1.10242_static.tar.gz
# has none, so RG's is made in prepare by rg_partition. The package keeps it, the run directories link it.
PARALLEL_CASES = {"MWP2": ("MW", 2), "MWP4": ("MW", 4), "JWP2": ("JW", 2), "JWP4": ("JW", 4),
                  "SCP2": ("SC", 2), "SCP4": ("SC", 4), "RGP2": ("RG", 2), "RGP4": ("RG", 4),
                  "RGR24P2": ("RGR24", 2), "RGR24P4": ("RGR24", 4), "RGCPP4": ("RGCP", 4),
                  # RGCPR (RGCP24's 24 h forecast and the convection_permitting restart from its 12:10 checkpoint),
                  # RGL and RGLR (the limited-area mesh: its partition is rg_partition's sectors of rgl.static.nc's
                  # cells), and the single changes RGCAM, RGOML, RGIAU and RGSND, each with every model run on 4 ranks
                  "RGCPRP4": ("RGCPR", 4), "RGLP4": ("RGL", 4), "RGLRP4": ("RGLR", 4), "RGCAMP4": ("RGCAM", 4),
                  "RGOMLP4": ("RGOML", 4), "RGIAUP4": ("RGIAU", 4), "RGSNDP4": ("RGSND", 4),
                  # the single scheme changes of mesoscale_reference (RGKF, RGNMP, RGCFT, RGSFC, RGTDK, RGTHA),
                  # config_microp_re (RGRE, RGCPRE and its restart RGCPRRE), the override sets (RGSST with its sfc phase
                  # on one rank, RGOV, RGOFF and their convection_permitting variants) and the soundings with
                  # convection_permitting (RGCPSND), each with every model run on 4 ranks
                  **{f"{base}P4": (base, 4) for base in ("RGKF", "RGNMP", "RGCFT", "RGSFC", "RGTDK", "RGTHA", "RGTHAG", "RGRE",
                                                          "RGCPRE", "RGCPRRE", "RGSST", "RGOV", "RGOFF", "RGCPSST",
                                                          "RGCPOV", "RGCPOFF", "RGCPSND")}}
CASES.update({case: CASES[base] for case, (base, _) in PARALLEL_CASES.items()})
# RGSTR, RGSTRP4: RGNMP's (RGNMPP4's) configuration with the output forms of streams.atmosphere (ci/rgstr/README.md):
# prepare_streams turns the base case's trial into the phases init, streams and restart
STREAMS_CASES = {"RGSTR": "RGNMP", "RGSTRP4": "RGNMPP4"}
STREAMS_PHASE = "streams"
STREAMS_STEPS = 24  # of each run; the checkpoint at half of them
# RGNMOA ... RGNMOH, RGNMOU: Noah-MP's output_noahmp in an output stream with RGNMA ... RGNMH's options and with
# RGURB's urban land use (ci/rgnmo/README.md), the same two phases
STREAMS_CASES.update({f"RGNMO{x}": f"RGNM{x}" for x in "ABCDEFGH"})
STREAMS_CASES["RGNMOU"] = "RGURB"
# RGPOC, RGPOT, RGPOR: the physics pools' fields outside the default streams with CAM's radiation, the aerosol-aware Thompson
# scheme and config_microp_re (ci/rgpo/README.md); RGPOC without the restart phase
STREAMS_CASES.update({"RGPOC": "RGCAM", "RGPOT": "RGCPTHA", "RGPOR": "RGRE"})
CASES.update({case: CASES[base] for case, base in STREAMS_CASES.items()})
RG_CASES = ("RG", "RG24", "RGR", "RGR24", "RGCP", "RGCP24", "RGCPR", "RG60", "RG60L", "RGVR", "RGVRL", "RG120", "RG120L", "RGV48", "RGV48L",
            "RGDEF", "RGDT", "RGL", "RGLR", "RGSST", "RGCP120", "RGOV", "RGOFF", "RGKF", "RGNMP",
            "RGCFT", "RGSFC", "RGTDK", "RGTHA", "RGTHAG", "RGRE", "RGCPRE", "RGCPRRE", "RGCPTHA", "RGCPTHAG", "RGXT",
            "RGCPSST", "RGCPOV", "RGCPOFF", "RGCPL", "RGCPLR", "RGLY", "RGSND", "RGCPSND", "RGKFSND", "RGOML", "RGCAM",
            "RGIAU", "RGUGWP", "RGNGW", "RGOVLN", "RGOVLR", "RGOVLM", "RGOVLE", "RGOVLX", "RGOVLEL", "RGOVLXL",
            "RGMPT", "RGNMIC", "RGGRN", "RGMYL", "RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYD", "RGMYT") + ("RGNMA", "RGNMB", "RGNMC", "RGNMD", "RGNME", "RGNMF", "RGNMG", "RGNMH") + ("RGURB",) + (
            "RGCPKF", "RGCPTDK", "RGCPNTK", "RGCPNMP", "RGCPCFT", "RGCPCAM") + ("RGCPYSU", "RGCPYSO", "RGMYNN") + (
            "RGXLW", "RGXSW", "RGXPBL", "RGXMP", "RGXLSM", "RGCPXLW", "RGCPXSW", "RGCPXPBL", "RGCPXMP", "RGCPXLSM", "RGCPXSFC", "RGMY2")
CP_CASES = ("RGCP", "RGCP24", "RGCPR", "RGCP120", "RGCPRE", "RGCPRRE", "RGCPTHA", "RGCPTHAG", "RGCPSST", "RGCPOV", "RGCPOFF", "RGCPSND", "RGCPL",
            "RGCPLR", "RGMYL", "RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYD", "RGMYT") + (
            "RGCPKF", "RGCPTDK", "RGCPNTK", "RGCPNMP", "RGCPCFT", "RGCPCAM") + ("RGCPYSU", "RGCPYSO") + (
            "RGCPXLW", "RGCPXSW", "RGCPXPBL", "RGCPXMP", "RGCPXLSM", "RGCPXSFC", "RGMY2")
# Cases whose microphysics is Thompson's and so run the tables phase: the convection_permitting cases and RGTHA
# (mesoscale_reference with config_microp_scheme = 'mp_thompson_aerosols').
THOMPSON_CASES = CP_CASES + ("RGTHA", "RGTHAG")
STATIC_CASES = ("RGVR", "RGVRL", "RGV48", "RGV48L")
# Long cases: (forecast seconds, history interval seconds); one restart one step after the midpoint.
LONG_CASES = {
    "RG24": (86400, 3 * 3600),
    "RGR24": (86400, 3 * 3600),
    "RGCP24": (86400, 3 * 3600),
    "RGCPR": (86400, 3 * 3600),
    "RGCP120": (86400, 3 * 3600),
    "RG60L": (3 * 3600, 3 * 3600),
    "RGVRL": (3 * 3600, 3 * 3600),
    "RG120L": (48 * 3600, 3 * 3600),
    "RGV48L": (12 * 3600, 3 * 3600),
    "RGDEF": (86400, 6 * 3600),
    "RGDT": (6 * 3600, 6 * 3600),
    "RGL": (86400, 6 * 3600),
    "RGLR": (86400, 6 * 3600),
    "RGCPL": (86400, 6 * 3600),
    "RGCPLR": (86400, 6 * 3600),
    "RGSST": (2 * 86400, 6 * 3600),
    "RGOV": (86400, 6 * 3600),
    "RGOFF": (86400, 6 * 3600),
    "RGKF": (86400, 6 * 3600),
    "RGNMP": (86400, 6 * 3600),
    "RGCFT": (86400, 6 * 3600),
    "RGSFC": (86400, 6 * 3600),
    "RGTDK": (86400, 6 * 3600),
    "RGTHA": (86400, 6 * 3600),
    "RGTHAG": (86400, 6 * 3600),
    "RGRE": (86400, 6 * 3600),
    "RGCPRE": (86400, 3 * 3600),
    "RGLY": (86400, 3 * 3600),
    "RGSND": (86400, 3 * 3600),
    "RGCPSND": (86400, 3 * 3600),
    "RGKFSND": (86400, 6 * 3600),
    "RGOML": (86400, 3 * 3600),
    "RGCAM": (86400, 3 * 3600),
    "RGIAU": (43200, 3 * 3600),
    "RGCPRRE": (86400, 3 * 3600),
    "RGCPTHA": (86400, 3 * 3600),
    "RGCPTHAG": (86400, 3 * 3600),
    # RGXT: 148 steps of 588 s, history at the start and the end (ci/rgxt/README.md)
    "RGXT": (87024, 87024),
    **{case: (86400, 3 * 3600) for case in ("RGCPKF", "RGCPTDK", "RGCPNTK", "RGCPNMP", "RGCPCFT", "RGCPCAM")},
    **{case: (86400, 3 * 3600) for case in ("RGCPYSU", "RGCPYSO", "RGMYNN")},
    "RGUGWP": (86400, 3 * 3600),
    "RGNGW": (86400, 3 * 3600),
    **{case: (6 * 3600, 3 * 3600) for case in ("RGOVLN", "RGOVLR", "RGOVLM", "RGOVLE", "RGOVLX", "RGOVLEL", "RGOVLXL",
                                                "RGMPT", "RGNMIC")},
    "RGGRN": (30 * 3600, 3 * 3600),
    **{case: (6 * 3600, 3 * 3600) for case in ("RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYD", "RGMYT")},
    # RGMYL: a 2 h forecast with hourly history (MPAS's own 6 h forecast with closure 3.0 stops near 03:00)
    "RGMYL": (2 * 3600, 3600),
    "RGCPSST": (2 * 86400, 6 * 3600),
    "RGCPOV": (86400, 6 * 3600),
    "RGCPOFF": (86400, 6 * 3600),
    **{case: (86400, 6 * 3600) for case in ("RGNMA", "RGNMB", "RGNMC", "RGNMD", "RGNME", "RGNMF", "RGNMG", "RGNMH")},
    "RGURB": (86400, 6 * 3600),
    **{case: (6 * 3600, 3 * 3600) for case in ("RGXLW", "RGXSW", "RGXPBL", "RGXMP", "RGXLSM", "RGCPXLW", "RGCPXSW", "RGCPXPBL", "RGCPXMP", "RGCPXLSM", "RGCPXSFC", "RGMY2")},
}
# Cases whose forecast runs the package's streams.atmosphere unchanged (the generated defaults): no stream interval
# is set, and the restart is the package's own (RGDEF: output_interval 1_00:00:00, written at the end of the 24 h;
# RGSST: at 24:00 and at the end of its 48 h).
DEFAULT_STREAM_CASES = ("RGDEF", "RGL", "RGLR", "RGSST", "RGOV", "RGOFF", "RGKF", "RGNMP", "RGCFT", "RGSFC", "RGTDK",
                        "RGTHA", "RGTHAG", "RGRE", "RGCPSST", "RGCPOV", "RGCPOFF", "RGCPL", "RGCPLR", "RGKFSND") + ("RGNMA", "RGNMB", "RGNMC", "RGNMD", "RGNME", "RGNMF", "RGNMG", "RGNMH") + ("RGURB",)
# Long cases on the 163842-cell meshes run no 10-step bisection phase (their short case has it), so that the two
# trials' forecasts fit in one runner job.
NO_STEPS_CASES = ("RG60L", "RGVRL", "RGV48L", "RGR", "RGR24", "RGCPR", "RGCPRRE", "RGLR", "RGCPLR", "RGLY",
                  "RGSND", "RGCPSND", "RGKFSND")
# Restart cases: (restart run seconds, output interval seconds of its history and diagnostics streams, seconds of its
# checkpoint after the restart, or None for one step after the midpoint). The restart phase starts at the forecast's
# checkpoint. MPAS anchors every output alarm and the physics alarms at the clock's
# start time, which on a restart is the checkpoint (xml_stream_parser.c:1291-1296 reference_time 'initial_time';
# mpas_atmphys_manager.F:466-650), and does not write history or diagnostics at that time (mpas_atm_core.F:669-673).
# RGR restarts at 01:10 and writes every 50 min, so its first history is at 02:00, a time of the forecast's own
# history; its checkpoint is one step after the midpoint, as in the forecast (02:10).
# RGR24 restarts at 12:10 and runs to 24:00 (11 h 50 min, 71 steps: 71 is prime, so no interval longer than one step
# both divides the run and ends at 24:00). Its history and diagnostics write every 3 h after the restart (15:10, 18:10,
# 21:10), none a time of the forecast's history, and its checkpoint is written at the end, 24:00, so the final state
# is in the reference; continuity.txt compares that checkpoint with the forecast's 24:00 history.
# RGCPR restarts RGCP24's forecast at 12:10 and runs to 24:00 exactly as RGR24 does RG24's; RGCPRRE does the same
# with RGCPRE's forecast.
# RGSST restarts from its first checkpoint, 24:00 (the generated daily restart), and runs to 48:00 with history and
# diagnostics every 3 h after it (27:00 ... 48:00; the forecast's history at 30:00, 36:00, 42:00 and 48:00 is compared
# in continuity.txt) and its checkpoint at the end. On the restart MPAS anchors the 'surface' stream's input alarm and
# the physics SST-update alarm at the restart time too.
# RGOV and RGOFF restart from their 12:00 checkpoint (the package's restart every 12 h) and run to 24:00 with history
# and diagnostics every 3 h and the checkpoint at the end. RGOV's alarms of 20 min (SW radiation), 30 min (convection)
# and 1 h (LW radiation) keep their phase at 12:00; its 50-min bucket alarm does not (43200 s is not a multiple of
# 3000 s), so its restart run need not continue the forecast bit for bit (continuity.txt records it).
# RGLR restarts RGL's forecast from its 09:00 checkpoint (the package's restart every 9 h) and runs to 24:00 with
# history and diagnostics every 3 h and the checkpoint at the end. The lbc_in stream's input alarm and file names are
# anchored at the stream's reference time (mpas_stream_manager.F:6254-6280 stream_mgr_add_alarm_c and
# mpas_adjust_alarm_to_reference_time; mpas_build_stream_filename :4136-4199), by default the clock's start, the
# restart time: lbc.2026-10-12_09.00.00.nc does not exist, and mpas_atm_update_bdy_tend's first read at 09:00 would
# fail (mpas_atm_boundaries.F:144-151). So the restart phase of every limited-area case sets the lbc_in stream's reference_time
# to the forecast's start (prepare_one), and `check_boundaries` looks for the files each run will read: the first read is the 06:00 file, then the 12:00 one, every 6 h after it.
# RGCPLR restarts RGCPL's forecast exactly as RGLR does RGL's.
# RGLY restarts its forecast from the 06:10 checkpoint (one step after the midpoint of 2024-02-28_18:00 to
# 2024-02-29_18:00) and runs 21 h to 2024-03-01_03:10 (126 steps) with history and diagnostics every 3 h after it
# (09:10 ... 03:10, the last one on March 1) and one checkpoint at 2024-02-29_18:00, a time of the forecast's history,
# which continuity.txt compares; the run goes on past it, as a checkpoint at the end could not be (no 3 h history time
# of the forecast lies in March).
RESTART_CASES = {"RGR": (6000, 3000, None), "RGR24": (42600, 3 * 3600, 42600), "RGCPR": (42600, 3 * 3600, 42600),
                 "RGCPRRE": (42600, 3 * 3600, 42600), "RGOML": (42600, 3 * 3600, 42600),
                 "RGCPTHA": (42600, 3 * 3600, 42600), "RGCPTHAG": (42600, 3 * 3600, 42600),
                 # the single scheme changes with convection_permitting restart as RGCPTHA does; RGCPCAM as RGCAM
                 **{case: (42600, 3 * 3600, 42600) for case in ("RGCPKF", "RGCPTDK", "RGCPNTK", "RGCPNMP", "RGCPCFT")},
                 "RGCPCAM": (43200, 3 * 3600, 43200),
                 # the PBL / surface-layer pairs restart as RGCPTHA does
                 **{case: (42600, 3 * 3600, 42600) for case in ("RGCPYSU", "RGCPYSO", "RGMYNN")},
                 "RGSST": (86400, 3 * 3600, 86400),
                 "RGOV": (43200, 3 * 3600, 43200), "RGOFF": (43200, 3 * 3600, 43200),
                 "RGKF": (43200, 3 * 3600, 43200), "RGNMP": (43200, 3 * 3600, 43200),
                 "RGCFT": (43200, 3 * 3600, 43200), "RGSFC": (43200, 3 * 3600, 43200),
                 "RGTDK": (43200, 3 * 3600, 43200), "RGTHA": (43200, 3 * 3600, 43200),
                 "RGTHAG": (43200, 3 * 3600, 43200),
                 "RGRE": (43200, 3 * 3600, 43200),
                 "RGLR": (54000, 3 * 3600, 54000), "RGCPLR": (54000, 3 * 3600, 54000),
                 "RGCPSST": (86400, 3 * 3600, 86400),
                 "RGCPOV": (43200, 3 * 3600, 43200), "RGCPOFF": (43200, 3 * 3600, 43200),
                 "RGLY": (75600, 3 * 3600, 42600),
                 "RGCAM": (43200, 3 * 3600, 43200),
                 "RGIAU": (31800, 3 * 3600, 31800),
                 "RGUGWP": (42600, 3 * 3600, 42600), "RGNGW": (42600, 3 * 3600, 42600),
                 "RGGRN": (53400, 3 * 3600, 53400),
                 # RGMYT restarts from its 03:10 checkpoint and runs to 06:00 (17 steps, a prime number: history,
                 # diagnostics and the checkpoint at the end, 06:00, a time of the forecast's history)
                 "RGMYT": (10200, 10200, 10200),
                 # the Noah-MP option cases restart as RGNMP does
                 **{case: (43200, 3 * 3600, 43200) for case in ("RGNMA", "RGNMB", "RGNMC", "RGNMD", "RGNME", "RGNMF", "RGNMG", "RGNMH")},
                 "RGURB": (43200, 3 * 3600, 43200)}
RESTART_PHASE = "restart"
# One-rank atmosphere_model on a 163842-cell mesh needs more than a standard runner's 16 GB of memory (rg60-001
# attempt, run 46066643405: killed at 15.25 GB resident, before the first step), so ci/host.sh adds a swap file of this
# many GiB on the runner disk for these cases. Swap changes where pages live, not a computed value.
SWAP_GIB = {case: 40 for case in ("RG60", "RG60L", "RGVR", "RGVRL")}
# The GWDO stage holds the global 30-arc-second terrain and land use in memory: the static phase on x5.30210 reached
# 14195472 KiB resident (run 46076927558) on a 16 GB runner, so RGV48 gets swap too.
SWAP_GIB.update({case: 16 for case in ("RGV48", "RGV48L")})
# Each real-data case's ci/ package directory and the graph file kept from its mesh archive.
RG_PACKAGES = {case: ("rg", "x1.10242.graph.info") for case in ("RG", "RG24", "RGR", "RGR24", "RGCP", "RGCP24", "RGCPR",
                                                                 "RGSND", "RGCPSND", "RGOML", "RGCAM", "RGIAU",
                                                                 "RGUGWP", "RGNGW",
                                                                 "RGOVLN", "RGOVLR", "RGOVLM", "RGOVLE", "RGOVLX",
                                                                 "RGOVLEL", "RGOVLXL", "RGMPT", "RGNMIC", "RGGRN",
                                                                 "RGMYL", "RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYD", "RGMYT",
                                                                 "RGCPTHA", "RGCPKF", "RGCPTDK", "RGCPNTK",
                                                                 "RGCPNMP", "RGCPCFT", "RGCPCAM",
                                                                 "RGCPYSU", "RGCPYSO", "RGMYNN",
                                                                 "RGXLW", "RGXSW", "RGXPBL", "RGXMP", "RGXLSM", "RGCPXLW", "RGCPXSW", "RGCPXPBL", "RGCPXMP", "RGCPXLSM", "RGCPXSFC", "RGMY2")}
RG_PACKAGES.update({case: ("rg60", "x1.163842.graph.info") for case in ("RG60", "RG60L")})
RG_PACKAGES.update({case: ("rgvr", "x4.163842.graph.info") for case in ("RGVR", "RGVRL")})
RG_PACKAGES.update({case: ("rg120", "x1.40962.graph.info") for case in ("RG120", "RG120L", "RGCP120")})
RG_PACKAGES.update({case: ("rgv48", "x5.30210.graph.info") for case in ("RGV48", "RGV48L")})
RG_PACKAGES.update({"RGDEF": ("rgdef", "x1.40962.graph.info"), "RGDT": ("rgdt", "x1.40962.graph.info")})
RG_PACKAGES.update({"RGL": ("rgl", "rgl.graph.info"), "RGLR": ("rglr", "rgl.graph.info")})
RG_PACKAGES.update({"RGCPL": ("rgl", "rgl.graph.info"), "RGCPLR": ("rglr", "rgl.graph.info")})  # with CP_NAMELIST
RG_PACKAGES.update({"RGSST": ("rgsst", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGOV": ("rgov", "x1.10242.graph.info"), "RGOFF": ("rgoff", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGKF": ("rgkf", "x1.10242.graph.info"), "RGKFSND": ("rgkf", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGNMP": ("rgnmp", "x1.10242.graph.info")})
RG_PACKAGES.update({case: ("rgnmp", "x1.10242.graph.info") for case in ("RGNMA", "RGNMB", "RGNMC", "RGNMD", "RGNME", "RGNMF", "RGNMG", "RGNMH")})  # with NOAHMP_CASES
RG_PACKAGES.update({"RGURB": ("rgurb", "x1.40962.graph.info")})
RG_PACKAGES.update({"RGCFT": ("rgcft", "x1.10242.graph.info"), "RGSFC": ("rgsfc", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGTDK": ("rgtdk", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGTHA": ("rgtha", "x1.10242.graph.info"), "RGTHAG": ("rgtha", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGCPTHAG": ("rg", "x1.10242.graph.info"), "RGXT": ("rgxt", "x1.10242.graph.info")})
RG_PACKAGES.update({"RGRE": ("rgre", "x1.10242.graph.info"), "RGCPRE": ("rgcpre", "x1.10242.graph.info"),
                    "RGCPRRE": ("rgcpre", "x1.10242.graph.info")})
RG_PACKAGES.update({case: (case.lower(), "x1.10242.graph.info") for case in ("RGCPSST", "RGCPOV", "RGCPOFF", "RGLY")})
# Limited-area cases: the first-guess files of the lbc phase, as (release-safe name in `inputs`, the name
# init_atmosphere case 9 reads: config_met_prefix and the time), every config_fg_interval seconds from the start time
# to config_stop_time of namelist.init_atmosphere.lbc. The 00 UTC file is RG's analysis (RG_MET); the others are the
# 6, 12, 18 and 24 h forecasts of the same GFS cycle (2026-10-12 00 UTC), from the same WPS 4.6.0 ungrib run.
LBC_CASES = {"RGL": (21600, (("rg-gfs-20261012T00.wps", "FILE:2026-10-12_00"),
                             ("rg-gfs-20261012T06.wps", "FILE:2026-10-12_06"),
                             ("rg-gfs-20261012T12.wps", "FILE:2026-10-12_12"),
                             ("rg-gfs-20261012T18.wps", "FILE:2026-10-12_18"),
                             ("rg-gfs-20261013T00.wps", "FILE:2026-10-13_00")))}
for _case in ("RGLR", "RGCPL", "RGCPLR"):
    LBC_CASES[_case] = LBC_CASES["RGL"]  # RGL's first guess and lbc phase
LBC_PHASE = "lbc"
LBC_SUFFIX = ".lbc"  # namelist.init_atmosphere.lbc and streams.init_atmosphere.lbc
# SST-update cases: the surface files of the sfc phase, as (release-safe name in `inputs`, the name init_atmosphere
# case 8 reads: config_sfc_prefix 'SST' and the time), every config_fg_interval seconds from the start time to
# config_stop_time of namelist.init_atmosphere.sfc. They are WPS 4.6.0 ungrib output of the GFS 2026-10-12 00 UTC cycle
# (f000 to f048) with Vtable.GFS reduced to its SEAICE, LANDSEA and SKINTEMP lines, the fields case 8 reads
# (mpas_init_atm_surface.F:170-270); their records are byte for byte those of the full ungrib files (ci/rgsst/README.md).
SFC_CASES = {"RGSST": (21600, tuple((f"rgsst-gfs-sfc-{d:%Y%m%dT%H}.wps", f"SST:{d:%Y-%m-%d_%H}")
                                    for d in (datetime(2026, 10, 12) + timedelta(hours=6 * n) for n in range(9))))}
SFC_CASES["RGCPSST"] = SFC_CASES["RGSST"]  # RGSST's surface files and sfc phase
SFC_PHASE = "sfc"
SFC_SUFFIX = ".sfc"  # namelist.init_atmosphere.sfc and streams.init_atmosphere.sfc
# The WPS geographic data sets the static stage reads (mpas_init_atm_static.F, mpas_init_atm_gwd.F, for the default
# config_*_data options): each tarball holds one top-level directory of that name, extracted under GEOG_DIR, which
# namelist.init_atmosphere.static names as config_geog_data_path.
GEOG_DATASETS = ("topo_gmted2010_30s", "modis_landuse_20class_30s", "soiltype_top_30s", "soiltemp_1deg",
                 "greenfrac_fpar_modis", "albedo_modis", "maxsnowalb_modis", "soilgrids", "landuse_30s")
GEOG_DIR = Path("/work/geog")
STATIC_SUFFIX = ".static"  # namelist.init_atmosphere.static and streams.init_atmosphere.static
# The namelist.atmosphere options the convection_permitting cases change in RG's package.
CP_NAMELIST = {"config_physics_suite": "'convection_permitting'"}
# The look-up tables that thompson_init reads with status='OLD' (module_mp_thompson.F:862-965) and build_tables
# writes in its working directory (src/core_atmosphere/utils/atmphys_build_tables_thompson.F:40-110).
THOMPSON_TABLES = ("MP_THOMPSON_QRacrQG_DATA.DBL", "MP_THOMPSON_QRacrQS_DATA.DBL",
                   "MP_THOMPSON_freezeH2O_DATA.DBL", "MP_THOMPSON_QIautQS_DATA.DBL")
TABLES_LOG = "build_tables.log"
# RG's first-guess file: the release-safe name in `inputs`, and the name init_atmosphere reads (config_met_prefix
# 'FILE' and config_start_time).
RG_MET = ("rg-gfs-20261012T00.wps", "FILE:2026-10-12_00")
# RGDT starts at 09 UTC: its init (config_start_time 2026-10-12_09:00:00) reads FILE:2026-10-12_09, which is RG's
# 00 UTC analysis staged under that name. init_atmosphere opens the file by the start time's name and does not
# compare the hdate inside it (mpas_init_atm_cases.F:3462, mpas_init_atm_read_met.F:119-130), so the initial state is
# RG120's fields valid at 09 UTC: a configuration test of the start time (solar geometry, julian day, alarms), not a
# meteorological analysis.
RG_MET_NAMES = {"RGDT": "FILE:2026-10-12_09"}
# RGLY starts at 2024-02-28_18:00:00: its init reads RG's analysis staged as FILE:2024-02-28_18, the same configuration
# test as RGDT's, in a leap year (ci/rgly/README.md).
RG_MET_NAMES["RGLY"] = "FILE:2024-02-28_18"
# Cases that run MPAS's clock options other than a start time and a duration (mpas_atm_core.F:298-363
# atm_simulation_clock_init): the forecast sets config_run_duration = 'none' and config_stop_time to its end, so the
# clock is created with the stop time; the restart phase sets config_start_time = 'file', so the start time is read
# from the run directory's restart_timestamp file (a copy of the forecast's, made just before the phase runs:
# before_phase), and both config_run_duration and the consistent config_stop_time (the clock takes the duration and
# compares the two, :341-350).
CLOCK_CASES = ("RGLY",)
# Sounding cases: (config_sounding_interval, the station names of ci/<case>/sounding_locations.txt in file order).
# soundings_setup reads sounding_locations.txt from the run directory (mpas_soundings.F:120-205); the file is copied
# into each model run's directory (not linked: the release keeps it with the outputs). soundings_compute writes one
# file per station each time its alarm rings, from the start (:253-325), named
# trim(name)//'.'//YYYYMMDDhhmm//'.snd' (:275).
SOUNDING_CASES = {"RGSND": ("'01:00:00'", ("BOULDER", "EDGE", "VERTEX", "NPOLE", "SPOLE", "NEW YORK", "SYDNEY",
                                           "ANCHORAGE_", "RIO", "LONDON", "EQUATOR"))}
SOUNDING_CASES["RGCPSND"] = SOUNDING_CASES["RGSND"]  # RGSND's interval and stations
SOUNDING_CASES["RGKFSND"] = SOUNDING_CASES["RGSND"]
# the ci/ directory of each sounding case's sounding_locations.txt
SOUNDING_DIRS = {"RGSND": "rgsnd", "RGCPSND": "rgsnd", "RGKFSND": "rgsnd"}
SOUNDING_LOCATIONS = "sounding_locations.txt"
# Ocean mixed layer cases: config_oml1d = true added to &physics after config_physics_suite (the generated namelist
# leaves it out: in_defaults="false", Registry.xml:2533); config_oml_hml0 (30 m), config_oml_gamma (0.14 K/m) and
# config_oml_relaxation_time (864000 s) keep their Registry defaults (Registry.xml:2538-2551). With
# config_oml_hml0 > 0 the init sets the mixed-layer depth to it and reads no h_oml_initial
# (mpas_atmphys_init.F:347-361).
OML_CASES = ("RGOML",)
# CAM radiation cases: the options added to &physics after config_physics_suite (the generated namelist leaves the
# radiation schemes out: the suite selects them, mpas_atmphys_control.F:127-151, and an option set in the namelist
# overrides the suite's choice). With both CAM schemes physics_init calls camradinit, which reads CAM_ABS_DATA.DBL
# and CAM_AEROPT_DATA.DBL from the run directory (mpas_atmphys_camrad_init.F:346, 614): the build's tables, linked
# into every run directory as the other tables. config_camrad_abs_update keeps its Registry default ('06:00:00').
CAM_CASES = {"RGCAM": (("config_radt_lw_scheme", "'cam_lw'"), ("config_radt_sw_scheme", "'cam_sw'"))}
CAM_CASES["RGCPCAM"] = CAM_CASES["RGCAM"]  # with CP_NAMELIST (ci/rgcpsc/README.md)
# Cases whose forecast writes the restart every this many seconds instead of one checkpoint one step after the
# midpoint: RGCAM's restart at 12:00 (and 24:00) keeps the phase of the CAM alarms (absorptivity update every 6 h from
# the start, radiation every 30 min), so its restart phase recomputes the CAM absorptivities at 12:00, as the forecast
# does.
FORECAST_RESTART_SECONDS = {"RGCAM": 43200, "RGCPCAM": 43200}
# IAU cases (incremental analysis update, mpas_atm_iau.F): config_IAU_option = 'on' with the Registry default window
# config_IAU_window_length_s = 21600 (6 h, 36 steps of 600 s). The 'iau' input stream (packages="iau", input_interval
# "initial_only", filename_interval "none") is read in atm_core_init, after the initial state, with whence NEAREST
# (mpas_atm_core.F:222-233): its file name is the template expanded at the clock's current time, the start time
# (mpas_stream_manager.F:3688-3695), and on a restart the restart time, where its one-time alarm (the clock's start)
# rings again. Its fields are the increments u_amb, rho_amb, theta_amb and qv_amb ... qg_amb (Registry.xml:3972-4009,
# var_struct tend_iau) and xtime. The increments: the iau phase runs init_atmosphere case 7 with RG's namelist at
# the time of `analysis` (its first-guess file, from RGL's 6-hourly GFS files), and make_increments writes
# `scale` times the difference of that initial state and the trial's own init (later minus earlier) as one record at
# the start time. Every model run links the file under the name it reads (the restart run under the restart time).
# RGIAU's forecast writes its restart every 3:10 (03:10, 06:20, 09:30): the restart phase starts at 03:10, inside
# the window, where MPAS's step counter starts again at 1 (mpas_atm_core.F:753), so it applies the increments for
# another 36 steps (03:10-09:10).
IAU_CASES = {"RGIAU": {"analysis": ("rg-gfs-20261012T06.wps", "FILE:2026-10-12_06"), "scale": 0.25}}
FORECAST_RESTART_SECONDS["RGIAU"] = 11400
IAU_PHASE = "iau"
IAU_FIELDS = (("u_amb", "u", "nEdges"), ("rho_amb", "rho", "nCells"), ("theta_amb", "theta", "nCells"),
              ("qv_amb", "qv", "nCells"), ("qc_amb", "qc", "nCells"), ("qr_amb", "qr", "nCells"),
              ("qi_amb", "qi", "nCells"), ("qs_amb", "qs", "nCells"), ("qg_amb", "qg", "nCells"))


# LES cases: the namelist.atmosphere options added to SC's package, each on a new line after config_horiz_mixing
# (the package sets none of them; Registry.xml:144-187 and 249-257 of the atmosphere core). config_les_model selects
# the model (mpas_atm_dissipation_models.F:57-78); the 'les' package (Registry.xml:485-487) adds the tke scalar
# (array_group turbulence, after the moist group) to the scalars of the model runs. The init file of case 5 already
# holds tke (core_init_atmosphere/Registry.xml:1174), zero everywhere. SCTKE: config_les_surface = 'specified' takes
# the heat and moisture fluxes and the drag coefficient below (DM:914-917, 1525-1544), and config_mix_scalars = true
# mixes every scalar, tke included (DM:1334-1409, 1559-1593).
# UGWP cases: the namelist.atmosphere options added to &physics after config_physics_suite (the generated namelist
# leaves them out: in_defaults="false", Registry.xml:2376-2394). With 'bl_ugwp_gwdo' the package ugwp_orog_stream reads
# the stream ugwp_oro_data_in once (mpas_atm_core_interface.F:224-236, mpas_atmphys_init.F:454-457), the file the init's
# ugwp_oro_data stream writes (both named x1.10242.ugwp_oro_data.nc in RG's streams); with config_ngw_scheme = true the
# stream ugwp_ngw_in reads ugwp_limb_tau.nc (:458-472), and with config_ugwp_diags = true the diag_ugwp stream writes
# every 6 h (RG's streams.atmosphere, as generated). config_knob_ugwp_tauamp keeps its default 0.13e-3.
# The init writes the orographic statistics with config_native_gwd_gsl_static = true (mpas_init_atm_cases.F:234-245,
# package gwd_gsl_stage_out) from the topo_ugwp_2.5m and topo_ugwp_30s data sets under config_geog_data_path
# (mpas_gsl_oro_data_lg_scale.F:145, mpas_gsl_oro_data_sm_scale.F:141): NCAR's topo_ugwp.tar.gz, extracted under
# GEOG_DIR. The other init stages are RG's, so the init file is RG's.
UGWP_CASES = {
    "RGUGWP": (("config_gwdo_scheme", "'bl_ugwp_gwdo'"),),
    "RGNGW": (("config_gwdo_scheme", "'bl_ugwp_gwdo'"), ("config_ngw_scheme", "true"), ("config_ugwp_diags", "true")),
}
UGWP_TOPO = ("topo_ugwp.tar.gz", ("topo_ugwp_2.5m", "topo_ugwp_30s"))
UGWP_NGW_FILE = "ugwp_limb_tau.nc"
UGWP_ORO_FIELDS = tuple(f"{name}{scale}" for scale in ("ls", "ss")
                        for name in ("var2d", "con", "oa1", "oa2", "oa3", "oa4", "ol1", "ol2", "ol3", "ol4"))

# Single-option cases: the options added to &physics after config_physics_suite (the generated namelist leaves them
# out: in_defaults="false", Registry.xml:2306-2314, 2341-2344, 2416-2423), each case one value (CASES above).
# config_radt_cld_overlap and config_radt_cld_dcorrlen are read by the RRTMG drivers on every call
# (mpas_atmphys_driver_radiation_lw.F:850-861, mpas_atmphys_driver_radiation_sw.F:904-915); config_microphysics_top
# sets mp_top_level in physics_init (mpas_atmphys_init.F:275-284); config_n_microp is read nowhere in MPAS 8.4.2
# (n_microp is set from the scheme, mpas_atmphys_manager.F:686-694); config_greeness_update is the interval of the
# alarm that interpolates the monthly greenness fraction and background albedo to the current day
# (mpas_atmphys_manager.F:231-236, 549-555), anchored at the clock's start.
OPTION_CASES = {
    "RGOVLN": (("config_radt_cld_overlap", "'none'"),),
    "RGOVLR": (("config_radt_cld_overlap", "'random'"),),
    "RGOVLM": (("config_radt_cld_overlap", "'maximum'"),),
    "RGOVLE": (("config_radt_cld_overlap", "'exponential'"),),
    "RGOVLX": (("config_radt_cld_overlap", "'exponential_random'"),),
    "RGOVLEL": (("config_radt_cld_overlap", "'exponential'"), ("config_radt_cld_dcorrlen", "'latitude_varying'")),
    "RGOVLXL": (("config_radt_cld_overlap", "'exponential_random'"), ("config_radt_cld_dcorrlen", "'latitude_varying'")),
    "RGMPT": (("config_microphysics_top", "15000.0"),),
    "RGNMIC": (("config_n_microp", "3"),),
    "RGGRN": (("config_greeness_update", "'05:00:00'"),),
    # RGCPTHA (RGCP24's package with CP_NAMELIST): RGTHA's microphysics in place of the suite's Thompson scheme
    "RGCPTHA": (("config_microp_scheme", "'mp_thompson_aerosols'"),),
    "RGCPTHAG": (("config_microp_scheme", "'mp_thompson_aerosols'"),),
    # the single scheme changes of mesoscale_reference (RGKF, RGTDK, RGNMP, RGCFT) and the suite's New Tiedtke, each
    # in place of convection_permitting's own scheme (RGCP24's package with CP_NAMELIST; ci/rgcpsc/README.md)
    "RGCPKF": (("config_convection_scheme", "'cu_kain_fritsch'"),),
    "RGCPTDK": (("config_convection_scheme", "'cu_tiedtke'"),),
    "RGCPNTK": (("config_convection_scheme", "'cu_ntiedtke'"),),
    "RGCPNMP": (("config_lsm_scheme", "'sf_noahmp'"),),
    "RGCPCFT": (("config_radt_cld_scheme", "'cld_fraction_thompson'"),),
    # the PBL / surface-layer pairs (ci/rgpbl/README.md): RGCPYSU and RGCPYSO with CP_NAMELIST, RGMYNN on RG24's package
    "RGCPYSU": (("config_pbl_scheme", "'bl_ysu'"), ("config_sfclayer_scheme", "'sf_monin_obukhov_rev'")),
    "RGCPYSO": (("config_pbl_scheme", "'bl_ysu'"), ("config_sfclayer_scheme", "'sf_monin_obukhov'")),
    "RGMYNN": (("config_pbl_scheme", "'bl_mynn'"),),
    # the single schemes switched off (ci/rgoffsw/README.md): RGX* with mesoscale_reference, RGCPX* with CP_NAMELIST
    **{case: ((key, "'off'"),) for prefix in ("RGX", "RGCPX") for case, key in (
        (prefix + "LW", "config_radt_lw_scheme"), (prefix + "SW", "config_radt_sw_scheme"),
        (prefix + "PBL", "config_pbl_scheme"), (prefix + "MP", "config_microp_scheme"),
        (prefix + "LSM", "config_lsm_scheme"))},
    "RGCPXSFC": (("config_sfclayer_scheme", "'off'"),),
}

# MYNN option cases: the config_mynn_* values of MPAS's MYNN PBL scheme (mpas_atmphys_driver_pbl.F:854-871,
# physics_wrf/module_bl_mynn.F:309-337, physics_mmm/bl_mynn.F90 and bl_mynn_subroutines.F90), several per case where
# their code is independent (ci/rgmy/README.md). RGMYL: the level-3 closure (prognostic tsq, qsq, cov) alone, with a
# 2 h forecast: MPAS's own 6 h forecast with it (and the TKE budget) stopped near 03:00 (run 46811315016, the same
# failure as RGMYA's). RGMYP: the original partial-condensation cloud PDF, no scale awareness, no dissipative heating, no mixing
# of the number concentrations. RGMYM: the original mixing length and the Kansas stability functions (these three
# were one case, whose forecast MPAS itself did not survive: run 46809292760, SIGSEGV in sf_mynn after
# MPAS_to_phys found pressure(1) < pressure(2) near 3 h). RGMYB: the Nakanishi-Niino cloud
# PDF, the BouLac mixing length, the top-down cloud-radiation TKE source, the mass-flux transport of momentum and
# TKE, the EDMF output, total-water mixing, the TKE budget. RGMYC: no EDMF, no mixing of the cloud species. RGMYD:
# the EDMF downdrafts alone (DDMF_JPL's cloud-top branch starts condensation_edmf from an uninitialized first guess,
# QCn, so whether it runs is recorded by its print lines in the model log). RGMYT: config_mynn_tkeadvect = true (the
# TKE taken from qke_adv every call), with a restart.
MYNN_CASES = {
    "RGMYL": (("config_mynn_closure", "3.0"),),
    "RGMYP": (("config_mynn_cloudpdf", "0"), ("config_mynn_scaleaware", "0"), ("config_mynn_dheat_opt", "0"),
              ("config_mynn_mixscalars", "0")),
    "RGMYM": (("config_mynn_mixlength", "0"), ("config_mynn_stfunc", "0")),
    "RGMYB": (("config_mynn_cloudpdf", "1"), ("config_mynn_mixlength", "1"), ("config_mynn_topdown", "1"),
              ("config_mynn_edmf_mom", "1"), ("config_mynn_edmf_tke", "1"), ("config_mynn_edmf_output", "1"),
              ("config_mynn_mixqt", "1"), ("config_mynn_tkebudget", "1")),
    "RGMYC": (("config_mynn_edmf", "0"), ("config_mynn_mixclouds", "0")),
    "RGMYD": (("config_mynn_edmf_dd", "1"),),
    "RGMYT": (("config_mynn_tkeadvect", "true"),),
    # RGMY2: closure 2.0, which bl_mynn_subroutines.F90 compares only with 2.5 and 3.0 (ci/rgoffsw/README.md)
    "RGMY2": (("config_mynn_closure", "2.0"),),
}
# The MYNN fields of diag_physics (Registry.xml:2785-2884) the MYNN cases add to the history stream: the restart
# fields and the TKE budget (dqke, qwt, qshear, qbuoy, qdiss), which no default stream writes.
MYNN_HISTORY_FIELDS = ("qke", "qke_adv", "tsq", "qsq", "cov", "el_pbl", "sh3d", "sm3d", "cldfrac_bl", "qc_bl",
                       "qi_bl", "edmf_a", "edmf_w", "edmf_qt", "edmf_qc", "edmf_thl", "edmf_ent", "sub_thl", "sub_qv",
                       "det_thl", "det_qv", "dqke", "qwt", "qshear", "qbuoy", "qdiss")


# Noah-MP option cases: the config_noahmp_iopt_* values of &physics_lsm_noahmp that MPAS v8.4.2 runs, set in RGNMP's
# package (whose namelist writes all 23 at their Registry defaults: dveg 4, crs 1, btr 1, runsrf 3, runsub 3, sfc 1,
# frz 1, inf 1, rad 3, alb 1, snf 1, tksno 1, tbot 2, stc 1, gla 1, rsf 4, soil 1, pedo 1, crop 0, irr 0, irrm 0,
# infdv 1, tdrn 0). Each case changes many options at once: their code paths are independent (ci/rgnm/README.md), and
# the eight values of dveg other than 4 need eight runs, which carry every other value. Left at the default:
# runsrf 8 and infdv (dynamic VIC reads an unset local, RunoffSurfaceDynamicVicMod.F90), runsub 5 (MMF groundwater:
# NoahmpGroundwaterInitMain is never called in MPAS), soil 4, crop, irr, irrm and tdrn (MPAS stops,
# mpas_atmphys_lsm_noahmpinit.F:208-212) and pedo (read only with soil 3).
NOAHMP_KEYS = ("dveg", "crs", "btr", "runsrf", "runsub", "sfc", "frz", "inf", "rad", "alb", "snf", "tksno", "tbot",
               "stc", "gla", "rsf", "soil")
NOAHMP_CASES = {case: tuple((f"config_noahmp_iopt_{key}", str(value)) for key, value in zip(NOAHMP_KEYS, values))
                for case, values in {
    #         dveg crs btr runsrf runsub sfc frz inf rad alb snf tksno tbot stc gla rsf soil
    "RGNMA": (1, 2, 2, 1, 1, 2, 2, 2, 1, 2, 2, 2, 1, 2, 2, 1, 2),
    "RGNMB": (2, 1, 3, 2, 2, 1, 1, 1, 2, 1, 3, 3, 2, 3, 1, 2, 3),
    "RGNMC": (3, 2, 1, 4, 4, 2, 2, 1, 3, 2, 4, 4, 1, 1, 2, 3, 1),
    "RGNMD": (5, 1, 2, 5, 3, 1, 1, 2, 1, 1, 5, 5, 2, 2, 1, 4, 2),
    "RGNME": (6, 2, 3, 6, 6, 1, 2, 1, 2, 2, 2, 2, 1, 3, 2, 1, 3),
    "RGNMF": (7, 1, 1, 7, 7, 2, 1, 2, 1, 1, 3, 3, 2, 1, 1, 2, 1),
    "RGNMG": (8, 2, 2, 3, 8, 1, 2, 2, 2, 2, 4, 4, 1, 2, 2, 3, 2),
    "RGNMH": (9, 1, 3, 1, 1, 2, 1, 1, 1, 1, 5, 5, 2, 3, 1, 1, 3),
}.items()}


LES_CASES = {
    "SCLES": (("config_les_model", "'3d_smagorinsky'"),),
    "SCTKE": (("config_les_model", "'prognostic_1.5_order'"), ("config_les_surface", "'specified'"),
              ("config_surface_heat_flux", "0.1"), ("config_surface_moisture_flux", "0.0001"),
              ("config_surface_drag_coefficient", "0.0013"), ("config_mix_scalars", "true")),
}
SUPERCELL_CASES = ("SC",) + tuple(LES_CASES)


# GOCART cases: NCAR's monthly GOCART aerosol climatology (the MPAS-Atmosphere download page's
# QNWFA_QNIFA_SIGMA_MONTHLY.dat, a WPS intermediate file) sits in the init's run directory, so init_atmosphere case 7
# turns on the package mp_thompson_aers_in (mpas_init_atm_core_interface.F:229-231) and init_atm_thompson_aerosols
# interpolates it to the start date and the MPAS levels (mpas_init_atm_thompson_aerosols.F:34-80): the init file holds
# nwfa and nifa (Registry.xml:602, 1167-1173). The model runs keep them (init_thompson_aerosols_forMPAS,
# mpas_atmphys_init_microphysics.F:169-230, "climatological GOCART data"). The model runs do not read the file.
GOCART_CASES = ("RGTHAG", "RGCPTHAG")
GOCART_FILE = "QNWFA_QNIFA_SIGMA_MONTHLY.dat"
PROFILE_LOG = {"nwfa": "--- initialize nwfa using an exponential distribution of CCN as a function of height.",
               "nifa": "--- initialize nifa using an exponential distribution of IN as a function of height."}
GOCART_LOG = ("--- initialize nwfa using the climatological GOCART data.",
              "--- initialize nifa using the climatological GOCART data.")


# Year-end cases (ci/rgye/README.md): the physics across December 31 -> January 1, where MPAS's date code takes the
# branches no October or February case reaches (the monthly climatologies' December-January interpolation, the ozone
# and CAM climatologies' year wrap and leap day, the landuse season of a December start, Noah-MP's phenology months and
# year length, the deep-soil temperature's end of year, the surface update file across the year). RG's mesh and its
# analysis staged as FILE:2024-12-30_00 (as RGLY's): 2024 is a leap year, so December 31 is day 366 and January 1 2025
# day 1 of a common year. RGYE (mesoscale_reference), RGCPYE (convection_permitting, CP_NAMELIST), RGCPNMPYE (RGCPYE with
# Noah-MP, RGCPNMP's change) and RGCAMYE (RGYE with the CAM radiation, RGCAM's change) run steps 0-10 and a 49 h
# forecast with history every 7 h: its last steps are on January 1 (the greenness alarm at 48:00, 2025-01-01_00:00),
# and the restart written at 42:00 (2024-12-31_18:00, a multiple of the CAM absorptivity interval) starts the restart
# phase to 49:00 across the year end (history, diagnostics and the checkpoint at its end, the forecast's last history
# time). RGSSTYE: RGSST's package (generated namelist and streams, the SST, diurnal SST and deep-soil updates) with
# config_dt = 595 s, 2_00:15:40 (292 steps) and history every 73 steps (12:03:55): the step at 2024-12-31_23:55:50
# lies within dt/2 of the end of December 31, where physics_update_deepsoiltemp takes its end-of-year branch
# (mpas_atmphys_update_surface.F:554-561) with two days accumulated; the sfc phase writes the surface file from RGSST's
# nine 6-hourly GFS surface files staged under 2024-12-30_00 .. 2025-01-01_00; the restart one step after the midpoint
# (2024-12-31_00:17:45) and the restart phase to the end (145 steps, history and diagnostics every 29 steps, the
# checkpoint at the end) cross the end of the year again from the checkpoint's accumulators. RGOVLELYE: RGOVLEL's options
# (the exponential overlap with the latitude-varying decorrelation length) from RG's analysis staged as
# FILE:2025-01-01_00, steps 0-10 and a 6 h forecast: the radiation's day of year 1 (juldat <= 181,
# module_ra_rrtmg_lw.F:2229-2233, module_ra_rrtmg_sw.F:1534-1538), which RGOVLEL's October start (day 285) does not take.
YE_CASES = ("RGYE", "RGCPYE", "RGCPNMPYE", "RGCAMYE")
CASES.update({case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc")
              for case in YE_CASES + ("RGSSTYE", "RGOVLELYE")})
RG_CASES += YE_CASES + ("RGSSTYE", "RGOVLELYE")
CP_CASES += ("RGCPYE", "RGCPNMPYE")
THOMPSON_CASES += ("RGCPYE", "RGCPNMPYE")
LONG_CASES.update({case: (49 * 3600, 7 * 3600) for case in YE_CASES})
LONG_CASES.update({"RGSSTYE": (292 * 595, 73 * 595), "RGOVLELYE": (6 * 3600, 3 * 3600)})
FORECAST_RESTART_SECONDS.update({case: 42 * 3600 for case in YE_CASES})
RESTART_CASES.update({case: (7 * 3600, 7 * 3600, 7 * 3600) for case in YE_CASES})
RESTART_CASES["RGSSTYE"] = (145 * 595, 29 * 595, 145 * 595)
RG_PACKAGES.update({case: ("rgye", "x1.10242.graph.info") for case in YE_CASES})
RG_PACKAGES.update({"RGSSTYE": ("rgsstye", "x1.10242.graph.info"), "RGOVLELYE": ("rgovlelye", "x1.10242.graph.info")})
RG_MET_NAMES.update({case: "FILE:2024-12-30_00" for case in YE_CASES + ("RGSSTYE",)})
RG_MET_NAMES["RGOVLELYE"] = "FILE:2025-01-01_00"
SFC_CASES["RGSSTYE"] = (21600, tuple((release, f"SST:{datetime(2024, 12, 30) + timedelta(hours=6 * n):%Y-%m-%d_%H}")
                                     for n, (release, _) in enumerate(SFC_CASES["RGSST"][1])))
CAM_CASES["RGCAMYE"] = CAM_CASES["RGCAM"]
OPTION_CASES["RGCPNMPYE"] = OPTION_CASES["RGCPNMP"]
OPTION_CASES["RGOVLELYE"] = OPTION_CASES["RGOVLEL"]

# The physics cadences one at a time (ci/rgcd/README.md): RGOV's package (RG's mesh and init, RGSST's generated namelist
# and streams, 24 h, the restart every 12 h) with only some of RGOV's eight changes kept, each case one part of RGOV's
# set at RGOV's values; every other option of the set is RGSST's generated value: config_radtlw_interval,
# config_radtsw_interval '00:30:00' and config_bucket_update 'none' set back, config_conv_interval,
# config_pbl_interval and the three bucket sizes left out (their Registry defaults 'none', 'none', 100.0, 100.0,
# 1.0e9, in_defaults="false"). RGCDLW: the LW interval '01:00:00'; RGCDSW: the SW interval '00:20:00'; RGCDRAD: both;
# RGCDCU: config_conv_interval '00:30:00'; RGCDPBL: config_pbl_interval '00:24:00'; RGCDBK: config_bucket_update
# '00:50:00' with the Registry bucket sizes; RGCDBS: config_bucket_update '00:50:00' with RGOV's sizes (2.0, 2.0, 5.0e6).
# RGCPCD*: the same with config_physics_suite = 'convection_permitting' (CP_NAMELIST) and the tables phase. Steps
# 0-10, the 24 h forecast with the package's streams and the restart phase from 12:00 to 24:00, as RGOV and RGCPOV.
CADENCE_SET = ("config_radtlw_interval", "config_radtsw_interval", "config_bucket_update", "config_conv_interval",
               "config_pbl_interval", "config_bucket_rainc", "config_bucket_rainnc", "config_bucket_radt")
# the generated value of each option of the set that RGSST's namelist writes (the others are left out)
CADENCE_GENERATED = {"config_radtlw_interval": "'00:30:00'", "config_radtsw_interval": "'00:30:00'",
                     "config_bucket_update": "'none'"}
CADENCE_KEPT = {
    "LW": ("config_radtlw_interval",),
    "SW": ("config_radtsw_interval",),
    "RAD": ("config_radtlw_interval", "config_radtsw_interval"),
    "CU": ("config_conv_interval",),
    "PBL": ("config_pbl_interval",),
    "BK": ("config_bucket_update",),
    "BS": ("config_bucket_update", "config_bucket_rainc", "config_bucket_rainnc", "config_bucket_radt"),
}
CADENCE_CASES = {prefix + "CD" + part: kept for prefix in ("RG", "RGCP") for part, kept in CADENCE_KEPT.items()}
CADENCE_CP = tuple(case for case in CADENCE_CASES if case.startswith("RGCPCD"))
CASES.update({case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc") for case in CADENCE_CASES})
RG_CASES += tuple(CADENCE_CASES)
CP_CASES += CADENCE_CP
THOMPSON_CASES += CADENCE_CP
LONG_CASES.update({case: (86400, 6 * 3600) for case in CADENCE_CASES})
DEFAULT_STREAM_CASES += tuple(CADENCE_CASES)
RESTART_CASES.update({case: (43200, 3 * 3600, 43200) for case in CADENCE_CASES})
RG_PACKAGES.update({case: ("rgov", "x1.10242.graph.info") for case in CADENCE_CASES})

# RGSST's surface updates one part at a time (ci/rgsu/README.md): RGSST's package (RG's mesh and init, RGSST's
# generated namelist and streams, 48 h, the restart every day, the restart phase from 24:00 to 48:00) with only some of
# its three updates on: S config_sst_update, D config_sstdiurn_update, T config_deepsoiltemp_update; the others are
# set back to their generated value false. Without config_sst_update the 'surface' stream is set back to its generated
# input_interval "none" (MPAS reads the stream at its own input alarm whatever config_sst_update is,
# mpas_atm_core.F:785-812) and the case has no sfc phase. RGSUS, RGSUD, RGSUT, RGSUSD, RGSUST, RGSUDT; RGCPSU*: the
# same with config_physics_suite = 'convection_permitting' (CP_NAMELIST) and the tables phase.
SURFACE_SET = {"S": "config_sst_update", "D": "config_sstdiurn_update", "T": "config_deepsoiltemp_update"}
SURFACE_PARTS = ("S", "D", "T", "SD", "ST", "DT")
SURFACE_CASES = {prefix + "SU" + part: tuple(SURFACE_SET[x] for x in part)
                 for prefix in ("RG", "RGCP") for part in SURFACE_PARTS}
SURFACE_CP = tuple(case for case in SURFACE_CASES if case.startswith("RGCPSU"))
SURFACE_INPUT = ('input_interval="6:00:00"', 'input_interval="none"')  # the 'surface' stream's, RGSST's and generated
CASES.update({case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc") for case in SURFACE_CASES})
RG_CASES += tuple(SURFACE_CASES)
CP_CASES += SURFACE_CP
THOMPSON_CASES += SURFACE_CP
LONG_CASES.update({case: LONG_CASES["RGSST"] for case in SURFACE_CASES})
DEFAULT_STREAM_CASES += tuple(SURFACE_CASES)
RESTART_CASES.update({case: RESTART_CASES["RGSST"] for case in SURFACE_CASES})
RG_PACKAGES.update({case: RG_PACKAGES["RGSST"] for case in SURFACE_CASES})
SFC_CASES.update({case: SFC_CASES["RGSST"] for case, on in SURFACE_CASES.items() if "config_sst_update" in on})


# RGOFF's switches one at a time (ci/rgos/README.md): RGOFF's package (RG's mesh and init, RGSST's generated namelist and
# streams, 24 h, the restart every 12 h) with only one of its six changes kept and the other five lines left out, as
# RGSST's generated namelist leaves them out (the suite's schemes, the Registry defaults true, true and false).
# RGOSCU: config_convection_scheme 'off'; RGOSGW: config_gwdo_scheme 'off'; RGOSCLD: config_radt_cld_scheme 'off'
# (cld_incidence for the radiation, mpas_atmphys_control.F:279-289); RGOSALB: config_sfc_albedo false; RGOSSNO:
# config_sfc_snowalbedo false; RGOSYSU: config_ysu_pblmix true. RGCPOS*: the same five (no YSU) on RGCPOFF's package
# (convection_permitting, the tables phase). Steps 0-10, the 24 h forecast with the package's streams and the restart
# phase from 12:00 to 24:00, as RGOFF and RGCPOFF.
SWITCH_SET = {"CU": "config_convection_scheme", "GW": "config_gwdo_scheme", "CLD": "config_radt_cld_scheme",
              "ALB": "config_sfc_albedo", "SNO": "config_sfc_snowalbedo", "YSU": "config_ysu_pblmix"}
SWITCH_CASES = {"RGOS" + part: key for part, key in SWITCH_SET.items()}
SWITCH_CASES.update({"RGCPOS" + part: key for part, key in SWITCH_SET.items() if part != "YSU"})
SWITCH_CP = tuple(case for case in SWITCH_CASES if case.startswith("RGCPOS"))
CASES.update({case: (7, "x1.10242_static.tar.gz", "x1.10242.static.nc") for case in SWITCH_CASES})
RG_CASES += tuple(SWITCH_CASES)
CP_CASES += SWITCH_CP
THOMPSON_CASES += SWITCH_CP
LONG_CASES.update({case: LONG_CASES["RGOFF"] for case in SWITCH_CASES})
DEFAULT_STREAM_CASES += tuple(SWITCH_CASES)
RESTART_CASES.update({case: RESTART_CASES["RGOFF"] for case in SWITCH_CASES})
RG_PACKAGES.update({case: RG_PACKAGES["RGCPOFF" if case in SWITCH_CP else "RGOFF"] for case in SWITCH_CASES})

# The partition file in a directory (ci/rgpd/README.md): config_block_decomp_file_prefix with a relative path, which
# MPAS opens in its run directory (mpas_block_decomp.F:109-128: prefix + N as the file name). RGPD is RG24's steps 0-10
# and 24 h forecast and RGR24's restart from the 12:10 checkpoint, RGCPPD the same of RGCP24 and RGCPR
# (convection_permitting, the tables phase), with only that option changed. One rank reads no partition, so only the
# multi-rank cases RGPDP2, RGPDP4 and RGCPPDP4 are references: rg_partition's file in package/partitions/, linked in
# partitions/ of each model run directory; no run directory holds a file of the bare name.
PARTITION_DIR = "partitions"
PARTITION_DIR_CASES = {"RGPD": "RGR24", "RGCPPD": "RGCPR"}
CASES.update({case: CASES[base] for case, base in PARTITION_DIR_CASES.items()})
RG_CASES += tuple(PARTITION_DIR_CASES)
CP_CASES += ("RGCPPD",)
THOMPSON_CASES += ("RGCPPD",)
LONG_CASES.update({case: LONG_CASES[base] for case, base in PARTITION_DIR_CASES.items()})
RESTART_CASES.update({case: RESTART_CASES[base] for case, base in PARTITION_DIR_CASES.items()})
RG_PACKAGES.update({case: RG_PACKAGES[base] for case, base in PARTITION_DIR_CASES.items()})
PARALLEL_CASES.update({"RGPDP2": ("RGPD", 2), "RGPDP4": ("RGPD", 4), "RGCPPDP4": ("RGCPPD", 4)})
# RGPDAP2 is RGPDP2 with an absolute path there, /var/tmp/mpas_rgpda_<flavour>/, a link to package/partitions/ made before each model run; no run
# directory holds the file under any name (not run yet)
ABSOLUTE_PARTITION = ("RGPDAP2",)
# RGUSRP3's configuration (ci/rgsio), no reference itself: RGR24 on three equal blocks (rg_partition)
PARALLEL_CASES["RGR24P3"] = ("RGR24", 3)
CASES["RGR24P3"] = CASES["RGR24"]
PARALLEL_CASES.update({case: ("RGPD", 2) for case in ABSOLUTE_PARTITION})
CASES.update({case: CASES[PARALLEL_CASES[case][0]] for case in ("RGPDP2", "RGPDP4", "RGCPPDP4", *ABSOLUTE_PARTITION)})

# The variable-resolution mesh x5.30210 with the restart, the other suite and several ranks (ci/rgv48/README.md): RGV48R is
# RGV48's package (mesoscale_reference), RGCPV48 the same with config_physics_suite = 'convection_permitting' (CP_NAMELIST)
# and the tables phase. Both: the static phase, steps 0-10, a 6 h forecast (90 steps of 240 s) with history every 3 h and
# one restart one step after 3 h, and the restart phase from the 03:04 checkpoint to 06:00 (44 steps) with history and
# diagnostics every 44 min (the last at 06:00, a time of the forecast's history) and the checkpoint at the end.
# RGV48RP2, RGV48RP4, RGCPV48P2 and RGCPV48P4: every model run on 2 or 4 ranks (rg_partition's longitude sectors, whose
# first cut, longitude 0, goes through the middle of the refinement).
VR48_CASES = ("RGV48R", "RGCPV48")
CASES.update({case: CASES["RGV48"] for case in VR48_CASES})
RG_CASES += VR48_CASES
CP_CASES += ("RGCPV48",)
THOMPSON_CASES += ("RGCPV48",)
STATIC_CASES += VR48_CASES
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in VR48_CASES})
RESTART_CASES.update({case: (44 * 240, 11 * 240, 44 * 240) for case in VR48_CASES})
RG_PACKAGES.update({case: RG_PACKAGES["RGV48"] for case in VR48_CASES})
# RGV48RP8 and RGCPV48P8: 8 ranks with NCAR's own METIS partition from the mesh archive (x5.30210.graph.info.part.8:
# 3762 to 3781 cells, every remainder by 4).
VR48_PARALLEL = {f"{case}P{ranks}": (case, ranks) for case in VR48_CASES for ranks in (2, 4, 8)}
ARCHIVE_PARTITIONS = tuple(f"{case}P8" for case in VR48_CASES)
PARALLEL_CASES.update(VR48_PARALLEL)
CASES.update({case: CASES["RGV48"] for case in VR48_PARALLEL})
SWAP_GIB.update({case: SWAP_GIB["RGV48"] for case in VR48_CASES + tuple(VR48_PARALLEL)})

# Any number of ranks (ci/rgpn/README.md). RGN and RGCPN are RG24's and RGCP24's packages (RGCPN with its tables phase)
# with steps 0-10, a 6 h forecast (history and diagnostics every 3 h, one restart one step after 3 h) and the restart
# phase from the 03:10 checkpoint to 06:00 (17 steps: history, diagnostics and the checkpoint at the end, a time of the
# forecast's history). Only their multi-rank cases are references. SIZED_PARTITIONS: the owned cells of each rank, in
# rank order; graph_partition grows blocks of exactly these sizes over the mesh's cell graph.
#   P3, P8          blocks of nearly equal size, with every remainder of the owned count by 4
#   P16             41 .. 4007 owned cells
#   P48, SCP48      one block of every size 1 .. 40 and eight large ones
# SCP16, SCP32, MWP8 and JWP16 read NCAR's own METIS partitions of the case archives; SCP32 is the supercell run of NCAR's tutorial.
RANK_CASES = {"RGN": "RG24", "RGCPN": "RGCP24"}
CASES.update({case: CASES[base] for case, base in RANK_CASES.items()})
RG_CASES += tuple(RANK_CASES)
CP_CASES += ("RGCPN",)
THOMPSON_CASES += ("RGCPN",)
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in RANK_CASES})
RESTART_CASES.update({case: (10200, 10200, 10200) for case in RANK_CASES})
RG_PACKAGES.update({case: RG_PACKAGES[base] for case, base in RANK_CASES.items()})


def every_size(cells):
    """48 blocks for a mesh of `cells` cells: sizes 1 .. 40 and eight that share the rest, large ones on rank 0 and
    between the small ones in rank order."""
    base, extra = divmod(cells - 820, 8)
    sizes = [*range(1, 41), *(base + (k < extra) for k in range(8))]
    return tuple(sizes[(17 * rank + 40) % 48] for rank in range(48))


_P3 = (3415, 3414, 3413)
_P8 = (1300, 1267, 1281, 1275, 1289, 1278, 1290, 1262)
_P16 = (333, 41, 2810, 44, 100, 59, 1501, 43, 64, 4007, 50, 190, 42, 750, 77, 131)
SIZED_PARTITIONS = {
    **{f"{case}P{len(sizes)}": sizes for case in RANK_CASES for sizes in (_P3, _P8, _P16, every_size(10242))},
    "RGCPNP2": (5123, 5119),
    "RGSNDP8": _P8,
    # every configuration with a 4-rank reference (x1.10242, whose blocks of 2560 and 2561 cells leave the remainders 0 and
    # 1) on three blocks with the remainders 3, 2 and 1: the single-precision loops have four lanes
    **{f"{base}P3": _P3 for base in ("RGKF", "RGNMP", "RGCFT", "RGSFC", "RGTDK", "RGTHA", "RGTHAG", "RGRE", "RGCPRE", "RGSST",
                                     "RGOV", "RGOFF", "RGCPSST", "RGCPOV", "RGCPOFF", "RGCAM", "RGOML", "RGIAU")},
    "RGLRP2": (1811, 1810),
    **{case: (700, 5, 43, 1201, 18, 333, 100, 1221) for case in ("RGLP8", "RGLRP8")},
    "MWP100": (16,) * 100,
    "SCP48": every_size(28080),
}
RANK_PARALLEL = {case: (case[:case.rindex("P")], len(sizes)) for case, sizes in SIZED_PARTITIONS.items()}
RANK_PARALLEL.update({"MWP8": ("MW", 8), "SCP16": ("SC", 16), "SCP32": ("SC", 32), "JWP16": ("JW", 16)})
PARALLEL_CASES.update(RANK_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in RANK_PARALLEL.items()})
SWAP_GIB.update({case: 16 for case, (_, ranks) in RANK_PARALLEL.items() if ranks >= 16})

# The dynamics coefficients and step counts (ci/rgdy/README.md): RG's package (RGL's for the limited-area case) with only
# the namelist options below changed; every one of them is a user's tuning option of the dynamics. RGDYA, RGCPDYA and
# RGDYL (also RGDYD, RGDYM) set every real coefficient to a value that is not a short binary fraction; RGDYB takes the
# branches MPAS leaves out at 0 (mpas_atm_time_integration.F:7372, mpas_atm_dissipation_models.F:728, 1073, 1306) and a config_zd above the model
# top; RGDYC one dynamics step per transport step with two acoustic steps, and an epssm transition of no width. Steps
# 0-10, a 6 h forecast with history every 3 h and one checkpoint one step after 3 h, and the restart phase from it to
# 06:00. RGCPDYAP4: RGCPDYA with every model run on 4 ranks.
DYN_CASES = {
    "RGDYA": (("config_smdiv", "0.0875"), ("config_visc4_2dsmag", "0.0435"), ("config_coef_3rd_order", "0.3175"),
              ("config_smagorinsky_coef", "0.1775"), ("config_del4u_div_factor", "7.3"),
              ("config_apvm_upwinding", "0.6175"), ("config_epssm", "0.0775"),
              ("config_zd", "17321.7"), ("config_xnutr", "0.1375"),
              ("config_epssm_minimum", "0.1325"), ("config_epssm_maximum", "0.4325"),
              ("config_epssm_transition_bottom_z", "11234.5"), ("config_epssm_transition_top_z", "23456.7")),
    "RGDYB": (("config_dynamics_split_steps", "2"), ("config_number_of_sub_steps", "6"),
              ("config_smdiv", "0.0"), ("config_visc4_2dsmag", "0.0"), ("config_apvm_upwinding", "0.0"),
              ("config_zd", "35000.0")),
    "RGDYC": (("config_dynamics_split_steps", "1"), ("config_number_of_sub_steps", "2"),
              ("config_smagorinsky_coef", "0.0"), ("config_coef_3rd_order", "1.0"), ("config_xnutr", "0.0"),
              ("config_epssm_transition_bottom_z", "16000.0"), ("config_epssm_transition_top_z", "16000.0")),
    "RGCPDYA": (("config_dynamics_split_steps", "4"), ("config_number_of_sub_steps", "5"),
                ("config_smdiv", "0.1235"), ("config_visc4_2dsmag", "0.0615"), ("config_coef_3rd_order", "0.4125"),
                ("config_smagorinsky_coef", "0.2165"), ("config_del4u_div_factor", "12.7"),
                ("config_apvm_upwinding", "0.3725"), ("config_epssm", "0.1325"),
                ("config_zd", "15432.1"), ("config_xnutr", "0.2825"),
                ("config_epssm_minimum", "0.1775"), ("config_epssm_maximum", "0.6225"),
                ("config_epssm_transition_bottom_z", "8765.4"), ("config_epssm_transition_top_z", "19876.5")),
    "RGDYL": (("config_dynamics_split_steps", "2"), ("config_number_of_sub_steps", "6"),
              ("config_smdiv", "0.1125"), ("config_visc4_2dsmag", "0.0565"), ("config_coef_3rd_order", "0.2875"),
              ("config_smagorinsky_coef", "0.1465"), ("config_del4u_div_factor", "8.9"),
              ("config_apvm_upwinding", "0.4475"), ("config_epssm", "0.0925"),
              ("config_relax_zone_divdamp_coef", "4.7"),
              ("config_zd", "18765.4"), ("config_xnutr", "0.1625"),
              ("config_epssm_minimum", "0.1225"), ("config_epssm_maximum", "0.5425"),
              ("config_epssm_transition_bottom_z", "13579.1"), ("config_epssm_transition_top_z", "24681.3")),
    # step counts above the others', with inexact step lengths: dt 400 s, 400 / 8 / 3 s (400 / 8 = 50 s: a division by 8
    # is always exact); 720 / 7 s and 720 / 7 / 10 s, so the boundary times of the substeps are not whole seconds either
    "RGDYD": (("config_dt", "400.0"), ("config_dynamics_split_steps", "8"), ("config_number_of_sub_steps", "3"),
              ("config_smdiv", "0.0915"), ("config_visc4_2dsmag", "0.0465"), ("config_coef_3rd_order", "0.2715"),
              ("config_smagorinsky_coef", "0.1385"), ("config_del4u_div_factor", "9.1"),
              ("config_apvm_upwinding", "0.5325"), ("config_epssm", "0.0675"),
              ("config_zd", "19283.7"), ("config_xnutr", "0.1775"),
              ("config_epssm_minimum", "0.1175"), ("config_epssm_maximum", "0.4725"),
              ("config_epssm_transition_bottom_z", "12345.6"), ("config_epssm_transition_top_z", "22222.3")),
    "RGDYM": (("config_dynamics_split_steps", "7"), ("config_number_of_sub_steps", "10"),
              ("config_smdiv", "0.1065"), ("config_visc4_2dsmag", "0.0535"), ("config_coef_3rd_order", "0.2635"),
              ("config_smagorinsky_coef", "0.1335"), ("config_del4u_div_factor", "11.3"),
              ("config_apvm_upwinding", "0.4715"), ("config_epssm", "0.1115"),
              ("config_relax_zone_divdamp_coef", "5.3"),
              ("config_zd", "20123.4"), ("config_xnutr", "0.2125"),
              ("config_epssm_minimum", "0.1085"), ("config_epssm_maximum", "0.5175"),
              ("config_epssm_transition_bottom_z", "14567.8"), ("config_epssm_transition_top_z", "26789.1")),
}
# the same coefficients together with hourly radiation (INTERVAL_CASES)
DYN_CASES.update({"RGIVDY": DYN_CASES["RGDYA"], "RGCPIVDY": DYN_CASES["RGCPDYA"]})
# RGDYO: RGDYL with an odd number of acoustic steps, so that rk steps 1 and 2 (n / 2 = 2 steps of dts / 5) read the lateral
# boundaries at times that are no half of the dynamics step
DYN_CASES["RGDYO"] = tuple((key, "5" if key == "config_number_of_sub_steps" else value) for key, value in DYN_CASES["RGDYL"])
CASES.update({case: CASES["RGL" if case in ("RGDYL", "RGDYM", "RGDYO") else "RG"] for case in DYN_CASES})
RG_CASES += tuple(DYN_CASES)
CP_CASES += ("RGCPDYA", "RGCPIVDY")
THOMPSON_CASES += ("RGCPDYA", "RGCPIVDY")
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in DYN_CASES})
RESTART_CASES.update({case: (10200, 10200, 10200) for case in DYN_CASES})  # 03:10 to 06:00, 17 steps of 600 s
RESTART_CASES["RGDYD"] = (10400, 10400, 10400)  # 03:06:40 to 06:00, 26 steps of 400 s
RESTART_CASES.update({case: (10080, 5040, 10080) for case in ("RGDYL", "RGDYM", "RGDYO")})  # 03:12 to 06:00, 14 steps of 720 s
RG_PACKAGES.update({case: RG_PACKAGES["RGL" if case in ("RGDYL", "RGDYM", "RGDYO") else "RG"] for case in DYN_CASES})
LBC_CASES["RGDYL"] = LBC_CASES["RGDYM"] = LBC_CASES["RGDYO"] = (21600, LBC_CASES["RGL"][1][:2])  # the boundaries at 00 and 06 UTC
PARALLEL_CASES["RGCPDYAP4"] = ("RGCPDYA", 4)
CASES["RGCPDYAP4"] = CASES["RGCPDYA"]

# The physics call intervals as users set them (ci/rgiv/README.md): RG's package (RGCPF10's for RGCPIVF) with only the
# namelist options below changed. RG's config_dt is 600 s. No LW radiation step without an SW step (MPAS 8.4.2 stops there,
# ci/rgcd/README.md). Steps 0-10, a 6 h forecast with history every 3 h and one checkpoint after 3 h, inside the
# intervals, and the restart phase from it to 06:00. RGIVBP4: RGIVB with every model run on 4 ranks.
INTERVAL_CASES = {
    # equal radiation intervals that are not a whole number of steps
    "RGIVA": (("config_radtlw_interval", "'00:15:00'"), ("config_radtsw_interval", "'00:15:00'")),
    # dt 400 s: SW every step (interval = dt), LW 9 steps, convection 13.5 steps, buckets 7.5 steps, dt_pbl = 9 dt
    "RGIVB": (("config_dt", "400.0"), ("config_radtlw_interval", "'01:00:00'"),
              ("config_radtsw_interval", "'00:06:40'"), ("config_conv_interval", "'01:30:00'"),
              ("config_pbl_interval", "'01:00:00'"), ("config_bucket_update", "'00:50:00'"),
              ("config_bucket_radt", "1.234e6"), ("config_bucket_rainc", "1.3"), ("config_bucket_rainnc", "0.7")),
    # every interval shorter than the step
    "RGIVC": (("config_radtlw_interval", "'00:05:00'"), ("config_radtsw_interval", "'00:02:30'"),
              ("config_conv_interval", "'00:04:00'"), ("config_pbl_interval", "'00:07:10'"),
              ("config_bucket_update", "'00:03:20'"),
              ("config_bucket_radt", "3.21e5"), ("config_bucket_rainc", "0.37"), ("config_bucket_rainnc", "0.53")),
    # equal radiation intervals of 6 steps, convection 2.5 steps, buckets 3.5 steps
    "RGCPIVA": (("config_radtlw_interval", "'01:00:00'"), ("config_radtsw_interval", "'01:00:00'"),
                ("config_conv_interval", "'00:25:00'"), ("config_pbl_interval", "'01:00:00'"),
                ("config_bucket_update", "'00:35:00'"),
                ("config_bucket_radt", "1.234e6"), ("config_bucket_rainc", "0.37"), ("config_bucket_rainnc", "0.53")),
    # SW 'none' (every step), LW no whole number of steps, the others shorter than the step; two buckets of size 0 (off)
    "RGCPIVB": (("config_radtlw_interval", "'00:17:20'"), ("config_radtsw_interval", "'none'"),
                ("config_conv_interval", "'00:05:00'"), ("config_pbl_interval", "'00:07:10'"),
                ("config_bucket_update", "'01:00:00'"),
                ("config_bucket_radt", "0.0"), ("config_bucket_rainc", "0.0"), ("config_bucket_rainnc", "0.41")),
    # the 10 km regional mesh, dt 60 s: 15 and 5 steps (FINE_CASES has its other settings)
    "RGCPIVF": (("config_radtlw_interval", "'00:15:00'"), ("config_radtsw_interval", "'00:15:00'"),
                ("config_conv_interval", "'00:05:00'")),
}
INTERVAL_RG = tuple(case for case in INTERVAL_CASES if case != "RGCPIVF")
CASES.update({case: CASES["RG"] for case in INTERVAL_RG})
RG_CASES += INTERVAL_RG
CP_CASES += ("RGCPIVA", "RGCPIVB")
THOMPSON_CASES += ("RGCPIVA", "RGCPIVB")
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in INTERVAL_RG})
RESTART_CASES.update({case: (10200, 10200, 10200) for case in INTERVAL_RG})  # 03:10 to 06:00, 17 steps of 600 s
RESTART_CASES["RGIVB"] = (10400, 10400, 10400)  # 03:06:40 to 06:00, 26 steps of 400 s
RG_PACKAGES.update({case: RG_PACKAGES["RG"] for case in INTERVAL_RG})
PARALLEL_CASES["RGIVBP4"] = ("RGIVB", 4)
CASES["RGIVBP4"] = CASES["RGIVB"]
# The hourly radiation of NCAR's tutorial (both intervals 01:00:00). RGIVP8, RGIVP16: mesoscale_reference at config_dt = 1200 s
# (3 steps an hour) on RGNP8's and RGNP16's partitions, RGCPIVP8: convection_permitting at RG's 600 s on
# RGCPNP8's (RGCPIVP16: RGCPNP16's): steps 0-10
# (10 steps of 1200 s: 03:20, the alarms of the first 3 hours; 600 s: 01:40), a 24 h forecast with history and diagnostics every 3 h and the checkpoint
# at 12:00, and the restart phase from it to 24:00. Their one-rank configurations RGIV and RGCPIV are no references.
_HOURLY = (("config_radtlw_interval", "'01:00:00'"), ("config_radtsw_interval", "'01:00:00'"))
HOURLY_CASES = {"RGIV": (("config_dt", "1200.0"),) + _HOURLY, "RGCPIV": _HOURLY}
INTERVAL_CASES.update(HOURLY_CASES)
CASES.update({case: CASES["RG"] for case in HOURLY_CASES})
RG_CASES += tuple(HOURLY_CASES)
CP_CASES += ("RGCPIV",)
THOMPSON_CASES += ("RGCPIV",)
RG_PACKAGES.update({case: RG_PACKAGES["RG"] for case in HOURLY_CASES})
LONG_CASES.update({case: (86400, 3 * 3600) for case in HOURLY_CASES})
FORECAST_RESTART_SECONDS.update({case: 43200 for case in HOURLY_CASES})
RESTART_CASES.update({case: (43200, 3 * 3600, 43200) for case in HOURLY_CASES})
HOURLY_PARALLEL = {"RGIVP8": ("RGIV", _P8), "RGIVP16": ("RGIV", _P16), "RGCPIVP8": ("RGCPIV", _P8),
                   "RGCPIVP16": ("RGCPIV", _P16)}
SIZED_PARTITIONS.update({case: sizes for case, (_, sizes) in HOURLY_PARALLEL.items()})
PARALLEL_CASES.update({case: (base, len(sizes)) for case, (base, sizes) in HOURLY_PARALLEL.items()})
CASES.update({case: CASES[base] for case, (base, _) in HOURLY_PARALLEL.items()})
# The longest step, config_dt = 1200 s, on one rank: RGIVN: SW 'none' (every step) with mesoscale_reference, LW at its default
# 00:30:00 (1.5 steps), the buckets every hour with their default sizes; RGCPDT20: convection_permitting; RGKFDT20: RGKF's
# Kain-Fritsch, whose closure time is then 3 or 2 steps (module_cu_kfeta.F:1319-1325). 6 h, one checkpoint at 03:20
LONG_STEP_CASES = {
    "RGIVN": (("config_dt", "1200.0"), ("config_radtsw_interval", "'none'"), ("config_bucket_update", "'01:00:00'")),
    "RGCPDT20": (("config_dt", "1200.0"),),
    "RGKFDT20": (("config_dt", "1200.0"),),
}
INTERVAL_CASES.update(LONG_STEP_CASES)
CASES.update({case: CASES["RG"] for case in LONG_STEP_CASES})
RG_CASES += tuple(LONG_STEP_CASES)
CP_CASES += ("RGCPDT20",)
THOMPSON_CASES += ("RGCPDT20",)
OPTION_CASES["RGKFDT20"] = (("config_convection_scheme", "'cu_kain_fritsch'"),)
RG_PACKAGES.update({case: RG_PACKAGES["RG"] for case in LONG_STEP_CASES})
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in LONG_STEP_CASES})
RESTART_CASES.update({case: (9600, 9600, 9600) for case in LONG_STEP_CASES})  # 03:20 to 06:00, 8 steps of 1200 s
# RGCPTHA with other time steps on one rank, NINT(config_dt / 90 s) microphysics calls a step (mpas_atmphys_driver_microphysics.F, n_microp):
# RGCPTHADT1: 60 s, one call; 30 min, history every 15 min, the checkpoint at 00:16. RGCPTHADT20: 1200 s, 13 calls; RGCPDT20's phases.
# RGCPTHAS15: 15 s, one call; 10 min, history every 5 min, the checkpoint at 00:05:15
AEROSOL_STEP_CASES = {"RGCPTHADT1": (("config_dt", "60.0"),), "RGCPTHADT20": (("config_dt", "1200.0"),),
                      "RGCPTHAS15": (("config_dt", "15.0"),)}
INTERVAL_CASES.update(AEROSOL_STEP_CASES)
CASES.update({case: CASES["RGCPTHA"] for case in AEROSOL_STEP_CASES})
RG_CASES += tuple(AEROSOL_STEP_CASES)
CP_CASES += tuple(AEROSOL_STEP_CASES)
THOMPSON_CASES += tuple(AEROSOL_STEP_CASES)
OPTION_CASES.update({case: OPTION_CASES["RGCPTHA"] for case in AEROSOL_STEP_CASES})
RG_PACKAGES.update({case: RG_PACKAGES["RGCPTHA"] for case in AEROSOL_STEP_CASES})
LONG_CASES.update({"RGCPTHADT1": (1800, 900), "RGCPTHADT20": (6 * 3600, 3 * 3600), "RGCPTHAS15": (600, 300)})
RESTART_CASES.update({"RGCPTHADT1": (840, 840, 840), "RGCPTHADT20": (9600, 9600, 9600), "RGCPTHAS15": (285, 285, 285)})  # 00:16 to 00:30, 03:20 to 06:00
SWAP_GIB.update({"RGIVP16": 16, "RGCPIVP16": 16})
# The hourly radiation together with dynamics options at 600 s: RGIVDY has RGDYA's coefficients, RGCPIVDY RGCPDYA's coefficients
# and step counts (DYN_CASES, whose phases they run: 6 h, the restart from 03:10, inside the interval)
INTERVAL_CASES.update({"RGIVDY": _HOURLY, "RGCPIVDY": _HOURLY})

# The year end on 4 ranks (ci/rgye/README.md): RGYE and RGCPYE with every model run on graph_partition's blocks of 41, 2562,
# 3631 and 4008 cells: a small block, and every remainder by 4
YE_PARALLEL = {f"{case}P4": case for case in ("RGYE", "RGCPYE")}
SIZED_PARTITIONS.update({case: (41, 2562, 3631, 4008) for case in YE_PARALLEL})
PARALLEL_CASES.update({case: (base, 4) for case, base in YE_PARALLEL.items()})
CASES.update({case: CASES[base] for case, base in YE_PARALLEL.items()})

# The diagnostic fields outside MPAS's default streams (ci/rgdg/README.md): RG's package with the fields below added to
# its history and diagnostics streams. history is hourly, diagnostics 3-hourly: only the diagnostics stream has
# dtheta_dt_mp, whose writing makes MPAS run the PV budget (mpas_pv_diagnostics.F:123-125, 147-149), which sets
# dtheta_dt_mix (:1613-1619) and adds tend_u_euler / rho_edge to tend_u_phys in place (:1512-1516), so the hourly files
# hold both fields with and without it. RGDGP4: RGDG with every model run on 4 ranks.
DIAG_HISTORY_FIELDS = ("cldfrac_low_UPP", "cldfrac_high_UPP", "cldfrac_tot_UPP", "dtheta_dt_mix", "tend_u_phys")
DIAG_DIAGNOSTICS_FIELDS = ("cldfrac_mid_UPP", "dtheta_dt_mp")
DIAG_CASES = ("RGDG", "RGCPDG", "RGPV")
CASES.update({case: CASES["RG"] for case in DIAG_CASES})
RG_CASES += DIAG_CASES
CP_CASES += ("RGCPDG",)
THOMPSON_CASES += ("RGCPDG",)
LONG_CASES.update({case: (6 * 3600, 3600) for case in DIAG_CASES})
RESTART_CASES.update({case: (10200, 10200, 10200) for case in DIAG_CASES})  # 03:10 to 06:00, 17 steps of 600 s
RG_PACKAGES.update({case: RG_PACKAGES["RG"] for case in DIAG_CASES})
PARALLEL_CASES["RGDGP4"] = ("RGDG", 4)
CASES["RGDGP4"] = CASES["RGDG"]
# RGPV: RGDG with every field of Registry_pv.xml in its two streams, the ones that RGDG leaves out. At the top level
# calc_gradxu_cell reads a wind that it never set (mpas_pv_diagnostics.F:1032): whether the two trials agree there, and
# an Intel and an AMD runner, is what this case asks.
PV_FIELDS = ("ertel_pv", "u_pv", "v_pv", "theta_pv", "vort_pv", "iLev_DT", "inTropo", "depv_dt_lw", "depv_dt_sw", "depv_dt_bl",
             "depv_dt_cu", "depv_dt_mp", "depv_dt_mix", "depv_dt_diab", "depv_dt_fric", "depv_dt_diab_pv", "depv_dt_fric_pv")

# RGPO?P4: the fields outside MPAS's default streams (ci/rgpo's and ci/rgdg's) written on 4 ranks with each scheme that
# computes them (ci/rgpop4/README.md); STREAMS_COLD: the cold start only
PARALLEL_CASES["RGCPNP4"] = ("RGCPN", 4)
CASES["RGCPNP4"] = CASES["RGCPN"]
POOL_RANK_CASES = {"RGPOCP4": "RGCAMP4", "RGPORP4": "RGREP4", "RGPOKP4": "RGKFP4", "RGPODP4": "RGTDKP4",
                   "RGPOFP4": "RGCFTP4", "RGPOXP4": "RGOFFP4", "RGPOHP4": "RGTHAP4", "RGPOPP4": "RGCPNP4",
                   "RGPOQP4": "RGCPREP4", "RGPOYP4": "RGCPOFFP4"}
STREAMS_CASES.update(POOL_RANK_CASES)
CASES.update({case: CASES[base] for case, base in POOL_RANK_CASES.items()})
STREAMS_COLD = ("RGPOC", "RGPOCP4", "RGPOQP4")

# RGCPF10 ... RGCPF03: convection_permitting on uniform regional meshes of 10, 8, 6, 5 and 3 km (ci/rgcpf/README.md), the
# spacings of the fine-grid branches of Grell-Freitas, MYNN and the surface layer. ci/rgcpf/make_mesh.py makes each trial's
# grid from the pinned MPAS-Tools archive and checks it against ci/rgcpf/mesh.sha256. Phases: tables, static, init, lbc,
# steps 0-10, the forecast and the restart phase from its first checkpoint, with the lbc_in stream anchored at the
# forecast's start as RGCPLR's. FINE_CASES: (config_dt, forecast seconds, first checkpoint, output interval of the
# restart run); the forecast writes history and diagnostics every hour.
FINE_CASES = {"RGCPF10": (60, 12 * 3600, 5 * 3600, 3600), "RGCPF08": (45, 12 * 3600, 5 * 3600, 3600),
              "RGCPF06": (36, 12 * 3600, 5 * 3600, 3600), "RGCPF06L80": (36, 12 * 3600, 5 * 3600, 3600), "RGCPF05": (30, 12 * 3600, 5 * 3600, 3600),
              "RGCPF03": (18, 6 * 3600, 9000, 1800),
              # the meshes with their tool's own meshDensity (ci/rgcpt/README.md); config_len_disp is left out
              "RGCPT06": (36, 12 * 3600, 5 * 3600, 3600), "RGCPT03": (15, 6 * 3600, 9000, 1800),
              "RGLT15": (90, 12 * 3600, 5 * 3600, 3600), "RGLT05": (30, 12 * 3600, 5 * 3600, 3600),
              "RGCPVL": (240, 12 * 3600, 5 * 3600, 3600), "RGLTVL": (240, 12 * 3600, 5 * 3600, 3600),
              # 7.5 and 3.75 km with either suite, 15 and 30 km with convection_permitting; <case>N: at 70 N, 140 W (ci/rgcpf/README.md)
              "RGLT075": (45, 12 * 3600, 5 * 3600, 3600), "RGCPF075": (45, 12 * 3600, 5 * 3600, 3600),
              "RGLT0375": (20, 6 * 3600, 9000, 1800), "RGCPF0375": (20, 6 * 3600, 9000, 1800),
              "RGLT0375N": (20, 6 * 3600, 9000, 1800), "RGCPF0375N": (20, 6 * 3600, 9000, 1800),
              "RGCPF15": (90, 12 * 3600, 5 * 3600, 3600), "RGCPF30": (180, 12 * 3600, 5 * 3600, 3600),
              # the ends of the ranges (ci/rgend/README.md)
              "RGCPF0276": (15, 3600, 1500, 2100), **{f"{suite}C": (720, 6 * 3600, 3 * 3600, 3600) for suite in ("RGLT", "RGCPT")},
              **{f"{suite}CS15": (15, 3600, 1500, 2100) for suite in ("RGLT", "RGCPT")},
              **{f"{suite}W": (240, 2 * 3600, 3600, 3600) for suite in ("RGLT", "RGCPT")},
              # RGCPF10's mesh with other call intervals (INTERVAL_CASES): 03:06 to 06:00 in 174 steps
              "RGCPIVF": (60, 6 * 3600, 11160, 5220)}
FINE_LEVELS = {"RGCPF06L80": 80}  # RGCPF06 with other vertical levels to its 30 km (ci/rgnl/README.md)
FINE_CP_CASES = tuple(case for case in FINE_CASES if not case.startswith("RGLT"))  # RGLT*: mesoscale_reference
CASES.update({case: (7, "x5.30210.tar.gz" if case in make_mesh.CUT_POINTS else "mpas-tools-a722955.tar.gz", "rgcpf.grid.nc")
              for case in FINE_CASES})
RG_CASES += tuple(FINE_CASES)
CP_CASES += FINE_CP_CASES
THOMPSON_CASES += FINE_CP_CASES
STATIC_CASES += tuple(FINE_CASES)
LONG_CASES.update({case: (forecast, 3600) for case, (_, forecast, _, _) in FINE_CASES.items()})
FORECAST_RESTART_SECONDS.update({case: first for case, (_, _, first, _) in FINE_CASES.items()})
RESTART_CASES.update({case: (forecast - first, every, forecast - first)
                      for case, (_, forecast, first, every) in FINE_CASES.items()})
RG_PACKAGES.update({case: ("rgcpf", "rgcpf.graph.info") for case in FINE_CASES})
LBC_CASES.update({case: (21600, LBC_CASES["RGL"][1][:forecast // 21600 + 1])
                  for case, (_, forecast, _, _) in FINE_CASES.items()})
LBC_CASES.update({case: (21600, LBC_CASES["RGL"][1][:2]) for case, (_, forecast, _, _) in FINE_CASES.items() if forecast < 21600})
SWAP_GIB.update({case: SWAP_GIB["RGV48"] for case in FINE_CASES})

# Kain-Fritsch on cells finer than RGKF's 240 km (ci/rgkf/README.md), where its closure time dx / wind leaves the 3600 s
# it is cut to (module_cu_kfeta.F:1319-1325, 2247). RGKF120: RGKF's configuration on x1.40962 (RGDEF's package, the generated
# namelist and streams), 24 h with a checkpoint at 12:00 and the restart phase to 24:00. RGKFV48: RGV48's package on x5.30210
# (240-48 km: dx differs by cell) with the static phase, 9 h (24 h do not fit in a job twice), a checkpoint at 04:36 and the
# restart phase to 09:00 (66 steps, output every 22). There the closure time stays at 3600 s: NCAR's refinement lies on the
# equator, in light winds. RGKFR48: RGKFV48 with the refinement turned to 45 S, 115 W (make_mesh.ROTATED), below the jet.
KF_MESH_CASES = {"RGKF120": "RGDEF", "RGKFV48": "RGV48", "RGKFR48": "RGV48"}
KF_V48_CASES = ("RGKFV48", "RGKFR48")
CASES.update({case: CASES[base] for case, base in KF_MESH_CASES.items()})
RG_CASES += tuple(KF_MESH_CASES)
RG_PACKAGES.update({case: RG_PACKAGES[base] for case, base in KF_MESH_CASES.items()})
OPTION_CASES.update({case: (("config_convection_scheme", "'cu_kain_fritsch'"),) for case in KF_MESH_CASES})
STATIC_CASES += KF_V48_CASES
SWAP_GIB.update({case: SWAP_GIB["RGV48"] for case in KF_V48_CASES})
LONG_CASES.update({"RGKF120": (86400, 6 * 3600), **{case: (9 * 3600, 3 * 3600) for case in KF_V48_CASES}})
FORECAST_RESTART_SECONDS.update({"RGKF120": 43200, **{case: 69 * 240 for case in KF_V48_CASES}})
RESTART_CASES.update({"RGKF120": (43200, 3 * 3600, 43200), **{case: (66 * 240, 22 * 240, 66 * 240) for case in KF_V48_CASES}})

# Vertical level counts other than 55 (ci/rgnl/README.md): RG24's and RGCP24's packages with config_nvertlevels and, for
# three of them (RGNL55: the top alone), the model top changed in namelist.init_atmosphere: (levels, top in m or None for RG's 30 km). Steps 0-10, a
# 24 h forecast with history and diagnostics every 3 h and the checkpoint at 12:00, and the restart phase from it to 24:00.
# The P48 cases run every model run on RGNP48's 48 ranks: one block of every size from 1 to 40 cells and eight large ones.
LEVELS = {26: None, 41: 25000, 54: None, 55: 25000, 80: 40000, 100: None}
LEVEL_CASES = {f"{prefix}{levels}": (levels, top) for prefix in ("RGNL", "RGCPNL") for levels, top in LEVELS.items()}
LEVEL_CASES.update({f"{prefix}{levels}T30": (levels, None) for prefix in ("RGNL", "RGCPNL") for levels in (41, 80)})  # 41 levels under MPAS's default top
# RGNL41M120, RGCPNL41M120: the same 41 levels on the 120-km x1.40962, RG120's and RGCP120's package (config_dt = 720 s): a 6 h
# forecast with history and diagnostics every 3 h and the checkpoint at 03:00, and the restart phase to 06:00, output every hour.
LEVEL_CASES_120 = {"RGNL41M120": "RG120", "RGCPNL41M120": "RGCP120"}
LEVEL_CASES.update({case: (41, None) for case in LEVEL_CASES_120})
LEVEL_CP = tuple(case for case in LEVEL_CASES if case.startswith("RGCP"))
CASES.update({case: CASES["RG24"] for case in LEVEL_CASES})
RG_CASES += tuple(LEVEL_CASES)
CP_CASES += LEVEL_CP
THOMPSON_CASES += LEVEL_CP
RG_PACKAGES.update({case: RG_PACKAGES["RG24"] for case in LEVEL_CASES})
LONG_CASES.update({case: (86400, 3 * 3600) for case in LEVEL_CASES})
FORECAST_RESTART_SECONDS.update({case: 43200 for case in LEVEL_CASES})
RESTART_CASES.update({case: (43200, 3 * 3600, 43200) for case in LEVEL_CASES})
CASES.update({case: CASES[base] for case, base in LEVEL_CASES_120.items()})
RG_PACKAGES.update({case: RG_PACKAGES[base] for case, base in LEVEL_CASES_120.items()})
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in LEVEL_CASES_120})
FORECAST_RESTART_SECONDS.update({case: 3 * 3600 for case in LEVEL_CASES_120})
RESTART_CASES.update({case: (3 * 3600, 3600, 3 * 3600) for case in LEVEL_CASES_120})
LEVEL_PARALLEL = {f"{case}P48": (case, 48) for case in ("RGNL41", "RGCPNL41")}
SIZED_PARTITIONS.update({case: every_size(10242) for case in LEVEL_PARALLEL})
SWAP_GIB.update({case: 16 for case in LEVEL_PARALLEL})
# 41 and 80 levels to 30 km on 4 ranks, RGP4's partition
LEVEL_PARALLEL.update({f"{prefix}{levels}T30P4": (f"{prefix}{levels}T30", 4) for prefix in ("RGNL", "RGCPNL") for levels in (41, 80)})
PARALLEL_CASES.update(LEVEL_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in LEVEL_PARALLEL.items()})
# RG*F: the fields outside MPAS's default streams (ci/rgpop4's) with other call intervals, dynamics options and levels
# (ci/rgf/README.md)
FIELD_CASES = {f"{base}F": base for base in ("RGIVB", "RGCPIVA", "RGDYA", "RGCPDYA", "RGNL41", "RGCPNL41", "RGNL54", "RGCPNL54")}
STREAMS_CASES.update(FIELD_CASES)
CASES.update({case: CASES[base] for case, base in FIELD_CASES.items()})
# SC (Kessler, 40 levels) with other counts: only config_nvertlevels of its namelist.init_atmosphere changes.
SC_LEVEL_CASES = {f"SCNL{levels}": levels for levels in (26, 45, 63)}
CASES.update({case: CASES["SC"] for case in SC_LEVEL_CASES})
SUPERCELL_CASES += tuple(SC_LEVEL_CASES)
# SCSED (ci/rgnl/README.md): SC on its mesh made RAIN_SCALE times larger, with a time step and a diffusion length as many times
# SC's, and rain in the initial state (make_rain), so that rain falls more than 0.75 of a layer in a step and Kessler splits
# its sedimentation (module_mp_kessler.F:125-193); SCSED<n>: with n levels. SC's rain never falls that far in its 3 s.
RAIN_SCALE = 20  # with 30 (90 s) MPAS ends in NaN after half an hour: gravity waves above 12 km, N dt about 1.8
RAIN_CASES = {"SCSED": None, "SCSED26": 26, "SCSED45": 45, "SCSED63": 63}
CASES.update({case: CASES["SC"] for case in RAIN_CASES})
SUPERCELL_CASES += tuple(RAIN_CASES)
# 15 minutes with history every 5 and the checkpoint at 00:08: the storm's updraft passes 20 m/s after 25 minutes, more than a layer
# in a step, and MPAS ends in NaN
LONG_CASES.update({case: (900, 300) for case in RAIN_CASES})
SC_LEVEL_CASES.update({case: levels for case, levels in RAIN_CASES.items() if levels})


# convection_permitting on limited-area meshes on several ranks (ci/rgcplp/README.md): RGCPL, RGCPLR and RGCPF10, 06 and 03
# with every model run on N ranks. METIS_PARTITIONS: METIS 5.1.0's blocks of the mesh's own graph file (every RGCPF* mesh has
# the same graph), kept as files because they depend on the METIS version. ZONED_PARTITIONS: the bdyMaskCell range each
# block of SIZED_PARTITIONS stays in: blocks of the specified zone only, of the relaxation zone only and of the interior
# only, down to one cell.
_ZONES8 = ((0, 0), (7, 7), None, (1, 5), (6, 7), (1, 5), None, (6, 7))
SIZED_PARTITIONS.update({**{case: (301, 1, 1475, 58, 7, 2, 1755, 22) for case in ("RGCPLP8", "RGCPLRP8")},
                         "RGCPF03P8": (415, 1, 1980, 58, 7, 2, 1890, 22)})
ZONED_PARTITIONS = {case: _ZONES8 for case in ("RGCPLP8", "RGCPLRP8", "RGCPF03P8")}
METIS_DIR = Path(__file__).resolve().parent / "rgcplp"
METIS_PARTITIONS = {**{f"{base}P4": METIS_DIR / "rgl.graph.info.part.4" for base in ("RGCPL", "RGCPLR")},
                    **{f"RGCPF{case}": METIS_DIR / f"rgcpf.graph.info.part.{case[3:]}"
                       for case in ("10P4", "06P4", "03P4", "06P3", "06P16")}}
LBC_CP_PARALLEL = {case: (case[:case.rindex("P")], int(case[case.rindex("P") + 1:]))
                   for case in (*ZONED_PARTITIONS, *METIS_PARTITIONS)}
PARALLEL_CASES.update(LBC_CP_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in LBC_CP_PARALLEL.items()})
SWAP_GIB.update({case: 16 for case in LBC_CP_PARALLEL})

# The regional meshes with their tool's own meshDensity on several ranks (ci/rgltp/README.md): RGCPT06, RGCPT03, RGCPVL, RGLT15
# and RGLTVL (RGCPVL's mesh with mesoscale_reference, on several ranks only) with every model run on N ranks. The partitions
# are files: METIS's, and blocks chosen so that a rank's last cells are ones whose scalar and vector pow(meshDensity, 0.25) differ.
TOOL_PARALLEL = {"RGCPT06P4": 4, "RGCPT03P4": 4, "RGCPVLP4": 4, "RGCPVLP8": 8, "RGLT15P3": 3, "RGLT15P4": 4, "RGLT15P16": 16,
                 "RGLTVLP4": 4, "RGLTVLP3": 3}
METIS_PARTITIONS.update({case: Path(__file__).resolve().parent / "rgltp" / f"{case[:case.rindex('P')].lower()}.part.{ranks}"
                         for case, ranks in TOOL_PARALLEL.items()})
PARALLEL_CASES.update({case: (case[:case.rindex("P")], ranks) for case, ranks in TOOL_PARALLEL.items()})
CASES.update({case: CASES[PARALLEL_CASES[case][0]] for case in TOOL_PARALLEL})
SWAP_GIB.update({case: 16 for case in TOOL_PARALLEL})
# RGLT15M4: RGLT15P4 with five cells moved, so that three of its four blocks hold a multiple of 4 cells (none of the partitions
# above has one with mesoscale_reference: in single precision no loop over owned cells of theirs ends without cells left over)
METIS_PARTITIONS["RGLT15M4"] = Path(__file__).resolve().parent / "rgltp" / "rglt15m4.part.4"
PARALLEL_CASES["RGLT15M4"] = ("RGLT15", 4)
CASES["RGLT15M4"] = CASES["RGLT15"]
SWAP_GIB["RGLT15M4"] = 16

# JWIDR2: JW on 2 ranks with the cells cut into two ranges of their IDs. MPAS 8.4.2 aborts on it, so it has no reference
# (ci/rgltp/README.md, "Partitions on which MPAS aborts"); a dispatch of mpasref shows the abort.
RANGE_PARTITIONS = {"JWIDR2": 2}
PARALLEL_CASES["JWIDR2"] = ("JW", 2)
CASES["JWIDR2"] = CASES["JW"]

# The single scheme changes of convection_permitting on 4 ranks (ci/rgsp4/README.md): the one-rank case's package with every
# model run on 4 ranks. _P4: blocks of nearly equal size with every remainder of the owned count by 4, land, sea ice and
# tropics on each. RGCPYSOP4: a block of 43 cells whose largest areaCell is not the other blocks'
# (mpas_atmphys_driver_sfclayer.F:883 takes the maximum over a rank's own block).
_P4 = (2563, 2561, 2560, 2558)
SINGLE_PARALLEL = {f"{base}P4": (base, 4) for base in ("RGCPNMP", "RGCPKF", "RGCPTHA", "RGCPTHAG", "RGCPYSU", "RGCPYSO",
                                                       "RGCPTDK", "RGCPNTK", "RGCPCFT", "RGCPCAM")}
# The PBL pair of mesoscale_reference, the config_mynn_* sets, RGOFF's switches one at a time and RGSST's surface updates one
# or two at a time, the same way
SINGLE_PARALLEL.update({f"{base}P4": (base, 4) for base in ("RGMYNN", "RGMYL", "RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYT", "RGMY2",
                                                            *SWITCH_CASES, *SURFACE_CASES)})
SIZED_PARTITIONS.update({case: _P4 for case in SINGLE_PARALLEL})
SIZED_PARTITIONS["RGCPYSOP4"] = (3401, 3400, 3398, 43)
PARALLEL_CASES.update(SINGLE_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in SINGLE_PARALLEL.items()})

# Soundings on a limited area and the edge tendencies there (ci/rglsnd/README.md). RGLSND and RGCPLSND: RGL's and RGCPL's
# package with RGSND's interval and the stations of ci/rglsnd/sounding_locations.txt, a 6 h forecast (two boundary times)
# with history every 3 h, no steps phase; RGLSNDP4 on rg_partition's sectors, RGCPLSNDP4 on METIS's blocks.
# SOUNDINGS_UNWRITTEN: stations no rank writes (the walk of the rank that owns the nearest cell ends in its own halo).
# RGLED and RGCPLED: RGLR's and RGCPLR's runs with rublten_Edge and rucuten_Edge added to the history stream.
LBC_SOUNDING_CASES = {"RGLSND": "RGL", "RGCPLSND": "RGCPL"}
LBC_EDGE_CASES = {"RGLED": "RGLR", "RGCPLED": "RGCPLR"}
LBC_EDGE_FIELDS = ("rublten_Edge", "rucuten_Edge")
_LBC_NEW = {**LBC_SOUNDING_CASES, **LBC_EDGE_CASES}
CASES.update({case: CASES[base] for case, base in _LBC_NEW.items()})
RG_CASES += tuple(_LBC_NEW)
CP_CASES += ("RGCPLSND", "RGCPLED")
THOMPSON_CASES += ("RGCPLSND", "RGCPLED")
RG_PACKAGES.update({case: RG_PACKAGES[base] for case, base in _LBC_NEW.items()})
LBC_CASES.update({case: LBC_CASES[base] for case, base in LBC_EDGE_CASES.items()})
LBC_CASES.update({case: (21600, LBC_CASES["RGL"][1][:2]) for case in LBC_SOUNDING_CASES})
LONG_CASES.update({case: (6 * 3600, 3 * 3600) for case in LBC_SOUNDING_CASES})
LONG_CASES.update({case: LONG_CASES[base] for case, base in LBC_EDGE_CASES.items()})
DEFAULT_STREAM_CASES += tuple(LBC_EDGE_CASES)
NO_STEPS_CASES += tuple(_LBC_NEW)
RESTART_CASES.update({case: RESTART_CASES[base] for case, base in LBC_EDGE_CASES.items()})
SOUNDING_CASES.update({case: ("'01:00:00'", ("CENTRE", "EDGE", "LONDON", "BORDER", "RELAX", "RIM", "EAST", "BOULDER"))
                       for case in LBC_SOUNDING_CASES})
SOUNDING_DIRS.update({case: "rglsnd" for case in LBC_SOUNDING_CASES})
SOUNDINGS_UNWRITTEN = {"RGLSNDP4": ("EAST",)}
PARALLEL_CASES.update({"RGLSNDP4": ("RGLSND", 4), "RGCPLSNDP4": ("RGCPLSND", 4)})
CASES.update({"RGLSNDP4": CASES["RGL"], "RGCPLSNDP4": CASES["RGCPL"]})
METIS_PARTITIONS["RGCPLSNDP4"] = METIS_DIR / "rgl.graph.info.part.4"
SWAP_GIB["RGCPLSNDP4"] = 16

# RGL60 (ci/rgl/README.md): RGL's package on a region cut out of the 60-km x1.163842 static file by MPAS-Limited-Area in each
# trial (region file, SHA-256 of the static file and the graph file it writes): config_dt = 360 s as RG60's, a 3 h forecast
# as RG60L's (history at 00:00 and 03:00, one restart at 01:36), no steps phase.
REGION_CASES = {"RGL60": ("x1.163842.static.nc", "Name: rgl60\nType: circle\nPoint: 40.0, 20.0\nradius: 9000000.0\n",
                          "cfa11f6d3340473ef5ff0108cc2e2e693612e134d366a5af0d7ef144f1a14d0f",
                          "d836060a524665b87125ed8c6915936d60b0be977452dc12f65f2753cced3370")}
REGION_DT = {"RGL60": "360.0"}
CASES["RGL60"] = (7, "x1.163842_static.tar.gz", "rgl60.static.nc")
RG_CASES += ("RGL60",)
RG_PACKAGES["RGL60"] = ("rgl", "rgl60.graph.info")
LBC_CASES["RGL60"] = (21600, LBC_CASES["RGL"][1][:2])
LONG_CASES["RGL60"] = (3 * 3600, 3 * 3600)
NO_STEPS_CASES += ("RGL60",)
SWAP_GIB["RGL60"] = 24
# RGCPL60: RGL60 with convection_permitting (not run yet)
REGION_CASES["RGCPL60"], REGION_DT["RGCPL60"] = REGION_CASES["RGL60"], REGION_DT["RGL60"]
CASES["RGCPL60"] = CASES["RGL60"]
RG_CASES += ("RGCPL60",)
CP_CASES += ("RGCPL60",)
THOMPSON_CASES += ("RGCPL60",)
RG_PACKAGES["RGCPL60"] = RG_PACKAGES["RGL60"]
LBC_CASES["RGCPL60"] = LBC_CASES["RGL60"]
LONG_CASES["RGCPL60"] = LONG_CASES["RGL60"]
NO_STEPS_CASES += ("RGCPL60",)
SWAP_GIB["RGCPL60"] = SWAP_GIB["RGL60"]
# RG60H (ci/rg60/README.md): the first 16 steps of RG60L, to 01:36, the time of RG60L's only checkpoint; RG60L's streams, so the
# output alarm (every 3 h) rings at 00:00 only and the checkpoint is RG60L's but for config_run_duration.
CASES["RG60H"] = CASES["RG60L"]
RG_CASES += ("RG60H",)
RG_PACKAGES["RG60H"] = RG_PACKAGES["RG60L"]
LONG_CASES["RG60H"] = (5760, LONG_CASES["RG60L"][1])
FORECAST_RESTART_SECONDS["RG60H"] = 5760
NO_STEPS_CASES += ("RG60H",)
SWAP_GIB["RG60H"] = SWAP_GIB["RG60L"]
# Cases whose two trials do not fit in one job: one trial, no comparison inside the job. Such a release is a reference only
# together with a second one of the same case, made on the other CPU vendor, and a refcompare run without a difference.
ONE_TRIAL_CASES = ()
ONE_TRIAL_NOTE = ("One trial, compared with nothing in this job. Valid only with a second release of this case from the other "
                  "CPU vendor and a refcompare run of the two without a difference.\n")
# JWDT (README.md): JW with another time step, six seconds per km of its 120-km mesh; the package has 450 s.
TIME_STEP_CASES = {"JWDT": "720.0"}
CASES["JWDT"] = CASES["JW"]

# ---- Larger, coarser and variable meshes, longer and shorter steps (ci/ulift/README.md) ----------------------------------
# RG60's package on other NCAR meshes: the mesh's name, config_dt, config_len_disp (the static file's nominalMinDc)
MESH_CASES = {"RG30": ("x1.655362", "180.0", "30000.0"),
              "RG480": ("x1.2562", "1800.0", "480000.0"), "RGCP480": ("x1.2562", "1800.0", "480000.0")}
CASES.update({case: (7, f"{mesh}_static.tar.gz", f"{mesh}.static.nc") for case, (mesh, _, _) in MESH_CASES.items()})
RG_CASES += tuple(MESH_CASES)
RG_PACKAGES.update({case: ("rg60", f"{mesh}.graph.info") for case, (mesh, _, _) in MESH_CASES.items()})
CP_CASES += ("RGCP480",)
THOMPSON_CASES += ("RGCP480",)
# The meshes x1.2562 was refined from (ci/rg12/README.md): its first 642, 162, 42 and 12 cells. ci/rg12/icosahedron.py writes them as a grid
# file; the phase `operators` (init_atmosphere's case 2) computes MPAS's operators on it; the static file has those and the surface fields
# of the same cells. 252 and 92 cells: the icosahedron's edges cut into 5 and 3 parts, the surface of the nearest cells; the remainder of
# their cells by 4 is 0. By the number of cells: config_len_disp, the mesh's nominalMinDc
TINY_SOURCE = ("x1.2562_static.tar.gz", "x1.2562.static.nc")
TINY_MESHES = {642: "838185.1", 252: "1264517.1", 162: "1717888.2", 92: "2232513.0", 42: "3526948.6", 12: "7053897.7"}
OPERATORS_PHASE = "operators"
# Either suite: RG<cells> and RGCP<cells> at 1800 s, <case>S<seconds> with another step. 12 cells have 300 s beside 15 s, because MPAS is not
# stable there with 15 s, though it runs to the end (README). RGRE12C: 12 cells at 1200 s with RGRE's option
COARSE_CASES = {f"{suite}{cells}{'' if dt == 1800 else f'S{dt}'}": (suite, cells, dt) for suite in ("RG", "RGCP")
                for cells, dt in ((480, 15), (480, 1200), (642, 1800), (252, 15), (252, 1800), (162, 1800), (92, 1800), (42, 15), (42, 1800),
                                  (12, 15), (12, 300), (12, 1800))}
COARSE_CASES["RGRE12C"] = ("RG", 12, 1200)
OPTION_CASES["RGRE12C"] = (("config_microp_re", "true"),)
TINY_CASES = {case: cells for case, (_, cells, _) in COARSE_CASES.items() if cells in TINY_MESHES}
# config_dt: the forecast, its history and its checkpoint, the restart run. 15 s: the second radiation call is in the step that starts at
# 00:30, after the checkpoint
COARSE_RUNS = {15: (3600, 1800, 1500, 2100), 300: (6 * 3600, 3 * 3600, 11100, 10500), 1200: (6 * 3600, 3 * 3600, 12000, 9600), 1800: (6 * 3600, 3 * 3600, 12600, 9000)}
for _case, (_suite, _cells, _dt) in COARSE_CASES.items():
    _mesh, _length = (f"x1.{_cells}", TINY_MESHES[_cells]) if _case in TINY_CASES else MESH_CASES["RG480"][::2]
    MESH_CASES[_case] = (_mesh, f"{_dt}.0", _length)
    CASES[_case] = (7, TINY_SOURCE[0], f"{_mesh}.static.nc")
    RG_CASES += (_case,)
    RG_PACKAGES[_case] = ("rg60", f"{_mesh}.graph.info")
    if _suite == "RGCP":
        CP_CASES += (_case,)
        THOMPSON_CASES += (_case,)
for _case, _dt in {**{case: dt for case, (_, _, dt) in COARSE_CASES.items()}, "RG480": 1800, "RGCP480": 1800}.items():
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case] = COARSE_RUNS[_dt][:2], COARSE_RUNS[_dt][2]
    RESTART_CASES[_case] = (COARSE_RUNS[_dt][3],) * 3
# Short runs of large meshes, one trial a job: the second radiation call is in the step that starts at 00:30, and one more step
# uses its tendencies. History at 00:00, diagnostics and the stream `fin` (FIN_FIELDS) at the start and at the end, one checkpoint
# at the end. RG30 and RGL30: 12 steps of 180 s; RGVRH and RGCPVRH: 14 steps of 150 s
SHORT_CASES = {"RG30": 2160, "RGL30": 2160, "RGVRH": 2100, "RGCPVRH": 2100}
# surface fields of the default history stream that the last step's physics leaves, without the size of a second history file
FIN_FIELDS = ("rainc", "rainnc", "hfx", "qfx", "gsw", "glw")
# RGL30: RGL60's circle cut out of the 30-km static file. The two SHA-256 are not known before the workflow `regioncut` has printed
# them (cases.py region): None stops the case
REGION_CASES["RGL30"] = ("x1.655362.static.nc", REGION_CASES["RGL60"][1].replace("rgl60", "rgl30"),
                         "fa51813a48ed4d08c18c234400d97ad9a4011dbe1d7c80f4bfc4ddf08130a326", "8cfbd821c2fdf8516306dde05df084875dc357329e4b80f65d3ea41bdaf59553")  # 287,047 cells
REGION_DT["RGL30"] = "180.0"
CASES["RGL30"] = (7, "x1.655362_static.tar.gz", "rgl30.static.nc")
RG_PACKAGES["RGL30"] = ("rgl", "rgl30.graph.info")
LBC_CASES["RGL30"] = LBC_CASES["RGL60"]
# RGVRH, RGCPVRH: x4.163842 (92-25 km), ci/rgvr's package
for _case in ("RGVRH", "RGCPVRH"):
    CASES[_case] = CASES["RGVR"]
    RG_PACKAGES[_case] = RG_PACKAGES["RGVR"]
STATIC_CASES += ("RGVRH", "RGCPVRH")
CP_CASES += ("RGCPVRH",)
THOMPSON_CASES += ("RGCPVRH",)
RG_CASES += ("RGL30", "RGVRH", "RGCPVRH")
LONG_CASES.update({case: (seconds, 3 * 3600) for case, seconds in SHORT_CASES.items()})
FORECAST_RESTART_SECONDS.update(SHORT_CASES)
NO_STEPS_CASES += tuple(SHORT_CASES)
# RG30P4: RG30 on 4 ranks (longitude sectors, 163841, 163841, 163840 and 163840 cells)
PARALLEL_CASES["RG30P4"] = ("RG30", 4)
CASES["RG30P4"] = CASES["RG30"]
ONE_TRIAL_CASES += (*SHORT_CASES, "RG30P4")
# 76 GiB of swap and 13 GiB of memory: what fits beside the files on the runner's disk. RG30 fits in FP32 only
SWAP_GIB.update({"RG30": 76, "RG30P4": 76, "RGL30": 76, "RGVRH": 40, "RGCPVRH": 44})
SINGLE_ONLY = ("RG30", "RG30P4")
# GiB of files a job needs beside its swap file, before the archive: one trial's NetCDF files (RG30 25, RGL30 25, RGVRH 12, RGCPVRH
# 15), the inputs packed and unpacked (RGVRH and RGCPVRH: with the geographic data), the image and the build. Estimates; ci/host.sh
# refuses to start with less. Such a case has its job to itself (check_job)
DISK_GIB = {"RG30": 31, "RG30P4": 31, "RGL30": 34, "RGVRH": 45, "RGCPVRH": 48}
# The step of 1200 s on 4 ranks with the default call intervals: RGDT20P4, RGCPDT20P4 (their one-rank cases: RGDT20 has no
# reference of its own; RGCPDT20)
CASES["RGDT20"] = CASES["RG"]
INTERVAL_CASES["RGDT20"] = LONG_STEP_CASES["RGCPDT20"]
RG_CASES += ("RGDT20",)
RG_PACKAGES["RGDT20"] = RG_PACKAGES["RG"]
LONG_CASES["RGDT20"] = LONG_CASES["RGCPDT20"]
RESTART_CASES["RGDT20"] = RESTART_CASES["RGCPDT20"]
for _case in ("RGDT20", "RGCPDT20"):
    PARALLEL_CASES[f"{_case}P4"] = (_case, 4)
    CASES[f"{_case}P4"] = CASES[_case]
# Kain-Fritsch on a limited area of 15 km cells at 90 s: RGLT15 with the scheme changed
CASES["RGLTKF15"] = CASES["RGLT15"]
FINE_CASES["RGLTKF15"] = FINE_CASES["RGLT15"]
RG_CASES += ("RGLTKF15",)
STATIC_CASES += ("RGLTKF15",)
OPTION_CASES["RGLTKF15"] = (("config_convection_scheme", "'cu_kain_fritsch'"),)
# Kain-Fritsch's nca (the seconds its tendencies still last) every 30 minutes of the forecast: which columns had convection
NCA_CASES = {"RGLTKF15": 1800}
for _table in (LONG_CASES, FORECAST_RESTART_SECONDS, RESTART_CASES, RG_PACKAGES, LBC_CASES, SWAP_GIB):
    _table["RGLTKF15"] = _table["RGLT15"]
# The fields outside the default streams (swdnb and the others of ci/rgpop4's streams) on 2 ranks with the suites' defaults:
# RGPOMP2, RGPOPP2 (and RGPOMP4: with mesoscale_reference's defaults on 4 ranks only RGDGP4 ran, whose fields are fewer), on halves of 5121 cells (RGCPNP2's blocks have a remainder by 4 that the FP32 build does not take)
PARALLEL_CASES.update({"RGNE2": ("RGN", 2), "RGNE4": ("RGN", 4), "RGCPNE2": ("RGCPN", 2)})
CASES.update({"RGNE2": CASES["RGN"], "RGNE4": CASES["RGN"], "RGCPNE2": CASES["RGCPN"]})
POOL_RANK_CASES.update({"RGPOMP2": "RGNE2", "RGPOPP2": "RGCPNE2", "RGPOMP4": "RGNE4"})
for _case in ("RGPOMP2", "RGPOPP2", "RGPOMP4"):
    STREAMS_CASES[_case] = POOL_RANK_CASES[_case]
    CASES[_case] = CASES[STREAMS_CASES[_case]]
# The idealized cases with other steps: JW with 300 s and, on 4 ranks, 720 s; MW with 3 s
TIME_STEP_CASES.update({"JWDT5": "300.0", "MWDT3": "3.0"})
CASES.update({"JWDT5": CASES["JW"], "MWDT3": CASES["MW"], "JWDTP4": CASES["JW"]})
PARALLEL_CASES["JWDTP4"] = ("JWDT", 4)

# ---- One more value of an option each (ci/rgdt3/README.md) ---------------------------------------------------------------
# The forms of the streams (ci/rgsio/README.md): case: (the case whose trial it changes, steps of the first run, steps to its
# checkpoint and of the restart run or None). Each run ends after an output that follows its last read. prepare_forms changes the trial's streams and namelists, stage_forms makes
# the input files those streams read
FORM_CASES = {
    "RGSSTI": ("RGSST", 66, None), "RGSSTT": ("RGSST", 126, None), "RGSSTF": ("RGSST", 54, None),
    "RGLONE": ("RGL", 66, None), "RGLREF": ("RGL", 66, None), "RGIAUN": ("RGIAU", 24, (19, 12)), "RGIAUA": ("RGIAU", 12, None),
    "RGRREC": ("RGR", 18, (12, 12)), "RGRSGL": ("RGR", 12, (6, 12)), "RGFLT": ("RGR", 12, None), "RGDIR": ("RGR", 12, (6, 12)),
    "RGREC30": ("RGR", 12, None), "RGTSN": ("RGR", 6, (6, 12)), "RGAPX": ("RGR", 12, (6, 12)), "RGRATT": ("RGR", 12, (6, 12)),
    "RGPIOP4": ("RGR24P4", 12, (6, 12)), "RGPIOSP4": ("RGR24P4", 12, (6, 12)), "RGPIODP4": ("RGR24P4", 12, (6, 12)),
    "RGSSTH": ("RGSST", 60, None), "RGSSTM": ("RGSST", 36, None), "RGSSTC": ("RGSST", 90, (90, 36)), "RGFLT1": ("RGR", 12, None),
    "RGOVW": ("RGR", 12, (6, 12)),  # output over existing files
    "RGUSRP3": ("RGR24P3", 12, (6, 12)),  # the attributes users set, together, on three ranks
    "RGABS": ("RGR", 12, (6, 12)),  # output under an absolute path
    "RGMON": ("RGR", 12, (6, 12)),  # files a month and a year long
    "RGAPH": ("RGR", 12, (6, 12)), "RGWA": ("RGR", 6, None), "RGCPWA": ("RGCP", 6, None), "MWDIAG": ("MW", 12, None), "JWDIAG": ("JW", 12, None)}
FORM_SURFACE = ("RGSSTI", "RGSSTT", "RGSSTF", "RGSSTC")  # the surface file cut into several
FORM_EARLY = {"RGSSTF": 3 * 3600, "RGSSTH": 3600}  # s from the surface stream's reference_time to the start
FORM_DRY = ("MWDIAG", "JWDIAG")  # no physics suite; the clock starts in the year 0, which datetime does not have: 2000, a leap year too
FORM_TASKS = {"RGPIOP4": ("2", "1"), "RGPIOSP4": ("0", "2")}  # config_pio_num_iotasks, config_pio_stride
CASES.update({case: CASES[base] for case, (base, *_) in FORM_CASES.items()})
FORM_DOUBLE_ONLY = ("RGRSGL", "RGFLT", "RGFLT1")  # the single-precision build writes and reads single precision anyway
FORM_TIMESTAMP = "rgtsn.restart_time"


def same_set_up(case, base):
    """`case` runs as `base` does: the same rows in every table of one-rank cases. What differs is written after it."""
    global RG_CASES, CP_CASES, THOMPSON_CASES, SUPERCELL_CASES, NO_STEPS_CASES
    CASES[case] = CASES[base]
    if base in RG_CASES:
        RG_CASES += (case,)
    if base in CP_CASES:
        CP_CASES += (case,)
    if base in THOMPSON_CASES:
        THOMPSON_CASES += (case,)
    if base in SUPERCELL_CASES:
        SUPERCELL_CASES += (case,)
    if base in NO_STEPS_CASES:
        NO_STEPS_CASES += (case,)
    for table in (RG_PACKAGES, LONG_CASES, FORECAST_RESTART_SECONDS, RESTART_CASES, SWAP_GIB, OPTION_CASES, INTERVAL_CASES,
                  LEVEL_CASES, RAIN_CASES, SC_LEVEL_CASES):
        if base in table:
            table[case] = table[base]


# DT130, DT130A: config_dt = 130 s with convection_permitting, DT130A with the aerosol-aware Thompson scheme. The scheme then
# takes one call of 130 s a step (NINT(130 / 90)), and its branch `dt > 120` (module_mp_thompson.F:2558-2562) is true: only steps of
# 121 to 134 s have it. DT121, DT121A, DT134, DT134A: both ends. WARM_CASES: the state of every step of the forecast, for the check that the branch had work (validate_warm).
# 60 steps: the branch first has work in call 21 (README). DT3, CPDT3: config_dt = 3 s with either suite, 200 steps
STEP_CASES = {**{f"DT{dt}{tail}": (base, f"{dt}.0", 60) for dt in (121, 130, 134) for tail, base in (("", "RGCP"), ("A", "RGCPTHA"))},
              "DT3": ("RG", "3.0", 200), "CPDT3": ("RGCP", "3.0", 200)}
WARM_CASES = tuple(case for case in STEP_CASES if case not in ("DT3", "CPDT3"))
for _case, (_base, _dt, _steps) in STEP_CASES.items():
    same_set_up(_case, _base)
    INTERVAL_CASES[_case] = (("config_dt", _dt),)
    _seconds, _half = int(float(_dt)) * _steps, int(float(_dt)) * (_steps // 2 + 1)
    LONG_CASES[_case] = (_seconds, _seconds // 2)
    FORECAST_RESTART_SECONDS[_case] = _half
    RESTART_CASES[_case] = (_seconds - _half,) * 3

# RGTHAW, RGTHAI: RGTHAG with nifa or nwfa of the init file set to zero everywhere: MPAS decides for each aerosol by itself whether
# the init holds a climatology (mpas_atmphys_init_microphysics.F:180, 211). RGTHAW keeps the water-friendly one, RGTHAI the
# ice-friendly one. 6 h, the checkpoint at 03:12
ZERO_AEROSOL = {"RGTHAW": "nifa", "RGTHAI": "nwfa"}
for _case in ZERO_AEROSOL:
    same_set_up(_case, "RGTHAG")
    LONG_CASES[_case] = (6 * 3600, 3 * 3600)
    FORECAST_RESTART_SECONDS[_case] = 11520
    RESTART_CASES[_case] = (10080, 10080, 10080)
GOCART_CASES += tuple(ZERO_AEROSOL)

# RGCP60, RGCP60H (ci/rg60/README.md): RG60L and RG60H with convection_permitting
for _case, _base in {"RGCP60": "RG60L", "RGCP60H": "RG60H"}.items():
    same_set_up(_case, _base)
    CP_CASES += (_case,)
    THOMPSON_CASES += (_case,)
    SWAP_GIB[_case] = 44  # RG60's 36.5 to 37.7 GiB in double precision, and the suite's own fields

# Several ranks where a suite has run one only (rg_partition's longitude sectors, not run yet): 15 s on 4 ranks, and the 81,921 cells a rank
# of the 60-km mesh on two (ci/rg60/README.md)
for _case, _base, _ranks in (("RG480S15P4", "RG480S15", 4), ("RGCP480S15P4", "RGCP480S15", 4), ("RG60LP2", "RG60L", 2), ("RGCP60P2", "RGCP60", 2)):
    PARALLEL_CASES[_case] = (_base, _ranks)
    CASES[_case] = CASES[_base]
    if _base in SWAP_GIB:
        SWAP_GIB[_case] = SWAP_GIB[_base]

# Options a suite has run at one step or on one mesh only (not run yet): the aerosol-aware Thompson scheme with
# mesoscale_reference at 15 and 1200 s (RGCPTHAS15's and RGCPTHADT20's phases) and with either suite on x1.40962 (24 h), Kain-Fritsch with
# convection_permitting at 240 s (6 h, the checkpoint at 03:12) and 1200 s (RGCPDT20's phases)
for _case, _base in (("RGTHAS15", "RGTHA"), ("RGTHADT20", "RGTHA"), ("RGTHA120", "RG120L"), ("RGCPTHA120", "RGCP120"), ("RGCPKFDT4", "RGCPKF"), ("RGCPKFDT20", "RGCPDT20")):
    same_set_up(_case, _base)
for _case in ("RGTHAS15", "RGTHADT20"):
    _twin = _case.replace("RGTHA", "RGCPTHA")
    for _table in (INTERVAL_CASES, LONG_CASES, RESTART_CASES):
        _table[_case] = _table[_twin]
    FORECAST_RESTART_SECONDS.pop(_case, None)
OPTION_CASES.update({_case: OPTION_CASES["RGCPTHA"] for _case in ("RGTHA120", "RGCPTHA120")})
THOMPSON_CASES += ("RGTHA120",)
LONG_CASES["RGTHA120"], FORECAST_RESTART_SECONDS["RGTHA120"] = (86400, 3 * 3600), 43920  # as RGCPTHA120
OPTION_CASES["RGCPKFDT20"] = OPTION_CASES["RGCPKF"]
INTERVAL_CASES["RGCPKFDT4"] = (("config_dt", "240.0"),)
LONG_CASES["RGCPKFDT4"], FORECAST_RESTART_SECONDS["RGCPKFDT4"], RESTART_CASES["RGCPKFDT4"] = (6 * 3600, 3 * 3600), 11520, (10080, 10080, 10080)

# RGPOG, RGPOGP4: RGCPTHAG and RGCPTHAGP4 with RGPOT's streams: taod5502d and taod5503d from GOCART's aerosols (validate_first_record)
STREAMS_CASES.update({"RGPOG": "RGCPTHAG", "RGPOGP4": "RGCPTHAGP4"})
CASES.update({case: CASES[STREAMS_CASES[case]] for case in ("RGPOG", "RGPOGP4")})

# RGZT28, RGZT34, RGCPZT28, RGCPZT34: 55 levels to 28 and 34 km. The longwave radiation adds a layer every 4 hPa above the model's
# top, so their number follows from it. RGN's phases: 6 h, the restart from 03:10
TOP_CASES = {f"{prefix}ZT{top}": top for prefix in ("RG", "RGCP") for top in (28, 34)}
for _case, _top in TOP_CASES.items():
    same_set_up(_case, "RGCPN" if _case.startswith("RGCP") else "RGN")
    LEVEL_CASES[_case] = (55, 1000 * _top)

# SCSED63T: SCSED63 on a mesh 40 times SC's, with 120 s: 0.38 s per metre of its 317 m layers
same_set_up("SCSED63T", "SCSED63")
RAIN_SCALES = {"SCSED63T": 40}
LONG_CASES["SCSED63T"] = (1200, 600)  # 10 steps, the checkpoint at 00:12

# ---- Every option set on 48 ranks (ci/rgsets48/README.md) ----------------------------------------------------------------
# <case>P48: the option set of a one-rank case with every model run on RGNP48's kind of partition, one block of every size from 1 to 40
# cells and eight large ones. One form: a forecast of 12 steps that keeps the state after steps 1, 2 and 10 (OFF_STATES), 10 steps with the
# suite's own options where these show that the set acted, and a restart run where the one-rank case has one. More steps, or another start, only
# where the option acts later (SET_STEPS, SET_STARTS). RGNMP ran before this was so and keeps its four phases, SCLES and SCTKE have SC's.
_SETS = (
    "RGKF", "RGNMP", "RGOV", "RGOFF", "RGTHA", "RGSST", "RGCPKF", "RGCPNMP", "RGCPTHA", "RGCPOV", "RGCPOFF", "RGCPSST", "RGTHAG",
    "RGCPTHAG", "RGIV", "RGCPIV", "RGTDK", "RGCFT", "RGSFC", "RGCAM", "RGRE", "RGMYNN", "RGCPTDK", "RGCPNTK", "RGCPCFT", "RGCPCAM",
    "RGCPYSU", "RGCPYSO", "RGCPRRE", "RGSND", "RGCPSND", "RGKFSND", "RGOML", "RGUGWP", "RGNGW", "RGIAU", "RGURB",
    *SURFACE_CASES, *SWITCH_CASES, *CADENCE_CASES,
    "RGIVA", "RGIVB", "RGIVC", "RGIVN", "RGCPIVA", "RGCPIVB", "RGIVDY", "RGCPIVDY", "RGDYA", "RGDYB", "RGDYC", "RGDYD", "RGCPDYA",
    "RGMYL", "RGMYP", "RGMYM", "RGMYB", "RGMYC", "RGMYT", "RGMY2", *NOAHMP_CASES,
    "RGOVLN", "RGOVLR", "RGOVLM", "RGOVLE", "RGOVLX", "RGOVLEL", "RGOVLXL", "RGMPT", "RGNMIC", "RGGRN",
    "RGXLW", "RGXMP", "RGXLSM", "RGCPXLW", "RGCPXMP", "RGCPXLSM", "SCLES", "SCTKE")
# the cases with the phases `steps`, `forecast` and, RGNMP, a restart run: forecast, history, checkpoint, restart run in seconds
SET_KEPT = {"RGNMP": (21600, 10800, 11520, 10080), "SCLES": (900, 300, 456, 0), "SCTKE": (900, 300, 456, 0)}
_NIGHT = tuple(case for case, on in SURFACE_CASES.items() if "config_deepsoiltemp_update" in on) + ("RGSST", "RGCPSST")
_YEAR = ("RGYE", "RGCPYE", "RGCPNMPYE", "RGCAMYE", "RGSSTYE")
# (steps of the forecast, step the restart run starts from) where it is not (12, 6) at 720 s, (12, 7) at the other steps
SET_STEPS = {
    # from 23:00; midnight, when the day's and the year's means are taken, is in both runs
    **{case: (12, 4) for case in (*_NIGHT, *_YEAR)},
    # the absorptivities every 6 h; the restart must be at such a time
    **{case: (42, 36) for case in ("RGCAM", "RGCPCAM")},
    # the buckets are looked at every 50 minutes: four times, so that 2 mm of rain have fallen somewhere
    **{case: (20, 10) for case in ("RGOV", "RGCPOV", "RGCDBS", "RGCPCDBS")},
    "RGGRN": (31, 25),  # the alarm at 05:00
    "RGIAU": (40, 34),  # the window's end at 06:00 in both runs
    # hourly calls: a second one after the restart; RGIVB: convection every 90 minutes
    **{case: (16, 7) for case in ("RGCPIV", "RGCPIVA", "RGCPIVB", "RGIVDY", "RGCPIVDY")}, "RGIVB": (26, 10),
    # 24 h. The year's mean is written in the step that starts 145 steps after the start: in both runs, and before the last checkpoint of both
    "RGSSTYE": (146, 73)}
SET_STARTS = {**{case: datetime(2026, 10, 11, 23) for case in _NIGHT}, **{case: datetime(2024, 12, 31, 23) for case in _YEAR},
              "RGSSTYE": datetime(2024, 12, 31)}  # a whole day before the deep soil's year ends (YE_DAY)
SET_SURFACE = 3600  # s between the surface files: RGSST's six-hourly files under hourly names
_GENERATED = ("rgkf", "rgnmp", "rgov", "rgoff", "rgtha", "rgcft", "rgsfc", "rgtdk", "rgre", "rgsst", "rgcpsst", "rgcpov", "rgcpoff",
              "rgurb")  # the packages with MPAS's generated namelist: config_dt 720 s; the others: 600 s
SET_CASES = {}
SET_FORMS = {}  # the one-rank set-up of a case with these lengths, no reference of its own: its case
_RANK_TABLES = ("PARALLEL_CASES", "STREAMS_CASES", "POOL_RANK_CASES", "DEFAULT_STREAM_CASES", "SINGLE_PARALLEL", "RANK_PARALLEL",
                "ONE_TRIAL_CASES", "NO_STEPS_CASES", "STATIC_CASES", "SET_STEPS", "SET_STARTS", "SET_CASES", "SET_FORMS", "SET_KEPT", "_SETS", "_NIGHT", "_YEAR",
                "KF_MESH_CASES", "FIELD_CASES", "SURFACE_PARALLEL")


def set_step(base):
    """config_dt of a one-rank RG case: its own line, or its package's."""
    text = (Path(__file__).resolve().parent / RG_PACKAGES[base][0] / "namelist.atmosphere").read_text()
    return int(float(dict((*INTERVAL_CASES.get(base, ()), *DYN_CASES.get(base, ()))).get("config_dt") or re.search(r"config_dt *= *([0-9.]+)", text)[1]))


def set_form(base, lengths=None):
    """<base>SHORT: the one-rank case with the lengths and the start of its case on 48 ranks; `lengths`: forecast, history, checkpoint, restart run in s."""
    short = f"{base}SHORT"
    for name, table in list(globals().items()):
        if name in _RANK_TABLES or name.strip("_") != name.strip("_").upper() or type(table) not in (dict, tuple) or base not in table:
            continue
        if type(table) is dict:
            table[short] = table[base]
        else:
            globals()[name] = table + (short,)
    if lengths is None:
        dt = set_step(base)
        steps, first = SET_STEPS.get(base, (12, 6 if dt == 720 else 7))
        first = first if base in RESTART_CASES else steps
        lengths = steps * dt, steps * dt, first * dt, (steps - first) * dt
        SET_FORMS[short] = base
    LONG_CASES[short], FORECAST_RESTART_SECONDS[short] = lengths[:2], lengths[2]
    if base in RESTART_CASES:
        RESTART_CASES[short] = (lengths[3],) * 3
    if base in SFC_CASES:
        start = SET_STARTS.get(base, datetime(2026, 10, 12))
        every = 21600 if base == "RGSSTYE" else SET_SURFACE
        SFC_CASES[short] = (every, tuple((SFC_CASES["RGSST"][1][n][0], f"SST:{start + timedelta(seconds=n * every):%Y-%m-%d_%H}")
                                         for n in range(lengths[0] // every + 1)))
    return short


def on_48_ranks(case, base, cells, lengths=None):
    PARALLEL_CASES[case], CASES[case] = (set_form(base, lengths), 48), CASES[base]
    SIZED_PARTITIONS[case], SWAP_GIB[case] = every_size(cells), 16


for _base in _SETS:
    _case = f"{_base}P48"
    on_48_ranks(_case, _base, 40962 if _base == "RGURB" else 28080 if _base.startswith("SC") else 10242, SET_KEPT.get(_base))
    SET_CASES[_case] = _base
# What else CPPMPAS 1.2.2 ran on fewer than 18 cells, with the suites' own options or one change: the year end, steps of 1200 s, a mesh
# of variable resolution, fields and forms of output streams outside MPAS's defaults. The same form of 12 steps,
# the year ends from 23:00; the three with other output streams keep their two runs of 24 steps
MORE_SETS = {f"{base}P48": base for base in ("RGYE", "RGCPYE", "RGCPNMPYE", "RGCAMYE", "RGSSTYE", "RGOVLELYE", "RGDT20", "RGCPDT20", "RGKFDT20",
                                             "RGCPTHADT20")}
for _case, _base in MORE_SETS.items():
    on_48_ranks(_case, _base, 10242)
MORE_SETS["RGV48P48"] = "RGV48"  # defined where the published static file is (RGV48B below)
for _case, _base in (("RGPOMP48", "RGNP48"), ("RGPOPP48", "RGCPNP48"), ("RGSTRP48", "RGNMPP48")):
    STREAMS_CASES[_case] = _base
    CASES[_case] = CASES[_base]
    SWAP_GIB[_case] = 16
    MORE_SETS[_case] = _base
POOL_RANK_CASES.update({"RGPOMP48": "RGNP48", "RGPOPP48": "RGCPNP48"})  # ci/rgpop4's streams
# What shows that the option acted. By default the phase `suite`: the same 10 steps with the suite's own options must end in another state.
# "same": MPAS reads the option nowhere, so the state must be the same. The others change a field later, checked in the checkpoints of the
# forecast and of the restarted run (validate_set). RGSND, RGCPSND, RGKFSND: the sounding files (validate)
SUITE_PHASE = "suite"
SUITE_EVIDENCE = {"suite", "same"}
SET_EVIDENCE = {f"{base}P48": ("sounding",) for base in ("RGSND", "RGCPSND", "RGKFSND")}
SET_EVIDENCE["RGNMICP48"] = ("same",)
SET_EVIDENCE["RGSSTYEP48"] = ("tlag", "year")
SET_EVIDENCE["RGGRNP48"] = ("green",)  # vegfra is that of the day: it does not change before midnight
for _base, _on in {**SURFACE_CASES, "RGSST": tuple(SURFACE_SET.values()), "RGCPSST": tuple(SURFACE_SET.values())}.items():
    SET_EVIDENCE[f"{_base}P48"] = tuple(kind for key, kind in (("config_sstdiurn_update", "suite"), ("config_sst_update", "sst"),
                                                               ("config_deepsoiltemp_update", "tlag")) if key in _on)
for _base in ("RGOV", "RGCPOV"):
    SET_EVIDENCE[f"{_base}P48"] = ("suite", "buckets")
for _base in ("RGCDBS", "RGCPCDBS"):
    SET_EVIDENCE[f"{_base}P48"] = ("buckets",)
for _base in ("RGCDBK", "RGCPCDBK"):
    SET_EVIDENCE[f"{_base}P48"] = ("buckets printed",)


# ---- One option set off the mesh it ran on (ci/rgmesh/README.md) ----------------------------------------------------------
# ---- The ends of the suites' ranges that no run had reached (ci/rgend/README.md); none has run ----------------------------
# <suite>LS: RGL's package on a circle of 240-km cells, the smallest region cut so far; S15: at 15 s. MPAS-Limited-Area gives the bytes pinned
# here from x1.10242's static file on a workstation too, where it also gives those of RGL's published files
END_RUNS = {720: (6 * 3600, 3 * 3600, 3 * 3600, 3 * 3600), 15: (3600, 1800, 1500, 2100)}  # forecast, history, checkpoint, restart run
END_REGION = ("x1.10242.static.nc", "Name: rgls\nType: circle\nPoint: 40.0, 20.0\nradius: 1200000.0\n",
              "3b93c4644a8698256606d136d01bed88655e1fe6072990d4a965a14902367692", "fc07a354092d6e1406a6684ef28b433d3cd78ac27a63f90523063d7ec24d6990")
# <suite>VS: x1.10242 drawn towards the south pole by a conformal map (icosahedron.py): a global mesh with a meshDensity other than 1 and
# 10,242 cells of 182 to 279 km. The phase `operators` makes its geometry, the surface is that of the nearest cells of x1.10242
STRETCHED = {}  # case: the factor between the largest and the smallest scale is its square
STRETCH, STRETCH_MESH, STRETCH_LENGTH = 1.1, "s11.10242", "181903.3"
END_CASES = {}  # case: config_dt
# The static file of x5.30210 from RGV48's first release, whose static phase it is (ci/inputs.sh): it takes about an hour to make
OFF_STATIC = "x5.30210.static.nc"
for _suite in ("RG", "RGCP"):
    for _dt in (720, 15):
        _tail = "" if _dt == 720 else f"S{_dt}"
        for _case in (f"{_suite}LS{_tail}", f"{_suite}VS{_tail}"):
            END_CASES[_case] = _dt
            RG_CASES += (_case,)
            LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case] = END_RUNS[_dt][:2], END_RUNS[_dt][2]
            RESTART_CASES[_case] = (END_RUNS[_dt][3],) * 3
            if _suite == "RGCP":
                CP_CASES += (_case,)
                THOMPSON_CASES += (_case,)
            PARALLEL_CASES[f"{_case}P4"] = (_case, 4)
        _case = f"{_suite}LS{_tail}"
        CASES[_case] = CASES[f"{_case}P4"] = (7, "x1.10242_static.tar.gz", "rgls.static.nc")
        RG_PACKAGES[_case], LBC_CASES[_case] = ("rgl", "rgls.graph.info"), (21600, LBC_CASES["RGL"][1][:2])
        REGION_CASES[_case], REGION_DT[_case] = END_REGION, f"{_dt}.0"
        _case = f"{_suite}VS{_tail}"
        CASES[_case] = CASES[f"{_case}P4"] = (7, "x1.10242_static.tar.gz", f"{STRETCH_MESH}.static.nc")
        RG_PACKAGES[_case] = ("rg60", f"{STRETCH_MESH}.graph.info")
        MESH_CASES[_case] = (STRETCH_MESH, f"{_dt}.0", STRETCH_LENGTH)
        TINY_CASES[_case], STRETCHED[_case] = 10242, STRETCH
        METIS_PARTITIONS[f"{_case}P4"] = METIS_DIR.parent / "rgend" / f"{STRETCH_MESH}.part.4"
        # x5.30210 itself, RGV48R's and RGCPV48's package: 15 s to the step after the second radiation call, 720 s for 12 steps
        _case = f"{_suite}V48S{_dt}"
        END_CASES[_case] = _dt
        CASES[_case], RG_PACKAGES[_case], SWAP_GIB[_case] = (*CASES["RGV48"][:2], OFF_STATIC), RG_PACKAGES["RGV48"], SWAP_GIB["RGV48"]
        RG_CASES += (_case,)
        LONG_CASES[_case] = (12 * 720,) * 2 if _dt == 720 else (2100, 2100)
        FORECAST_RESTART_SECONDS[_case] = LONG_CASES[_case][0]
        if _suite == "RGCP":
            CP_CASES += (_case,)
            THOMPSON_CASES += (_case,)
    # x1.40962 on 1, 2 and 4 ranks with a restart: for several GPUs
    _case = f"{_suite}120R"
    END_CASES[_case] = 720
    CASES[_case], RG_PACKAGES[_case], SWAP_GIB[_case] = CASES[f"{_suite}120"], RG_PACKAGES[f"{_suite}120"], 16
    RG_CASES += (_case,)
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = END_RUNS[720][:2], END_RUNS[720][2], (END_RUNS[720][3],) * 3
    if _suite == "RGCP":
        CP_CASES += (_case,)
        THOMPSON_CASES += (_case,)
    for _ranks in (2, 4):
        PARALLEL_CASES[f"{_case}P{_ranks}"], CASES[f"{_case}P{_ranks}"], SWAP_GIB[f"{_case}P{_ranks}"] = (_case, _ranks), CASES[_case], 16
    # RGL60 and RGCPL60 on two ranks, one with all cells but one: the largest block a limited area can have
    PARALLEL_CASES[f"{_suite}L60P2"], CASES[f"{_suite}L60P2"] = (f"{_suite}L60", 2), CASES[f"{_suite}L60"]
    SIZED_PARTITIONS[f"{_suite}L60P2"], SWAP_GIB[f"{_suite}L60P2"] = (74553, 1), SWAP_GIB["RGL60"]
ONE_CELL_BLOCKS = ("RGL60P2", "RGCPL60P2")  # which cell: one_cell_block
# mesoscale_reference on a uniform fine region on several ranks: RGLT0375's 3.75 km at 20 s
PARALLEL_CASES["RGLT0375P4"], CASES["RGLT0375P4"] = ("RGLT0375", 4), CASES["RGLT0375"]
METIS_PARTITIONS["RGLT0375P4"], SWAP_GIB["RGLT0375P4"] = METIS_DIR / "rgcpf.graph.info.part.4", 16

# <case><kind>: the option set of the one-rank case <case> on another kind of mesh, short. The package, mesh and step are those of the case
# OFF_KINDS names. One run of 12 steps, which also writes the state after steps 1, 2 and 10 (OFF_STATES), with the usual files at its end; no
# step runs twice. OFF_ALL_PHASES, the four that ran before this was so: steps 0-10, the phase `suite`, 12 steps, a restart run of 6 from step 6
OFF_KINDS = {"M60": "RG60", "M120": "RG120", "MV": "RGV48", "ML": "RGL", "ML60": "RGL60", "M240": "RG"}
OFF_DT = {"M60": 360, "M120": 720, "MV": 240, "ML": 720, "ML60": 360, "M240": 600}
OFF_ALL_PHASES = ("RGCPNMPM120", "RGNMPMV", "RGREML", "RGCPRREML")
OFF_STATES = (1, 2, 10)
_OVERLAP = ("RGOVLE", "RGOVLEL", "RGOVLX", "RGOVLXL", "RGOVLM", "RGOVLN", "RGOVLR")
_SURFACE = ("RGSST", "RGSUS", "RGSUSD", "RGSUST", "RGSUD", "RGSUT", "RGSUDT", "RGOSALB", "RGOSSNO")  # what the model reads or changes at the surface
_SURFACE_CP = tuple(case.replace("RG", "RGCP", 1) for case in _SURFACE)
_MYNN = ("RGMY2", "RGMYP", "RGMYC", "RGMYM", "RGMYT", "RGMYB")
# mesoscale_reference on global meshes; _UNIFORM: accepted on uniform ones only
_GLOBAL = (*_OVERLAP, *_SURFACE, "RGSND", "RGIAU", "RGTDK", "RGOSCU", "RGOFF", "RGOSGW", "RGXLSM", "RGNMP", "RGNMA", "RGURB", "RGRE", "RGTHA", "RGXMP",
           "RGMPT", "RGNMIC", "RGOML", "RGOSCLD", "RGCAM", "RGXLW", "RGOSYSU")
_UNIFORM = ("RGCDBS", "RGCDCU", "RGCDPBL", "RGCDLW", "RGCDRAD", "RGOV", "RGUGWP", "RGNGW", "RGMYNN", "RGCFT", "RGSFC")
OFF_CASES = {f"{base}{kind}": (base, kind) for kind, bases in {
    "M60": _GLOBAL + _UNIFORM,
    # RGGRN: its alarm at 05:00 is 51 steps of 60 km away, more than a job has time for
    "M120": ("RGGRN", *_SURFACE_CP, *_MYNN, "RGCPSND", "RGCPCDBS", "RGCPCDCU", "RGCPCDPBL", "RGCPCDLW", "RGCPCDRAD", "RGCPOV", "RGCPNTK", "RGCPTDK",
             "RGCPOSCU", "RGCPOFF", "RGCPOSGW", "RGCPXLSM", "RGCPNMP", "RGCPRRE", "RGCPXMP", "RGCPYSO", "RGCPYSU", "RGCPCFT", "RGCPOSCLD", "RGCPCAM",
             "RGCPXLW"),
    "M240": ("RGCPIVF",),
    "MV": ("RGGRN", *_GLOBAL),
    "ML": ("RGGRN", *_OVERLAP, *_SURFACE, "RGRE", "RGMPT", "RGNMIC", "RGOML", "RGOSYSU", *_SURFACE_CP, *_MYNN, "RGCPRRE"),
    "ML60": ("RGDYL", "RGDYM", "RGDYO", "RGCPIVF"),
}.items() for base in bases}
# The year end of the option sets that have one, as further one-phase cases (ci/rgaxis/README.md); their dates: START_CASES below
YE_OFF = {f"{base}{kind}": (base, kind) for kind, bases in {
    "M60": ("RGCAMYE", "RGSSTYE", "RGOVLELYE"),
    "M120": ("RGCAMYE", "RGSSTYE", "RGOVLELYE", "RGCPNMPYE"),
    "MV": ("RGCAMYE", "RGSSTYE", "RGOVLELYE", "RGCPNMPYE")}.items() for base in bases}
OFF_CASES.update(YE_OFF)
# no divisor of an hour: a step from 23:00 on must lie less than half a step before midnight (ci/rgsstye/README.md)
YE_DT = {"RGSSTYEM60": 350, "RGSSTYEM120": 700, "RGSSTYEMV": 236}
# The year's mean is the sum of the days' means divided by their number, so a day must have ended before the year does. The first step of a run
# from 00:00 ends one (it lies on midnight): these start at 2024-12-31_00:00 and run past the next midnight, with steps 0-10 as a phase of their
# own, not a state after every step. At 60 km that is 247 steps of up to 6 minutes, more than a job has time for: RGSSTYEM60 starts at 23:00,
# and MPAS divides 0 by 0: the year's mean becomes NaN in every column, nothing else does (validate_set, evidence "no year").
YE_DAY = {"RGSSTYEM120": 126, "RGSSTYEMV": 370}  # case: steps
OFF_SURFACE = 3600  # s between the surface files: RGSST's six-hourly files under hourly names, so that a short run reads the next one


def off_lengths(base, kind):
    """(steps of the forecast, step of the checkpoint the restart run starts from or None) of a case of OFF_CASES."""
    dt = OFF_DT[kind]
    if f"{base}{kind}" in OFF_ALL_PHASES:
        return 12, 6
    if f"{base}{kind}" in YE_DAY:
        return YE_DAY[f"{base}{kind}"], None
    if f"{base}{kind}" in YE_OFF:  # from 23:00 past midnight
        return 20 if kind == "MV" else 12, None
    if base == "RGGRN":  # the alarm at 05:00
        return 5 * 3600 // dt + 1, None
    if kind == "ML" and base in ("RGOSALB", "RGCPOSALB"):  # it is night over the region until 04:00
        return 30, None
    if base in ("RGOV", "RGCPOV", "RGCDBS", "RGCPCDBS"):  # the buckets are looked at every 50 minutes: twice
        return max(12, -(-6000 // dt) + 1), None
    if base in SOUNDING_CASES or base in SFC_CASES:  # the soundings and the surface file of 00:00 and 01:00
        return max(12, 3600 // dt + 2), None
    return 12, None


def off_evidence(base, kind):
    """What must show that the option acted (validate_set): a field; where none tells, "reference": the runs of the same option set elsewhere, most
    of them against the suite's own options (ci/rgsets48's phase `suite`)."""
    if f"{base}{kind}" in OFF_ALL_PHASES:
        return ("suite",)
    if base == "RGSSTYE":
        return "sst", "tlag", "year" if f"{base}{kind}" in YE_DAY else "no year"
    if base in SOUNDING_CASES:
        return ("sounding",)
    if base == "RGGRN":
        return ("green",)
    if base in ("RGCDBS", "RGCPCDBS", "RGOV", "RGCPOV"):
        return ("buckets",)
    if base in ("RGOSSNO", "RGCPOSSNO", "RGOFF", "RGCPOFF"):
        return ("snoalb",)
    if base == "RGURB":
        return ("urban", "reference")
    if base in SURFACE_CASES or base in SFC_CASES:
        on = SURFACE_CASES.get(base, tuple(SURFACE_SET.values()))
        return tuple(name for key, name in (("config_sst_update", "sst"), ("config_deepsoiltemp_update", "tlag")) if key in on) or ("reference",)
    return ("reference",)


def package_options(base):
    """The lines of &physics in which the package of `base` differs from ci/rg's, those that stage_rg leaves in it."""
    lines = []
    for directory in (RG_PACKAGES[base][0], "rg"):
        text = (Path(__file__).resolve().parent / directory / "namelist.atmosphere").read_text()
        body = re.search(r"(?ms)^&physics[ \t]*\n(.*?)^/", text)[1]
        lines.append(dict(re.split(r"\s*=\s*", line.strip(), maxsplit=1) for line in body.splitlines()))
    changed = {key: value for key, value in lines[0].items() if lines[1].get(key) != value and key != "config_physics_suite"}
    kept = CADENCE_CASES.get(base) or SURFACE_CASES.get(base) or (SWITCH_CASES[base],) if base in (
        *CADENCE_CASES, *SURFACE_CASES, *SWITCH_CASES) else tuple(changed)
    return tuple((key, value) for key, value in changed.items() if key in kept)


for _case, (_base, _kind) in OFF_CASES.items():
    same_set_up(_case, OFF_KINDS[_kind])
    for _table in (LBC_CASES, REGION_CASES, REGION_DT):
        if OFF_KINDS[_kind] in _table:
            _table[_case] = _table[OFF_KINDS[_kind]]
    if _case in LBC_CASES:
        LBC_CASES[_case] = (21600, LBC_CASES["RGL"][1][:2])
    if _kind == "MV" and _case in OFF_ALL_PHASES:
        STATIC_CASES += (_case,)
    elif _kind == "MV":
        CASES[_case] = (*CASES[_case][:2], OFF_STATIC)
    if _base in CP_CASES:
        CP_CASES += (_case,)
    if _base in THOMPSON_CASES:
        THOMPSON_CASES += (_case,)
    if _case not in NO_STEPS_CASES and _case not in (*OFF_ALL_PHASES, *YE_DAY):
        NO_STEPS_CASES += (_case,)
    for _table in (OPTION_CASES, CAM_CASES, MYNN_CASES, NOAHMP_CASES, UGWP_CASES, IAU_CASES, DYN_CASES, SOUNDING_CASES, SOUNDING_DIRS):
        if _base in _table:
            _table[_case] = _table[_base]
    if _base in OML_CASES:
        OML_CASES += (_case,)
    _steps, _first = off_lengths(_base, _kind)
    _dt = YE_DT.get(_case, OFF_DT[_kind])
    LONG_CASES[_case] = (_steps * _dt, _steps * _dt)
    FORECAST_RESTART_SECONDS[_case] = (_first or _steps) * _dt
    if _first:
        RESTART_CASES[_case] = ((_steps - _first) * _dt,) * 3
    if _base in SFC_CASES:
        _every = 21600 if _case in YE_DAY else OFF_SURFACE
        SFC_CASES[_case] = (_every, tuple((SFC_CASES["RGSST"][1][n][0], f"SST:{datetime(2026, 10, 12) + timedelta(seconds=n * _every):%Y-%m-%d_%H}")
                                          for n in range(_steps * _dt // _every + 1)))
    if _options := tuple((key, value) for key, value in INTERVAL_CASES.get(_base, ()) if key != "config_dt") + (
            package_options(_base) if _base in RG_CASES and _base not in (*DYN_CASES, "RGCPIVF") else ()):
        INTERVAL_CASES[_case] = _options
    if _case in YE_DT:
        INTERVAL_CASES[_case] = (*INTERVAL_CASES.get(_case, ()), ("config_dt", f"{_dt}.0"))
    SWAP_GIB[_case] = max(SWAP_GIB.get(_case, 0), 48 if _kind == "M60" else 16)
    if _kind == "M60" or _case == "RGNMPMV":
        # one trial a job. 60 km: 12 steps of 200 s (Intel) to 372 s (AMD) in double precision; x5.30210: an hour of static phase a trial.
        # GiB: RG60's and RG30's kind of files without the initdump, the inputs, the image
        ONE_TRIAL_CASES += (_case,)
        DISK_GIB[_case] = 40 if _kind == "M60" else 36
    if _case in YE_DAY:  # 370 steps of 20 s on AMD: two trials would come near the end of a job
        ONE_TRIAL_CASES += (_case,)
        DISK_GIB[_case] = 20


def drop_nml(text, key):
    """The namelist without the line that sets `key`."""
    match = assignment(text, key)
    if not match:
        raise ValueError(f"Missing {key}")
    start = text.rindex("\n", 0, match.start()) + 1
    end = text.index("\n", match.end()) + 1
    if text[start:end].strip() != match[0].strip():
        raise ValueError(f"{key} shares its line")
    return text[:start] + text[end:]


def met_name(case):
    return RG_MET_NAMES.get(case, RG_MET[1])
CI_DIR = Path(__file__).resolve().parent
STEPS = 10
STAMP = "$Y-$M-$D_$h.$m.$s"
BISECTION_TEMPLATE = f"step.{STAMP}.nc"
# The build's precision (ci/host.sh FLAVOUR): the bisection and initdump streams are written in it, and every float
# of every output has its size.
FLAVOUR = os.environ.get("FLAVOUR", "double")
STREAM_PRECISION = {"double": "double", "single": "single"}[FLAVOUR]
FLOAT_BYTES = {"double": 8, "single": 4}[FLAVOUR]
# Prognostic state (u, w, rho_zz, theta_m, scalars) and the diagnosed rho, theta and pressure_p.
BISECTION_FIELDS = ("xtime", "Time", "u", "w", "rho_zz", "theta_m", "rho", "theta", "pressure_p")
# Fields that atm_mpas_init_block (src/core_atmosphere/mpas_atm_core.F:366-617) computes before the first step and
# that no package stream writes: written once, at the initial time (the first stream write of atm_core_run,
# mpas_atm_core.F:701, after the init block), by the short run's "initdump" stream. Mesh-pool fields are
# time-invariant; the diag and state fields are those of time level 1 after the init block and the initial
# atm_compute_solve_diagnostics / mpas_reconstruct (mpas_atm_core.F:507-563). The stream only reads memory: it
# changes no computed value, and every other output of the run is unchanged.
INITDUMP_TEMPLATE = "initdump.nc"
INITDUMP_FIELDS = (
    "xtime",
    # atm_compute_signs, inverses, atm_adv_coef_compression, atm_couple_coef_3rd_order
    "invAreaCell", "invDvEdge", "invDcEdge", "invAreaTriangle", "edgesOnCell_sign", "edgesOnVertex_sign",
    "zb_cell", "zb3_cell", "kiteForCell", "advCellsForEdge", "nAdvCellsForEdge", "adv_coefs", "adv_coefs_3rd",
    # atm_initialize_deformation_weights, atm_compute_mesh_scaling, atm_compute_damping_coefs, bdy masks
    "deformation_coef_c2", "deformation_coef_s2", "deformation_coef_cs", "deformation_coef_c", "deformation_coef_s",
    "meshScalingDel2", "meshScalingDel4", "meshScalingRegionalCell", "meshScalingRegionalEdge",
    "etp", "etm", "ewp", "ewm", "specZoneMaskCell", "specZoneMaskEdge", "specZoneMaskVertex", "nearestRelaxationCell",
    # atm_init_coupled_diagnostics
    "theta_m", "rho_zz", "ru", "rw", "rho_p", "rtheta_base", "rtheta_p", "exner", "exner_base", "pressure_p",
    "pressure_base",
    # initial atm_compute_solve_diagnostics and mpas_reconstruct
    "v", "rho_edge", "vorticity", "divergence", "ke", "pv_edge", "pv_vertex", "pv_cell", "gradPVt", "gradPVn",
    "uReconstructX", "uReconstructY", "uReconstructZ", "uReconstructZonal", "uReconstructMeridional",
)
PHASES = ("init", "steps", "forecast")
CP_PHASES = ("tables",) + PHASES
STATIC_PHASES = ("static",) + PHASES
INIT_CORE_PHASES = (OPERATORS_PHASE, "static", "init", "lbc", "sfc", "iau")  # run by init_atmosphere_model


def plan_phases(plan):
    """The run directories of a trial in run order (plans without "phases" have the three of PHASES)."""
    return tuple(plan.get("phases", PHASES))
PACKAGE_PREFIXES = ("namelist.", "streams.", "stream_list.")


def stream(root, name):
    items = [item for item in root if isinstance(item.tag, str) and item.get("name") == name]
    if len(items) != 1:
        raise ValueError(f"Expected one {name} stream, got {len(items)}")
    return items[0]


def interval(value):
    """MPAS interval '[D_]h:m:s' or 's' in seconds."""
    if value.strip().isdigit():
        return int(value)
    days, sep, rest = value.strip().rpartition("_")
    h, m, s = (int(field) for field in rest.split(":"))
    return ((int(days) if sep else 0) * 24 + h) * 3600 + m * 60 + s


def duration(seconds):
    minutes, s = divmod(seconds, 60)
    hours, m = divmod(minutes, 60)
    days, h = divmod(hours, 24)
    return f"{days}_{h:02}:{m:02}:{s:02}"


def assignment(text, key):
    matches = list(re.finditer(rf"(?im)^([ \t]*{key}[ \t]*=[ \t]*)([^!,\r\n]+)", text))
    if len(matches) > 1:
        raise ValueError(f"{key} is set more than once")
    return matches[0] if matches else None


def nml_value(text, key):
    match = assignment(text, key)
    if not match:
        raise ValueError(f"Missing {key}")
    return match[2].strip().strip("'\"")


def set_nml(text, key, value):
    match = assignment(text, key)
    if not match:
        raise ValueError(f"Missing {key}")
    old = match[2].rstrip()
    return text[:match.start(2)] + value + text[match.start(2) + len(old):]


def add_nml(text, after, key, value):
    """A new line 'key = value' after the line that sets `after`, with its indentation."""
    if assignment(text, key):
        raise ValueError(f"{key} is already set")
    match = assignment(text, after)
    if not match:
        raise ValueError(f"Missing {after}")
    end = text.index("\n", match.end()) + 1
    return text[:end] + f"{match[1].split(after)[0]}{key} = {value}\n" + text[end:]


def flat_name(path):
    if not path or Path(path).name != path or path in {".", ".."}:
        raise ValueError(f"Expected a file name without directories, got {path!r}")
    return path


def extract_geog(downloads):
    """Extract the geographic data sets once per run under GEOG_DIR (both trials read the same files)."""
    marker = GEOG_DIR / ".complete"
    if marker.is_file():
        return
    GEOG_DIR.mkdir(parents=True)
    for name in GEOG_DATASETS:
        with tarfile.open(downloads / f"{name}.tar.bz2", "r:bz2") as source:
            members = source.getmembers()
            tops = {Path(m.name).parts[0] for m in members if Path(m.name).parts}
            if tops != {name}:
                raise ValueError(f"{name}.tar.bz2 holds {sorted(tops)}, expected one directory {name}")
            source.extractall(GEOG_DIR, members=members, filter="data")
    marker.write_text("\n".join(GEOG_DATASETS) + "\n")


def extract_ugwp(downloads):
    """Extract NCAR's topo_ugwp data set once per run under GEOG_DIR (its two directories topo_ugwp_2.5m and
    topo_ugwp_30s, which the init's GSL orography code reads)."""
    archive, tops_expected = UGWP_TOPO
    marker = GEOG_DIR / ".complete-ugwp"
    if marker.is_file():
        return
    GEOG_DIR.mkdir(parents=True, exist_ok=True)
    with tarfile.open(downloads / archive, "r:gz") as source:
        members = source.getmembers()
        tops = {Path(m.name).parts[0] for m in members if Path(m.name).parts}
        if tops != set(tops_expected):
            raise ValueError(f"{archive} holds {sorted(tops)}, expected {list(tops_expected)}")
        source.extractall(GEOG_DIR, members=members, filter="data")
    marker.write_text("\n".join(tops_expected) + "\n")


def cut_region(case, downloads, package, check=True):
    """The static file and the graph file of a REGION_CASES case: MPAS-Limited-Area's create_region, unmodified."""
    source_name, points, *sums = REGION_CASES[case]
    _, archive, mesh = CASES[case]
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        with tarfile.open(downloads / make_mesh.CUT_ARCHIVES[0], "r:gz") as source:
            source.extractall(work / "tool", filter="data")
        tool, = (work / "tool").iterdir()
        with tarfile.open(downloads / archive, "r:gz") as source:
            for member in source.getmembers():
                if member.isfile() and Path(member.name).name == source_name:
                    with source.extractfile(member) as data, (work / source_name).open("xb") as out:
                        shutil.copyfileobj(data, out)
        (work / "region.pts").write_text(points)
        subprocess.run([sys.executable, tool / "create_region", "region.pts", source_name], cwd=work, check=True,
                       stdout=subprocess.DEVNULL)
        names = (mesh, RG_PACKAGES[case][1])
        digests = [make_mesh.sha256(work / name) for name in names]  # both, before either file is moved
        for name, digest in zip(names, digests, strict=True):
            print(f"{case}: {digest}  {name}", flush=True)
        if check and digests != sums:
            raise ValueError(f"{case}: the SHA-256 of {names} are {digests}, pinned {sums}")
        for name in names:
            shutil.move(work / name, package / name)


def cut_made(package, case):
    """The region of a case whose global mesh the job made itself: cut in the package, the global static file removed."""
    import netCDF4 as nc

    source_name, points, *_ = REGION_CASES[case]
    names = (CASES[case][2], RG_PACKAGES[case][1])
    with tempfile.TemporaryDirectory(dir=package.parent) as work:
        work = Path(work)
        with tarfile.open(package / REGION_TOOL, "r:gz") as source:
            source.extractall(work / "tool", filter="data")
        tool, = (work / "tool").iterdir()
        shutil.move(package / source_name, work / source_name)
        (work / "region.pts").write_text(points)
        subprocess.run([sys.executable, tool / "create_region", "region.pts", source_name], cwd=work, check=True, stdout=subprocess.DEVNULL)
        with nc.Dataset(work / names[0]) as data:
            cells = len(data.dimensions["nCells"])
        if cells != REGION_CELLS[case]:
            raise ValueError(f"{case}: the region has {cells} cells, expected {REGION_CELLS[case]}")
        for name in names:
            print(f"{case}: {make_mesh.sha256(work / name)}  {name}", flush=True)
            shutil.move(work / name, package / name)
    (package / REGION_TOOL).unlink()  # the package is published, the tool has no licence


def region_facts(case, downloads, out):
    """The files of a REGION_CASES case cut into `out`, their SHA-256, and what CPPMPAS's limits need: the cells and the spacing."""
    import netCDF4 as nc
    import numpy as np

    if case not in REGION_CASES:
        raise ValueError(f"{case} is not one of {', '.join(REGION_CASES)}")
    out.mkdir(parents=True)
    cut_region(case, downloads, out, check=False)
    with nc.Dataset(out / CASES[case][2]) as data:
        data.set_auto_maskandscale(False)
        print(f"{case}: nCells {len(data.dimensions['nCells'])}, nEdges {len(data.dimensions['nEdges'])}, "
              f"nVertices {len(data.dimensions['nVertices'])}")
        radius = float(data.getncattr("sphere_radius"))
        scale = 6371229.0 / radius if radius < 1.0e6 else 1.0  # NCAR's static files are on the Earth, its grid files on the unit sphere
        for name, factor in (("dcEdge", scale), ("meshDensity", 1.0)):
            values = np.asarray(data.variables[name][:], dtype=np.float64) * factor
            if not np.isfinite(values).all():
                raise ValueError(f"{case}: {name} is not finite")
            print(f"{case}: {name} {values.min():.9g} to {values.max():.9g}")
        if "nominalMinDc" in data.variables:
            print(f"{case}: nominalMinDc {float(data.variables['nominalMinDc'][...]):.9g}")
    if REGION_CASES[case][2:] == (None, None):
        print(f"{case}: put the two SHA-256 into REGION_CASES (ci/cases.py), nCells into CPPMPAS's row of {case}")


def tiny_source(case):
    """The static file a TINY_CASES mesh takes its surface from."""
    return "x1.10242.static.nc" if case in STRETCHED or case in BETWEEN_MESHES else TINY_SOURCE[1]


# ---- Dates, aerosol input, analysis update, output forms and idealized meshes that no run had (ci/rgaxis/README.md); none has run ----
START_CASES = {}  # case: config_start_time in place of the package's, with RG's analysis staged under that date
for _case, _base, _start, _runs in (
        # the end of a common year (2025): 26 h, the restart from 22:00 across midnight
        ("RGYC", "RGYE", datetime(2025, 12, 31), (26 * 3600, 13 * 3600, 22 * 3600, 4 * 3600)),
        ("RGCPYC", "RGCPYE", datetime(2025, 12, 31), (26 * 3600, 13 * 3600, 22 * 3600, 4 * 3600)),
        # the end of February of a common year, and the day of the year 181 to 182
        ("RGFEB", "RGYE", datetime(2025, 2, 28), (26 * 3600, 13 * 3600, 22 * 3600, 4 * 3600)),
        ("RGCPFEB", "RGCPYE", datetime(2025, 2, 28), (26 * 3600, 13 * 3600, 22 * 3600, 4 * 3600)),
        ("RGJUL", "RGYE", datetime(2025, 6, 30), (26 * 3600, 13 * 3600, 22 * 3600, 4 * 3600)),
        ("RGCPJUL", "RGCPYE", datetime(2025, 6, 30), (26 * 3600, 13 * 3600, 22 * 3600, 4 * 3600)),
        # a restart at 60 km and on x4.163842: from step 6 of 12, from step 7 of 14
        ("RG60R", "RG60L", None, (12 * 360, 12 * 360, 6 * 360, 6 * 360)),
        ("RGVRHR", "RGVRH", None, (2100, 2100, 1050, 1050)),
        ("RGCPVRHR", "RGCPVRH", None, (2100, 2100, 1050, 1050)),
        # RGYE's year end on x5.30210: 2 h from 23:00, the restart from 23:48
        ("RGYEV48", "RGV48R", datetime(2024, 12, 31, 23), (7200, 3600, 12 * 240, 18 * 240)),
        ("RGCPYEV48", "RGCPV48", datetime(2024, 12, 31, 23), (7200, 3600, 12 * 240, 18 * 240)),
        # RGLY's February 29 with convection_permitting, its phases and its clock options
        ("RGCPLY", "RGLY", datetime(2024, 2, 28, 18), None),
        # config_IAU_option at both ends of config_dt: 15 s inside the window; 1200 s to 09:00, the restart from 06:20, after the window
        ("RGIAUS15", "RGIAU", None, (600, 300, 315, 285)),
        ("RGIAUDT20", "RGIAU", None, (9 * 3600, 3 * 3600, 22800, 9600)),
        # GOCART's aerosols at the ends of config_dt that RGCPTHA has
        ("RGCPTHAGS15", "RGCPTHAS15", None, None),
        ("RGCPTHAGDT20", "RGCPTHADT20", None, None)):
    same_set_up(_case, _base)
    if _start:
        START_CASES[_case] = f"{_start:%Y-%m-%d_%H}:00:00"
        RG_MET_NAMES[_case] = f"FILE:{_start:%Y-%m-%d_%H}"
    if _runs:
        LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = _runs[:2], _runs[2], (_runs[3],) * 3
for _case in ("RGYEV48", "RGCPYEV48"):  # the static file from RGV48's release, as part B's
    CASES[_case] = (*CASES["RGV48"][:2], OFF_STATIC)
for _case, (_base, _) in YE_OFF.items():
    _start = datetime(2025, 1, 1) if _base == "RGOVLELYE" else datetime(2024, 12, 31, 0 if _case in YE_DAY else 23)
    # RGOVLELYE: the days of the year up to 181, not the crossing
    START_CASES[_case], RG_MET_NAMES[_case] = f"{_start:%Y-%m-%d_%H}:00:00", f"FILE:{_start:%Y-%m-%d_%H}"
    if _case in SFC_CASES:
        _every, _files = SFC_CASES[_case]
        SFC_CASES[_case] = (_every, tuple((_file, f"SST:{_start + timedelta(seconds=n * _every):%Y-%m-%d_%H}") for n, (_file, _) in enumerate(_files)))
CLOCK_CASES += ("RGCPLY",)
STATIC_CASES += ("RGVRHR", "RGCPVRHR")
SHORT_CASES.update({"RGVRHR": 2100, "RGCPVRHR": 2100})
SWAP_GIB["RG60R"] = 48
DISK_GIB.update({"RG60R": 40, "RGVRHR": 53, "RGCPVRHR": 56, "RGCP60": 48})  # 8 more than RGVRH and RGCPVRH: a history file, a checkpoint and what the restart run writes; RGCP60 has the cells of RGCPVRH
# RGCP60 in double: 10,937 s of forecast a trial on Intel (run 52252282698), so two trials do not fit in a job
ONE_TRIAL_CASES += ("RG60R", "RGVRHR", "RGCPVRHR", "RGCP60")
CP_CASES += ("RGCPLY",)
THOMPSON_CASES += ("RGCPLY",)
for _case, _dt in (("RGIAUS15", "15.0"), ("RGIAUDT20", "1200.0")):
    IAU_CASES[_case], INTERVAL_CASES[_case] = IAU_CASES["RGIAU"], (("config_dt", _dt),)
GOCART_CASES += ("RGCPTHAGS15", "RGCPTHAGDT20")
PARALLEL_CASES["RGTHAGP2"], CASES["RGTHAGP2"] = ("RGTHAG", 2), CASES["RGTHAG"]
# RGCPL on RGLRP2's two blocks: convection_permitting on a limited area on 2 ranks
for _case in ("RGCPLP2", "RGCPLRP2"):  # and its restart from 09:00
    SIZED_PARTITIONS[_case] = SIZED_PARTITIONS["RGLRP2"]
    PARALLEL_CASES[_case], CASES[_case] = (_case[:-2], 2), CASES[_case[:-2]]
# RGSTR's output forms with convection_permitting; their intervals are whole steps of RGNMP's 720 s, not of RGCPNMP's 600 s
STREAMS_CASES["RGCPSTR"], CASES["RGCPSTR"] = "RGCPNMP", CASES["RGCPNMP"]
STREAMS_DT = {"RGCPSTR": 720}
# the same forms on RGL's limited area, either suite. RGLB, RGCPLB: RGL and RGCPL with steps 0-10 and a restart phase, for prepare_streams
for _case, _base, _long in (("RGLSTR", "RGLB", "RGL"), ("RGCPLSTR", "RGCPLB", "RGCPL")):
    same_set_up(_base, _long)
    LBC_CASES[_base] = LBC_CASES[_long]
    FORECAST_RESTART_SECONDS[_base], RESTART_CASES[_base] = 54000, (32400,) * 3
    STREAMS_CASES[_case], CASES[_case] = _base, CASES[_base]
STREAM_FORMS = ("RGSTR", "RGSTRP4", "RGSTRP48", "RGCPSTR", "RGLSTR", "RGCPLSTR")
# RGPOMP2's and RGPOPP2's streams (RGDG's fields with them) on 2,562 cells and on x5.30210. RGV48B, RGCPV48B: RGV48R and RGCPV48 with the published static file
for _base, _long in (("RGV48B", "RGV48R"), ("RGCPV48B", "RGCPV48")):
    same_set_up(_base, _long)
    CASES[_base] = (*CASES["RGV48"][:2], OFF_STATIC)
on_48_ranks("RGV48P48", "RGV48B", 30210)
# One trial a job, as both CPU vendors run them anyway; RGNMPP48 has run with two
ONE_TRIAL_CASES += tuple(case for case in (*SET_CASES, *MORE_SETS) if case != "RGNMPP48")
for _case, _base in {"RGPOM480": "RG480", "RGPOP480": "RGCP480", "RGPOMV48": "RGV48B", "RGPOPV48": "RGCPV48B"}.items():
    POOL_RANK_CASES[_case] = STREAMS_CASES[_case] = _base
    CASES[_case] = CASES[_base]
    if _base in SWAP_GIB:
        SWAP_GIB[_case] = SWAP_GIB[_base]
# The baroclinic wave off NCAR's mesh: JW's package on 642 cells (icosahedron.py), with 26 and with 41 levels; the mountain wave with 41 levels
JW_GRIDS = {"JW642": 642, "JW642L41": 642, "JW642DT": 642}
TIME_STEP_CASES["JW642DT"] = "720.0"
CASES.update({case: (*CASES["JW"][:2], f"x1.{cells}.grid.nc") for case, cells in JW_GRIDS.items()})
CASES["MWNL41"] = CASES["MW"]
SC_LEVEL_CASES.update({"JW642L41": 41, "MWNL41": 41})
# MW and SC on another plane: Y2 twice as many cells (the periodic mesh put beside itself), D2 twice the spacing and the diffusion length at the same step
PLANE_CASES = {"MWY2": ("MW", 1), "MWD2": ("MW", 2), "SCY2": ("SC", 1), "SCD2": ("SC", 2)}
for _case, (_base, _) in PLANE_CASES.items():
    same_set_up(_case, _base)
    if _base == "SC":
        LONG_CASES[_case] = (900, 300)
# Limited areas around a five-sided cell of the 30- and 15-km meshes (ci/rgfive/README.md): RGL60's set-up with steps 0-10 and a restart phase.
# The circles' centres: the five-sided cell with the most convection and the one with sea ice at the highest latitude. The two meshes have them at other
# places. x1.2621442 is symmetric about the equator, where the region tool's search for the nearest cell never ends: centres a few km beside the cell
FIVE_MESHES = {30: ("x1.655362", "180.0", 840000.0, {"": (26.565, -102.953), "I": (90.0, 0.0)}),
               15: ("x1.2621442", "90.0", 420000.0, {"": (0.04, 58.33), "I": (-58.25, 90.07)})}
FIVE_SUMS = {  # static file, graph file
    "rglf30": ("503727e15a90e139431615a0698ce790cf2e282098836082d359d05ae896461b", "6be4827d38a9cc67dac29e64f7294399d2ae73af6dde8dc63375548c5726ff29"),
    "rglf30i": ("00d34cdbfd47b77aabd388f4e7f17397fba016c0642bad655d7627c92956b4d5", "8ac233e81359e4702fb3dfc22ccc6e72ab7acc2252d6e4ecfbd02733b0a36ec9"),
    "rglf15": ("609fc921af6643a424e4e5624ed72da61ed0e1255ef0f4ef20e53aed1f795e54", "6ac29d187908974c9d34f110e4bcdeb9f860e18eaf510cbd07f47f85f0dbb116"),
    "rglf15i": ("4c2dd24a6b3e8cbcb3dafc4271f515862aa7f588d42a76df09a77c123bcbdea6", "9c6a8f784fed02663a304a845e2be956e52b9d25a3bc17b5671929420a0d8bb1")}
FIVE_CASES = {}  # case: (km, place)
for _km, (_mesh, _dt, _radius, _places) in FIVE_MESHES.items():
    for _place, (_lat, _lon) in _places.items():
        _name = f"rglf{_km}{_place.lower()}"
        for _case in (f"RGLF{_km}{_place}", f"RGCPLF{_km}{_place}"):
            FIVE_CASES[_case] = (_km, _place)
            CASES[_case], RG_PACKAGES[_case] = (7, f"{_mesh}_static.tar.gz", f"{_name}.static.nc"), ("rgl", f"{_name}.graph.info")
            REGION_CASES[_case] = (f"{_mesh}.static.nc", f"Name: {_name}\nType: circle\nPoint: {_lat}, {_lon}\nradius: {_radius}\n",
                                   *FIVE_SUMS[_name])
            REGION_DT[_case], LBC_CASES[_case], SWAP_GIB[_case] = _dt, LBC_CASES["RGL60"], SWAP_GIB["RGL60"]
            LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (6 * 3600, 3600), 3 * 3600, (3 * 3600,) * 3
            RG_CASES += (_case,)
            if _case.startswith("RGCP"):
                CP_CASES += (_case,)
                THOMPSON_CASES += (_case,)
# RGLF30I on rg_partition's four longitude sectors, which meet at the five-sided cell: it is rank 1's, its neighbours are on all four ranks
PARALLEL_CASES["RGLF30IP4"], CASES["RGLF30IP4"], SWAP_GIB["RGLF30IP4"] = ("RGLF30I", 4), CASES["RGLF30I"], SWAP_GIB["RGLF30I"]
AXIS_CASES = (*START_CASES, *FIVE_CASES, "RGLF30IP4", "RG60R", "RGVRHR", "RGCPVRHR", "RGLSTR", "RGCPLSTR", "RGPOM480", "RGPOP480", "RGPOMV48", "RGPOPV48", *PLANE_CASES, "RGIAUS15", "RGIAUDT20", "RGCPTHAGS15", "RGCPTHAGDT20", "RGTHAGP2", "RGCPLP2", "RGCPLRP2", "RGCPSTR", *JW_GRIDS, "MWNL41")
for _short, _base in SET_FORMS.items():
    if _base in SET_STARTS:
        START_CASES[_short], RG_MET_NAMES[_short] = f"{SET_STARTS[_base]:%Y-%m-%d_%H}:00:00", f"FILE:{SET_STARTS[_base]:%Y-%m-%d_%H}"

# ---- One option off its set, the clock's end between two steps, 127 levels, cycling (ci/rgone/README.md) -------------------
# RGMPTH: RGN with the suite's Thompson scheme of convection_permitting. RGNL127, RGCPNL127: RGN and RGCPN with 127 levels under the 30-km top
for _case, _base in {"RGNM": "RGN", "RGCPNM": "RGCPN", "RGLOG": "RGN", "RGLUS": "RGDYL", "RGMPTH": "RGN", "RGNL127": "RGN", "RGCPNL127": "RGCPN",
                     "RGDAC": "RGN", "RGCPDAC": "RGCPN", "RGSTP": "RGN", "RGDUR": "RGN", "SCNM": "SC", "SCMIX": "SC"}.items():
    same_set_up(_case, _base)
DYN_CASES.update({case: (("config_monotonic", "false"),) for case in ("RGNM", "RGCPNM")})
# RGLUS: RGL's region and options without the split, with 180 s for the whole step. MPAS divides the relaxation zone's filter by config_dt whatever the
# split; on RGL's mesh MPAS fails without the split and with the default config_relax_zone_divdamp_coef of 6.0, and runs with 2.0 (ci/rgone/README.md)
DYN_CASES["RGLUS"] = (("config_dt", "180.0"), ("config_split_dynamics_transport", "false"), ("config_relax_zone_divdamp_coef", "2.0"))
LBC_CASES["RGLUS"] = LBC_CASES["RGDYL"]
RESTART_CASES["RGLUS"] = (10620, 10620, 10620)  # 03:03 to 06:00, 59 steps of 180 s
# RGLUSC: without the split too, but with the default coefficient, on RGLTC's region: there meshDensity weakens the filter to a fifth, which is stable. 360 s
same_set_up("RGLUSC", "RGLTC")
FINE_CASES["RGLUSC"], LBC_CASES["RGLUSC"] = (360, *FINE_CASES["RGLTC"][1:]), LBC_CASES["RGLTC"]
STATIC_CASES += ("RGLUSC",)
DYN_CASES["RGLUSC"] = (("config_split_dynamics_transport", "false"),)
# options of &printout, each with the option its line follows
PRINT_CASES = {"RGLOG": (("config_print_global_minmax_vel", "false", None), ("config_print_global_minmax_sca", "true", "config_print_global_minmax_vel"))}
IDEAL_OPTIONS = {"SCNM": ("config_monotonic", "false"), "SCMIX": ("config_mix_scalars", "true")}
THOMPSON_CASES += ("RGMPTH",)
OPTION_CASES["RGMPTH"] = (("config_microp_scheme", "'mp_thompson'"),)
LEVEL_CASES.update({case: (127, None) for case in ("RGNL127", "RGCPNL127")})
# the restart run with config_do_DAcycling = true: MPAS couples the state again from u, w, theta and rho (mpas_atm_core.F:522)
CYCLE_CASES = ("RGDAC", "RGCPDAC")
# The clock's end lies END_SECONDS before the last step's: 01:55:00 with steps of 600 s, so that the 12th step passes it. RGSTP gives it by config_stop_time,
# RGDUR by config_run_duration. `end`, a stream with output_interval "final_only", is written after that step
SHORT_ENDS = {"RGSTP": 300, "RGDUR": 300}
END_ONLY = ("u", "theta", "rho", "surface_pressure")
for _case in SHORT_ENDS:
    LONG_CASES[_case] = (7200, 3600)
    RESTART_CASES.pop(_case)
NO_STEPS_CASES += tuple(SHORT_ENDS)
PARALLEL_CASES["RGUGWPP4"], CASES["RGUGWPP4"] = ("RGUGWP", 4), CASES["RGUGWP"]
# Options outside the references' sets (ci/rgone/README.md): of &damping, each with the option its line follows; the transport by
# config_positive_definite; the third-order Runge-Kutta scheme
for _case, _base in {"RGRAY": "RGN", "RGRAY2": "RGN", "RGCAMD": "RGN", "RGCAMD8": "RGN", "RGPDF": "RGN", "MWRK3": "MW", "SCRK3": "SC",
                     "RGLRK3": "RGDYL", "SCMPT": "SC", "SCBUK": "SC"}.items():
    if _case in CASES or _case in PARTITION_DIR_CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
DAMPING_CASES = {
    "RGRAY": (("config_rayleigh_damp_u", "true", "config_xnutr"),),
    "RGRAY2": (("config_rayleigh_damp_u", "true", "config_xnutr"), ("config_rayleigh_damp_u_timescale_days", "2.0", "config_rayleigh_damp_u"),
               ("config_number_rayleigh_damp_u_levels", "10", "config_rayleigh_damp_u_timescale_days")),
    "RGCAMD": (("config_mpas_cam_coef", "0.2", "config_xnutr"),),
    "RGCAMD8": (("config_mpas_cam_coef", "0.2", "config_xnutr"), ("config_number_cam_damping_levels", "8", "config_mpas_cam_coef")),
}
DYN_CASES["RGPDF"] = (("config_monotonic", "false"), ("config_positive_definite", "true"))
IDEAL_OPTIONS.update({case: ("config_time_integration_order", "3") for case in ("MWRK3", "SCRK3")})
DYN_CASES["RGLRK3"], LBC_CASES["RGLRK3"] = (("config_time_integration_order", "3"),), LBC_CASES["RGDYL"]
# options of &physics with Kessler's microphysics alone, each with the option its line follows
IDEAL_PHYSICS = {
    "SCMPT": (("config_microphysics_top", "8000.0", "config_microp_scheme"),),
    "SCBUK": (("config_bucket_update", "'00:05:00'", None), ("config_bucket_rainnc", "0.1", "config_bucket_update")),
}
# RGLESV: RGN with the 3-d Smagorinsky model, which mixes the scalars too and takes the surface layer's fluxes; not run yet
same_set_up("RGLESV", "RGN")
DYN_CASES["RGLESV"] = (("config_les_model", "'3d_smagorinsky'"), ("config_les_surface", "'varying'"), ("config_mix_scalars", "true"))
# SCTKESP: SCTKE with three dynamics steps to one of the transport; not run yet
same_set_up("SCTKESP", "SCTKE")
LES_CASES["SCTKESP"] = LES_CASES["SCTKE"]
IDEAL_PHYSICS["SCTKESP"] = (("config_split_dynamics_transport", "true", None), ("config_dynamics_split_steps", "3", None))

# ---- Time steps between and beyond the references' (ci/rgstep/README.md); none has run ------------------------------------
# <case>: the case it differs from in config_dt alone, and that step. One run without a restart, of STEP_LENGTH's steps: the state after steps 1, 2 and 10,
# the usual files at its end, and the second call of the radiation, in the first step that starts at or after 00:30, with one step or more after it
NEW_STEPS = {
    # the smallest global meshes, whose references have 1800 s
    "RG642D10": ("RG642", 600), "RGCP642D10": ("RGCP642", 600), "RG162S15": ("RG162", 15), "RGCP162S15": ("RGCP162", 15), "RG92S15": ("RG92", 15), "RGCP92S15": ("RGCP92", 15),
    "RG480D25": ("RG480", 1500), "RGCP480D25": ("RGCP480", 1500), "RG120DT20": ("RG120", 1200), "RGCP120DT20": ("RGCP120", 1200),
    "RGS15": ("RGN", 15), "RGDT3": ("RGN", 180), "RGDT25": ("RGN", 1500), "RGCPS15": ("RGCPN", 15), "RGCPDT6": ("RGCPN", 360), "RGCPDT25": ("RGCPN", 1500),
    "RGKFDT3": ("RGKF", 180), "RGTHADT6": ("RGTHA", 360), "RGTHADT10": ("RGTHA", 600),
    # NINT(config_dt / 90 s) calls of the aerosol-aware Thompson scheme a step: 1, 1, 2, 3, 4, 7 and 10
    "RGCPTHAS90": ("RGCPTHA", 90), "RGCPTHADT2": ("RGCPTHA", 120), "RGCPTHAS135": ("RGCPTHA", 135), "RGCPTHADT5": ("RGCPTHA", 300), "RGCPTHAD315": ("RGCPTHA", 315),
    "RGCPTHAD585": ("RGCPTHA", 585), "RGCPTHADT15": ("RGCPTHA", 900),
    # between two references of the same set-up (ci/rgbetween/README.md)
    "RGCPD15": ("RGCPN", 900), "RGSSTD11": ("RGSST", 660), "RGCP480S130": ("RGCP480", 130)}
STEP_LENGTH = {_dt: max(12, -(-1800 // _dt) + 2) for _, _dt in NEW_STEPS.values()}
STEP_LENGTH.update({120: 18, 135: 18})  # RGCPTHADT2, RGCPTHAS135
for _case, (_base, _dt) in NEW_STEPS.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case] = (STEP_LENGTH[_dt] * _dt,) * 2, STEP_LENGTH[_dt] * _dt
    RESTART_CASES.pop(_case, None)
    if _base in MESH_CASES:
        MESH_CASES[_case] = (MESH_CASES[_base][0], f"{_dt}.0", MESH_CASES[_base][2])
        if _base in TINY_CASES:
            TINY_CASES[_case] = TINY_CASES[_base]
    else:
        INTERVAL_CASES[_case] = (*INTERVAL_CASES.get(_base, ()), ("config_dt", f"{_dt}.0"))
SWAP_GIB.update({"RG120DT20": 16, "RGCP120DT20": 16})
# Kain-Fritsch must have started somewhere within 63 minutes (validate_nca)
STEP_LENGTH_KF = 21
LONG_CASES["RGKFDT3"], FORECAST_RESTART_SECONDS["RGKFDT3"] = (STEP_LENGTH_KF * 180,) * 2, STEP_LENGTH_KF * 180
NCA_CASES["RGKFDT3"] = 1800
# RGSSTD11: past the surface stream's second read, in the first step that starts at or after 06:00 (the 34th)
SFC_CASES["RGSSTD11"] = (21600, SFC_CASES["RGSST"][1][:2])  # 00 and 06 UTC
LONG_CASES["RGSSTD11"], FORECAST_RESTART_SECONDS["RGSSTD11"] = (36 * 660,) * 2, 36 * 660
# RGCP480S130: one Thompson call of 130 s, whose branch `dt > 120` must have work (WARM_CASES), in DT130's number of steps
LONG_CASES["RGCP480S130"], FORECAST_RESTART_SECONDS["RGCP480S130"] = (60 * 130,) * 2, 60 * 130
WARM_CASES += ("RGCP480S130",)

# Those of them whose settings also have to start again: steps 0-10, a forecast with a checkpoint, and the restart run from it to the forecast's end.
# <case>: the base, config_dt, the forecast's steps, the step of the checkpoint, which lies between two calls of the radiation (every 30 minutes)
BETWEEN_STEPS = {"RGD12": ("RGN", 720, 12, 6), "RGCPD12": ("RGCPN", 720, 12, 6), "RGCPTHAD12": ("RGCPTHA", 720, 12, 6), "RGCPTHAD30": ("RGCPTHA", 30, 62, 31),
                 "RGKFD15": ("RGKF", 900, 12, 5), "RG480S600": ("RG480", 600, 12, 5), "RGCP480S600": ("RGCP480", 600, 12, 5),
                 "RG120D10": ("RG120", 600, 12, 5)}
# More steps that ordinary runs take on these meshes. At 1800 s every step calls the radiation. 120 s takes 18 steps, for a call before the checkpoint and one after it
USUAL_STEPS = {"RGD15": ("RGN", 900, 12, 5), "RGCPD15R": ("RGCPN", 900, 12, 5), "RGD30": ("RGN", 1800, 12, 5), "RGCPD30": ("RGCPN", 1800, 12, 5),
               **{f"{base}D{name}": (base, dt, 12, first) for base in ("RG480", "RGCP480") for name, dt, first in (("12", 720, 6), ("15", 900, 5), ("40", 2400, 5))},
               "RGCP120D10": ("RGCP120", 600, 12, 5), **{f"{base}D{name}": (base, dt, 12, first) for base in ("RG120", "RGCP120") for name, dt, first in (("6", 360, 7), ("15", 900, 5))},
               **{f"{base}{name}": (base, dt, steps, first) for base in ("RGV48R", "RGCPV48") for name, dt, steps, first in (("S120", 120, 18, 10), ("S180", 180, 12, 7))}}
BETWEEN_STEPS.update(USUAL_STEPS)
for _case, (_base, _dt, _steps, _first) in BETWEEN_STEPS.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (_steps * _dt,) * 2, _first * _dt, ((_steps - _first) * _dt,) * 3
    if _base in MESH_CASES:
        MESH_CASES[_case] = (MESH_CASES[_base][0], f"{_dt}.0", MESH_CASES[_base][2])
        if _base in TINY_CASES:
            TINY_CASES[_case] = TINY_CASES[_base]
    else:
        INTERVAL_CASES[_case] = (*INTERVAL_CASES.get(_base, ()), ("config_dt", f"{_dt}.0"))
NCA_CASES["RGKFD15"] = 1800
SWAP_GIB.update({case: 16 for case, (base, *_) in BETWEEN_STEPS.items() if base in ("RG120", "RGCP120")})
STATIC_CASES += tuple(case for case, (base, *_) in BETWEEN_STEPS.items() if base in STATIC_CASES)

# ---- Rank counts and blocks between the references' (ci/rgbetween/README.md); none has run ---------------------------------
# <case>: the one-rank case whose runs it repeats, and the owned cells of each rank. Smallest and largest block lie within those of the references on
# both sides, and the owned counts have the remainders by 4 that these have. RGLT15B4 is on 4 ranks, as RGLT15P4 and RGLT15M4 are
_BETWEEN_12 = (41, 617, 617, 618, 618, 619, 619, 620, 621, 622, 623, 4007)
_BETWEEN_V48 = {3: (7552, 7553, 15105), 6: (3762, 4720, 4721, 4723, 4731, 7553)}
BETWEEN_RANKS = {
    "RGD12P4": ("RGD12", None), "RGCPD12P4": ("RGCPD12", None),  # None: rg_partition's longitude sectors, the blocks of RGP4 and RGCPP4
    **{f"{base}P{len(sizes)}": (base, sizes) for base in ("RGN", "RGCPN")
       for sizes in ((1262, 1500, 1501, 1603, 1815, 2561), _BETWEEN_12, (1, *(208,) * 24, *(207,) * 6, 4007))},
    **{f"{base}P12": (base, _BETWEEN_12) for base in ("RGIV", "RGCPIV")},
    **{f"{base}P{ranks}": (base, sizes) for base in ("RGV48R", "RGCPV48") for ranks, sizes in _BETWEEN_V48.items()},
    **{f"{base}P3": (base, (905, 905, 1811)) for base in ("RGLR", "RGCPL")},
    "RGLRP6": ("RGLR", (5, 598, 599, 599, 599, 1221)), "RGCPLRP6": ("RGCPLR", (1, 466, 466, 466, 467, 1755)),
    "RGCPF03P6": ("RGCPF03", (1, 598, 598, 599, 599, 1980)), "RGCPF06P10": ("RGCPF06", (265, 373, 373, *(374,) * 6, 1120)),
    "RGLT15B4": ("RGLT15", (419, 1147, 1148, 1661)), "RGLT15P10": ("RGLT15", (1, 336, *(339,) * 6, 343, 1661)),
    "RGCPVLP6": ("RGCPVL", (1, 737, 737, 738, 738, 2792)),
    "RG60LP4": ("RG60L", None)}  # as RG60LP2
for _case, (_base, _sizes) in BETWEEN_RANKS.items():
    if _case in CASES or _case in PARALLEL_CASES:
        raise ValueError(f"{_case} is already a case")
    CASES[_case], PARALLEL_CASES[_case] = CASES[_base], (_base, len(_sizes) if _sizes else 4)
    if _sizes:
        SIZED_PARTITIONS[_case] = _sizes
    SWAP_GIB[_case] = max(16, SWAP_GIB.get(_base, 0))

# ---- The idealized cases with other steps, levels, meshes, ranks and split rain (ci/rgideal/README.md); none has run ------
IDEAL_CASES = {  # case: the case whose set-up it takes, (forecast, history) in s or None for the base's own
    "JWDT3": ("JW", (2160, 1080)), "JWDT750": ("JW", (9000, 4500)), "JW30": ("JW", (4500, 4500)), "JW30S180": ("JW", (1800, 1800)),
    "JW642L4": ("JW642", None), "JW642L256": ("JW642", None), "MWDT1": ("MW", (1200, 600)), "MWDT2": ("MW", (1200, 600)), "MWDT7": ("MW", (1400, 700)),
    "MWNL4": ("MW", (360, 180)), "MWNL25": ("MW", (360, 180)), "MWNL256": ("MW", (360, 180)),
    "SCDT1": ("SC", (900, 300)), "SCDT2": ("SC", (900, 300)), "SCDT6": ("SC", (900, 300)), "SCLESDT6": ("SCLES", (900, 300)), "SCTKEDT6": ("SCTKE", (900, 300)),
    "SCY6": ("SC", (36, 18)), "SCSED90": ("SCSED", (1080, 540)), "SCSED129": ("SCSED", (900, 300)), "SCLESSED": ("SCLES", (900, 300)), "SCTKESED": ("SCTKE", (900, 300))}
for _case, (_base, _lengths) in IDEAL_CASES.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
    if _base in LES_CASES:
        LES_CASES[_case] = LES_CASES[_base]
    if _lengths:
        LONG_CASES[_case] = _lengths
TIME_STEP_CASES.update({"JWDT3": "180.0", "JWDT750": "750.0", "JW30S180": "180.0", "MWDT1": "1.0", "MWDT2": "2.0", "MWDT7": "7.0", "SCDT1": "1.0", "SCDT2": "2.0",
                        "SCDT6": "6.0", "SCLESDT6": "6.0", "SCTKEDT6": "6.0"})
SC_LEVEL_CASES.update({"JW642L4": 4, "JW642L256": 256, "MWNL4": 4, "MWNL25": 25, "MWNL256": 256, "SCSED129": 129})
JW_GRIDS.update({"JW642L4": 642, "JW642L256": 642})
# twice SC's spacing and diffusion length with twice its step; SCY6: SC's plane six times beside itself, 168,480 cells
PLANE_CASES.update({"SCDT6": ("SC", 2), "SCLESDT6": ("SCLES", 2), "SCTKEDT6": ("SCTKE", 2), "SCY6": ("SC", 1)})
PLANE_COPIES = {"SCY6": 6}
# make_rain on a mesh RAIN_SCALE times SC's, 60 s, with the LES models; SCSED90: 30 times, 90 s, 12 steps (MPAS ends in NaN after half an hour)
RAIN_CASES.update({"SCLESSED": None, "SCTKESED": None})
RAIN_SCALES["SCSED90"] = 30
# 15 s: the vertical diffusion is explicit, K dt / dz**2 = 500 * 15 / 155**2 = 0.31, as SCSED63's 0.30; with 30 s it was 0.62, above the limit of 0.5, and MPAS
# ended in NaN (runs 53150646255, 53150656064)
RAIN_SCALES["SCSED129"] = 5
# JW on NCAR's 30-km mesh: the static file's mesh brought back to the unit sphere that init_atmosphere's case 2 reads (unit_sphere)
JW_SPHERES = {case: ("x1.655362_static.tar.gz", "x1.655362.static.nc", "30000.0") for case in ("JW30", "JW30S180")}
CASES.update({case: (*CASES["JW"][:2], "x1.655362.grid.nc") for case in JW_SPHERES})
ONE_TRIAL_CASES += tuple(JW_SPHERES)  # ten steps in one phase that keeps the state after steps 1, 2 and 10: the files of two trials do not fit
SWAP_GIB.update({**{case: 60 for case in JW_SPHERES}, "SCY6": 16})  # estimates
DISK_GIB.update({case: 40 for case in JW_SPHERES})
IDEAL_PARALLEL = {"JWDTP2": ("JWDT", 2), "JWDTP8": ("JWDT", 8), "MWDT3P4": ("MWDT3", 4), "SCDT6P4": ("SCDT6", 4), "SCSEDP4": ("SCSED", 4)}  # NCAR's own partitions
PARALLEL_CASES.update(IDEAL_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in IDEAL_PARALLEL.items()})
# ---- Diffusion lengths, durations, dates, soundings, ranks and streams (ci/rgruns/README.md); none has run --------------------
# One run without a restart, of 12 steps (the soundings 25): the state after steps 1, 2 and 10, the usual files at its end
ONE_RUNS = {  # case: the case whose set-up it takes, config_dt in s, config_len_disp in m or None for the base's own
    "RG12L240": ("RG12", 600, 240000), "RG642L240": ("RG642", 600, 240000), "RGCP642L240": ("RGCP642", 600, 240000), "RGRE12L240": ("RGRE12C", 1200, 240000),
    "RGLEN16": ("RGN", 600, 16000), "RGCPLEN20": ("RGCPN", 600, 20000), "RG60DT20": ("RG60L", 1200, None), "RGV48S150": ("RGV48B", 150, None),
    "RGAPR": ("RGN", 600, None), "RGCPSEP": ("RGCPN", 600, None), "RGCAM1869": ("RGCAM", 600, None), "RGSND2": ("RGSND", 600, None), "RGCPSND2": ("RGCPSND", 600, None),
    "RGTHA120F12": ("RGTHA120", 720, None)}
for _case, (_base, _dt, _length) in ONE_RUNS.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
    LONG_CASES[_case] = ((25 if _base in SOUNDING_CASES else 12) * _dt,) * 2
    FORECAST_RESTART_SECONDS[_case] = LONG_CASES[_case][0]
    RESTART_CASES.pop(_case, None)
    if _base in MESH_CASES:
        MESH_CASES[_case] = (MESH_CASES[_base][0], f"{_dt}.0", f"{_length}.0" if _length else MESH_CASES[_base][2])
        if _base in TINY_CASES:
            TINY_CASES[_case] = TINY_CASES[_base]
    else:
        INTERVAL_CASES[_case] = (*INTERVAL_CASES.get(_base, ()), ("config_dt", f"{_dt}.0"), *((("config_len_disp", f"{_length}.0"),) if _length else ()))
ONE_TRIAL_CASES += ("RG60DT20",)
DISK_GIB["RG60DT20"] = 40
CAM_CASES["RGCAM1869"] = CAM_CASES["RGCAM"]
START_CASES.update({"RGAPR": "2026-04-15_23:30:00", "RGCPSEP": "2026-09-22_23:30:00", "RGCAM1869": "1869-02-28_00:00:00"})
RG_MET_NAMES.update({case: f"FILE:{START_CASES[case][:13]}" for case in ("RGAPR", "RGCPSEP", "RGCAM1869")})
STOP_CASES = ("RGAPR",)  # config_run_duration = 'none' and config_stop_time, the end of the last step
for _case in ("RGSND2", "RGCPSND2"):
    SOUNDING_CASES[_case], SOUNDING_DIRS[_case] = ("'02:00:00'", SOUNDING_CASES["RGSND"][1]), "rgsnd"
# Longer forecasts, with the usual files every 3 h and the checkpoint one step after the middle; their first hours have steps 0-10 already
LONGER_RUNS = {"RG60L6": ("RG60L", 6), "RG72": ("RG24", 72), "RGCP72": ("RGCP24", 72)}
for _case, (_base, _hours) in LONGER_RUNS.items():
    same_set_up(_case, _base)
    LONG_CASES[_case] = (_hours * 3600, 3 * 3600)
NO_STEPS_CASES += ("RG72", "RGCP72")
ONE_TRIAL_CASES += tuple(LONGER_RUNS)
DISK_GIB.update({"RG60L6": 40, "RG72": 20, "RGCP72": 20})  # estimates
# The increment's window of 6 h with a step that does not divide it: NINT(21600 / 595) = 36 steps have it, and the run started again after step 35 counts from 0
same_set_up("RGIAUD595", "RGIAU")
IAU_CASES["RGIAUD595"], INTERVAL_CASES["RGIAUD595"] = IAU_CASES["RGIAU"], (("config_dt", "595.0"),)
LONG_CASES["RGIAUD595"], FORECAST_RESTART_SECONDS["RGIAUD595"], RESTART_CASES["RGIAUD595"] = (39 * 595,) * 2, 35 * 595, (4 * 595,) * 3
# One-rank cases that only their case on several ranks uses. RGDT20H: RGDT20 with the checkpoint after step 9; RGLD6: RGL for 12 steps of 360 s
same_set_up("RGDT20H", "RGDT20")
FORECAST_RESTART_SECONDS["RGDT20H"], RESTART_CASES["RGDT20H"] = 9 * 1200, (9 * 1200,) * 3
same_set_up("RGLD6", "RGL")
LBC_CASES["RGLD6"], INTERVAL_CASES["RGLD6"], LONG_CASES["RGLD6"] = (21600, LBC_CASES["RGL"][1][:2]), (("config_dt", "360.0"),), (4320, 2160)
LBC_SIX_HOURS = (*LBC_SOUNDING_CASES, "RGLD6")  # one interval of boundary files
MORE_PARALLEL = {"RGDT20P2": ("RGDT20H", 2), "RGLD6P4": ("RGLD6", 4), "RGTHA120P4": ("RGTHA120F12", 4), "RGTHAD10P4": ("RGTHADT10", 4), "RGCP480P4": ("RGCP480", 4),
                 "DT130P4": ("DT130", 4), "RGTHAIP4": ("RGTHAI", 4), "RGTHAWP4": ("RGTHAW", 4), "RGNT4": ("RGN", 4), "RGCPNT4": ("RGCPN", 4)}
PARALLEL_CASES.update(MORE_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in MORE_PARALLEL.items()})
RANK0_AEROSOL = {"RGTHAIP4": "nifa", "RGTHAWP4": "nwfa"}  # the aerosol the init file holds, in the cells of rank 0 only: MPAS asks for its maximum over all ranks
# ci/rgpop4's streams: RGPOMP2's with 720 s, RGPOMP4's and RGPOPP4's on blocks of other sizes (RGPOPTP4: the cold start only)
SIZED_PARTITIONS.update({"RGNT4": (2558, 2559, 2562, 2563), "RGCPNT4": (2558, 2559, 2562, 2563)})
for _case, _base in {"RGPOM720P2": "RGNE2", "RGPOMTP4": "RGNT4", "RGPOPTP4": "RGCPNT4"}.items():
    POOL_RANK_CASES[_case] = STREAMS_CASES[_case] = _base
    CASES[_case] = CASES[_base]
STREAMS_DT["RGPOM720P2"] = 720
STREAMS_COLD += ("RGPOPTP4",)
# ---- Changed input files, the aerosols' climatology, and streams (ci/rginputs/README.md); none has run ---------------------
def twelve_steps(case, base, dt, forecast=None, history=None):
    """`case` runs as `base` does, but once, without a restart, 12 steps unless given; the state after steps 1, 2 and 10 stays (TWELVE_STEPS)."""
    global TWELVE_STEPS
    if case in CASES:
        raise ValueError(f"{case} is already a case")
    same_set_up(case, base)
    TWELVE_STEPS += (case,)
    LONG_CASES[case] = (forecast or 12 * dt, history or 12 * dt)
    FORECAST_RESTART_SECONDS[case] = LONG_CASES[case][0]
    RESTART_CASES.pop(case, None)
    INTERVAL_CASES[case] = (*INTERVAL_CASES.get(base, ()), ("config_dt", f"{dt}.0"))


TWELVE_STEPS = ()
# What rewrite_init changes in init_atmosphere's file before the first model run
INIT_CHANGES = {"RGNOSST": {"without": "sst"}, "RGCPNOSST": {"without": "sst"}, "RGCDF1": {"form": "NETCDF3_CLASSIC"}, "RGCDF2": {"form": "NETCDF3_64BIT_OFFSET"},
                **{f"RGSOIL{n}": {"soil": n} for n in (5, 6, 7, 8)}, "RGCPSOIL8": {"soil": 8}}
for _case in INIT_CHANGES:
    twelve_steps(_case, "RGCPN" if _case.startswith("RGCP") else "RGN", 600)
# The air of an init file made lighter towards one pole and heavier towards the other, until 1 % of the cells have a top pressure below the first
# value, in Pa, and 1 % above the second: RRTMG's longwave then adds 1 layer in some columns and 4 in others (scale_columns)
INIT_CHANGES["RGLW14"] = {"top": (590.0, 1410.0)}
twelve_steps("RGLW14", "RGN", 600, history=6 * 600)
# Uniform meshes between NCAR's (ci/rg12/README.md), 12 steps, the surface of x1.10242's nearest cells: the case it runs like, the cells, config_dt, config_len_disp
BETWEEN_MESHES = {"RG384": ("RG642", 4002, 600, 384000), "RG40": ("RG642", 368642, 240, 40000), "RGCP160D11": ("RGCP642", 23042, 660, 160000), "RGN10243": ("RG642", 10243, 480, 240000)}
for _case, (_base, _cells, _dt, _length) in BETWEEN_MESHES.items():
    twelve_steps(_case, _base, _dt)
    del INTERVAL_CASES[_case]  # MESH_CASES has the step
    MESH_CASES[_case], TINY_CASES[_case] = (f"x1.{_cells}", f"{_dt}.0", f"{_length}.0"), _cells
    CASES[_case], RG_PACKAGES[_case] = (7, "x1.10242_static.tar.gz", f"x1.{_cells}.static.nc"), ("rg60", f"x1.{_cells}.graph.info")
# RGL90 (ci/rgl/README.md): RGL's set-up on a circle of 20,018 cells cut out of a 90-km mesh, the icosahedron's edges in 85 parts
twelve_steps("RGL90", "RGL", 540)
del INTERVAL_CASES["RGL90"]
MESH_CASES["RGL90"], TINY_CASES["RGL90"], BETWEEN_MESHES["RGL90"] = ("x1.72252", "540.0", "90000.0"), 72252, ("RGL", 72252, 540, 90000)
CASES["RGL90"], RG_PACKAGES["RGL90"] = (7, "x1.10242_static.tar.gz", "rgl90.static.nc"), ("rgl", "rgl90.graph.info")
REGION_CASES["RGL90"] = ("x1.72252.static.nc", "Name: rgl90\nType: circle\nPoint: 40.0, 20.0\nradius: 6421000.0\n", None, None)
REGION_DT["RGL90"], REGION_CELLS = "540.0", {"RGL90": 20018}
LBC_CASES["RGL90"] = (21600, LBC_CASES["RGL"][1][:2])  # the boundaries at 00 and 06 UTC
REGION_TOOL = "region_tool.tar.gz"  # in the package: MPAS-Limited-Area for the cut before the init phase
# Two days of other weather (ci/rgdays/README.md): the case it runs like, the start, and the first-guess files in place of RG's
WEATHER = {"STM": ("2023-09-10_12", "2023-09-10_18", ("rg-gfs-20230910T12.wps", "rg-gfs-20230910T18.wps")),
           "WIN": ("2025-01-25_00", "2025-01-25_06", ("rg-gfs-20250125T00.wps", "rg-gfs-20250125T06.wps"))}
WEATHER_CASES = {"RG60STM": "STM", "RG60WIN": "WIN", "RGL60STM": "STM", "RGL60WINR": "WIN"}
STORMS = {"Daniel": (32.0, 21.5), "Lee": (21.75, -61.0)}  # the lowest sea-level pressure of both in the analysis of 2023-09-10 12 UTC
RG_RELEASES = {}  # the first-guess file in the `inputs` release, where it is not RG's
for _case, _day in WEATHER_CASES.items():
    _start, _next, _files = WEATHER[_day]
    if _case == "RGL60WINR":
        same_set_up(_case, "RGL60")
        LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (12 * 360,) * 2, 6 * 360, (6 * 360,) * 3
    else:
        twelve_steps(_case, "RGL60" if "L" in _case else "RG60L", 360)
    if "L" in _case:
        REGION_CASES[_case], REGION_DT[_case] = REGION_CASES["RGL60"], REGION_DT["RGL60"]
        LBC_CASES[_case] = (21600, ((_files[0], f"FILE:{_start}"), (_files[1], f"FILE:{_next}")))
    else:
        ONE_TRIAL_CASES += (_case,)
        SWAP_GIB[_case], DISK_GIB[_case] = SWAP_GIB["RG60R"], DISK_GIB["RG60R"]
    START_CASES[_case], RG_MET_NAMES[_case], RG_RELEASES[_case] = f"{_start}:00:00", f"FILE:{_start}", _files[0]
# RGCPL30 (ci/ulift/README.md): RGL30's mesh and step with convection_permitting. RG40: 0.56 of RG30's cells
twelve_steps("RGCPL30", "RGL30", 180)
REGION_CASES["RGCPL30"], REGION_DT["RGCPL30"], LBC_CASES["RGCPL30"] = REGION_CASES["RGL30"], REGION_DT["RGL30"], LBC_CASES["RGL30"]
CP_CASES += ("RGCPL30",)
THOMPSON_CASES += ("RGCPL30",)
ONE_TRIAL_CASES += ("RGCPL30", "RG40")
SWAP_GIB["RG40"] = 76
# RGCPL30 in double precision needs about 72 GiB of memory (ci/ulift/README.md); a runner has 12.6 for the model, 3 of swap of its own and these
SWAP_GIB["RGCPL30"] = 64
# In double precision the state after a step has 2.4 GB, and thirteen of them do not fit beside the swap file (run 52616565445, full in step 11):
# drop_states deletes the ones after_phase would delete while the model runs
DROP_STATES = ("RG40", "RGCPL30")
DROPPED = set()
# At the end of the run, KiB a cell in double precision: init 17.3, two histories 35, the checkpoint 57.3 (43 with mesoscale_reference), five states
# of 7.3 (6.5), diagnostics 2, the static file 4.6, the boundaries 7.8; and the inputs and the image. RG40 in double precision does not fit: it needs 53 GiB
# of files and 75 to 78 of memory, and ci/host.sh refuses it before anything is made
DISK_GIB.update({"RGCPL30": 51, "RG40": 53 if os.environ.get("FLAVOUR", "double") == "double" else 45})
# RGCPL30 and RG40 in double precision (ci/ulift/README.md): 3 steps, a cold start only. RGCPL30's twelve steps took 3204 s each there, most of
# it swapping (run 52815511056): 10.7 h, and a job has 6. The states after steps 1 and 2 stay, and the checkpoint is the state after step 3
THREE_STEPS = {"RGCPL30S3": "RGCPL30", "RG40S3": "RG40"}
for _case, _base in THREE_STEPS.items():
    _dt = 180 if _base == "RGCPL30" else 240
    twelve_steps(_case, _base, _dt, forecast=3 * _dt, history=3 * _dt)
    ONE_TRIAL_CASES += (_case,)
REGION_CASES["RGCPL30S3"], REGION_DT["RGCPL30S3"], LBC_CASES["RGCPL30S3"] = REGION_CASES["RGCPL30"], REGION_DT["RGCPL30"], LBC_CASES["RGCPL30"]
del INTERVAL_CASES["RG40S3"]  # MESH_CASES has the step
MESH_CASES["RG40S3"], TINY_CASES["RG40S3"], BETWEEN_MESHES["RG40S3"] = MESH_CASES["RG40"], TINY_CASES["RG40"], BETWEEN_MESHES["RG40"]
DROP_STATES += tuple(THREE_STEPS)
DISK_GIB.update({case: DISK_GIB[base] for case, base in THREE_STEPS.items()})
SOIL_BELOW = 0.5  # m, the thickness of each soil layer below MPAS's four
# What table_text changes in MPAS's NoahmpTable.TBL
NOAHMP_TABLES = {"RGNMPRUC": "ruc", "RGNMPRUCD10": "ruc", "RGNMTEXTRA": "extra", "RGNMTORDER": "order", "RGNMTUNUSED": "unused"}
for _case in NOAHMP_TABLES:
    twelve_steps(_case, "RGNMP", 600 if _case == "RGNMPRUCD10" else 720)
# The history holds xtime and swdnb only, every 4 steps of 720 s: between the calls of the shortwave radiation, which RGOV has every 20 minutes
SWDNB_CASES = {"RGOVSW": "RGOV", "RGCPOVSW": "RGCPOV"}
for _case, _base in SWDNB_CASES.items():
    twelve_steps(_case, _base, 720, 20 * 720, 4 * 720)
# RGTHAW's and RGTHAI's init with convection_permitting and 600 s
for _case, _zero in {"RGCPTHAW": "nifa", "RGCPTHAI": "nwfa"}.items():
    same_set_up(_case, "RGCPTHAG")
    ZERO_AEROSOL[_case] = _zero
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (6 * 3600, 3 * 3600), 11400, (10200,) * 3
GOCART_CASES += ("RGCPTHAW", "RGCPTHAI")
# ci/rgpo's streams: RGPOHG with both climatologies in mesoscale_reference; RGPOHR with the profiles, 12 steps, the restart run of 5 from step 7
STREAMS_CASES.update({"RGPOHG": "RGTHAG", "RGPOHR": "RGTHA"})
# ci/rgpop4's: the convection's edge tendency with the scheme off or Kain-Fritsch, and the two suites on finer meshes for 12 steps; the cold start only
_POOLS = {"RGPOK": "RGKF", "RGPOCU": "RGOSCU", "RGCPPOK": "RGCPKF", "RGCPPOCU": "RGCPOSCU", "RGPOM60": "RG60", "RGPOPM120": "RGCP120"}
POOL_RANK_CASES.update(_POOLS)
STREAMS_CASES.update(_POOLS)
STREAMS_COLD += tuple(_POOLS)
CASES.update({case: CASES[STREAMS_CASES[case]] for case in ("RGPOHG", "RGPOHR", *_POOLS)})
STREAMS_RUNS = {"RGPOHR": (12, 7, 5), "RGPOM60": (12, 6, 0), "RGPOPM120": (12, 6, 0)}  # steps, steps to the checkpoint, steps of the restart run; the others: 24, 12, 24
SWAP_GIB.update({"RGPOM60": SWAP_GIB["RG60"], "RGPOPM120": 16})
ONE_TRIAL_CASES += ("RGPOM60",)
DISK_GIB["RGPOM60"] = 40
# ---- Restart runs on other blocks than the forecast (ci/rgranks/README.md); none has run ---------------------
# case: the case whose set-up it takes, config_dt in s, the step of the checkpoint; 12 steps, the restart run from the checkpoint to their end
RESTART_STEPS = {"RGR5": ("RGN", 600, 5), "RGCPR5": ("RGCPN", 600, 5), "RGR6D3": ("RGN", 180, 6), "RGCPR6D11": ("RGCPN", 660, 6),
                 "RGLR5": ("RGL", 720, 5),
                 **{f"{_base}S{_dt}": (_base, _dt, _first) for _base in ("RGL", "RGCPL") for _dt, _first in ((600, 5), (360, 7))}}
# The option sets that run on 4 ranks, each at its own config_dt. The checkpoint lies between two calls of the radiation, or for the SST updates at 06:00,
# where the restart run reads the surface stream's second record
RESTART_SETS = ("RGKF", "RGNMP", "RGCFT", "RGSFC", "RGTDK", "RGTHA", "RGTHAG", "RGCAM", "RGOML", "RGIAU", "RGRE", "RGSST", "RGOV", "RGOFF",
                "RGCPRE", "RGCPSST", "RGCPOV", "RGCPOFF")
SETS_600 = ("RGCAM", "RGOML", "RGIAU", "RGCPRE")  # ci/rg's namelist; the others have MPAS's generated 720 s
RESTART_LENGTH = {f"{_base}R30": 36 for _base in RESTART_SETS if _base in SFC_CASES}  # steps of the forecast; the others 12
RESTART_STEPS.update({f"{_base}R{_first}": (_base, _dt, _first) for _base in RESTART_SETS
                      for _dt, _first in [(600, 5) if _base in SETS_600 else (720, 30 if _base in SFC_CASES else 6)]})
for _case, (_base, _dt, _first) in RESTART_STEPS.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
    INTERVAL_CASES[_case] = (*INTERVAL_CASES.get(_base, ()), ("config_dt", f"{_dt}.0"))
    _steps = RESTART_LENGTH.get(_case, 12)
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (_steps * _dt,) * 2, _first * _dt, ((_steps - _first) * _dt,) * 3
    for _table in (CAM_CASES, IAU_CASES):
        if _base in _table:
            _table[_case] = _table[_base]
    if _base in SFC_CASES:
        SFC_CASES[_case] = (21600, SFC_CASES[_base][1][:2])  # 00 and 06 UTC
    if _base in OML_CASES:
        OML_CASES += (_case,)
    if _base in GOCART_CASES:
        GOCART_CASES += (_case,)
    if _base in LBC_CASES:
        LBC_CASES[_case], LBC_SIX_HOURS = (21600, LBC_CASES[_base][1][:2]), (*LBC_SIX_HOURS, _case)
NCA_CASES["RGKFR6"] = 3600
RESTART_BLOCKS = {  # case: its one-rank case, the ranks before the checkpoint and after it, a file with the blocks of the restart run or None for rg_partition's
    "RGR5P14": ("RGR5", 1, 4, None), "RGR5P12": ("RGR5", 1, 2, None), "RGR5P21": ("RGR5", 2, 1, None), "RGR5P41": ("RGR5", 4, 1, None),
    "RGR5P42": ("RGR5", 4, 2, None), "RGR5P24": ("RGR5", 2, 4, None), "RGCPR5P42": ("RGCPR5", 4, 2, None), "RGMETP4": ("RGR6D3", 4, 4, "x1.10242.graph.info.part.4"),
    "RGCPMETP4": ("RGCPR6D11", 4, 4, "x1.10242.graph.info.part.4"),
    "RGCPR5P14": ("RGCPR5", 1, 4, None), "RGCPR5P41": ("RGCPR5", 4, 1, None), "RGLR5P14": ("RGLR5", 1, 4, None), "RGLR5P41": ("RGLR5", 4, 1, None),
    # METIS's blocks with single cells moved, so that their sizes have the remainders by 4 of rg_partition's
    "RGBLKP4": ("RGR5", 4, 4, "x1.10242.graph.info.part.4.moved"), "RGCPBLKP4": ("RGCPR5", 4, 4, "x1.10242.graph.info.part.4.moved"),
    "RGBLKP2": ("RGR5", 2, 2, "x1.10242.graph.info.part.2.moved"), "RGLRBLKP4": ("RGLR5", 4, 4, "rgl.graph.info.part.4.moved"),
    **{f"{case}P{before}{after}": (case, before, after, None) for case, (base, *_) in RESTART_STEPS.items() if base in RESTART_SETS for before, after in ((1, 4), (4, 1))}}
for _case, (_base, _before, _after, _) in RESTART_BLOCKS.items():
    # plan.json's mpi_ranks and partition_file: the forecast's, or the restart run's if the forecast is on one rank
    PARALLEL_CASES[_case], CASES[_case] = (_base, _before if _before > 1 else _after), CASES[_base]
# Two forms of ci/rgsio: a checkpoint with a field that no active package has, and an output file with the name of MPAS's restart_timestamp
FORM_CASES.update({"RGRAUX": ("RGR", 12, (6, 12)), "RGSTRSTAMP": ("RGR", 12, None)})
CASES.update({case: CASES["RGR"] for case in ("RGRAUX", "RGSTRSTAMP")})
# The checkpoint with every field of the restart stream whose package is off, as a run with other schemes may leave them (not run yet)
AUX_ALL = {"RGRAUXF": "RGR", "RGCPRAUXF": "RGCPR"}
FORM_CASES.update({case: (base, 12, (6, 12)) for case, base in AUX_ALL.items()})
CASES.update({case: CASES[base] for case, base in AUX_ALL.items()})
AUX_DIMS = {"nSoilComps": 8, "nSnowLevels": 3, "nzSnowLevels": 7, "SIXTY": 60}  # Registry_noahmp.xml:7-19, with four soil levels
AUX_FIELD, AUX_VALUE = "soilcomp", -9999.0  # Noah-MP's, on nSoilComps = 8 (Registry_noahmp.xml:27)
# The step enters Kessler's scheme: there must be cloud water after the start (validate_cloud)
CLOUD_CASES = ("SCDT1", "SCDT2", "SCDT6", "SCDT6P4", "SCLESDT6", "SCTKEDT6")

# ---- Time steps that runs of finer meshes take (ci/rgbetween/README.md); none has run ------------------------
# The form of BETWEEN_STEPS: the base, config_dt, the forecast's steps, the step of the checkpoint. A limited area has the boundaries of 00 and 06 UTC
FINER_STEPS = {"RGCPF03S15": ("RGCPF03", 15, 132, 66), "RGCPF03S12": ("RGCPF03", 12, 160, 80), "RGLT15S60": ("RGLT15", 60, 34, 17), "RGCPF15S60": ("RGCPF15", 60, 34, 17),
               "RGCPF30S150": ("RGCPF30", 150, 14, 6), "RGL60S300": ("RGL60", 300, 12, 5), "RGCPL60S300": ("RGCPL60", 300, 12, 5),
               "RG60S300": ("RG60R", 300, 12, 5), "RGCP60S300": ("RGCP60", 300, 12, 5), "RGD5": ("RGN", 300, 12, 5), "RGCPD5": ("RGCPN", 300, 12, 5)}
BETWEEN_STEPS.update(FINER_STEPS)
for _case, (_base, _dt, _steps, _first) in FINER_STEPS.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    same_set_up(_case, _base)
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (_steps * _dt,) * 2, _first * _dt, ((_steps - _first) * _dt,) * 3
    INTERVAL_CASES[_case] = (*INTERVAL_CASES.get(_base, ()), ("config_dt", f"{_dt}.0"))
    if _base in STATIC_CASES:
        STATIC_CASES += (_case,)
    if _base in FINE_CASES:
        FINE_CASES[_case] = (_dt, _steps * _dt, _first * _dt, (_steps - _first) * _dt)
    if _base in REGION_CASES:
        REGION_CASES[_case], REGION_DT[_case] = REGION_CASES[_base], f"{_dt}.0"
    if _base in LBC_CASES:
        LBC_CASES[_case], LBC_SIX_HOURS = (21600, LBC_CASES[_base][1][:2]), (*LBC_SIX_HOURS, _case)
    if _base in ("RG60R", "RGCP60"):  # 163842 cells: one trial a job
        ONE_TRIAL_CASES += (_case,)
        SWAP_GIB[_case], DISK_GIB[_case] = 48, 48 if _base == "RGCP60" else DISK_GIB[_base]
# The same steps on 4 ranks: METIS's blocks of RGCPF03P4, and rg_partition's longitude sectors of x1.40962
FINER_RANKS = {"RGCPF03S15P4": "RGCPF03S15", "RG120D10P4": "RG120D10", "RGCP120D10P4": "RGCP120D10"}
for _case, _base in FINER_RANKS.items():
    PARALLEL_CASES[_case], CASES[_case], SWAP_GIB[_case] = (_base, 4), CASES[_base], 16
METIS_PARTITIONS["RGCPF03S15P4"] = METIS_PARTITIONS["RGCPF03P4"]

# ---- The supercell with 40 thin or uneven layers (ci/sclev/README.md); none has run ------
# case: the case whose set-up it takes, the thicknesses in m from the surface up. Its init runs a patched init_atmosphere_model (levels.py)
THIN_250 = (250, 750, *[500] * 38)
THIN_450 = (450, 550, *[500] * 38)
LAYER_CASES = {
    "SCDZ20": ("SC", (20, 980, *[500] * 38)), "SCLESDZ250": ("SCLES", THIN_250), "SCTKEDZ250": ("SCTKE", THIN_250), "SCY2DZ250": ("SCY2", THIN_250),
    "SCDZ": ("SC", (*[500] * 19, 250, 750, *[500] * 19)), "SCSEDU": ("SCSED", (400, 600) * 20), "SCDZ450": ("SC", THIN_450),
    "SCM2DZ450": ("SC", THIN_450), "SCSEDDZ450": ("SCSED", THIN_450)}
for _case, (_base, _layers) in LAYER_CASES.items():
    if _case in CASES:
        raise ValueError(f"{_case} is already a case")
    levels.interfaces(_layers)
    same_set_up(_case, _base)
    if _base in LES_CASES:
        LES_CASES[_case] = LES_CASES[_base]
    LONG_CASES[_case] = (900, 300)
PLANE_CASES["SCY2DZ250"] = PLANE_CASES["SCY2"]
PLANE_SIZES = {"SCM2DZ450": (158, 181)}  # columns and cells in a column: 28,598 cells
# rain in the initial state on SC's own mesh with SC's step: SCSED's, its radius 20 times smaller as the mesh is
THIN_RAIN = ("SCDZ20", "SCLESDZ250", "SCTKEDZ250", "SCY2DZ250", "SCDZ")
RAIN_CASES.update({case: None for case in THIN_RAIN})
RAIN_SCALES.update({case: 1 for case in THIN_RAIN})
RAIN_RADIUS = {case: 15.0e3 for case in THIN_RAIN}
RAIN_RADIUS["SCSED129"] = 75.0e3  # as SCSED's 300 km on a mesh 20 times SC's
# 3 s and 250 m: Kessler splits a fall faster than 62.5 m/s, which no rain has (README); there must be rain, not a split
RAIN_WHOLE = ("SCLESDZ250", "SCTKEDZ250", "SCY2DZ250P4", "SCY2DZ250", "SCDZP4", "SCDZ")
LAYER_PARALLEL = {"SCY2DZ250P4": ("SCY2DZ250", 4), "SCDZ450P4": ("SCDZ450", 4), "SCDZP4": ("SCDZ", 4)}
PARALLEL_CASES.update(LAYER_PARALLEL)
CASES.update({case: CASES[base] for case, (base, _) in LAYER_PARALLEL.items()})
RANGE_PARTITIONS["SCY2DZ250P4"] = 4  # NCAR's partition is for 28,080 cells
CLOUD_CASES += ("SCDZ20", "SCDZ", "SCDZP4", "SCDZ450", "SCDZ450P4", "SCM2DZ450")


# The log switches need just two steps. Keep a full checkpoint for the column checks.
for _case, _base in (("RGSCA", "RGLOG"), ("RGVEL", "RG"), ("RGTH", "RGMPTH"),
                     ("RGNL101", "RGNL100"), ("RGCPNL101", "RGCPNL100"), ("RGINTOK", "RG")):
    same_set_up(_case, _base)
    NO_STEPS_CASES += (_case,)
    RESTART_CASES.pop(_case, None)
    _end = 1200 if _case in ("RGSCA", "RGVEL") else 7200
    LONG_CASES[_case] = (_end, _end)
    FORECAST_RESTART_SECONDS[_case] = _end
PRINT_CASES["RGSCA"] = PRINT_CASES["RGLOG"]
PRINT_CASES["RGVEL"] = (("config_print_global_minmax_vel", "true", None),
                        ("config_print_global_minmax_sca", "false", "config_print_global_minmax_vel"))
LEVEL_CASES.update({case: (101, 30000) for case in ("RGNL101", "RGCPNL101")})

COLUMN_FIELDS = {"RGNL101": ("rthcuten", "rthratenlw"), "RGCPNL101": ("rthcuten", "qke", "rthratenlw"),
                 "RGTH": ("rthmpten",)}

same_set_up("RGR24TS", "RGR24")
STREAMS_CASES["RGSTRAEX"] = STREAMS_CASES["RGSTR"]
STREAM_FORMS += ("RGSTRAEX",)
CASES["RGSTRAEX"] = CASES["RGSTR"]

# Use the SST switch alone. Keep the stream alarm separate from the physics alarm.
SST_FORMS = {
    "RGSUSDATE": ("sfc.$Y-$M-$D.nc", "none"),
    "RGSUSROT": ("sfc.$Y-$M-$D_$h.$m.$s.nc", "input_interval"),
    "RGSSTROT": ("surface.$h.nc", "06:00:00"),
    "RGSSTTOK": ("x1.$M242.sfc_update.nc", "none"),
    "RGSUSREF": ("x1.10242.sfc_update.nc", "none"),
    "RGSSTREF": ("x1.10242.sfc_update.nc", "none"),
}
FORM_EARLY.update(RGSUSREF=3600, RGSSTREF=3600)
FORM_CASES.update({
    "RGSUSDATE": ("RGSUS", 38, (20, 18)), "RGSUSROT": ("RGSUS", 38, None),
    "RGSUSREF": ("RGSUS", 38, None), "RGSSTREF": ("RGSUS", 35, None),
    "RGSSTROT": ("RGSUS", 65, None), "RGSSTTOK": ("RGSUS", 12, None),
    "MWSTR": ("MW", 10, (5, 5)), "RGR24MULT": ("RGR24", 73, (73, 71))})
# Restart runs of the idealized cases on other ranks than the forecast (ci/rgranks/README.md), with NCAR's own blocks; not run yet
IDEAL_RESTARTS = {"MWR5P12": ("MW", 1, 2), "MWR5P14": ("MW", 1, 4), "MWR5P21": ("MW", 2, 1), "MWR5P41": ("MW", 4, 1), "MWR5P24": ("MW", 2, 4),
                  "MWR5P42": ("MW", 4, 2), "SCR5P41": ("SC", 4, 1)}
FORM_CASES.update({case: (f"{base}P{before if before > 1 else after}", *((10, (5, 5)) if base == "MW" else (300, (200, 100))))
                   for case, (base, before, after) in IDEAL_RESTARTS.items()})
CASES.update({case: CASES[base] for case, (base, *_) in IDEAL_RESTARTS.items()})
FORM_HISTORY = {**{case: 2 if base == "MW" else 100 for case, (base, *_) in IDEAL_RESTARTS.items()}, "MWSTR": 2, "RGR24MULT": 73, "RGSUSDATE": 19, "RGSUSROT": 19,
                "RGSUSREF": 19, "RGSSTREF": 35, "RGSSTROT": 65}
CASES.update({case: CASES[FORM_CASES[case][0]] for case in (*SST_FORMS, "MWSTR", "RGR24MULT")})

# Input files of other forms (ci/rgsio/README.md), not run yet: an init file of two records, packages in the surface stream, the gravity
# wave drag's files by the year of the start
FORM_CASES.update({"RGINREC": ("RGR", 12, None), "RGSSTPKG": ("RGSST", 36, None), "RGNGWTOK": ("RGNGW", 12, None)})
CASES.update({case: CASES[FORM_CASES[case][0]] for case in ("RGINREC", "RGSSTPKG", "RGNGWTOK")})
# Other spellings of what list-directed READs take: restart_timestamp, the soundings' places, the clock's two times; not run yet
# RGSEP8: RGR24 from a day whose month and day have one digit, the base of RGDATE and RGDATE2
same_set_up("RGSEP8", "RGR24")
START_CASES["RGSEP8"], RG_MET_NAMES["RGSEP8"] = "2026-09-08_00:00:00", "FILE:2026-09-08_00"
FORM_CASES.update({"RGRQUOTE": ("RGR", 12, (6, 6)), "RGRCR": ("RGR", 12, (6, 6)), "RGSNDCR": ("RGSND", 12, None), "RGDATE": ("RGSEP8", 144, None), "RGDATE2": ("RGSEP8", 144, None)})
CASES.update({case: CASES[FORM_CASES[case][0]] for case in ("RGRQUOTE", "RGRCR", "RGSNDCR", "RGDATE", "RGDATE2")})
FORM_HISTORY.update(RGDATE=24, RGDATE2=24)
CLOCK_SPELLINGS = {"RGDATE": ("%Y-%m-%d", "{0.year}-{0.month}-{0.day}_{0.hour}:{0.minute}:{0.second}"),  # config_start_time, config_stop_time
                   "RGDATE2": ("{0.year}-{0.month}-{0.day}_{0.hour}:{0.minute}:{0.second}", "%Y-%m-%d")}
# The mountain wave's mesh, which is joined at its four sides, with is_periodic = YES and its two periods; not run yet
FORM_CASES["MWPER"], FORM_HISTORY["MWPER"], CASES["MWPER"] = ("MW", 10, None), 2, CASES["MW"]
PLANE_GEOMETRY = ("edgeNormalVectors", "coeffs_reconstruct", "deformation_coef_c2", "deformation_coef_s2", "deformation_coef_cs", "deformation_coef_c",
                  "deformation_coef_s", "uReconstructX", "uReconstructY", "uReconstructZ")
# RGBOOT: the mesh from the file of the day before, another state in it, and the state from the start's; not run yet
FORM_CASES["RGBOOT"], CASES["RGBOOT"] = ("RGR", 12, None), CASES["RGR"]
# RGINVAR: the init file in two, the fields of the stream `invariant` (Registry.xml:506-598) and the others; the checkpoint has the others alone. Not run yet
FORM_CASES["RGINVAR"], CASES["RGINVAR"] = ("RGR", 12, (6, 12)), CASES["RGR"]
INVARIANT_FIELDS = (
    "latCell lonCell xCell yCell zCell indexToCellID latEdge lonEdge xEdge yEdge zEdge indexToEdgeID latVertex lonVertex xVertex yVertex zVertex "
    "indexToVertexID cellsOnEdge nEdgesOnCell nEdgesOnEdge edgesOnCell edgesOnEdge weightsOnEdge dvEdge dcEdge angleEdge areaCell areaTriangle "
    "edgeNormalVectors localVerticalUnitVectors cellTangentPlane cellsOnCell verticesOnCell verticesOnEdge edgesOnVertex cellsOnVertex "
    "kiteAreasOnVertex fEdge fVertex meshDensity nominalMinDc bdyMaskCell bdyMaskEdge bdyMaskVertex cf1 cf2 cf3 zgrid rdzw dzu rdzu fzm fzp zxu "
    "zz zb zb3 dss deriv_two coeffs_reconstruct isltyp ivgtyp mminlu isice_lu iswater_lu landmask shdmin shdmax snoalb albedo12m greenfrac var2d "
    "con oa1 oa2 oa3 oa4 ol1 ol2 ol3 ol4 soilcomp soilcl1 soilcl2 soilcl3 soilcl4").split()
# The surface stream with a record_interval of an hour, which the physics' alarm has, beside reads at the start and at 05:00 (RGSUSREF's file); lbc_in's of three
# hours; a surface input_interval of zero, a read in every step from a file with records 20 minutes apart. Not run yet
SST_FORMS["RGRECSFC"], FORM_EARLY["RGRECSFC"] = SST_FORMS["RGSUSREF"], 3600
FORM_CASES.update({"RGRECSFC": ("RGSUS", 33, None), "RGRECLBC": ("RGL", 6, None), "RGSFCZERO": ("RGSUS", 6, None)})
FORM_HISTORY.update(RGRECSFC=33, RGSFCZERO=3)
CASES.update({case: CASES[FORM_CASES[case][0]] for case in ("RGRECSFC", "RGRECLBC", "RGSFCZERO")})
# The first run of NCAR's tutorial (ci/rgtut/README.md): the surface stream once a day, as the tutorial writes it. RGTUT: 1200 s, both
# radiations every hour and config_sst_update = false, where MPAS reads the stream all the same; RGSSTD: RGSUS, config_sst_update = true at
# 720 s. 30 h with the checkpoint at 24:00, where both runs read the second record. Not run yet
# RGTUTR: RGTUT, whose restart run has the tutorial's stream of the 10 m wind every hour and its soundings every three
DAILY_SURFACE = {"RGTUT": "86400", "RGSSTD": "86400", "RGTUTR": "86400"}  # the surface streams' intervals as written
SURFACE_CASES.update({"RGTUT": (), "RGSSTD": SURFACE_CASES["RGSUS"], "RGTUTR": ()})
TUTORIAL_STATIONS = ("Boulder", "NewDelhi", "McMurdo")
for _case in DAILY_SURFACE:
    same_set_up(_case, "RGSUS")
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (30 * 3600, 6 * 3600), 86400, (6 * 3600, 3 * 3600, 6 * 3600)
    SFC_CASES[_case] = (86400, SFC_CASES["RGSST"][1][:5:4])  # 00 UTC of 12 and 13 October
INTERVAL_CASES["RGTUT"] = INTERVAL_CASES["RGTUTR"] = HOURLY_CASES["RGIV"]
# RGTUTMV: the tutorial's run on x5.30210, 240 s and the Registry's radiation intervals, with the same daily stream. 27 h, as 450 steps and a
# restart run of 90 would come near the end of a job: 405 steps, and 45 from 24:00. Not run yet
same_set_up("RGTUTMV", "RGV48")
CASES["RGTUTMV"], DAILY_SURFACE["RGTUTMV"], SFC_CASES["RGTUTMV"] = (*CASES["RGV48"][:2], OFF_STATIC), "86400", SFC_CASES["RGTUT"]
LONG_CASES["RGTUTMV"], FORECAST_RESTART_SECONDS["RGTUTMV"], RESTART_CASES["RGTUTMV"] = (27 * 3600, 9 * 3600), 86400, (3 * 3600,) * 3
ONE_TRIAL_CASES += ("RGTUTMV",)
DISK_GIB["RGTUTMV"] = 36
# RGTUTP2, RGTUTP4: RGTUT on two and four ranks, as a desktop runs the tutorial (rg_partition's longitude sectors). Not run yet
for _ranks in (2, 4):
    PARALLEL_CASES[f"RGTUTP{_ranks}"], CASES[f"RGTUTP{_ranks}"], DAILY_SURFACE[f"RGTUTP{_ranks}"] = ("RGTUT", _ranks), CASES["RGTUT"], "86400"
# RGTUL60: the namelist of the tutorial's regional run (60 km, 360 s, two acoustic steps, config_epssm written as 0.1) on RGL60's area, with
# a restart run from RGL60's checkpoint. Not run yet
same_set_up("RGTUL60", "RGL60")
REGION_CASES["RGTUL60"], REGION_DT["RGTUL60"], LBC_CASES["RGTUL60"] = REGION_CASES["RGL60"], REGION_DT["RGL60"], LBC_CASES["RGL60"]
DYN_CASES["RGTUL60"] = (("config_number_of_sub_steps", "2"), ("config_epssm", "0.1"))
FORECAST_RESTART_SECONDS["RGTUL60"], RESTART_CASES["RGTUL60"] = 5760, (5040,) * 3  # 01:36 to 03:00, 14 steps
# RGLBC3, RGLBC1: RGL with the boundaries every three hours, as MPAS's own streams.atmosphere has it (Registry.xml:1185-1192), and every hour, as
# ERA5 comes: RGL's six-hourly first-guess files under three-hourly and hourly names, so that the boundaries change at every read. 6 h and 2 h,
# and a restart run that begins inside an interval and reads at least one more file. Not run yet
LBC_EVERY = {"RGLBC3": ("3:00:00", 30, 12), "RGLBC1": ("1:00:00", 10, 3)}  # as written, steps of 720 s, steps to the checkpoint
for _case, (_written, _steps, _first) in LBC_EVERY.items():
    same_set_up(_case, "RGL")
    _every = int(_written.split(":")[0]) * 3600
    LBC_CASES[_case] = (_every, tuple((LBC_CASES["RGL"][1][n][0], f"FILE:2026-10-12_{n * _every // 3600:02}") for n in range(_steps * 720 // _every + 1)))
    LONG_CASES[_case], FORECAST_RESTART_SECONDS[_case], RESTART_CASES[_case] = (_steps * 720,) * 2, _first * 720, ((_steps - _first) * 720,) * 3
SURFACE_PACKAGES = {None: "bl_ysu_in", "sst": "mp_wsm6_in", "xice": "mp_thompson_in"}  # of the stream (None) and of its fields; the last is off
UGWP_TEMPLATES = {"ugwp_oro_data_in": "ugwp_oro.$Y.nc", "ugwp_ngw_in": "ugwp_limb.$Y.nc"}

# ci/rgout: the ends of the clock, the alarm of the physics diagnostics, fields of the dynamics in a stream.
# CLOCK_ENDS: config_run_duration and config_stop_time in s from the start, None for 'none'; the final_only stream's file.
CLOCK_ENDS = {"RGZERO": (0, None, "last.nc"), "RGEQUAL": (None, 0, "last.nc"), "RGEQUALR": (None, 0, "last.nc"), "RGLZERO": (0, None, "last.nc"),
              "RGWARN": (600, 1200, "last.nc"), "RGOVER": (None, 1, "last.$s.nc"), "RGDOVER": (1, None, "last.$s.nc")}
CLOCK_WARNING = "config_run_duration and config_stop_time are inconsistent: using config_run_duration."
# DIAG_ALARMS: the steps between two writes of `output` and of `diagnostics`, 0 for none, and the other stream's time.
DIAG_FIELDS = ("relhum", "relhum_500hPa", "refl10cm", "refl10cm_max", "refl10cm_1km", "refl10cm_1km_max", "w_velocity_max")
DIAG_ALARMS = {f"{base}{tail}": (base, *row) for base in ("RG", "RGCP", "RGCPTHA") for tail, row in (
    ("AUX", (2, 3, "step")), ("AUXREV", (3, 2, "step")), ("AUXOFF", (2, 0, "step")), ("AUXDIA", (0, 2, "step")), ("AUXSAME", (2, 2, "step")),
    ("AUXNONE", (0, 0, "step")), ("AUXONCE", (2, 3, "final_only")), ("MAX", (1, 0, "step")))}
DYNAMICS_FIELDS = {
    "RGHIST": ("cofrz cofwr cofwz coftz cofwt a_tri alpha_tri gamma_tri ru_save rw_save rtheta_p_save rho_p_save rho_zz_old_split cqu cqw ruAvg wwAvg "
               "ruAvg_split wwAvg_split rtheta_pp_old h_divergence eddy_visc_horz tend_u tend_w tend_theta tend_rho euler_tend_u euler_tend_w "
               "euler_tend_theta east north tend_w_pgf tend_w_buoy").split(),
    "RGIAUH": ["u_amb", "rho_amb", "theta_amb"],
    "RGLHIST": "lbc_u lbc_ru lbc_w lbc_rho lbc_rho_zz lbc_rho_edge lbc_theta lbc_rtheta_m".split(),
    "SCLESH": "bn2 eddy_visc_vert eddy_visc_horz prandtl_3d_inv".split(), "SCTKEH": "bn2 eddy_visc_vert eddy_visc_horz prandtl_3d_inv".split(),
    "RGNGWOUT": ["LATS", "DAYS", "ABSMF"]}  # not run yet
DYNAMICS_ZERO = {"RGHIST": ("tend_w_pgf", "tend_w_buoy"), "SCLESH": ("prandtl_3d_inv",)}  # never assigned: the Registry's default in every record
# The same with a stream whose packages are all inactive (INACTIVE) or the diagnostics' record_interval of one step; not run yet
OTHER_ALARMS = {"RGINACTD": ("RG", 2, 3, "step"), "RGINACTR": ("RG", 2, 3, "step"), "RGRECDIA": ("RG", 4, 2, "step"),
                "RGNODIAG": ("RG", 2, 0, "step")}  # a streams file without a stream `diagnostics` (ci/rgtut)
INACTIVE = {"RGINACTD": "diagnostics", "RGINACTR": "restart"}
# what MPAS writes into log.*.err for RGNODIAG (mpas_stream_manager.F, MPAS_stream_mgr_get_property)
NO_DIAGNOSTICS = "ERROR: Stream diagnostics does not exist in call to MPAS_stream_mgr_get_property()."
OUTPUT_CASES = (*CLOCK_ENDS, *DIAG_ALARMS, *OTHER_ALARMS, *DYNAMICS_FIELDS)
FORM_CASES.update({case: ("RGL" if case == "RGLZERO" else "RGR", 0 if 0 in ends[:2] else 1, None) for case, ends in CLOCK_ENDS.items()})
FORM_CASES["RGEQUALR"] = ("RGR", 6, (6, 0))
FORM_CASES.update({case: (row[0], 4, None) for case, row in {**DIAG_ALARMS, **OTHER_ALARMS}.items()})
FORM_CASES.update({case: (base, 2, None) for case, base in zip(DYNAMICS_FIELDS, ("RG", "RGIAU", "RGL", "SCLES", "SCTKE", "RGNGW"))})
CASES.update({case: CASES[FORM_CASES[case][0]] for case in OUTPUT_CASES})

# The I/O tasks (ci/rgpio/README.md): RG[CP]PIO<tasks>S<stride>P<ranks>, config_pio_num_iotasks and config_pio_stride as written, 0 for the
# one MPAS derives (mpas_framework.F:134-141). 12 steps with a checkpoint at 6, and 6 from it. RGPIOP4 and RGPIOSP4 above are 2/1 and 0/2 on 4 ranks.
IO_TASKS = {
    ("RGPIO", "RGR24P2"): ((1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (0, 2)),
    ("RGPIO", "RGR24P4"): ((1, 0), (1, 1), (1, 4), (2, 0), (2, 2), (4, 0), (4, 1), (0, 3)),
    ("RGPIO", "RGNP8"): ((1, 0), (1, 1), (1, 8), (2, 0), (2, 1), (2, 4), (4, 0), (4, 1), (4, 2), (8, 0), (8, 1), (0, 2), (0, 4)),
    ("RGPIO", "RGNP16"): ((1, 0), (1, 1), (1, 16), (2, 0), (2, 1), (2, 8), (4, 0), (4, 1), (4, 4), (8, 0), (8, 1), (8, 2), (16, 0), (16, 1), (0, 4)),
    ("RGCPPIO", "RGCPRP4"): ((1, 0), (1, 1), (1, 4), (2, 0), (2, 1), (2, 2), (4, 0), (4, 1), (0, 2)),
    ("RGCPPIO", "RGCPNP8"): ((2, 3),),
    ("RGLPIO", "RGLRP4"): ((2, 2),),
}
IO_TASK_CASES = {f"{name}{tasks}S{stride}P{PARALLEL_CASES[base][1]}": (base, tasks, stride)
                 for (name, base), pairs in IO_TASKS.items() for tasks, stride in pairs}
FORM_CASES.update({case: (base, 12, (6, 6)) for case, (base, *_) in IO_TASK_CASES.items()})
FORM_TASKS.update({case: (str(tasks), str(stride)) for case, (_, tasks, stride) in IO_TASK_CASES.items()})
CASES.update({case: CASES[base] for case, (base, *_) in IO_TASK_CASES.items()})
SWAP_GIB.update({case: SWAP_GIB[base] for case, (base, *_) in IO_TASK_CASES.items() if base in SWAP_GIB})


def io_tasks(tasks, stride, ranks):
    """The number of I/O tasks and their stride as MPAS works them out (mpas_framework.F:134-141, mpas_io.F:174-196)."""
    if not tasks and not stride:
        raise ValueError("config_pio_num_iotasks and config_pio_stride are both 0")
    tasks, stride = tasks or ranks // stride, stride or ranks // tasks
    if not (0 < tasks <= ranks and 0 < stride <= ranks and tasks * stride <= ranks):
        raise ValueError(f"MPAS refuses {tasks} I/O tasks with a stride of {stride} on {ranks} ranks")
    return tasks, stride


def stage_rg(case, downloads, package):
    """RG cases: the static (or grid) file and its graph partition file from NCAR's archive, the met file, and the
    case's ci/ package directory."""
    _, archive, mesh = CASES[case]
    directory, graph = RG_PACKAGES[case]
    if case in FINE_CASES:
        make_mesh.make_mesh(downloads if case in make_mesh.CUT_POINTS else downloads / archive, case, package)
    elif case in REGION_CASES and case not in TINY_CASES:
        cut_region(case, downloads, package)
    else:
        with tarfile.open(downloads / archive, "r:gz") as source:
            for member in source.getmembers():
                name = Path(member.name).name
                if member.isfile() and name in ({mesh, graph} if case not in TINY_CASES else {tiny_source(case)}):
                    with source.extractfile(member) as data, (package / flat_name(name)).open("xb") as out:
                        shutil.copyfileobj(data, out)
    if mesh == OFF_STATIC:
        shutil.copyfile(downloads / mesh, package / mesh)
    if case in make_mesh.ROTATED:
        make_mesh.rotate_mesh(downloads / make_mesh.TOOLS_ARCHIVE, case, package / mesh)
    if case in TINY_CASES:
        mesh = tiny_source(case)
        if case in REGION_CASES:
            shutil.copyfile(downloads / make_mesh.CUT_ARCHIVES[0], package / REGION_TOOL)
    if not (package / mesh).is_file():
        raise ValueError(f"{archive} lacks the static file {mesh}")
    shutil.copyfile(downloads / RG_RELEASES.get(case, RG_MET[0]), package / flat_name(met_name(case)))
    for release_name, name in LBC_CASES.get(case, (0, ()))[1] + SFC_CASES.get(case, (0, ()))[1]:
        if name != met_name(case):
            shutil.copyfile(downloads / release_name, package / flat_name(name))
    if case in IAU_CASES:
        release_name, name = IAU_CASES[case]["analysis"]
        shutil.copyfile(downloads / release_name, package / flat_name(name))
    for item in sorted((CI_DIR / directory).iterdir()):
        if item.name.startswith(PACKAGE_PREFIXES):
            shutil.copyfile(item, package / item.name)
    if case in GOCART_CASES:
        shutil.copyfile(downloads / GOCART_FILE, package / GOCART_FILE)
    configure_rg(case, downloads, package)


def configure_rg(case, downloads, package):
    """Apply the case tables to the package files."""
    mesh = CASES[case][2]
    if case in SOUNDING_CASES:
        shutil.copyfile(CI_DIR / SOUNDING_DIRS[case] / SOUNDING_LOCATIONS, package / SOUNDING_LOCATIONS)
        path = package / "namelist.atmosphere"
        path.write_text(set_nml(path.read_text(), "config_sounding_interval", SOUNDING_CASES[case][0]))
    if case in OML_CASES:
        path = package / "namelist.atmosphere"
        path.write_text(add_nml(path.read_text(), "config_physics_suite", "config_oml1d", "true"))
    if case in IAU_CASES:
        path = package / "namelist.atmosphere"
        path.write_text(set_nml(path.read_text(), "config_IAU_option", "'on'"))
    if case in CAM_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in reversed(CAM_CASES[case]):
            text = add_nml(text, "config_physics_suite", key, value)
        path.write_text(text)
    if case in OPTION_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in reversed(OPTION_CASES[case]):
            text = add_nml(text, "config_physics_suite", key, value)
        path.write_text(text)
    if case in CADENCE_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key in CADENCE_SET:
            if key in CADENCE_CASES[case]:
                continue
            text = set_nml(text, key, CADENCE_GENERATED[key]) if key in CADENCE_GENERATED else drop_nml(text, key)
        path.write_text(text)
    if case in SURFACE_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key in SURFACE_SET.values():
            if key not in SURFACE_CASES[case]:
                text = set_nml(text, key, "false")
        path.write_text(text)
        if "config_sst_update" not in SURFACE_CASES[case]:
            path = package / "streams.atmosphere"
            text = path.read_text()
            if text.count(SURFACE_INPUT[0]) != 1:
                raise ValueError(f"{case}: expected the 'surface' stream's {SURFACE_INPUT[0]} once")
            path.write_text(text.replace(*SURFACE_INPUT))
    if case in OFF_CASES or (case in (*SET_FORMS, *NEW_STEPS, *RESTART_STEPS, *DAILY_SURFACE) and case in SFC_CASES):
        stage_off_mesh(case, package)
    if case in SWITCH_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key in SWITCH_SET.values():
            if key != SWITCH_CASES[case] and (case not in SWITCH_CP or key != "config_ysu_pblmix"):
                text = drop_nml(text, key)
        path.write_text(text)
    if case in PARTITION_DIR_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        prefix = flat_name(nml_value(text, "config_block_decomp_file_prefix"))
        path.write_text(set_nml(text, "config_block_decomp_file_prefix", f"'{PARTITION_DIR}/{prefix}'"))
    if case in DYN_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in DYN_CASES[case]:
            text = set_nml(text, key, value) if assignment(text, key) else add_nml(text, "config_smdiv", key, value)
        path.write_text(text)
        if case in LBC_CASES:  # the lbc phase to the end of the 6 h forecast
            path = package / ("namelist.init_atmosphere" + LBC_SUFFIX)
            path.write_text(set_nml(path.read_text(), "config_stop_time", "'2026-10-12_06:00:00'"))
    if case in COLUMN_FIELDS:
        path = package / "stream_list.atmosphere.output"
        path.write_text(path.read_text().rstrip() + "\n" + "\n".join(COLUMN_FIELDS[case]) + "\n")
    if case == "RGR24TS":
        path = package / "namelist.atmosphere"
        path.write_text(add_nml(path.read_text(), "config_pio_stride", "config_restart_timestamp_name", "'last_restart'"))
    if case in PRINT_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value, after in PRINT_CASES[case]:
            text = add_nml(text, after, key, value) if after else set_nml(text, key, value)
        path.write_text(text)
    if case in DAMPING_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value, after in DAMPING_CASES[case]:
            text = add_nml(text, after, key, value)
        path.write_text(text)
    if case in MESH_CASES:  # RG60's files under the mesh's name, its time step and length scale
        name, dt, len_disp = MESH_CASES[case]
        for path in sorted([*package.glob("namelist.*"), *package.glob("streams.*")]):
            path.write_text(path.read_text().replace("x1.163842", name))
        path = package / "namelist.atmosphere"
        text = set_nml(path.read_text(), "config_dt", dt)
        path.write_text(set_nml(text, "config_len_disp", len_disp) if assignment(text, "config_len_disp") else add_nml(text, "config_dt", "config_len_disp", len_disp))
    if case in END_CASES and mesh == OFF_STATIC:
        path = package / "namelist.atmosphere"
        path.write_text(set_nml(path.read_text(), "config_dt", f"{END_CASES[case]}.0"))
    if case in REGION_CASES:  # RGL's files under the region's name, the time step of its mesh, the boundaries to 06 UTC
        name = CASES[case][2].split(".")[0]
        for path in sorted([*package.glob("namelist.*"), *package.glob("streams.*")]):
            path.write_text(re.sub(r"\brgl\.", f"{name}.", path.read_text()))
        path = package / "namelist.atmosphere"
        path.write_text(set_nml(path.read_text(), "config_dt", REGION_DT[case]))
        path = package / ("namelist.init_atmosphere" + LBC_SUFFIX)
        text = path.read_text()
        if case in WEATHER_CASES:
            text = set_nml(text, "config_start_time", f"'{WEATHER[WEATHER_CASES[case]][0]}:00:00'")
        path.write_text(set_nml(text, "config_stop_time", f"'{WEATHER[WEATHER_CASES[case]][1]}:00:00'" if case in WEATHER_CASES else "'2026-10-12_06:00:00'"))
    if case in LBC_EVERY:
        every, files = LBC_CASES[case]
        path = package / ("namelist.init_atmosphere" + LBC_SUFFIX)
        text = set_nml(path.read_text(), "config_fg_interval", str(every))
        path.write_text(set_nml(text, "config_stop_time", f"'{files[-1][1].split(':', 1)[1]}:00:00'"))
        for name, entry, key in (("streams.init_atmosphere" + LBC_SUFFIX, "lbc", "output_interval"), ("streams.atmosphere", "lbc_in", "input_interval")):
            path = package / name
            text, count = re.subn(rf'(<immutable_stream name="{entry}"[^>]*?\b{key}=")6:00:00(")', rf"\g<1>{LBC_EVERY[case][0]}\g<2>", path.read_text())
            if count != 1:
                raise ValueError(f"{case}: {count} streams {entry} every six hours in {name}")
            path.write_text(text)
    if case in LBC_SIX_HOURS:  # the lbc phase to the first boundary file after the start
        path = package / ("namelist.init_atmosphere" + LBC_SUFFIX)
        path.write_text(set_nml(path.read_text(), "config_stop_time", "'2026-10-12_06:00:00'"))
    if case in LBC_EDGE_CASES:
        path = package / "stream_list.atmosphere.output"
        names = path.read_text().split()
        if set(names) & set(LBC_EDGE_FIELDS):
            raise ValueError(f"{case}: the history stream list already has the added fields")
        path.write_text("".join(f"{field}\n" for field in names + list(LBC_EDGE_FIELDS)))
    if case in DIAG_CASES:
        for name, fields in (("output", DIAG_HISTORY_FIELDS), ("diagnostics", DIAG_DIAGNOSTICS_FIELDS)):
            path = package / f"stream_list.atmosphere.{name}"
            names = path.read_text().split()
            fields += PV_FIELDS if case == "RGPV" else ()
            if set(names) & set(DIAG_HISTORY_FIELDS + DIAG_DIAGNOSTICS_FIELDS + fields):
                raise ValueError(f"{case}: the {name} stream list already has the added fields")
            path.write_text("".join(f"{field}\n" for field in names + list(fields)))
    if case in NOAHMP_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in NOAHMP_CASES[case]:
            text = set_nml(text, key, value)
        path.write_text(text)
    if case in MYNN_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in reversed(MYNN_CASES[case]):
            text = add_nml(text, "config_physics_suite", key, value)
        path.write_text(text)
        path = package / "stream_list.atmosphere.output"
        names = path.read_text().split()
        if set(names) & set(MYNN_HISTORY_FIELDS):
            raise ValueError(f"{case}: the history stream list already has MYNN fields")
        path.write_text("".join(f"{name}\n" for name in names + list(MYNN_HISTORY_FIELDS)))
    if case in UGWP_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in reversed(UGWP_CASES[case]):
            text = add_nml(text, "config_physics_suite", key, value)
        path.write_text(text)
        path = package / "namelist.init_atmosphere"
        text = set_nml(path.read_text(), "config_native_gwd_gsl_static", "true")
        path.write_text(set_nml(text, "config_geog_data_path", f"'{GEOG_DIR}/'"))
        if dict(UGWP_CASES[case]).get("config_ngw_scheme") == "true":
            shutil.copyfile(downloads / UGWP_NGW_FILE, package / UGWP_NGW_FILE)
    if case in FINE_CASES:
        dt, forecast, _, _ = FINE_CASES[case]
        path = package / "namelist.atmosphere"
        text = set_nml(path.read_text(), "config_dt", f"{dt:.1f}")
        text = (set_nml(text, "config_len_disp", f"{make_mesh.SPACING[case]:.1f}") if case in make_mesh.SPACING
                else drop_nml(text, "config_len_disp"))
        path.write_text(set_nml(text, "config_run_duration", f"'{duration(forecast)}'"))
        path = package / ("namelist.init_atmosphere" + LBC_SUFFIX)
        stop = datetime(2026, 10, 12) + timedelta(seconds=max(forecast, 21600))  # the boundary files are 6 hours apart
        path.write_text(set_nml(path.read_text(), "config_stop_time", f"'{stamp_of(stop)}'"))
    if case in FINE_LEVELS:  # every init_atmosphere: the static fields, the initial state and the boundaries
        for path in sorted(package.glob("namelist.init_atmosphere*")):
            path.write_text(set_nml(path.read_text(), "config_nvertlevels", str(FINE_LEVELS[case])))
    if case in INTERVAL_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in INTERVAL_CASES[case]:
            text = set_nml(text, key, value) if assignment(text, key) else add_nml(text, "config_bucket_update", key, value)
        path.write_text(text)
    if case in LEVEL_CASES:
        levels, top = LEVEL_CASES[case]
        path = package / "namelist.init_atmosphere"
        text = set_nml(path.read_text(), "config_nvertlevels", str(levels))
        if top is not None:
            text = set_nml(set_nml(text, "config_ztop", f"{top:.1f}"), "config_hybrid_top_z", f"{top:.1f}")
        path.write_text(text)
    if case in START_CASES:
        for name, keys in (("atmosphere", ("config_start_time",)), ("init_atmosphere", ("config_start_time", "config_stop_time")),
                           ("init_atmosphere" + SFC_SUFFIX, ("config_start_time",))):
            path = package / f"namelist.{name}"
            if name.endswith(SFC_SUFFIX) and case not in SFC_CASES:
                continue
            text = path.read_text()
            for key in keys:
                text = set_nml(text, key, f"'{START_CASES[case]}'")
            path.write_text(text)
    if case in CP_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in CP_NAMELIST.items():
            text = set_nml(text, key, value)
        path.write_text(text)


def stage_off_mesh(case, package):
    """What the option set of an OFF_CASES case needs beside its namelist lines: RGSST's surface phase under the mesh's name, with hourly
    files, and the limited area's boundaries to 06 UTC."""
    mesh = CASES[case][2].split(".")[0] if case in LBC_CASES else ".".join(CASES[case][2].split(".")[:2])
    if case in SFC_CASES:
        every, files = SFC_CASES[case]
        written = DAILY_SURFACE.get(case, f"{every // 3600}:00:00")
        for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
            text = (CI_DIR / "rgsst" / (name + SFC_SUFFIX)).read_text().replace("x1.10242.", f"{mesh}.")
            if name.startswith("namelist"):
                text = set_nml(text, "config_fg_interval", str(every))
                text = set_nml(text, "config_stop_time", f"'{files[-1][1].split(':', 1)[1]}:00:00'")
            else:
                head, found, tail = text.partition('<immutable_stream name="surface"')
                if not found or 'output_interval="6:00:00"' not in tail:
                    raise ValueError(f"{case}: no surface stream to change")
                text = head + found + tail.replace('output_interval="6:00:00"', f'output_interval="{written}"', 1)
            (package / (name + SFC_SUFFIX)).write_text(text)
        set_surface_input(package / "streams.atmosphere", written)
    if case in LBC_CASES:
        path = package / ("namelist.init_atmosphere" + LBC_SUFFIX)
        path.write_text(set_nml(path.read_text(), "config_stop_time", "'2026-10-12_06:00:00'"))


def validate_daily_surface(trial, plan, start):
    """DAILY_SURFACE: the sst of the two records differs, MPAS's log has the read of every day that a run begins or passes, and the last history of
    the forecast and of the restart run holds the second record's sst over the sea."""
    import netCDF4 as nc
    import numpy as np

    case, source, every = plan["case"], trial / SFC_PHASE / plan["sfc"]["file"], plan["sfc"]["interval_seconds"]
    start = start.replace(year=start.year - 400)  # time_value's shift off again: the log and the file names have the run's own year
    with nc.Dataset(source) as data:
        records_of = {f: np.ma.getdata(data[f][:]) for f in ("sst", "xice")}
    if len(records_of["sst"]) != 2 or np.array_equal(*records_of["sst"]):
        raise ValueError(f"{case}: sst is the same in both surface records: the second read would not show")
    print(case, "cells that differ between the surface records:", {f: int(np.sum(a != b)) for f, (a, b) in records_of.items()}, flush=True)
    for phase, first, end in (("steps", 0, STEPS * plan["dt_seconds"]), ("forecast", 0, plan["forecast_seconds"]),
                              (RESTART_PHASE, plan["restart_seconds"], plan["forecast_seconds"])):
        reads = re.findall(r"Read 'surface' input stream valid at (\S+)", (trial / phase / "log.atmosphere.0000.out").read_text())
        expected = [stamp_of(start + timedelta(seconds=s)) for s in range(first, end, every)]
        if reads != expected:
            raise ValueError(f"{case} {phase}: read {reads}, expected {expected}")
        if phase == "steps":
            continue
        last = files_at(trial / phase, plan["history_template"])[-1]
        with nc.Dataset(last) as data:
            held = np.ma.getdata(data["sst"][0])
        same = [float(np.mean(values == held)) for values in records_of["sst"]]
        if not same[1] > max(0.5, same[0]):
            raise ValueError(f"{case} {phase}: {last.name} does not hold the sst of the second record (equal cells by record: {same})")
        if (case, phase) == ("RGTUTR", RESTART_PHASE):
            # both also at the restart time: atm_core_run resets the alarms of restart, output and diagnostics alone (mpas_atm_core.F:665-673)
            begin, hours = start + timedelta(seconds=first), (end - first) // 3600
            for pattern, wanted in (("*.snd", [f"{name}.{begin + timedelta(hours=h):%Y%m%d%H%M}.snd" for h in range(0, hours + 1, 3) for name in TUTORIAL_STATIONS]),
                                    ("surface_winds.*.nc", [f"surface_winds.{begin + timedelta(hours=h):%Y-%m-%d_%H}.nc" for h in range(hours + 1)])):
                found = sorted(p.name for p in (trial / phase).glob(pattern))
                if found != sorted(wanted):
                    raise ValueError(f"{case} {phase}: {found}, expected {sorted(wanted)}")
        print(case, phase, "surface records read:", *reads, "cells with the sst of each at the end:", *same, flush=True)


def set_surface_input(path, every):
    """The input_interval of the 'surface' stream, the rest of the file as it is."""
    text = path.read_text()
    changed, count = re.subn(r'(<stream name="surface"[^>]*?input_interval=")[^"]*(")', rf"\g<1>{every}\g<2>", text)
    if count != 1:
        raise ValueError(f"{path}: {count} surface streams")
    path.write_text(changed)


def stage_package(case, downloads, package):
    """Copy the case configuration, tables and mesh from the top directory of the package."""
    if case in RG_CASES:
        stage_rg(case, downloads, package)
        return
    _, archive, mesh = CASES[case]
    with tarfile.open(downloads / archive, "r:gz") as source:
        members = source.getmembers()
        roots = {Path(m.name).parent for m in members if m.isfile() and Path(m.name).name == "namelist.atmosphere"}
        if len(roots) != 1:
            raise ValueError(f"{archive} must have one namelist.atmosphere")
        root = roots.pop()
        for member in members:
            path = Path(member.name)
            if not member.isfile() or path.parent != root:
                continue
            if (path.name == mesh or path.name.startswith(PACKAGE_PREFIXES) or path.name.endswith(".TBL")
                    or path.name.lower().startswith("readme")):
                with source.extractfile(member) as data, (package / flat_name(path.name)).open("xb") as out:
                    shutil.copyfileobj(data, out)
    if case in JW_GRIDS:  # the package's files under the name of a mesh made here
        with tarfile.open(downloads / TINY_SOURCE[0], "r:gz") as source:
            member = next(m for m in source.getmembers() if m.isfile() and Path(m.name).name == TINY_SOURCE[1])
            with source.extractfile(member) as data, (package / TINY_SOURCE[1]).open("xb") as out:
                shutil.copyfileobj(data, out)
        icosahedron("grid", package / TINY_SOURCE[1], package / mesh, JW_GRIDS[case])
        for path in sorted([*package.glob("namelist.*"), *package.glob("streams.*")]):
            path.write_text(path.read_text().replace("x1.40962", mesh.removesuffix(".grid.nc")))
    if case in JW_SPHERES:
        source_archive, name, length = JW_SPHERES[case]
        with tarfile.open(downloads / source_archive, "r:gz") as source:
            member = next(m for m in source.getmembers() if m.isfile() and Path(m.name).name == name)
            with source.extractfile(member) as data, (package / name).open("xb") as out:
                shutil.copyfileobj(data, out)
        unit_sphere(package / name, package / mesh)
        (package / name).unlink()
        for path in sorted([*package.glob("namelist.*"), *package.glob("streams.*")]):
            path.write_text(path.read_text().replace("x1.40962", mesh.removesuffix(".grid.nc")))
        path = package / "namelist.atmosphere"
        path.write_text(set_nml(path.read_text(), "config_len_disp", length))
    if not (package / mesh).is_file():
        raise ValueError(f"{archive} lacks the mesh {mesh}")
    if case in LES_CASES:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value in reversed(LES_CASES[case]):
            text = add_nml(text, "config_horiz_mixing", key, value)
        path.write_text(text)
    if case in TIME_STEP_CASES:
        path = package / "namelist.atmosphere"
        path.write_text(set_nml(path.read_text(), "config_dt", TIME_STEP_CASES[case]))
    if case in IDEAL_OPTIONS:
        path = package / "namelist.atmosphere"
        key, value = IDEAL_OPTIONS[case]
        text = path.read_text()
        path.write_text(set_nml(text, key, value) if assignment(text, key) else add_nml(text, "config_horiz_mixing", key, value))
    if case in IDEAL_PHYSICS:
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key, value, after in IDEAL_PHYSICS[case]:
            text = add_nml(text, after, key, value) if after else set_nml(text, key, value)
        path.write_text(text)
    if case in SC_LEVEL_CASES:
        path = package / "namelist.init_atmosphere"
        path.write_text(set_nml(path.read_text(), "config_nvertlevels", str(SC_LEVEL_CASES[case])))
    if case in PLANE_SIZES:
        levels.tile_plane(package / mesh, *PLANE_SIZES[case])
    if case in PLANE_CASES:
        scale = PLANE_CASES[case][1]
        if scale == 1:
            double_plane(package / mesh, PLANE_COPIES.get(case, 2))
        else:
            scale_plane(package / mesh, scale)
            path = package / "namelist.atmosphere"
            text = path.read_text()
            path.write_text(set_nml(text, "config_len_disp", str(float(Decimal(nml_value(text, "config_len_disp")) * scale))))
    if case in RAIN_CASES:
        scale = RAIN_SCALES.get(case, RAIN_SCALE)
        scale_plane(package / mesh, scale)
        path = package / "namelist.atmosphere"
        text = path.read_text()
        for key in ("config_dt", "config_len_disp"):
            text = set_nml(text, key, str(float(Decimal(nml_value(text, key)) * scale)))
        path.write_text(text)


def scale_plane(path, factor):
    """Multiply every distance of a planar periodic mesh file by `factor`, its areas by the square."""
    import netCDF4 as nc

    with nc.Dataset(path, "r+") as data:
        data.set_auto_maskandscale(False)
        if data.on_a_sphere.strip() != "NO":
            raise ValueError(f"{path} is not a planar mesh")
        for name in ("x_period", "y_period"):
            if name in data.ncattrs():
                data.setncattr(name, data.getncattr(name) * factor)
        for name in [a + b for b in ("Cell", "Edge", "Vertex") for a in "xyz"] + ["dcEdge", "dvEdge", "nominalMinDc"]:
            if name in data.variables:
                data.variables[name][...] = data.variables[name][...] * factor
        for name in ("areaCell", "areaTriangle", "kiteAreasOnVertex"):
            data.variables[name][...] = data.variables[name][...] * factor**2


def unit_sphere(source, target):
    """The mesh of a static file as a grid file on the unit sphere, with the variables of JW's own grid file: distances divided by the
    sphere's radius, areas by its square."""
    import netCDF4 as nc
    import numpy as np

    names = [a + b for b in ("Cell", "Edge", "Vertex") for a in ("lat", "lon", "x", "y", "z")] + [
        "meshDensity", "indexToCellID", "indexToEdgeID", "indexToVertexID", "cellsOnEdge", "nEdgesOnCell", "nEdgesOnEdge", "edgesOnCell", "edgesOnEdge", "weightsOnEdge",
        "dvEdge", "dcEdge", "angleEdge", "areaCell", "areaTriangle", "cellsOnCell", "verticesOnCell", "verticesOnEdge", "edgesOnVertex", "cellsOnVertex", "kiteAreasOnVertex"]
    with nc.Dataset(source) as old, nc.Dataset(target, "w", format="NETCDF3_64BIT_OFFSET") as new:
        old.set_auto_maskandscale(False)
        radius = float(old.sphere_radius)
        if old.on_a_sphere.strip() != "YES" or not radius > 1.0e6:
            raise ValueError(f"{source} is not a mesh of the Earth's size")
        new.setncatts({"on_a_sphere": "YES", "sphere_radius": 1.0})
        for name in ("nCells", "nEdges", "nVertices", "maxEdges", "maxEdges2", "TWO", "vertexDegree"):
            new.createDimension(name, len(old.dimensions[name]))
        new.createDimension("Time", None)
        for name in names:
            value = old.variables[name][...]
            if value.dtype.kind == "f":
                value = value.astype("f8")
                if name.startswith(("area", "kite")):
                    value /= radius ** 2
                elif name in ("dvEdge", "dcEdge") or name[0] in "xyz":
                    value /= radius
            new.createVariable(name, "i4" if value.dtype.kind == "i" else "f8", old.variables[name].dimensions)[...] = value
        if not np.isclose(new.variables["areaCell"][:].sum(), 4 * np.pi, rtol=1e-4):
            raise ValueError(f"the cells of {source} do not cover the sphere")


def double_plane(path, copies=2):
    """Put a planar periodic mesh beside itself in y: `copies` times the cells and the period, the same cells in each part."""
    import netCDF4 as nc
    import numpy as np

    places = {"nCells": "Cell", "nEdges": "Edge", "nVertices": "Vertex"}
    links = {f"{a}On{b}": (a[0].upper() + a[1:], b) for a, b in (
        ("cells", "Cell"), ("edges", "Cell"), ("vertices", "Cell"), ("cells", "Edge"), ("vertices", "Edge"), ("edges", "Edge"), ("cells", "Vertex"), ("edges", "Vertex"))}
    element = {"Cells": "Cell", "Edges": "Edge", "Vertices": "Vertex"}
    old = path.with_name(path.name + ".one")
    path.rename(old)
    with nc.Dataset(old) as one, nc.Dataset(path, "w", format=one.data_model) as two:
        one.set_auto_maskandscale(False)
        two.set_auto_maskandscale(False)
        if one.on_a_sphere.strip() != "NO":
            raise ValueError(f"{path} is not a planar mesh")
        y = {name: one.variables[f"y{name}"][:] for name in places.values()}
        rows = np.unique(np.round(y["Cell"], 3))
        period = len(rows) * (rows[-1] - rows[0]) / (len(rows) - 1)
        two.setncatts({k: one.getncattr(k) * (copies if k == "y_period" else 1) for k in one.ncattrs()})
        for name, size in one.dimensions.items():
            two.createDimension(name, None if size.isunlimited() else len(size) * (copies if name in places else 1))
        for name, source in one.variables.items():
            target = two.createVariable(name, source.dtype, source.dimensions)
            target.setncatts({k: source.getncattr(k) for k in source.ncattrs()})
            value = source[...]
            axis = [n for n, d in enumerate(source.dimensions) if d in places]
            if not axis:
                target[...] = value
                continue
            both = [value] * copies
            if name in links:
                to, owner = links[name]
                to = element[to]
                count = len(y[to])
                step = y[to][np.maximum(value, 1) - 1] - y[owner][:, None]  # more than half a period away: across the seam
                across = np.where(step > period / 2, -1, np.where(step < -period / 2, 1, 0))
                both = [np.where(value > 0, value + (part + across) % copies * count, value) for part in range(copies)]
            elif name.startswith("indexTo"):
                both = [value + part * len(value) for part in range(copies)]
            elif name in ("yCell", "yEdge", "yVertex"):
                both = [value + part * period for part in range(copies)]
            target[...] = np.concatenate(both, axis=axis[0])
    old.unlink()


def make_rain(path, radius=300.0e3):
    """Write rain into the initial state: 15 g/kg up to 12 km, less above, 1 g/kg at 20 km, times cos(pi/2 r / R)**2 inside
    R = 300 km around the mean of the cell centres."""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path, "r+") as data:
        data.set_auto_maskandscale(False)
        x, y = (np.asarray(data.variables[name][:], "f8") for name in ("xCell", "yCell"))
        z = np.asarray(data.variables["zgrid"][:], "f8")
        z = 0.5 * (z[:, 1:] + z[:, :-1])
        r = np.minimum(np.hypot(x - x.mean(), y - y.mean()) / radius, 1.0)
        rain = np.interp(z, (0.0, 12.0e3, 20.0e3), (0.015, 0.015, 0.001)) * (np.cos(0.5 * np.pi * r) ** 2 * (r < 1.0))[:, None]
        qr = data.variables["qr"]
        if qr[:].any():
            raise ValueError(f"{path} has rain already")
        qr[0] = rain.astype(qr.dtype)


def rain_parts(path, dt):
    """The most parts into which Kessler splits the fall of the initial rain in a step (module_mp_kessler.F:97-125)."""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        rain, rho = (np.asarray(data.variables[name][0], "f8") for name in ("qr", "rho"))
        depth = np.diff(np.asarray(data.variables["zgrid"][:], "f8"), axis=1)
    speed = 36.34 * (0.001 * rho * np.maximum(rain, 0.0)) ** 0.1364 * np.sqrt(rho[:, :1] / rho)
    return max(1, int(np.floor((speed * dt / depth).max() / 0.75 + 1.0)))


def check_rain(path, dt, case):
    """There is rain, and Kessler splits its first fall except in the cases of RAIN_WHOLE."""
    import netCDF4 as nc

    parts = rain_parts(path, dt)
    print(f"{case}: Kessler splits the first fall of the rain into up to {parts} parts", flush=True)
    if parts < 2 and case not in RAIN_WHOLE:
        raise ValueError(f"{case}: the rain falls less than 0.75 of a layer in a step")
    if case in RAIN_WHOLE and parts > 1:
        raise ValueError(f"{case}: Kessler splits the fall")
    with nc.Dataset(path) as data:
        if not (data.variables["qr"][0] > 0).any():
            raise ValueError(f"{case}: there is no rain")


NOAHMP_TABLE = "NoahmpTable.TBL"


def table_text(text, change):
    """MPAS's Noah-MP table with one change: the soil parameters of STAS_RUC in use ("ruc"), one of them changed that is not in use ("unused"),
    a group that no read asks for ("extra"), or two groups in the other order ("order")."""
    def once(pattern, new, text):
        text, count = re.subn(pattern, new, text, flags=re.S | re.M)
        if count != 1:
            raise ValueError(f"{NOAHMP_TABLE}: {count} places for the change {change}")
        return text

    if change == "ruc":
        return once(r'^( *SLTYPE *= *)"STAS"', r'\1"STAS_RUC"', text)
    if change == "unused":
        return once(r"^(&noahmp_soil_stas_ruc_parameters\n(?:(?!^/).)*?^ *BB *= *)4\.050,", r"\g<1>4.125,", text)
    if change == "extra":
        return text.rstrip("\n") + "\n\n&unused\n X = 1\n/\n"
    if change == "order":
        group = r"(^&{}\n.*?^/\n)"
        return once(group.format("noahmp_rad_parameters") + r"(\s*)" + group.format("noahmp_global_parameters"), r"\3\2\1", text)
    raise ValueError(f"{NOAHMP_TABLE}: no change {change}")


def rewrite_init(path, without=None, form=None, soil=None):
    """The file again without the variable `without`, in the format `form`, or with `soil` layers in the ground: those below the fourth are
    SOIL_BELOW thick and hold what the fourth does."""
    import netCDF4 as nc
    import numpy as np

    old = path.with_name(path.name + ".first")
    path.rename(old)
    with nc.Dataset(old) as a, nc.Dataset(path, "w", format=form or a.data_model) as b:
        for data in (a, b):
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
        b.set_fill_off()
        if without and without not in a.variables:
            raise ValueError(f"{path} has no {without}")
        layers = len(a.dimensions["nSoilLevels"]) if soil else 0
        if soil and (layers != 4 or soil <= layers):
            raise ValueError(f"{path} has {layers} soil layers")
        b.setncatts({name: a.getncattr(name) for name in a.ncattrs()})
        for name, dim in a.dimensions.items():
            b.createDimension(name, None if dim.isunlimited() else soil if soil and name == "nSoilLevels" else len(dim))
        kept = {name: v for name, v in a.variables.items() if name != without}
        for name, v in kept.items():
            b.createVariable(name, v.dtype, v.dimensions).setncatts({x: v.getncattr(x) for x in v.ncattrs()})
        for name, v in kept.items():
            value = v[...]
            if soil and "nSoilLevels" in v.dimensions:
                if v.dimensions[-1] != "nSoilLevels" or name not in ("dz", "dzs", "zs", "sh2o", "smois", "tslb"):
                    raise ValueError(f"{path} {name}: not a field of the ground this knows")
                more = np.repeat(value[..., -1:], soil - layers, axis=-1)
                if name == "dz" and value.any():  # MPAS 8.4.2 writes it and sets it nowhere
                    raise ValueError(f"{path} dz is not 0")
                if name == "dzs":
                    more[...] = SOIL_BELOW
                if name == "zs":  # the middle of the layer (mpas_atmphys_initialize_real.F:326-331)
                    more = value[..., -1:] + a.variables["dzs"][...][..., -1:] / 2 + SOIL_BELOW * (np.arange(soil - layers) + 0.5)
                value = np.concatenate([value, more.astype(value.dtype)], axis=-1)
            b.variables[name][...] = value
    if form:
        with path.open("rb") as data:
            if (magic := data.read(4)) != {"NETCDF3_CLASSIC": b"CDF\x01", "NETCDF3_64BIT_OFFSET": b"CDF\x02"}[form]:
                raise ValueError(f"{path} begins with {magic}, not as {form}")
    old.unlink()


RD, RV, CP, GRAVITY = 287.0, 461.6, 7.0 * 287.0 / 2.0, 9.80616  # mpas_constants.F


def column_state(theta, rho, qv):
    """Pressure and temperature from the potential temperature, the density of the dry air and the water vapour, as the atmosphere makes them."""
    pressure = 1.0e5 * (RD * rho * theta * (1.0 + RV / RD * qv) / 1.0e5) ** (CP / (CP - RD))
    return pressure, theta * (pressure / 1.0e5) ** (RD / CP)


def top_pressure(pressure, zgrid):
    """At the top interface, from the two highest layers (mpas_atmphys_interface.F:494-506)."""
    import numpy as np

    z1, z2 = (0.5 * (zgrid[:, -n] + zgrid[:, -n - 1]) for n in (1, 2))
    w = (zgrid[:, -1] - z2) / (z1 - z2)
    return np.exp(w * np.log(pressure[:, -1]) + (1.0 - w) * np.log(pressure[:, -2]))


def added_layers(top):
    """RRTMG's longwave layers above the model's top: max(nint(p / 4 hPa), 1) (module_ra_rrtmg_lw.F:11822)."""
    import numpy as np

    return np.maximum(np.floor(np.asarray(top, "f8") / 400.0 + 0.5), 1).astype(int)


def scale_columns(path, top):
    """Multiply the pressure of each column by one factor, exp(a + b sin(latitude)), so that 1 % of the cells have less than top[0] at the model's top and
    1 % more than top[1]. Pressure and total density times the same factor stay in hydrostatic balance at the same virtual temperature. Where the factor is
    above 1 the water vapour is divided by it, else the air would be far above saturation. The wind stays."""
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path, "r+") as data:
        data.set_auto_maskandscale(False)
        theta, rho, qv = (np.asarray(data.variables[name][0], "f8") for name in ("theta", "rho", "qv"))
        zgrid, side = np.asarray(data.variables["zgrid"][...], "f8"), np.sin(np.asarray(data.variables["latCell"][...], "f8"))
        pressure, _ = column_state(theta, rho, qv)
        first = np.log(top_pressure(pressure, zgrid))
        few = max(1, len(first) // 100)

        def ends(b):
            values = np.sort(first + b * side)
            return values[few], values[-few - 1]

        wanted = np.log(top[1] / top[0])
        tries = [b for b in np.linspace(-1.0, 1.0, 2001) if ends(b)[1] - ends(b)[0] >= wanted]
        if not tries:
            raise ValueError(f"{path}: no factor gives the top pressures {top}")
        b = min(tries, key=abs)
        low, high = ends(b)
        factor = np.exp(0.5 * (np.log(top[0]) + np.log(top[1]) - low - high) + b * side)[:, None]
        moist = qv / np.maximum(factor, 1.0)
        dry = factor * rho * (1.0 + qv) / (1.0 + moist)
        heat = factor * pressure / (RD * dry * (1.0 + RV / RD * moist))
        fields = {"rho": dry, "qv": moist, "theta": heat * (1.0e5 / (factor * pressure)) ** (RD / CP)}

        def unbalanced(p, density):
            """The largest vertical force that is left, as a part of the weight."""
            middle = 0.5 * (zgrid[:, 1:] + zgrid[:, :-1])
            weight = 0.5 * GRAVITY * (density[:, 1:] + density[:, :-1])
            return np.abs(np.diff(p, axis=1) / np.diff(middle, axis=1) + weight).max(axis=1) / weight.min(axis=1)

        after, _ = column_state(fields["theta"], dry, moist)
        extra = (unbalanced(after, dry * (1.0 + moist)) - unbalanced(pressure, rho * (1.0 + qv))).max()
        layers = np.bincount(added_layers(top_pressure(after, zgrid)))
        print(f"{path.name}: pressure times {factor.min():.4f} to {factor.max():.4f}; cells by layers added above the top:", *layers, f"; more out of balance by {extra:.2e}", flush=True)
        if extra > 1.0e-6 or len(layers) < 5 or not layers[1] or not layers[4]:
            raise ValueError(f"{path}: out of balance, or no cell with 1 or with 4 added layers")
        for name, value in fields.items():
            data.variables[name][0] = value.astype(data.variables[name].dtype)
        held = data.variables["surface_pressure"]
        held[0] = (held[0] * factor[:, 0]).astype(held.dtype)


def validate_change(init, history, checkpoint, case):
    """The changed input acted: without sst the model starts with 0 everywhere, every layer of the ground is in the checkpoint and the
    temperature of MPAS's four and of the lowest one has changed in more than half of the land, and swdnb is there at every time and not 0.
    The added layers between those start with one temperature: without a gradient a right run may leave them as they are."""
    import netCDF4 as nc
    import numpy as np

    def read(path, name):
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            return np.asarray(data.variables[name][...])

    change = INIT_CHANGES.get(case, {})
    if change.get("without") and read(history[0], change["without"]).any():
        raise ValueError(f"{case}: {change['without']} is not 0 at the start")
    if change.get("soil"):
        first, last, land = read(init, "tslb"), read(checkpoint, "tslb"), read(init, "landmask") == 1
        if last.shape[-1] != change["soil"] or not np.isfinite(last).all():
            raise ValueError(f"{case}: the checkpoint's tslb has {last.shape[-1]} layers or is not finite")
        changed = (first != last)[0][land].mean(axis=0)  # the ground's layers in the columns of land
        print(f"{case}: the part of the land whose soil temperature has changed, by layer:", *(f"{x:.3f}" for x in changed), flush=True)
        between = changed[4:-1]
        if len(between):
            print(f"{case}: added layers above the lowest that changed in more than half of the land: {(between > 0.5).sum()} of {len(between)}", flush=True)
        if not land.any() or min(*changed[:4], changed[-1]) <= 0.5:
            raise ValueError(f"{case}: one of MPAS's four soil layers or the lowest one did not change in half of the land")
    if change.get("top"):
        seen = set()  # the air moves back to its balance: 4 layers are gone after two hours, so one file with each number is enough
        for path in history[1:]:
            layers = np.bincount(added_layers(read(path, "plrad")[0]), minlength=5)
            print(f"{case}: {path.name}: cells by layers added above the top:", *layers, flush=True)
            seen.update(np.flatnonzero(layers).tolist())
        if not {1, 4} <= seen:
            raise ValueError(f"{case}: no cell with 1 or with 4 added layers")
    if case in SWDNB_CASES:
        lit = [int((read(path, "swdnb") > 0).sum()) for path in history]
        print(f"{case}: columns with swdnb above 0 at each time:", *lit, flush=True)
        if not all(lit[1:]):
            raise ValueError(f"{case}: swdnb is 0 everywhere")


def validate_weather(init, history, checkpoints, case):
    """The weather the case is for: rain near both storms' centres within the run; or ground below -30 C, snow and sea ice at the start and at the end of
    every run (checkpoints: the last of each), and cloud ice and snow in the air at the end."""
    import netCDF4 as nc
    import numpy as np

    def read(path, name):
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            return np.asarray(data.variables[name][0], "f8")

    if WEATHER_CASES[case] == "STM":
        fallen = sum(read(history[-1], name) - read(history[0], name) for name in ("rainc", "rainnc"))
        lat, lon = read_mesh(init, "latCell"), read_mesh(init, "lonCell")
        for storm, place in STORMS.items():
            a, b = np.radians(place)
            near = np.arccos(np.clip(np.sin(a) * np.sin(lat) + np.cos(a) * np.cos(lat) * np.cos(lon - b), -1, 1)) * 6371.0 < 300
            print(f"{case}: {storm}: {near.sum()} cells within 300 km, rain up to {fallen[near].max(initial=0):.2f} mm", flush=True)
            if fallen[near].max(initial=0) < 0.1:
                raise ValueError(f"{case}: no rain at {storm}")
        return
    land = read_mesh(init, "landmask") == 1
    for path in (init, *checkpoints):
        counts = {"below 243 K": (read(path, "skintemp") < 243.15).sum(), "snow on land": (read(path, "snow")[land] > 0).sum(), "sea ice": (read(path, "xice")[~land] > 0).sum(),
                  **{name: (read(path, name) > 1e-6).sum() for name in ("qi", "qs") if path != init}}
        print(f"{case}: {path.parent.name}/{path.name}:", *(f"{name}: {count}" for name, count in counts.items()), flush=True)
        if not all(counts.values()):
            raise ValueError(f"{case}: {path.name}: not the cold day it is for: {counts}")


def read_mesh(path, name):
    import netCDF4 as nc
    import numpy as np

    with nc.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        return np.asarray(data.variables[name][...])


def zero_field(path, name):
    """Set the variable `name` of a file to zero everywhere; it must have held something."""
    import netCDF4 as nc

    with nc.Dataset(path, "r+") as data:
        data.set_auto_maskandscale(False)
        if not data.variables[name][...].any():
            raise ValueError(f"{path} {name} is zero already")
        data.variables[name][...] = 0


def keep_on_rank0(path, name, partition):
    """Set the variable `name` of a file to zero in the cells that `partition` does not give to rank 0; both parts must have held something."""
    import netCDF4 as nc
    import numpy as np

    other = np.array([int(line) for line in partition.read_text().split()]) != 0
    with nc.Dataset(path, "r+") as data:
        data.set_auto_maskandscale(False)
        variable = data.variables[name]
        if variable.dimensions[:2] != ("Time", "nCells"):
            raise ValueError(f"{path} {name} has the dimensions {variable.dimensions}")
        values = variable[...]
        if not values[:, other].any() or not values[:, ~other].any():
            raise ValueError(f"{path} {name} is zero already on rank 0 or on all the others")
        values[:, other] = 0
        variable[...] = values


def check_rank0(trial, plan):
    """MPAS asks for each aerosol's maximum over all ranks (mpas_atmphys_init_microphysics.F:172-212): at the start of the forecast the one that the init
    file holds on rank 0 only is the file's everywhere, 0 on the other ranks, and the one it does not hold is a profile, on every rank."""
    import netCDF4 as nc
    import numpy as np

    case = plan["case"]
    held, other = RANK0_AEROSOL[case], ZERO_AEROSOL[plan["base_case"]]
    blocks = np.array([int(line) for line in (trial / "package" / plan["partition_file"]).read_text().split()])
    first = files_at(trial / "steps", plan["bisection_template"])[0]
    with nc.Dataset(trial / "init" / plan["init_file"]) as a, nc.Dataset(first) as b:
        for data in (a, b):
            data.set_auto_maskandscale(False)
        before, after, made = a.variables[held][0], b.variables[held][0], b.variables[other][0]
    for rank in range(blocks.max() + 1):
        mine = blocks == rank
        print(f"{case}: rank {rank}: largest {held} {after[mine].max():.6g}, {other} {made[mine].min():.6g} to {made[mine].max():.6g}", flush=True)
        if not np.array_equal(before[mine], after[mine]) or bool(after[mine].any()) != (rank == 0):
            raise ValueError(f"{case}: rank {rank} did not keep the init file's {held}")
        if not (made[mine] > 0).all():
            raise ValueError(f"{case}: rank {rank} has no profile of {other}")


def check_blocks(trial, plan):
    """Each run of a case of RESTART_BLOCKS finds the blocks of its own number of ranks and no others, and its log says so many ranks."""
    for phase, ranks in plan["phase_ranks"].items():
        file = plan["restart_partition_file"] if phase == RESTART_PHASE and "restart_partition_file" in plan else plan["partition_file"]
        found = {path.name: path.resolve() for path in (trial / phase).glob("*.graph.info*")}
        name = f"{plan['partition_file'].rpartition('.')[0]}.{ranks}"
        if found != ({} if ranks == 1 else {name: (trial / "package" / file).resolve()}):
            raise ValueError(f"{plan['case']} {phase}: {ranks} ranks, but the blocks {found}")
        said = re.findall(r"Log File for task +0 of +(\d+)", (trial / phase / "log.atmosphere.0000.out").read_text(errors="replace"))
        if said != [str(ranks)]:
            raise ValueError(f"{plan['case']} {phase}: MPAS's log says {said} ranks, not {ranks}")


def rg_partition(mesh_path, ranks):
    """A partition of RG's mesh into `ranks` blocks for config_block_decomp_file_prefix (one 0-based block ID per cell,
    in cell order, the graph.info.part.N format mpas_block_decomp.F:107-250 reads): the cells sorted by lonCell (ties
    by cell ID) and cut into `ranks` runs of nearly equal length (the first nCells % ranks runs one cell longer), i.e.
    longitude sectors. Any partition is valid input for MPAS; this one is deterministic and needs no METIS."""
    import netCDF4 as nc

    with nc.Dataset(mesh_path) as data:
        data.set_auto_maskandscale(False)
        lon = [float(x) for x in data.variables["lonCell"][:]]
    order = sorted(range(len(lon)), key=lambda i: (lon[i], i))
    base, extra = divmod(len(lon), ranks)
    block = [0] * len(lon)
    start = 0
    for rank in range(ranks):
        length = base + (rank < extra)
        for i in order[start:start + length]:
            block[i] = rank
        start += length
    return "".join(f"{b}\n" for b in block)


def graph_partition(mesh_path, sizes, zones=()):
    """A partition of a mesh into connected-as-possible compact blocks with exactly sizes[rank] owned cells, in the
    graph.info.part.N format. Deterministic and without METIS: the blocks are grown one after another, the smallest
    first; each starts at the free cell with the most neighbours already in a block (the first by cell ID) and takes the
    free neighbour cell with the most neighbours in the block itself (the first reached), or, when it has none left,
    the next free start cell. The blocks have irregular edges, corners where several meet, and, where small ones lie
    side by side, neighbours that only the second halo layer reaches. zones[rank] = (low, high): a block of cells with
    low <= bdyMaskCell <= high only (a limited-area mesh: 0 interior, 1-5 relaxation zone, 6-7 specified zone); None or
    no entry: any cell."""
    import heapq
    import netCDF4 as nc

    with nc.Dataset(mesh_path) as data:
        data.set_auto_maskandscale(False)
        counts = data.variables["nEdgesOnCell"][:].tolist()
        rows = data.variables["cellsOnCell"][:].tolist()
        mask = data.variables["bdyMaskCell"][:].tolist() if zones else ()
    neighbours = [[c - 1 for c in row[:n] if c > 0] for row, n in zip(rows, counts)]
    if sum(sizes) != len(neighbours) or min(sizes) < 1:
        raise ValueError(f"the block sizes sum to {sum(sizes)}, the mesh has {len(neighbours)} cells")
    block = [-1] * len(neighbours)
    taken = [0] * len(neighbours)  # neighbours already in a block
    starts = [(0, i) for i in range(len(neighbours))]
    for rank in sorted(range(len(sizes)), key=lambda r: (sizes[r], r)):
        inside, reached, order, heap = {}, {}, 0, []
        low, high = (zones[rank] if zones else None) or (None, None)
        outside = []  # start cells that are not in the block's zone
        for _ in range(sizes[rank]):
            cell = -1
            while heap:
                n, _, i = heapq.heappop(heap)
                if block[i] < 0 and -n == inside[i]:
                    cell = i
                    break
            while cell < 0:
                n, i = heapq.heappop(starts)
                if block[i] < 0 and -n == taken[i]:
                    if low is None or low <= mask[i] <= high:
                        cell = i
                    else:
                        outside.append((n, i))
            block[cell] = rank
            for i in neighbours[cell]:
                if block[i] >= 0:
                    continue
                taken[i] += 1
                heapq.heappush(starts, (-taken[i], i))
                if low is not None and not low <= mask[i] <= high:
                    continue
                inside[i] = inside.get(i, 0) + 1
                if i not in reached:
                    reached[i] = order
                    order += 1
                heapq.heappush(heap, (-inside[i], reached[i], i))
        for start in outside:
            heapq.heappush(starts, start)
    if [block.count(rank) for rank in range(len(sizes))] != list(sizes):
        raise ValueError("the partition does not have the block sizes asked for")
    return "".join(f"{b}\n" for b in block)


def one_cell_block(mesh_path):
    """Rank 1 owns one interior cell, rank 0 all others. An edge belongs to the rank of its first cell, and MPAS's group exchange returns before
    the receive on a rank that sends nothing (mpas_halo.F:625-628), so the cell must be the first of some of its edges and the second of others: the
    first such cell. Cell 1 is the first of all its edges: rank 0 then sends none, and MPAS stops in the first step (MPI_ERR_TRUNCATE)."""
    import netCDF4 as nc

    with nc.Dataset(mesh_path) as data:
        data.set_auto_maskandscale(False)
        mask = data.variables["bdyMaskCell"][:].tolist()
        pairs = [(a, b) for a, b in data.variables["cellsOnEdge"][:].tolist() if a > 0 and b > 0]
    both = {a for a, _ in pairs} & {b for _, b in pairs}
    cell = min(c for c in both if mask[c - 1] == 0)
    return "".join(f"{int(i == cell)}\n" for i in range(1, len(mask) + 1))


def boundary_times(entry, start, seconds):
    """The times of the files that a run of `seconds` from `start` reads through the lbc_in stream `entry`, as MPAS does: both the alarm and
    the file names count from the stream's reference_time, by default the start of the run's clock, a restart's own start; the first read is
    the latest time not after the start, then every interval up to the end (mpas_atm_boundaries.F:144-157, mpas_build_stream_filename)."""
    every = timedelta(seconds=interval(entry.get("input_interval")))
    if entry.get("filename_interval") != "input_interval" and entry.get("filename_template") != "lbc.nc":  # RGLONE: one file with every time
        raise ValueError("lbc_in must have one file an interval")
    reference = datetime.strptime(entry.get("reference_time", stamp_of(start)), "%Y-%m-%d_%H:%M:%S")
    times = [reference + (start - reference) // every * every]
    while times[-1] < start + timedelta(seconds=seconds):
        times.append(times[-1] + every)
    return times


def check_boundaries(trial):
    """Every model run of a limited-area case finds the boundary files it will read, among those that the lbc phase writes."""
    plan = json.loads((trial / "plan.json").read_text())
    if not plan.get("lbc"):
        return
    for phase in plan_phases(plan):
        if phase == "tables" or phase in INIT_CORE_PHASES:
            continue
        text = (trial / phase / "namelist.atmosphere").read_text()
        start = datetime.strptime(nml_value(text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
        entry = stream(ET.parse(trial / phase / "streams.atmosphere").getroot(), "lbc_in")
        for moment in boundary_times(entry, start, interval(nml_value(text, "config_run_duration"))):
            name = expand(plan["lbc"]["template"] if plan["case"] == "RGLONE" else entry.get("filename_template"), moment)
            if name not in plan["lbc"]["files"] or not (trial / phase / name).is_symlink():
                raise ValueError(f"{plan.get('case')} {phase}: the run reads {name}, which the lbc phase does not write")


def prepare(case, downloads, build, trial):
    """Stage one trial of `case` and check that its runs find their boundary files."""
    prepare_phases(case, downloads, build, trial)
    check_boundaries(trial)


def archive_partition(archive, partition, package):
    """The blocks NCAR's archive has for a number of ranks."""
    with tarfile.open(archive, "r:gz") as source:
        found = [m for m in source.getmembers() if m.isfile() and Path(m.name).name == partition]
        if len(found) != 1:
            raise ValueError(f"{archive.name} has {len(found)} files {partition}")
        with source.extractfile(found[0]) as data, (package / partition).open("xb") as out:
            shutil.copyfileobj(data, out)


def restart_ranks(case, trial, downloads):
    """Each run of an IDEAL_RESTARTS trial gets the blocks of its own number of ranks; a run on one rank gets none."""
    base, before, after = IDEAL_RESTARTS[case]
    plan = json.loads((trial / "plan.json").read_text())
    plan["phase_ranks"] = {"forecast": before, RESTART_PHASE: after}
    if before == 1:
        (trial / "forecast" / plan["partition_file"]).unlink()
    elif after != before:
        (trial / RESTART_PHASE / plan["partition_file"]).unlink()
        if after > 1:
            again = f"{plan['partition_file'].rpartition('.')[0]}.{after}"
            archive_partition(downloads / CASES[base][1], again, trial / "package")
            (trial / RESTART_PHASE / again).symlink_to(Path("..") / "package" / again)
            plan["restart_partition_file"] = again
    (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")


def prepare_phases(case, downloads, build, trial):
    """Stage one trial of `case`; a multi-rank case (PARALLEL_CASES) is its one-rank case's trial plus the partition."""
    if case in GENERATED and FLAVOUR not in GENERATED[case].precisions:
        raise ValueError(f"{case}: precision {FLAVOUR} is not requested")
    if case in SINGLE_ONLY and FLAVOUR != "single":
        raise ValueError(f"{case} in double precision needs about 145 GiB of memory; a runner has 13 GiB and 76 GiB of swap")
    if case in THREE_STEPS and FLAVOUR != "double":
        raise ValueError(f"{case} is {THREE_STEPS[case]} in double precision; single precision runs {THREE_STEPS[case]} itself")
    if case in STREAMS_CASES:
        prepare_phases(STREAMS_CASES[case], downloads, build, trial)
        prepare_streams(case, trial)
        return
    if case in FORM_CASES:
        if case in FORM_DOUBLE_ONLY and FLAVOUR != "double":
            raise ValueError(f"{case}: the single-precision build has no other precision to read")
        prepare_phases(FORM_CASES[case][0], downloads, build, trial)
        prepare_forms(case, trial)
        if case in IDEAL_RESTARTS:
            restart_ranks(case, trial, downloads)
        return
    if case not in PARALLEL_CASES:
        prepare_one(case, downloads, build, trial)
        if case in OFF_CASES:
            plan = json.loads((trial / "plan.json").read_text())
            stage_set(case, trial, plan, OFF_CASES[case][0], off_evidence(*OFF_CASES[case]))
            (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        return
    base, ranks = PARALLEL_CASES[case]
    prepare_one(base, downloads, build, trial)
    package = trial / "package"
    plan = json.loads((trial / "plan.json").read_text())
    prefix = nml_value((package / "namelist.atmosphere").read_text(), "config_block_decomp_file_prefix")
    if base in PARTITION_DIR_CASES:
        directory, _, name = prefix.partition("/")
        if directory != PARTITION_DIR:
            raise ValueError(f"{case}: the partition prefix {prefix!r} is not in {PARTITION_DIR}/")
        partition = f"{directory}/{flat_name(name + str(ranks))}"
        (package / directory).mkdir()
    else:
        partition = flat_name(f"{prefix}{ranks}")
    if case in ONE_CELL_BLOCKS:
        (package / partition).write_text(one_cell_block(package / plan["mesh"]))
    elif case in SIZED_PARTITIONS:
        (package / partition).write_text(graph_partition(package / plan["mesh"], SIZED_PARTITIONS[case],
                                                         ZONED_PARTITIONS.get(case, ())))
    elif case in RANGE_PARTITIONS:
        import netCDF4 as nc
        with nc.Dataset(package / plan["mesh"]) as data:
            cells = data.dimensions["nCells"].size
        (package / partition).write_text("".join(f"{i * ranks // cells}\n" for i in range(cells)))
    elif case in METIS_PARTITIONS:
        shutil.copyfile(METIS_PARTITIONS[case], package / partition)
    elif base in RG_CASES and case not in ARCHIVE_PARTITIONS:
        (package / partition).write_text(rg_partition(package / plan["mesh"], ranks))
    else:
        archive_partition(downloads / CASES[base][1], partition, package)
    blocks = [int(line) for line in (package / partition).read_text().split()]
    if case in GENERATED:
        spec.check_blocks(package / partition, GENERATED[case].run)
    if sorted(set(blocks)) != list(range(ranks)):
        raise ValueError(f"{partition} does not use exactly the blocks 0..{ranks - 1}")
    _, before, after, file = RESTART_BLOCKS.get(case, (base, ranks, ranks, None))
    if file or after not in (1, ranks):  # the restart run's own blocks; one rank reads none
        again = f"{partition}.{RESTART_PHASE}" if after == ranks else flat_name(f"{prefix}{after}")
        if file:
            shutil.copyfile(CI_DIR / "rgranks" / file, package / again)
        else:
            (package / again).write_text(rg_partition(package / plan["mesh"], after))
        if sorted({int(x) for x in (package / again).read_text().split()}) != list(range(after)) or len((package / again).read_text().split()) != len(blocks):
            raise ValueError(f"{again} is no partition of {len(blocks)} cells into {after} blocks")
        plan["restart_partition_file"] = again
    if case in RESTART_BLOCKS:
        plan["phase_ranks"] = {phase: after if phase == RESTART_PHASE else before for phase in ("steps", "forecast", RESTART_PHASE) if phase in plan_phases(plan)}
    for phase in ("steps", "forecast", RESTART_PHASE):
        if phase in plan_phases(plan):
            link = trial / phase / partition
            link.parent.mkdir(exist_ok=True)
            if phase == RESTART_PHASE and "restart_partition_file" in plan:
                link = link.with_name(flat_name(f"{prefix}{after}"))
                link.symlink_to(Path("..") / "package" / plan["restart_partition_file"])
            elif plan.get("phase_ranks", {}).get(phase) != 1:
                link.symlink_to(os.path.relpath(package / partition, link.parent))
    if case in ABSOLUTE_PARTITION:
        move_partition(trial, [phase for phase in ("steps", "forecast", RESTART_PHASE) if phase in plan_phases(plan)])
    plan.update(case=case, base_case=GENERATED[case].base if case in GENERATED else base, mpi_ranks=ranks, partition_file=partition,
                partition_cells=len(blocks))
    if case in SET_CASES or case in SET_EVIDENCE:
        stage_set(case, trial, plan, {**SET_CASES, **MORE_SETS}[case], SET_EVIDENCE.get(case, ("suite",)))
    if case in SOUNDINGS_UNWRITTEN:
        plan["soundings"]["stations"] = [name for name in plan["soundings"]["stations"] if name not in SOUNDINGS_UNWRITTEN[case]]
    (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")


def group(text, name):
    """The start and the end of the namelist group `name` in `text`."""
    match = re.search(rf"(?ms)^&{name}\b.*?^/[ \t]*\n", text)
    if not match:
        raise ValueError(f"Missing &{name}")
    return match.span()


def suite_namelist(base, text):
    """The namelist `text` of option set `base` with the suite's own options: the groups &physics and &physics_lsm_noahmp of ci/rg (Noah-MP's
    options and the urban land use are compared with Noah-MP's defaults), the dynamics options, the analysis update and the LES model as the
    package without the set has them."""
    if base in LES_CASES:
        for key, _ in LES_CASES[base]:
            text = drop_nml(text, key)
        return text
    plain = (CI_DIR / "rg" / "namelist.atmosphere").read_text()
    for name in ("physics", "physics_lsm_noahmp"):
        old, new = group(text, name), group(plain, name)
        block = plain[slice(*new)]
        if name == "physics" and base in CP_CASES:
            for key, value in CP_NAMELIST.items():
                block = set_nml(block, key, value)
        if name == "physics" and (base in NOAHMP_CASES or base == "RGURB"):
            block = add_nml(block, "config_physics_suite", "config_lsm_scheme", "'sf_noahmp'")
        text = text[:old[0]] + block + text[old[1]:]
    for key, _ in DYN_CASES.get(base, ()):
        text = set_nml(text, key, nml_value(plain, key)) if assignment(plain, key) else drop_nml(text, key)
    if base in IAU_CASES:
        text = set_nml(text, "config_IAU_option", "'off'")
    return text


def stage_set(case, trial, plan, base, evidence):
    """What shows that option set `base` of a SET_CASES or OFF_CASES case acted; for "suite" and "same" the phase `suite`: the directory of the
    steps phase with the suite's own options, which writes the state after the last of its steps only."""
    plan["set_evidence"] = list(evidence)
    if not SUITE_EVIDENCE & set(evidence):
        return
    run = trial / SUITE_PHASE
    source = "steps" if "steps" in plan_phases(plan) else "forecast"
    shutil.copytree(trial / source, run, symlinks=True)
    path = run / "namelist.atmosphere"
    text = set_nml(path.read_text(), "config_run_duration", f"'{duration(STEPS * plan['dt_seconds'])}'")
    plain = suite_namelist(base, text)
    if plain == text:
        raise ValueError(f"{case}: the suite's options are the case's")
    path.write_text(plain)
    path = run / "streams.atmosphere"
    tree = ET.parse(path, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    root = tree.getroot()
    if source == "forecast":
        for item in root:
            if isinstance(item.tag, str) and "output" in item.get("type", "").split(";"):
                item.set("output_interval", "none")
    elif case not in OFF_CASES:
        root.remove(stream(root, "initdump"))
    for item in root:  # without config_sst_update MPAS would still read the surface file; a limited area's lbc_in has the same interval and stays
        if item.get("name") == "surface" and SURFACE_INPUT[0] == f'input_interval="{item.get("input_interval")}"':
            item.set("input_interval", "none")
    state = stream(root, "bisection")
    state.set("output_interval", duration(STEPS * plan["dt_seconds"]))
    for item in list(state):
        if item.get("name") not in ("xtime", "u", "theta", "scalars"):
            state.remove(item)
    tree.write(path, encoding="unicode")
    if case in SFC_CASES or (source == "forecast" and PARALLEL_CASES[case][0] in SFC_CASES):
        set_surface_input(path, "none")
    phases = list(plan_phases(plan))
    phases.insert(phases.index(source) + 1, SUITE_PHASE)
    plan["phases"] = phases


def prepare_streams(case, trial):
    """The base case's trial with the phases init, streams (a cold start) and restart, both with ci/rgstr's streams."""
    forms = case in STREAM_FORMS
    source = Path(__file__).resolve().parent / (
        "rgstr" if forms else "rgf" if case in FIELD_CASES else "rgpop4" if case in POOL_RANK_CASES else "rgpo" if case.startswith("RGPO") else "rgnmo")
    plan = json.loads((trial / "plan.json").read_text())
    package = trial / "package"
    shutil.rmtree(trial / "forecast")
    (trial / "steps").rename(trial / STREAMS_PHASE)
    if plan.pop("set_evidence", None):  # RGSTRP48: the phase `suite` is its base case's
        shutil.rmtree(trial / SUITE_PHASE)
    if case in STREAMS_COLD and not (trial / RESTART_PHASE).exists():
        shutil.copytree(trial / STREAMS_PHASE, trial / RESTART_PHASE, symlinks=True)  # removed again below
    start = datetime.strptime(nml_value((package / "namelist.atmosphere").read_text(), "config_start_time"),
                              "%Y-%m-%d_%H:%M:%S")
    if case in STREAMS_DT:
        plan["dt_seconds"] = STREAMS_DT[case]
        for directory in (package, trial / STREAMS_PHASE, trial / RESTART_PHASE):
            path = directory / "namelist.atmosphere"
            path.write_text(set_nml(path.read_text(), "config_dt", f"{STREAMS_DT[case]}.0"))
    dt = int(plan["dt_seconds"])
    cold, first, again = STREAMS_RUNS.get(case, (STREAMS_STEPS, STREAMS_STEPS // 2, STREAMS_STEPS))
    checkpoint_seconds = first * dt
    checkpoint = start + timedelta(seconds=checkpoint_seconds)
    for path in (trial / RESTART_PHASE).glob("restart.*"):
        path.unlink()
    name = expand(plan["restart_template"], checkpoint)
    (trial / RESTART_PHASE / name).symlink_to(Path("..") / STREAMS_PHASE / name)
    boundaries = re.search(r'<immutable_stream name="lbc_in".*?/>\n', (package / "streams.atmosphere").read_text(), re.S) if plan.get("lbc") else None
    for path in source.glob("stream*"):
        shutil.copyfile(path, package / path.name)
        for phase in (STREAMS_PHASE, RESTART_PHASE):
            shutil.copyfile(path, trial / phase / path.name)
    if boundaries:  # the limited area's own init file and lbc_in, which a restart run reads from the forecast's start on
        for directory in (package, trial / STREAMS_PHASE, trial / RESTART_PHASE):
            path = directory / "streams.atmosphere"
            entry = boundaries[0]
            if directory.name == RESTART_PHASE:
                entry = entry.replace("/>", f' reference_time="{stamp_of(start)}" />')
            text, found = re.subn(r"x1\.10242\.init\.nc", plan["init_file"], path.read_text())
            if found != 1 or text.count("</streams>") != 1:
                raise ValueError(f"{case}: ci/rgstr's streams are not as expected")
            path.write_text(text.replace("</streams>", f"{entry}</streams>"))
    if case == "RGSTRAEX":
        path = trial / RESTART_PHASE / "streams.atmosphere"
        text = path.read_text()
        line = '\t<var name="hfx"/>\n'
        if text.count(line) != 1 or stream(ET.fromstring(text), "app").find("var[@name='hfx']") is None:
            raise ValueError("Expected hfx in app alone")
        path.write_text(text.replace(line, ""))
    if not forms:
        for directory in (package, trial / STREAMS_PHASE, trial / RESTART_PHASE):
            path = directory / "streams.atmosphere"
            text = path.read_text().replace("@INPUT@", plan["init_file"])
            for key, seconds in (("@EVERY@", 4 * dt), ("@BUDGET@", (7 if case in FIELD_CASES else 8) * dt), ("@CHECKPOINT@", min(first, again) * dt if directory.name == RESTART_PHASE else checkpoint_seconds)):
                text = text.replace(key, duration(seconds))
            if case == "RGCPDYAF":  # the budget at the start and at the end only
                text, removed = re.subn(r'<stream name="pv".*?</stream>\n\n', "", text, flags=re.S)
                if removed != 1:
                    raise ValueError(f"{case}: {removed} streams pv")
            path.write_text(text)
    for phase in (STREAMS_PHASE, RESTART_PHASE):
        nml = trial / phase / "namelist.atmosphere"
        text = set_nml(nml.read_text(), "config_run_duration", f"'{duration((again if phase == RESTART_PHASE else cold) * dt)}'")
        if phase == RESTART_PHASE:
            text = set_nml(text, "config_start_time", f"'{stamp_of(checkpoint)}'")
        nml.write_text(text)
    plan.update(case=case, base_case=STREAMS_CASES[case],
                phases=(["tables"] if plan.get("thompson_tables") else []) + ["init"] + ([LBC_PHASE] if boundaries else []) + [STREAMS_PHASE] + (
                    [RESTART_PHASE] if case not in STREAMS_COLD else []),
                allow_errors=[STREAMS_PHASE, RESTART_PHASE] if forms else [], input_restart=name,
                steps_per_run=cold, **({"restart_steps": again} if again and again != cold else {}))
    for key in ("restart_run", "bisection_steps", "bisection_template", "bisection_fields", "initdump_template",
                "initdump_fields"):
        plan.pop(key, None)
    if case in STREAMS_COLD:
        shutil.rmtree(trial / RESTART_PHASE)
    (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")


# The cases whose output check_streams_written requires complete and finite. The ones published before it only printed what they held
# (files, variables and records of each run, as the published 4-rank cases with the same active packages: RGPODP4 and RGPOFP4, RGPOPP4)
CHECKED_STREAMS_CASES = {"RGPOMP2": ((11, 1459, 20), (9, 1251, 18)), "RGPOPP2": ((11, 1587, 20), (9, 1377, 18)),
                         "RGPOMP4": ((11, 1459, 20), (9, 1251, 18)), "RGPOM720P2": ((11, 1459, 20), (9, 1251, 18)),
                         "RGPOMTP4": ((11, 1459, 20), (9, 1251, 18)), "RGPOPTP4": ((11, 1587, 20),),  # STREAMS_COLD
                         **{case: (None,) for case in _POOLS}, "RGPOHG": (None, None), "RGPOHR": (None, None)}  # their totals are not known


def check_streams_written(trial):
    """Each run of a trial with ci/rgpop4's streams wrote every output stream at every one of its times, in the build's precision and
    finite, and CHECKED_STREAMS_CASES' number of variables. MPAS leaves out the fields whose package is off (Registry.xml), so the names
    a stream lacks are printed and the total decides. A restarted run writes no history and no diagnostics at its start
    (mpas_atm_core.F:670-701), but the other streams; no run writes a checkpoint there."""
    import netCDF4 as nc
    import numpy as np

    plan = json.loads((trial / "plan.json").read_text())
    dt = plan["dt_seconds"]
    for phase, totals in zip((STREAMS_PHASE, RESTART_PHASE)[:1 if plan["case"] in STREAMS_COLD else 2], CHECKED_STREAMS_CASES[plan["case"]], strict=True):
        run = trial / phase
        run_seconds = (plan.get("restart_steps", plan["steps_per_run"]) if phase == RESTART_PHASE else plan["steps_per_run"]) * dt
        variables = times = 0
        begin = datetime.strptime(nml_value((run / "namelist.atmosphere").read_text(), "config_start_time"), "%Y-%m-%d_%H:%M:%S")
        expected = set()
        for item in ET.parse(run / "streams.atmosphere").getroot():
            if "output" not in item.get("type", "").split(";") or item.get("packages"):
                continue
            every = item.get("output_interval")
            if every in ("none", "initial_only"):
                raise ValueError(f"{phase}: the stream {item.get('name')} writes {every}")
            seconds = [run_seconds] if every == "final_only" else list(range(0, run_seconds + 1, interval(every)))
            if item.get("name") == "restart" or (phase == RESTART_PHASE and item.get("name") in ("output", "diagnostics")):
                seconds = [s for s in seconds if s]
            moments = [begin + timedelta(seconds=s) for s in seconds]
            one_file = item.get("filename_interval") == "none"
            names = [expand(item.get("filename_template"), begin)] if one_file else [
                expand(item.get("filename_template"), m) for m in moments]
            wanted = {f.get("name") for f in item if f.tag == "var"}
            for f in item.iter("file"):
                wanted |= set((run / f.get("name")).read_text().split())
            stamps = []
            for name in names:
                path = run / name
                if not path.is_file() or path.is_symlink():
                    raise ValueError(f"{phase}/{name} of the stream {item.get('name')} was not written")
                expected.add(name)
                stamps += records(path)
                with nc.Dataset(path) as data:
                    data.set_auto_maskandscale(False)
                    variables += len(data.variables)
                    if missing := sorted(wanted - set(data.variables)):
                        print(f"{phase}/{name} without", *missing, flush=True)
                    for variable in data.variables.values():
                        if variable.dtype.kind != "f":
                            continue
                        if variable.dtype.itemsize != FLOAT_BYTES:
                            raise ValueError(f"{phase}/{name} {variable.name} is {variable.dtype}, not {FLAVOUR}")
                        if not variable.size or not np.isfinite(variable[...]).all():
                            raise ValueError(f"{phase}/{name} {variable.name} is empty or not finite")
            if stamps != [stamp_of(m) for m in moments]:
                raise ValueError(f"{phase}: the stream {item.get('name')} holds {stamps}, expected {[stamp_of(m) for m in moments]}")
            times += len(stamps)
        written = {p.name for p in run.glob("*.nc") if not p.is_symlink()}
        if written != expected:
            raise ValueError(f"{phase}/ holds {sorted(written ^ expected)}, more or less than its streams write")
        if totals and (len(written), variables, times) != totals:
            raise ValueError(f"{phase}/ holds {len(written)} files, {variables} variables and {times} records, expected {totals}")


def check_convection(trial, case):
    """The cold start of a case of _POOLS has the edge tendency of its convection scheme: MPAS always writes rucuten_Edge, and only the two Tiedtke
    schemes fill it (mpas_atmphys_todynamics.F:450-463), after the first step. The others hold 0. Convective rain tells whether a scheme ran;
    without one MPAS has no rainc at all (Registry.xml: its packages are the three schemes')."""
    import netCDF4 as nc
    import numpy as np

    run = trial / STREAMS_PHASE
    text = (run / "namelist.atmosphere").read_text()
    suite = {"mesoscale_reference": "cu_ntiedtke", "convection_permitting": "cu_grell_freitas"}
    own = re.search(r"^ *config_convection_scheme *= *'(\w+)'", text, re.M)
    scheme = own[1] if own and own[1] != "suite" else suite[nml_value(text, "config_physics_suite")]
    (pool,), (end,) = (list(run.glob(f"{name}.*.nc")) for name in ("pool", "fin"))
    with nc.Dataset(pool) as data, nc.Dataset(end) as last:
        for file, name in ((data, "rucuten_Edge"), (last, "rainc")):
            file.set_auto_maskandscale(False)
            if name == "rainc" and scheme == "off":
                if name in file.variables:
                    raise ValueError(f"{case}: rainc is there without a convection scheme")
            elif name not in file.variables:
                raise ValueError(f"{case}: no {name}")
        edges = [int(np.count_nonzero(record)) for record in data.variables["rucuten_Edge"]]
        rain = 0 if scheme == "off" else int((last.variables["rainc"][-1] > 0).sum())
    print(f"{case}: {scheme}; values of rucuten_Edge that are not 0, by record: {edges}; cells with convective rain at the end: {rain}", flush=True)
    if edges[0] or (not all(edges[1:]) if scheme in ("cu_tiedtke", "cu_ntiedtke") else any(edges)):
        raise ValueError(f"{case}: rucuten_Edge is not as {scheme} leaves it")
    if not rain and scheme != "off":
        raise ValueError(f"{case}: {rain} cells with convective rain, with the scheme {scheme}")


def validate_streams(trial):
    """The files each run of a STREAMS_CASES trial must have written; the comparison of the trials does the rest."""
    import netCDF4 as nc
    import numpy as np

    case = json.loads((trial / "plan.json").read_text())["case"]
    if case.startswith("RGPO") or case in FIELD_CASES or case in POOL_RANK_CASES:
        for path in sorted(p for p in (trial / STREAMS_PHASE).glob("*.nc") if p.name.startswith(("pool.", "pv.", "fin.", "bini.", "bfin."))):
            with nc.Dataset(path) as data:
                data.set_auto_mask(False)
                fields = [v for name, v in data.variables.items() if name != "xtime"]
                print(case, path.name, len(fields), "fields; only 0:",
                      *sorted(v.name for v in fields if not np.any(v[:])), flush=True)
        not_finite = []
        if case in POOL_RANK_CASES or case in FIELD_CASES:  # the totals of each run's directory, and the fields with a value that is not finite
            for phase in (STREAMS_PHASE, RESTART_PHASE):
                files = [p for p in sorted((trial / phase).glob("*.nc")) if not p.is_symlink()]
                variables = times = 0
                for path in files:
                    with nc.Dataset(path) as data:
                        data.set_auto_mask(False)
                        variables, times = variables + len(data.variables), times + len(data.dimensions["Time"])
                        if path.name.startswith(("pool.", "pv.", "fin.", "bini.", "bfin.")):
                            bad = [n for n, v in data.variables.items() if v.dtype.kind == "f" and not np.isfinite(v[:]).all()]
                            if bad:
                                print(case, phase, path.name, "NOT FINITE:", *bad, flush=True)
                                not_finite += [f"{phase}/{path.name} {name}" for name in bad]
                if files:
                    print(case, phase, len(files), "files", variables, "variables", times, "records", flush=True)
        if case in CHECKED_STREAMS_CASES:
            check_streams_written(trial)
            if not_finite:
                raise ValueError(f"{case}: not finite: {not_finite}")
        if case in _POOLS:
            check_convection(trial, case)
        return
    if case not in STREAM_FORMS:
        constant = []
        for phase, stamp in ((STREAMS_PHASE, "00.00"), (RESTART_PHASE, "02.24")):
            with nc.Dataset(trial / phase / f"noahmp.2026-10-12_{stamp}.00.nc") as data:
                data.set_auto_mask(False)
                fields = [v for name, v in data.variables.items() if name != "xtime"]
                if len(fields) != 90:
                    raise ValueError(f"{case} {phase}: {len(fields)} fields of output_noahmp, expected 90")
                constant.append({v.name for v in fields if np.isin(v[:], (0.0, -9999.0)).all()})
        print(case, "fields that hold only 0 or -9999:", *sorted(constant[0] & constant[1]), flush=True)
        return
    if case == "RGSTRAEX":
        name = "app.2026-285_00000.nc"
        with nc.Dataset(trial / STREAMS_PHASE / name) as cold, nc.Dataset(trial / RESTART_PHASE / name) as resumed:
            for data in (cold, resumed):
                data.set_auto_maskandscale(False)
            for key in ("xtime", "t2m", "hfx"):
                if cold[key][:].tobytes() != resumed[key][:25].tobytes():
                    raise ValueError(f"{case}: append changed earlier {key}")
            if np.any(resumed["hfx"][25:]) or not np.all(resumed["t2m"][25:].any(axis=1)):
                raise ValueError(f"{case}: expected new t2m records with empty hfx")
    records = {STREAMS_PHASE: {"app.2026-285_00000.nc": 25, "ovr.2026.nc": 13, "ovs.nc": 9},
               RESTART_PHASE: {"app.2026-285_00000.nc": 37}}
    for phase, wanted in records.items():
        for name, count in wanted.items():
            with nc.Dataset(trial / phase / name) as data:
                if len(data.dimensions["Time"]) != count:
                    raise ValueError(f"{phase}/{name} holds {len(data.dimensions['Time'])} records, expected {count}")
        print(phase, *sorted(p.name for p in (trial / phase).glob("*.nc") if not p.is_symlink()), flush=True)


def check_user_streams(trial, start, every):
    """RGUSRP3: the records of each file, those the restart run wrote (the others were laid there as zeros), the precisions, no field of the inactive package."""
    import netCDF4 as nc
    import numpy as np

    at = [stamp_of(start + timedelta(seconds=every * n)) for n in range(4)]
    day, early, late = f"history.{start:%Y-%m-%d}.nc", f"diag.{start:%Y-%m-%d_%H}.nc", f"diag.{start + timedelta(seconds=2 * every):%Y-%m-%d_%H}.nc"
    wanted = {"forecast": {day: ([0, 1, 2], [0, 1, 2]), early: ([0, 1], [0, 1]), late: ([2], [2]), "first.nc": ([0], [0]), "last.nc": ([2], [2])},
              RESTART_PHASE: {day: ([0, 1, 2, 3], [2, 3]), early: ([0, 1], []), late: ([2, 3], [2, 3]), "first.nc": ([1], [1]), "last.nc": ([3], [3])}}
    for phase, files in wanted.items():
        for name, (there, full) in files.items():
            with nc.Dataset(trial / phase / name) as data:
                data.set_auto_mask(False)
                real = [v for v in data.variables.values() if v.dtype in ("f4", "f8") and "Time" in v.dimensions]
                if records(trial / phase / name) != [at[k] for k in there]:
                    raise ValueError(f"RGUSRP3 {phase}: {name} at {records(trial / phase / name)}")
                found = [k for n, k in enumerate(there) if any(np.any(v[n]) for v in real)]
                if found != full:
                    raise ValueError(f"RGUSRP3 {phase}: {name} is not zero at the hours {found}, expected {full}")
                size = "f4" if name == day else "f8" if name in (early, late) else None
                if size and {v.dtype.str[1:] for v in real} != {size}:
                    raise ValueError(f"RGUSRP3 {phase}: {name} holds {({v.dtype.str for v in real})}, not {size}")
                if name in ("first.nc", "last.nc") and ("w" in data.variables or "u" not in data.variables):
                    raise ValueError(f"RGUSRP3 {phase}: {name} holds {list(data.variables)}")


def absolute_partition():
    return f"/var/tmp/mpas_rgpda_{FLAVOUR}"


def move_partition(trial, phases):
    """The model runs of a case of ABSOLUTE_PARTITION: the prefix with the absolute directory, and no partition file in the run directories."""
    for directory in ("package", *phases):
        path = trial / directory / "namelist.atmosphere"
        text = path.read_text()
        prefix = nml_value(text, "config_block_decomp_file_prefix")
        if not prefix.startswith(PARTITION_DIR + "/"):
            raise ValueError(f"{directory}: the partition prefix {prefix!r} is not in {PARTITION_DIR}/")
        path.write_text(set_nml(text, "config_block_decomp_file_prefix", f"'{absolute_partition()}/{flat_name(prefix[len(PARTITION_DIR) + 1:])}'"))
        if directory != "package":
            shutil.rmtree(trial / directory / PARTITION_DIR)


def link_partition(trial):
    link = Path(absolute_partition())
    if link.is_symlink():
        link.unlink()
    link.symlink_to((trial / "package" / PARTITION_DIR).resolve())


def check_absolute_partition(trial, plan):
    name = f"{absolute_partition()}/{Path(plan['partition_file']).name}"
    for phase in ("steps", "forecast", RESTART_PHASE):
        if phase not in plan_phases(plan):
            continue
        prefix = nml_value((trial / phase / "namelist.atmosphere").read_text(), "config_block_decomp_file_prefix")
        if f"{prefix}{plan['mpi_ranks']}" != name:
            raise ValueError(f"{phase}/ reads {prefix}{plan['mpi_ranks']}, not {name}")
        if (trial / phase / PARTITION_DIR).exists() or list((trial / phase).glob("*.graph.info*")):
            raise ValueError(f"{phase}/ must hold no partition file")


def absolute_output(phase):
    return f"/var/tmp/mpas_rgabs_{FLAVOUR}_{phase}"


def form_start(trial):
    text = nml_value((trial / "package" / "namelist.atmosphere").read_text(), "config_start_time")
    return datetime.strptime(re.sub("^0000-", "2000-", text), "%Y-%m-%d_%H:%M:%S")


def form_stamp(case, moment):
    return re.sub("^2000-", "0000-", stamp_of(moment)) if case in (*FORM_DRY, "MWSTR", *IDEAL_RESTARTS, "MWPER", "SCLESH", "SCTKEH") else stamp_of(moment)


def output_clock(case, text, start):
    """config_run_duration and config_stop_time of a CLOCK_ENDS case."""
    seconds, stop, _ = CLOCK_ENDS[case]
    text = set_nml(text, "config_run_duration", "'none'" if seconds is None else f"'{duration(seconds)}'")
    until = "'none'" if stop is None else f"'{stamp_of(start + timedelta(seconds=stop))}'"
    if assignment(text, "config_stop_time"):
        return set_nml(text, "config_stop_time", until)
    return add_nml(text, "config_run_duration", "config_stop_time", until)


def output_streams(case, root, dt):
    """The output streams of an OUTPUT_CASES run. A stream manager without a checkpoint writes no restart_timestamp."""
    restart, output, diagnostics = (stream(root, name) for name in ("restart", "output", "diagnostics"))
    if case in CLOCK_ENDS:
        for item in (output, diagnostics):
            item.set("output_interval", duration(dt))
        for name, when, file in (("first", "initial_only", "first.nc"), ("last", "final_only", CLOCK_ENDS[case][2])):
            add_stream(root, name, ("u",), when)
            stream(root, name).set("filename_template", file)
            stream(root, name).set("filename_interval", "none")
        return
    restart.set("output_interval", "none")
    if case in DYNAMICS_FIELDS:
        output.set("output_interval", "1:00:00")
        diagnostics.set("output_interval", "none")
        add_stream(root, "extra", ("u", *DYNAMICS_FIELDS[case]), duration(dt))
        stream(root, "extra").set("filename_template", "extra.nc")
        stream(root, "extra").set("filename_interval", "none")
        return
    _, *steps, when = {**DIAG_ALARMS, **OTHER_ALARMS}[case]
    for item, every in zip((output, diagnostics), steps):
        item.set("output_interval", duration(every * dt) if every else "none")
        for child in list(item):
            item.remove(child)
        for name in ("xtime", "u"):
            ET.SubElement(item, "var", name=name)
    if case in INACTIVE:  # config_IAU_option is 'off'
        stream(root, INACTIVE[case]).set("packages", "iau")
    if case == "RGNODIAG":
        root.remove(diagnostics)
    if case == "RGINACTD":
        # w_velocity_max in the stream that is never written and in one written at the end alone: only the first is counted
        # (mpas_atm_diagnostics_utils.F:200-209), so its alarm alone has the maximum computed, and sets it back after step 3
        ET.SubElement(diagnostics, "var", name="w_velocity_max")
        add_stream(root, "late", ("w_velocity_max", "w"), "final_only")
        del stream(root, "late").attrib["filename_interval"]
    if case == "RGINACTR":
        stream(root, "restart").set("output_interval", duration(2 * dt))
    if case == "RGRECDIA":
        diagnostics.set("record_interval", duration(dt))
    # each write of w_velocity_max sets it back: MAX, whose state files are compared for some steps only, goes without
    add_stream(root, "state", DIAG_FIELDS[:-1] if case.endswith("MAX") or case == "RGINACTD" else DIAG_FIELDS, duration(dt) if when == "step" else when)
    if when != "step":
        del stream(root, "state").attrib["filename_interval"]


def prepare_forms(case, trial):
    """The base case's trial with the phases before its forecast, a forecast and, for the cases that have one, a restart run, each
    with the streams of the form."""
    base, steps, again = FORM_CASES[case]
    plan = json.loads((trial / "plan.json").read_text())
    package = trial / "package"
    if (trial / "steps").exists():
        shutil.rmtree(trial / "steps")
    if not again and (trial / RESTART_PHASE).exists():
        shutil.rmtree(trial / RESTART_PHASE)
    dt = int(plan["dt_seconds"])
    if case.startswith("RGSUS") or case in ("RGRECSFC", "RGSFCZERO"):
        dt = plan["dt_seconds"] = 600
    if case == "MWSTR" or case in IDEAL_RESTARTS:
        shutil.copytree(trial / "forecast", trial / RESTART_PHASE, symlinks=True)
    start = form_start(trial)
    checkpoint = start + timedelta(seconds=again[0] * dt) if again else None
    template = plan["restart_template"]
    if case == "RGRREC":  # one file a day, its second record is the checkpoint's
        template = "restart.$Y-$M-$D.nc"
    if case == "RGDIR":
        template = "rst/restart.$Y-$M-$D_$h.$m.$s.nc"
    for phase in ("forecast", RESTART_PHASE) if again else ("forecast",):
        run = trial / phase
        text = set_nml((run / "namelist.atmosphere").read_text(), "config_run_duration", f"'{duration((steps if phase == 'forecast' else again[1]) * dt)}'")
        if case in CLOCK_ENDS and (case != "RGEQUALR" or phase == RESTART_PHASE):
            text = output_clock(case, text, checkpoint or start)
        if case in SST_FORMS or case == "RGSFCZERO":
            text = set_nml(text, "config_dt", f"{dt}.0")
        if phase == RESTART_PHASE:
            text = set_nml(text, "config_start_time", "'file'" if case in ("RGTSN", "RGEQUALR", "RGRQUOTE", "RGRCR") else f"'{form_stamp(case, checkpoint)}'")
            if case == "MWSTR" or case in IDEAL_RESTARTS:
                text = set_nml(text, "config_do_restart", "true")
        if case in CLOCK_SPELLINGS:
            first, last = (moment.strftime(form) if "%" in form else form.format(moment)
                           for form, moment in zip(CLOCK_SPELLINGS[case], (start, start + timedelta(seconds=steps * dt))))
            text = set_nml(set_nml(text, "config_start_time", f"'{first}'"), "config_run_duration", "'none'")
            text = (set_nml if assignment(text, "config_stop_time") else lambda t, n, v: add_nml(t, "config_run_duration", n, v))(text, "config_stop_time", f"'{last}'")
        if case == "RGTSN":
            text = add_nml(text, "config_pio_stride", "config_restart_timestamp_name", f"'{FORM_TIMESTAMP}'")
        if case in FORM_TASKS:
            text = set_nml(set_nml(text, "config_pio_num_iotasks", FORM_TASKS[case][0]), "config_pio_stride", FORM_TASKS[case][1])
        (run / "namelist.atmosphere").write_text(text)
        tree = ET.parse(run / "streams.atmosphere")
        root = tree.getroot()
        restart, output, diagnostics = (stream(root, name) for name in ("restart", "output", "diagnostics"))
        every = FORM_HISTORY.get(case, 6)
        if phase == RESTART_PHASE and case in ("RGR24MULT", "RGSUSDATE"):
            every = again[1]
        output.set("output_interval", duration(every * dt))
        diagnostics.set("output_interval", duration(3 * dt))
        restart.set("filename_template", template)
        # the restart run of a file with several records does not write into the file it has open for reading
        restart.set("output_interval", "none" if not again or (case in ("RGRREC", "RGRQUOTE", "RGRCR") and phase == RESTART_PHASE)
                    else duration(again[0] * dt if phase == "forecast" and case != "RGRREC" else 6 * dt))
        if case in SST_FORMS:
            surface = stream(root, "surface")
            name, spacing = SST_FORMS[case]
            surface.set("filename_template", name)
            surface.set("filename_interval", spacing)
            if case in FORM_EARLY or phase == RESTART_PHASE:
                # A restart between reads must still read at 06 UTC.
                surface.set("reference_time", stamp_of(start - timedelta(seconds=FORM_EARLY.get(case, 0))))
            add_stream(root, "sea", ("sst", "xice", "xicem", "skintemp"), duration(dt))
            diagnostics.set("output_interval", duration(every * dt))
            if phase == RESTART_PHASE:
                restart.set("output_interval", duration(again[1] * dt))
        if case == "MWSTR":
            output.set("filename_template", "history.$Y-$M-$D_$h.$m.$s.nc")
            output.attrib.pop("filename_interval", None)
            diagnostics.set("output_interval", "none")
            restart.set("output_interval", duration(30))
            for name, when in (("begin", "initial_only"), ("end", "final_only")):
                add_stream(root, name, ("u", "w", "theta", "rho"), when)
                del stream(root, name).attrib["filename_interval"]
        if case in IDEAL_RESTARTS:
            output.set("filename_template", "history.$Y-$M-$D_$h.$m.$s.nc")
            output.attrib.pop("filename_interval", None)
            diagnostics.set("output_interval", "none")
            restart.set("output_interval", duration(again[phase == RESTART_PHASE] * dt))
        if case == "MWPER":
            output.set("filename_template", "history.$Y-$M-$D_$h.$m.$s.nc")
            output.attrib.pop("filename_interval", None)
            diagnostics.set("output_interval", "none")
            # rings at the start alone: an interval longer than the run
            add_stream(root, "geometry", PLANE_GEOMETRY, "1:00:00")
        if case == "RGR24MULT":
            diagnostics.set("output_interval", duration(every * dt))
            if phase == "forecast":
                # The first two rings after 23:50 are 06:00 and 12:10. Keep both in one native file.
                restart.set("reference_time", stamp_of(start - timedelta(minutes=10)))
                restart.set("output_interval", "06:10:00")
                restart.set("filename_interval", "none")
                restart.set("filename_template", expand(template, checkpoint))
            else:
                restart.set("output_interval", duration(again[1] * dt))
        if case == "RGRREC":
            restart.set("filename_interval", "1_00:00:00")
        if case == "RGRSGL":
            restart.set("precision", "single")
        if case == "RGSTRSTAMP":  # one output file and nothing else
            output.set("filename_template", "restart_timestamp")
            output.set("filename_interval", "none")
            diagnostics.set("output_interval", "none")
        if case == "RGDIR":
            output.set("filename_template", "out/history/history.$Y-$M-$D_$h.$m.$s.nc")
            diagnostics.set("filename_template", "out/diag.$Y-$M-$D_$h.$m.$s.nc")
        if case == "RGOVW":
            output.set("clobber_mode", "overwrite")
            diagnostics.set("clobber_mode", "truncate")
        if case == "RGUSRP3":
            # a file a day counted from midnight of the day before, and a file of two hours; the restart run finds both (stage_forms)
            for item, values in ((output, (("filename_template", "history.$Y-$M-$D.nc"), ("filename_interval", "1_00:00:00"), ("reference_time", stamp_of(form_start(trial) - timedelta(days=1))),
                                           ("precision", "single"), ("clobber_mode", "overwrite"), ("output_interval", duration(6 * dt)))),
                                 (diagnostics, (("filename_template", "diag.$Y-$M-$D_$h.nc"), ("filename_interval", duration(12 * dt)), ("reference_time", stamp_of(form_start(trial))), ("precision", "double"), ("clobber_mode", "truncate"),
                                                ("output_interval", duration(6 * dt))))):
                for name, value in values:
                    item.set(name, value)
            for name, when in (("first", "initial_only"), ("last", "final_only")):
                add_stream(root, name, ("u", "theta", "w"), when)
                item = stream(root, name)
                item.set("filename_template", f"{name}.nc")
                item.set("filename_interval", "none")
                item[-1].set("packages", "iau")  # w, in a package that is not active: not in the file
        if case == "RGABS":  # stage_forms makes the first directory a link into the run's own
            output.set("filename_template", absolute_output(phase) + "/out/history/history.$Y-$M-$D_$h.$m.$s.nc")
            diagnostics.set("filename_template", absolute_output(phase) + "/diag.$Y-$M-$D_$h.$m.$s.nc")
        if case == "RGMON":
            # the User's Guide's 5.3.3: a file a month, counted from the first of a month of another year, appended to; and a file a
            # year whose year turns an hour after the start, so that the run writes two
            for name, value in (("filename_template", "diagnostics.$Y-$M.nc"), ("filename_interval", "01-00_00:00:00"), ("reference_time", "2014-01-01_00:00:00"),
                                ("precision", "single"), ("clobber_mode", "append"), ("output_interval", duration(6 * dt))):
                diagnostics.set(name, value)
            turn = start + timedelta(seconds=6 * dt)
            for name, value in (("filename_template", "history.$Y-$M-$D_$h.$m.$s.nc"), ("filename_interval", "01-00-00_00:00:00"), ("reference_time", stamp_of(turn.replace(year=2011)))):
                output.set(name, value)
        if case == "RGREC30":  # the diagnostics alarm every 30 minutes, the streams every hour: refl10cm_1km_max is the largest of both
            output.set("record_interval", duration(3 * dt))
            diagnostics.set("output_interval", duration(6 * dt))
        if case in FORM_DRY:  # every field of MPAS's default 'diagnostics' stream
            output.set("filename_template", "history.$Y-$M-$D_$h.$m.$s.nc")
            output.attrib.pop("filename_interval", None)
            shutil.copyfile(Path(__file__).resolve().parent / "rg" / "stream_list.atmosphere.diagnostics", run / "stream_list.atmosphere.diagnostics")
            ET.SubElement(diagnostics, "file", name="stream_list.atmosphere.diagnostics")
        if case in ("RGWA", "RGCPWA"):  # the diagnostics alarm in every step
            diagnostics.set("output_interval", duration(dt))
            for name in ("relhum", "refl10cm"):
                ET.SubElement(diagnostics, "var", name=name)
        if case == "RGAPH" and phase == RESTART_PHASE:  # the forecast's stream has hfx
            listed = run / "stream_list.atmosphere.output"
            names = listed.read_text().split("\n")
            names.remove("hfx")
            listed.unlink()
            listed.write_text("\n".join(names))
        if case in ("RGAPX", "RGAPH"):
            output.set("filename_template", "history.nc")
            output.set("filename_interval", "none")
            output.set("clobber_mode", "append")
        if case in FORM_SURFACE + ("RGSSTM", "RGSSTH"):
            surface = stream(root, "surface")
            names = {"RGSSTI": "sfc.$Y-$M-$D_$h.$m.$s.nc", "RGSSTT": "sfc.$Y-$M-$D.nc", "RGSSTF": "sfc.$D_$h.nc", "RGSSTC": "sfc.$Y-$M-$D.nc",
                     "RGSSTM": plan["sfc"]["file"].replace("x1.10242.", "x1.$M242.")}
            surface.set("filename_template", names.get(case, plan["sfc"]["file"]))
            surface.set("filename_interval", {"RGSSTI": "input_interval", "RGSSTF": "6:00:00"}.get(case, "none"))
            if case == "RGSSTT":  # $M is 10: the init file's own name
                stream(root, "input").set("filename_template", "x1.$M242.init.nc")
            if case in FORM_EARLY:
                surface.set("reference_time", stamp_of(start - timedelta(seconds=FORM_EARLY[case])))
        if case == "RGSSTPKG":
            surface = stream(root, "surface")
            surface.set("packages", SURFACE_PACKAGES[None])
            for listed in surface.findall("file") + surface.findall("var"):
                surface.remove(listed)
            for name in ("sst", "xice"):
                ET.SubElement(surface, "var", name=name, packages=SURFACE_PACKAGES[name])
        if case == "RGRECSFC":
            stream(root, "surface").set("record_interval", "01:00:00")
        if case == "RGRECLBC":
            stream(root, "lbc_in").set("record_interval", "03:00:00")
        if case == "RGSFCZERO":
            for name, value in (("input_interval", "00:00:00"), ("record_interval", duration(2 * dt)), ("filename_interval", "none")):
                stream(root, "surface").set(name, value)
            add_stream(root, "sea", ("sst", "xice", "xicem", "skintemp"), duration(dt))
        if case == "RGBOOT":
            for name, value in (("filename_template", "ic.$Y-$M-$D.nc"), ("filename_interval", "none"), ("reference_time", stamp_of(start - timedelta(days=1)))):
                stream(root, "input").set(name, value)
        if case == "RGINVAR":
            root.insert(0, ET.Element("immutable_stream", name="invariant", type="input", filename_template="invariant.nc", filename_interval="none",
                                      input_interval="initial_only"))
        if case == "RGNGWTOK":
            for name, new in UGWP_TEMPLATES.items():
                stream(root, name).set("filename_template", new)
                stream(root, name).set("filename_interval", "none")
        if case == "RGLONE":
            stream(root, "lbc_in").set("filename_template", "lbc.nc")
            stream(root, "lbc_in").set("filename_interval", "none")
        if case == "RGLREF":
            stream(root, "lbc_in").set("reference_time", stamp_of(start - timedelta(hours=6)))
        if case in OUTPUT_CASES and (case != "RGEQUALR" or phase == RESTART_PHASE):
            output_streams(case, root, dt)
        tree.write(run / "streams.atmosphere", encoding="unicode")
        if phase == RESTART_PHASE:
            for path in run.glob("restart.*"):
                path.unlink()
            name = template
            for token, value in (("$Y", "%Y"), ("$M", "%m"), ("$D", "%d"), ("$h", "%H"), ("$m", "%M"), ("$s", "%S")):
                name = name.replace(token, checkpoint.strftime(value))
            if case == "MWSTR" or case in IDEAL_RESTARTS:
                name = name.replace("2000-", "0000-")
            plan["input_restart"] = name
            if case not in ("RGRATT", "RGRAUX", *AUX_ALL):  # stage_forms makes theirs
                (run / name).parent.mkdir(exist_ok=True)
                (run / name).symlink_to(os.path.relpath(trial / "forecast" / name, (run / name).parent))
    if case == "RGFLT":  # the init file in single precision
        path = trial / "init" / "streams.init_atmosphere"
        tree = ET.parse(path)
        stream(tree.getroot(), "output").set("precision", "single")
        tree.write(path, encoding="unicode")
    if case in ("RGAPX", "RGAPH", "RGMON"):  # MPAS reports the records of the forecast that `append` leaves as they are, in log.*.err, and goes on
        plan["allow_errors"] = [RESTART_PHASE]
    if case == "RGNODIAG":  # MPAS reports the missing stream and goes on; validate_forms asks for that message and no other
        plan["allow_errors"] = ["forecast"]
    plan.update(case=case, base_case=base, forecast_steps=steps, forecast_seconds=steps * dt, restart_template=template, steps_per_run=again[1] if again else steps,
                phases=[p for p in plan_phases(plan) if p in INIT_CORE_PHASES + ("tables",)] + ["forecast"] + ([RESTART_PHASE] if again else []))
    # what the forecast's streams say
    root = ET.parse(trial / "forecast" / "streams.atmosphere").getroot()
    every, history = (stream(root, name).get("output_interval") for name in ("restart", "output"))
    plan.update(history_template=stream(root, "output").get("filename_template"), history_interval_seconds=0 if history == "none" else interval(history),
                restart_seconds=0 if every == "none" else interval(every), restart_timestamp_file=FORM_TIMESTAMP if case == "RGTSN" else "restart_timestamp")
    for key in ("restart_run", "bisection_steps", "bisection_template", "bisection_fields", "initdump_template", "initdump_fields"):
        plan.pop(key, None)
    (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")


def copy_records(out, wanted, change=None, single=(), only=lambda name: True):
    """`out`, a CDF-5 file with the records `wanted` = [(path, index)] of files with one layout, the variables `single` in single precision,
    of the variables those that only(name) takes.
    change(data) works on the open result."""
    import netCDF4 as nc

    out.unlink(missing_ok=True)
    with nc.Dataset(out, "w", format="NETCDF3_64BIT_DATA") as o:
        o.set_fill_off()
        for n, (path, index) in enumerate(wanted):
            with nc.Dataset(path) as a:
                for data in (a, o):
                    data.set_auto_maskandscale(False)
                    data.set_auto_chartostring(False)
                if n == 0:
                    o.setncatts({name: a.getncattr(name) for name in a.ncattrs()})
                    for name, dim in a.dimensions.items():
                        o.createDimension(name, None if dim.isunlimited() else len(dim))
                    for name, v in a.variables.items():
                        if not only(name):
                            continue
                        o.createVariable(name, "f4" if name in single else v.dtype, v.dimensions).setncatts({x: v.getncattr(x) for x in v.ncattrs()})
                for name, v in a.variables.items():
                    if not only(name):
                        continue
                    if "Time" in v.dimensions:
                        o.variables[name][n] = v[index]
                    elif n == 0:
                        o.variables[name][...] = v[...]
        if change:
            change(o)


def plane_periods(data):
    """The two periods of a plane of cells in rows and columns; every edge must then join cells dcEdge apart, some of them over each seam."""
    import numpy as np

    x, y, dc = (np.ma.getdata(data[name][:]).astype("f8") for name in ("xCell", "yCell", "dcEdge"))
    columns, rows = (np.unique(np.round(a, 2)) for a in (x, y))
    periods = [float(np.round(columns[-1] - columns[0] + columns[1] - columns[0], 2)), 0.5 * float(dc[0]) * len(rows)]
    ends = np.ma.getdata(data["cellsOnEdge"][:]) - 1
    if ends.min() < 0 or ends.max() >= len(x):
        raise ValueError("an edge of the plane has one cell")
    gaps = []
    for a, period in zip((x, y), periods):
        gap = a[ends[:, 1]] - a[ends[:, 0]]
        over = np.abs(gap) > 0.5 * period
        if not over.any():
            raise ValueError("no edge crosses a side of the plane")
        gaps.append(np.where(over, gap - np.sign(gap) * period, gap))
    if np.abs(np.hypot(*gaps) - dc).max() > 1e-3 * dc.mean():
        raise ValueError(f"periods {periods}: an edge does not join neighbours")
    return periods


def package_fields():
    """(name, type, dimensions as in the file) of the restart stream's fields that a package switches on."""
    rows = [line.split("\t") for line in (CI_DIR / "rgsio" / "package_fields.tsv").read_text().splitlines() if not line.startswith("#")]
    return [(name, kind, tuple(dims.split())) for name, kind, dims, _ in rows]


def stage_forms(trial, phase):
    """The input files of a FORM_CASES run, from the files the earlier phases wrote."""
    import netCDF4 as nc
    import numpy as np

    plan = json.loads((trial / "plan.json").read_text())
    case, run = plan["case"], trial / phase
    letters = lambda stamp: np.frombuffer(stamp.ljust(64).encode(), "S1")
    if case in SST_FORMS and case != "RGSSTTOK":
        source = trial / SFC_PHASE / plan["sfc"]["file"]
        (run / source.name).unlink()
        times = [datetime.strptime(s, "%Y-%m-%d_%H:%M:%S") for s in records(source)]
        if case in FORM_EARLY:
            # Shift the labels, keeping the original SST and ice pairs together.
            def shift(data):
                for n, moment in enumerate(times[:3]):
                    data["xtime"][n] = letters(stamp_of(moment - timedelta(hours=1)))
            copy_records(run / source.name, [(source, i) for i in range(3)], shift)
        else:
            files = {}
            for n, moment in enumerate(times[:1 + plan["forecast_seconds"] // 21600]):
                files.setdefault(expand(SST_FORMS[case][0], moment), []).append((source, n))
            for name, wanted in files.items():
                copy_records(run / name, wanted)
    if case in FORM_SURFACE:
        source = trial / SFC_PHASE / plan["sfc"]["file"]
        (run / plan["sfc"]["file"]).unlink()  # MPAS must not find the whole file
        stamps, files = records(source), {}
        for n, stamp in enumerate(stamps):
            moment = datetime.strptime(stamp, "%Y-%m-%d_%H:%M:%S")
            name = {"RGSSTI": f"sfc.{moment:%Y-%m-%d_%H.%M.%S}.nc", "RGSSTT": f"sfc.{moment:%Y-%m-%d}.nc", "RGSSTC": f"sfc.{moment:%Y-%m-%d}.nc",
                    "RGSSTF": f"sfc.{moment - timedelta(hours=3):%d_%H}.nc"}[case]
            files.setdefault(name, []).append((source, n))
        for name, wanted in files.items():
            copy_records(run / name, wanted)
    if case == "RGFLT1":
        (run / plan["init_file"]).unlink()
        copy_records(run / plan["init_file"], [(trial / "init" / plan["init_file"], 0)], single=("theta",))
    if case == "MWPER":
        name = plan["init_file"]
        (run / name).unlink()
        shutil.copyfile(trial / "init" / name, run / name)
        with nc.Dataset(run / name, "a") as o:
            periods = plane_periods(o)
            o.setncattr("is_periodic", "YES")
            for att, value in zip(("x_period", "y_period"), periods):
                o.setncattr(att, type(o.getncattr(att))(value))
    if case == "RGINREC":  # an hour before the start another state, then the start's: MPAS must read the second record everywhere
        name = plan["init_file"]
        source = trial / "init" / name
        start = datetime.strptime(records(source)[0], "%Y-%m-%d_%H:%M:%S")

        def change(o):
            o.variables["xtime"][0] = letters(stamp_of(start - timedelta(hours=1)))
            for field in ("theta", "skintemp", "tslb"):  # the state, the physics' fields of one and of several levels
                o.variables[field][0] = o.variables[field][0] + 2.0
        (run / name).unlink()
        copy_records(run / name, [(source, 0), (source, 0)], change)
    if case == "RGBOOT":
        source, start = trial / "init" / plan["init_file"], form_start(trial)

        def earlier(o):  # the bootstrap's fields stay
            o.variables["xtime"][0] = letters(stamp_of(start - timedelta(days=1)))
            for field in ("theta", "skintemp", "tslb"):
                o.variables[field][0] = o.variables[field][0] + 2.0
            o.variables["fEdge"][:] = o.variables["fEdge"][:] * 0.5
        (run / plan["init_file"]).unlink()
        copy_records(run / f"ic.{start - timedelta(days=1):%Y-%m-%d}.nc", [(source, 0)], earlier)
        copy_records(run / f"ic.{start:%Y-%m-%d}.nc", [(source, 0)])
    if case == "RGSSTPKG":  # an ice cover that would show at once if MPAS read it
        source = trial / SFC_PHASE / plan["sfc"]["file"]

        def change(o):
            o.variables["xice"][:] = 1.0 - o.variables["xice"][:]
        (run / source.name).unlink()
        copy_records(run / source.name, [(source, n) for n in range(len(records(source)))], change)
    if case == "RGSFCZERO":
        source = trial / SFC_PHASE / plan["sfc"]["file"]
        (run / source.name).unlink()

        def times(data):
            for n in range(3):
                data["xtime"][n] = letters(stamp_of(form_start(trial) + timedelta(minutes=20 * n)))
        copy_records(run / source.name, [(source, n) for n in range(3)], times)
    if case == "RGINVAR":
        source, name = trial / "init" / plan["init_file"], plan["init_file"]
        copy_records(run / "invariant.nc", [(source, 0)], only=lambda v: v in INVARIANT_FIELDS)
        (run / name).unlink(missing_ok=True)
        if phase != RESTART_PHASE:
            copy_records(run / name, [(source, 0)], only=lambda v: v not in INVARIANT_FIELDS)
    if case == "RGNGWTOK":  # the files of the start's year, and beside them the year before with half of every value
        year = form_start(trial).year
        for name, old in (("ugwp_oro_data_in", plan["ugwp"]["oro_file"]), ("ugwp_ngw_in", plan["ugwp"]["ngw_file"])):
            source = (run / old).resolve()
            (run / old).unlink()
            for y in (year - 1, year):
                shutil.copyfile(source, run / UGWP_TEMPLATES[name].replace("$Y", str(y)))
            (run / UGWP_TEMPLATES[name].replace("$Y", str(year - 1))).chmod(0o644)
            with nc.Dataset(run / UGWP_TEMPLATES[name].replace("$Y", str(year - 1)), "a") as o:
                o.set_auto_maskandscale(False)
                for v in o.variables.values():
                    if v.dtype in ("f4", "f8"):
                        v[...] = v[...] * 0.5
    if case == "RGUSRP3" and phase == RESTART_PHASE:  # the forecast's files, every real field zero: what the run writes over shows
        def nothing(o):
            for v in o.variables.values():
                if v.dtype in ("f4", "f8"):
                    v[...] = 0.0
        for path in sorted((trial / "forecast").glob("*.nc")):
            if not path.is_symlink() and path.name.startswith(("history.", "diag.")):
                copy_records(run / path.name, [(path, n) for n in range(len(records(path)))], nothing)
    if case == "RGOVW" and phase == RESTART_PHASE:
        # the forecast's files of the restart run's first output, every real field zero: a run that leaves them shows
        def change(o):
            for v in o.variables.values():
                if v.dtype in ("f4", "f8"):
                    v[...] = 0.0
        last = stamp_of(form_start(trial) + timedelta(seconds=FORM_CASES[case][1] * int(plan["dt_seconds"])))
        for path in sorted((trial / "forecast").glob("*.nc")):
            if not path.is_symlink() and not path.name.startswith("restart") and records(path) == [last]:
                copy_records(run / path.name, [(path, 0)], change)
    if case == "RGABS":  # the files of an absolute path stay with the run's others; both trials have one text of the streams
        (run / "absolute").mkdir(exist_ok=True)
        link = Path(absolute_output(phase))
        if link.is_symlink():
            link.unlink()
        link.symlink_to((run / "absolute").resolve())
    if case == "RGMON" and phase == RESTART_PHASE:
        for path in (trial / "forecast").glob("diagnostics.*.nc"):
            shutil.copyfile(path, run / path.name)
    if case == "RGAPH" and phase == RESTART_PHASE:
        shutil.copyfile(trial / "forecast" / "history.nc", run / "history.nc")
    if case == "RGLONE":
        for name in plan["lbc"]["files"]:
            (run / name).unlink()
        copy_records(run / "lbc.nc", [(trial / LBC_PHASE / name, 0) for name in plan["lbc"]["files"]])
    if case in ("RGIAUN", "RGIAUA"):
        # RGIAUN: an hour before and an hour after the start, the second with half the increments: a cold start takes the first of
        # two equally near records, the restart at 03:10 the second. RGIAUA: two hours before and one after: the nearest is not the latest before
        source = trial / IAU_PHASE / plan["iau"]["file"]
        start = datetime.strptime(records(source)[0], "%Y-%m-%d_%H:%M:%S")

        def change(o):
            for n, hours in enumerate((-1, 1) if case == "RGIAUN" else (-2, 1)):
                o.variables["xtime"][n] = letters(stamp_of(start + timedelta(hours=hours)))
            for name in plan["iau"]["fields"]:
                o.variables[name][1] = o.variables[name][1] * 0.5

        name = plan["iau"]["restart_name" if phase == RESTART_PHASE else "name"]
        (run / name).unlink()
        copy_records(run / name, [(source, 0), (source, 0)], change)
    if case == "RGAPX" and phase == RESTART_PHASE:
        # the forecast's history file with one more variable, for the restart run to append to: MPAS writes nothing to that
        # variable, and its new records hold what PnetCDF leaves there
        def change(o):
            o.createVariable("user_field", "f8" if FLAVOUR == "double" else "f4", ("Time", "nCells"))[:] = np.full(
                (len(o.dimensions["Time"]), len(o.dimensions["nCells"])), 7.0)
        copy_records(run / "history.nc", [(trial / "forecast" / "history.nc", n) for n in range(len(records(trial / "forecast" / "history.nc")))], change)
    if case == "RGRATT" and phase == RESTART_PHASE:
        def change(o):
            for name in ("ru_p", "rw_p", "rt_diabatic_tend", "rthdynten", "theta_m"):
                if name in o.variables:
                    o.variables[name].setncattr("long_name", f"{name} of the checkpoint")
        copy_records(run / plan["input_restart"], [(trial / "forecast" / plan["input_restart"], 0)], change)
    if case == "RGRAUX" and phase == RESTART_PHASE:
        def change(o):
            if AUX_FIELD in o.variables or "nSoilComps" in o.dimensions:
                raise ValueError(f"{case}: the checkpoint has {AUX_FIELD} already")
            o.createDimension("nSoilComps", 8)
            o.createVariable(AUX_FIELD, "f8" if FLAVOUR == "double" else "f4", ("nCells", "nSoilComps"))[:] = np.full((len(o.dimensions["nCells"]), 8), AUX_VALUE)
        copy_records(run / plan["input_restart"], [(trial / "forecast" / plan["input_restart"], 0)], change)
    if case in AUX_ALL and phase == RESTART_PHASE:
        def change(o):
            for name, kind, dims in package_fields():
                if name in o.variables:
                    continue
                for d in dims:
                    if d not in o.dimensions:
                        o.createDimension(d, AUX_DIMS[d])
                o.createVariable(name, "i4" if kind == "integer" else "f8" if FLAVOUR == "double" else "f4", dims)
            for name, kind, dims in package_fields():
                if name not in before:
                    shape = [1 if d == "Time" else len(o.dimensions[d]) for d in dims]
                    o.variables[name][:] = np.full(shape, AUX_VALUE)
        with nc.Dataset(trial / "forecast" / plan["input_restart"]) as data:
            before = set(data.variables)
        copy_records(run / plan["input_restart"], [(trial / "forecast" / plan["input_restart"], 0)], change)
    if case == "RGEQUALR" and phase == RESTART_PHASE:
        (run / "restart_timestamp").unlink(missing_ok=True)
        (run / "restart_timestamp").write_text((trial / "forecast" / "restart_timestamp").read_text())
    if case in ("RGRQUOTE", "RGRCR") and phase == RESTART_PHASE:
        # RGRQUOTE: an empty record, then the forecast's stamp in apostrophes, with CR LF; RGRCR: the stamp as MPAS writes it, with CR LF
        stamp = stamp_of(form_start(trial) + timedelta(seconds=FORM_CASES[case][2][0] * plan["dt_seconds"]))
        (run / "restart_timestamp").unlink(missing_ok=True)
        (run / "restart_timestamp").write_bytes(b"\r\n '" + stamp.encode() + b"'\r\n" if case == "RGRQUOTE" else b" " + stamp.encode() + b"\r\n")
    if case == "RGSNDCR":
        places = run / plan["soundings"]["locations"]
        places.write_bytes(places.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    if case == "RGTSN" and phase == RESTART_PHASE:
        (run / FORM_TIMESTAMP).write_text((trial / "forecast" / FORM_TIMESTAMP).read_text())


def written(run, name):
    """The times in the files <name>.*nc that the run wrote."""
    return [stamp for path in sorted(run.glob(f"{name}.*")) if path.suffix == ".nc" and not path.is_symlink() for stamp in records(path)]


def validate_outputs(trial, plan):
    """An OUTPUT_CASES trial: every stream's times, the alarm of the physics diagnostics in the log, and that the fields hold what they are there for."""
    import netCDF4 as nc
    import numpy as np

    case, dt = plan["case"], int(plan["dt_seconds"])
    _, steps, again = FORM_CASES[case]
    run, start = trial / (RESTART_PHASE if again else "forecast"), form_start(trial)
    if again:
        start += timedelta(seconds=again[0] * dt)
        steps = again[1]
    at = lambda numbers: [form_stamp(case, start + timedelta(seconds=n * dt)) for n in numbers]
    log = (run / "log.atmosphere.0000.out").read_text()
    if log.count("Begin timestep") != steps:
        raise ValueError(f"{case}: {log.count('Begin timestep')} steps, expected {steps}")
    if case in CLOCK_ENDS:
        both = [] if again else range(steps + 1)  # a restart run writes neither at its start (mpas_atm_core.F:666-673)
        for name, numbers in (("first", [0]), ("last", [steps]), ("history", both), ("diag", both)):
            if written(run, name) != at(numbers):
                raise ValueError(f"{case}: {name} at {written(run, name)}, expected {at(numbers)}")
        if (CLOCK_WARNING in log) != (case == "RGWARN"):
            raise ValueError(f"{case}: the warning about the two ends of the clock")
        if CLOCK_ENDS[case][2] != "last.nc" and not (run / "last.01.nc").is_file():
            raise ValueError(f"{case}: the last file has the time of the clock's end in its name: {sorted(p.name for p in run.glob('last*'))}")
        return
    if case in DYNAMICS_FIELDS:
        with nc.Dataset(run / "extra.nc") as data:
            data.set_auto_maskandscale(False)
            if records(run / "extra.nc") != at(range(3)):
                raise ValueError(f"{case}: extra.nc at {records(run / 'extra.nc')}")
            for name in DYNAMICS_FIELDS[case]:
                values = data[name][:]
                moving = "Time" in data[name].dimensions
                busy = [bool(record.any()) for record in values] if moving else [bool(values.any())]
                print(case, name, "nonzero in the records", busy, "of", values.dtype, flush=True)
                if name in DYNAMICS_ZERO.get(case, ()):
                    if any(busy):
                        raise ValueError(f"{case}: {name} is assigned")
                elif not busy[-1]:
                    raise ValueError(f"{case}: {name} is zero at the end")
                if case == "RGLHIST" and busy != [False, True, True]:
                    raise ValueError(f"{case}: {name} nonzero in {busy}")
                if case == "RGIAUH" and not (busy[0] and values[0].tobytes() == values[1].tobytes() == values[2].tobytes()):
                    raise ValueError(f"{case}: the increments {name} change")
        return
    base, output, diagnostics, when = {**DIAG_ALARMS, **OTHER_ALARMS}[case]
    if case == "RGNODIAG":
        errors = re.findall(r"^(?:CRITICAL )?ERROR: .*$", "\n".join(path.read_text() for path in sorted(run.glob("log.*.err"))), flags=re.M)
        if [line.strip() for line in errors] != [NO_DIAGNOSTICS]:
            raise ValueError(f"{case}: the error log has {errors}")
    for name, every in (("history", output), ("diag", 0 if case == "RGINACTD" else diagnostics)):
        if written(run, name) != (at(range(0, steps + 1, every)) if every else []):
            raise ValueError(f"{case}: {name} at {written(run, name)}")
    if written(run, "state") != at(range(steps + 1) if when == "step" else [steps]):
        raise ValueError(f"{case}: state at {written(run, 'state')}")
    if case == "RGINACTR" and (list(run.glob("restart.*.nc")) or (run / "restart_timestamp").read_text().split() != at([steps])):
        raise ValueError(f"{case}: a checkpoint, or no restart_timestamp of the last alarm")
    if case == "RGRECDIA":
        diagnostics = 1
    # mpas_atmphys_manager.F:615-644: the shorter of the two intervals, or the one there is
    alarm = min((n for n in (output, diagnostics) if n), default=0)
    found = [flag == "T" for flag in re.findall(r"time to calculate additional physics_diagnostics\s*=\s*([TF])", log)]
    if case == "RGNODIAG":  # MPAS compares a string that no routine set (mpas_atmphys_manager.F:625-632): what it does is the question
        print(case, "physics diagnostics in the steps", found, flush=True)
    elif found != [bool(alarm) and n % alarm == 0 for n in range(1, steps + 1)]:
        raise ValueError(f"{case}: physics diagnostics in the steps {found}")
    values = []
    for path in sorted(run.glob("state.*.nc")):
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            values.append({name: data[name][0].copy() for name in DIAG_FIELDS if name in data.variables})
    print(case, "largest refl10cm_1km_max", [float(v["refl10cm_1km_max"].max()) for v in values], flush=True)
    if when != "step":
        return
    for n in range(1, steps + 1):
        same = all(values[n][name].tobytes() == values[n - 1][name].tobytes() for name in ("relhum", "refl10cm", "refl10cm_1km"))
        if same == found[n - 1]:
            raise ValueError(f"{case}: step {n} {'computed' if found[n - 1] else 'did not compute'} the diagnostics, but the arrays say otherwise")
    if case == "RGINACTD" and not (values[4]["refl10cm_1km_max"] < values[3]["refl10cm_1km_max"]).any():
        raise ValueError(f"{case}: the maximum was not set back after step 3")
    if case == "RGINACTD":
        if written(run, "late") != at([steps]):
            raise ValueError(f"{case}: late at {written(run, 'late')}")
        with nc.Dataset(next(run.glob("late.*.nc"))) as data:
            held, w = np.ma.getdata(data["w_velocity_max"][0]), np.ma.getdata(data["w"][0])
        # of step 4 alone, over the levels 1 to nVertLevels (mpas_convective_diagnostics.F:156)
        if not (held > 0).any() or held.tobytes() != np.maximum(w[:, :-1].max(axis=1), 0).astype(held.dtype).tobytes():
            raise ValueError(f"{case}: w_velocity_max is not the last step's")
    if alarm and not (values[-1]["refl10cm_max"] > 0).any():
        raise ValueError(f"{case}: no column with a radar return")


def validate_forms(trial):
    """The files each run of a FORM_CASES trial must have written, and that the form acted."""
    import netCDF4 as nc
    import numpy as np

    plan = json.loads((trial / "plan.json").read_text())
    if plan["case"] in OUTPUT_CASES:
        validate_outputs(trial, plan)
        return
    case, dt = plan["case"], int(plan["dt_seconds"])
    _, steps, again = FORM_CASES[case]
    start = form_start(trial)
    for phase in ("forecast", RESTART_PHASE) if again else ("forecast",):
        first = start + timedelta(seconds=again[0] * dt) if phase == RESTART_PHASE else start
        count = again[1] if phase == RESTART_PHASE else steps
        every = FORM_HISTORY.get(case, 6)
        if phase == RESTART_PHASE and case in ("RGR24MULT", "RGSUSDATE"):
            every = count
        wanted = [form_stamp(case, first + timedelta(seconds=n * dt)) for n in range(0, count + 1, every)]
        found = [stamp for path in sorted((trial / phase).rglob("restart_timestamp" if case == "RGSTRSTAMP" else "history*.nc")) if not path.is_symlink() for stamp in records(path)]
        if case in ("RGAPX", "RGAPH", "RGUSRP3") and phase == RESTART_PHASE:  # the forecast's records at steps 0, 6 and 12, then the run's own
            wanted = [stamp_of(start + timedelta(seconds=n * dt)) for n in range(0, again[0] + count + 1, 6)]
        if phase == RESTART_PHASE and (case in ("MWSTR", *IDEAL_RESTARTS, "RGR24MULT", "RGSUSDATE") or found == wanted[1:]):
            wanted = wanted[1:]
        if found != wanted:
            raise ValueError(f"{case} {phase}: history at {found}, expected {wanted}")
        print(case, phase, *sorted(str(p.relative_to(trial / phase)) for p in (trial / phase).rglob("*.nc") if not p.is_symlink()), flush=True)
    if case in IDEAL_RESTARTS:
        check_blocks(trial, plan)
        for phase, numbers in (("forecast", [n for n in range(again[0], steps + 1, again[0])]), (RESTART_PHASE, [steps])):
            files = [p for p in sorted((trial / phase).glob("restart.*.nc")) if not p.is_symlink()]
            if [s for p in files for s in records(p)] != [form_stamp(case, start + timedelta(seconds=n * dt)) for n in numbers]:
                raise ValueError(f"{case} {phase}: checkpoints {[p.name for p in files]}")
        if IDEAL_RESTARTS[case][0] == "SC":
            with nc.Dataset(files[-1]) as data:
                if not (data["qc"][:] > 0).any():
                    raise ValueError(f"{case}: no cloud water at the end")
    if case == "MWSTR":
        for phase, begin in (("forecast", 0), (RESTART_PHASE, 30)):
            for name, seconds in (("begin", [begin]), ("end", [60]), ("restart", [30, 60] if not begin else [60])):
                found = [s for p in sorted((trial / phase).glob(name + ".*.nc")) if not p.is_symlink() for s in records(p)]
                if found != [form_stamp(case, start + timedelta(seconds=s)) for s in seconds]:
                    raise ValueError(f"{case} {phase}: {name} at {found}")
    if case == "RGR24MULT":
        found = records(trial / RESTART_PHASE / plan["input_restart"])
        if found != ["2026-10-12_06:00:00", "2026-10-12_12:10:00"]:
            raise ValueError(f"{case}: checkpoint records {found}")
        if records(trial / RESTART_PHASE / "restart.2026-10-13_00.00.00.nc") != ["2026-10-13_00:00:00"]:
            raise ValueError(f"{case}: missing midnight checkpoint")
    if case in SST_FORMS:
        with nc.Dataset(trial / SFC_PHASE / plan["sfc"]["file"]) as source:
            for phase in ("forecast", RESTART_PHASE) if again else ("forecast",):
                first = again[0] if phase == RESTART_PHASE else 0
                log = (trial / phase / "log.atmosphere.0000.out").read_text()
                reads = re.findall(r"Read 'surface' input stream valid at (\S+)", log)
                shift = FORM_EARLY.get(case, 0)
                expected = [stamp_of(start + timedelta(seconds=t)) for t in range(-shift, steps * dt, 21600)]
                if reads != expected:
                    raise ValueError(f"{case} {phase}: read {reads}, expected {expected}")
                for n in range(first + 1, steps + 1):
                    moment = start + timedelta(seconds=n * dt)
                    path = trial / phase / expand("sea." + STAMP + ".nc", moment)
                    # Reads precede steps, so the record changes one step after the alarm.
                    index = ((n - 1) * dt + shift) // 21600
                    with nc.Dataset(path) as data:
                        if shift:
                            # Only the physics alarm changes the saved ice after initialization.
                            ice = data["xicem"][0]
                            changed = n > 1 and not np.array_equal(ice, previous)
                            if changed != (n == (18000 if case == "RGRECSFC" else 21600) // dt + 1):
                                raise ValueError(f"{case}: unexpected saved ice at step {n}")
                            previous = ice
                        held = np.ma.getdata(data["sst"][0])
                        same = np.mean(np.ma.getdata(source["sst"][:]) == held, axis=1)
                        if same[index] <= 0.5 or same.argmax() != index:
                            raise ValueError(f"{case} {phase} step {n}: expected SST record {index}, matches {same}")
    if case in FORM_SURFACE + ("RGSSTM", "RGSSTH", "RGSSTPKG"):  # each history holds sst (stream_list.atmosphere.output): the record that MPAS had to read last before it
        source, reads = trial / SFC_PHASE / plan["sfc"]["file"], []
        stamps, shift = records(source), FORM_EARLY.get(case, 0)
        for path in [p for phase in ("forecast", RESTART_PHASE) for p in sorted((trial / phase).glob("history.*.nc"))]:
            seconds = int((datetime.strptime(records(path)[0], "%Y-%m-%d_%H:%M:%S") - start).total_seconds())
            # the read is before the step, so an output at the time of a read shows the one before
            read = max(0, (seconds - 1 + shift) // 21600 * 21600 - shift) if seconds else 0
            wanted = max(n for n, s in enumerate(stamps) if s <= stamp_of(start + timedelta(seconds=read)))
            reads.append(wanted)
            with nc.Dataset(source) as a, nc.Dataset(path) as b:
                held = np.ma.getdata(b["sst"][0])
                same = [float(np.mean(np.ma.getdata(a["sst"][n]) == held)) for n in range(len(stamps))]
                # over the sea; the land surface changes the rest
                if seconds and not (same[wanted] > 0.5 and max(range(len(stamps)), key=same.__getitem__) == wanted):
                    raise ValueError(f"{case}: {path.name} does not hold the sst of {stamps[wanted]} (equal cells by record: {same})")
        print(case, "surface records in the history files:", *reads, flush=True)
        if len(set(reads)) < 2:
            raise ValueError(f"{case}: one record only")
    if case in ("RGRQUOTE", "RGRCR") and (trial / RESTART_PHASE / "restart_timestamp").read_bytes()[-2:] != b"\r\n":
        raise ValueError(f"{case}: the restart run did not keep its restart_timestamp")
    if case == "RGSNDCR":
        every, stations = plan["soundings"]["interval_seconds"], plan["soundings"]["stations"]
        wanted = sorted(f"{name}.{start + timedelta(seconds=s):%Y%m%d%H%M}.snd" for s in range(0, steps * dt + 1, every) for name in stations)
        found = sorted(p.name for p in (trial / "forecast").glob("*.snd"))
        if found != wanted:
            raise ValueError(f"{case}: soundings {found}")
    if case in ("RGSFCZERO", "RGRECSFC"):
        log = (trial / "forecast" / "log.atmosphere.0000.out").read_text()
        read = re.findall(r"Read 'surface' input stream valid at (\S+)", log)
        if case == "RGSFCZERO" and read != [stamp_of(start + timedelta(minutes=20 * (n // 2))) for n in range(steps)]:
            raise ValueError(f"{case}: read {read}")
    if case == "RGINVAR":
        for path in sorted((trial / "forecast").glob("restart.*.nc")):
            with nc.Dataset(path) as data:
                if set(INVARIANT_FIELDS) & set(data.variables) or not {"u", "rho", "u_init", "skintemp"} <= set(data.variables):
                    raise ValueError(f"{case}: {path.name} has fields of the invariant stream, or not its own")
    if case == "RGBOOT" and "input file 'ic.2026-10-11.nc'" not in (trial / "forecast" / "log.atmosphere.0000.out").read_text():
        raise ValueError(f"{case}: the mesh is not from the file of the reference time")
    if case in ("RGINREC", "RGBOOT"):  # the first history is the start's state: theta is diagnosed anew from theta_m, the record before is 2 K warmer
        with nc.Dataset(trial / "init" / plan["init_file"]) as a, nc.Dataset(sorted((trial / "forecast").glob("history.*.nc"))[0]) as b:
            if float(np.abs(np.ma.getdata(a["theta"][0]) - np.ma.getdata(b["theta"][0])).max()) > 0.1:
                raise ValueError(f"{case}: the first history does not hold the second record's theta")
    if case == "RGFLT1":
        with nc.Dataset(trial / "forecast" / plan["init_file"]) as data:
            if [n for n, v in data.variables.items() if v.dtype == np.float32] != ["theta"]:
                raise ValueError(f"{case}: not theta alone in single precision")
    if case in FORM_DRY:
        with nc.Dataset(sorted((trial / "forecast").glob("diag.*.nc"))[-1]) as data:
            flat = [n for n in ("height_500hPa", "temperature_850hPa", "uzonal_500hPa", "w_500hPa", "mslp", "meanT_500_300", "z_isobaric", "t_isobaric",
                                "uzonal_6km", "temperature_surface", "w_velocity_max", "wind_speed_level1_max") if np.ptp(np.ma.getdata(data[n][0])) == 0]
            if flat:
                raise ValueError(f"{case}: the diagnostics {flat} are the same everywhere")
    if case in ("RGWA", "RGCPWA"):
        files = sorted((trial / "forecast").glob("diag.*.nc"))
        if len(files) != steps + 1:
            raise ValueError(f"{case}: {len(files)} diagnostics files")
        for path in files[1:]:
            with nc.Dataset(path) as data:
                if not all(np.ptp(np.ma.getdata(data[n][0])) > 0 for n in ("relhum", "refl10cm")):
                    raise ValueError(f"{case}: {path.name}: relhum or refl10cm is the same everywhere")
    if case == "RGRAUX":  # MPAS read the checkpoint with the field, which is not in what it writes
        with nc.Dataset(trial / RESTART_PHASE / plan["input_restart"]) as data:
            if not (data[AUX_FIELD][:] == AUX_VALUE).all():
                raise ValueError(f"{case}: the checkpoint has not the {AUX_FIELD} it was given")
        written = [path for path in (trial / RESTART_PHASE).glob("*.nc") if not path.is_symlink() and path.name != plan["input_restart"]]
        for path in written:
            with nc.Dataset(path) as data:
                if AUX_FIELD in data.variables or "nSoilComps" in data.dimensions:
                    raise ValueError(f"{case}: {path.name} has {AUX_FIELD}")
        if not any(path.name.startswith("restart.") for path in written):
            raise ValueError(f"{case}: the restart run wrote no checkpoint")
    if case in AUX_ALL:
        with nc.Dataset(trial / "forecast" / plan["input_restart"]) as data:
            own = set(data.variables)
        added = [name for name, *_ in package_fields() if name not in own]
        with nc.Dataset(trial / RESTART_PHASE / plan["input_restart"]) as data:
            if not {"soilcomp", "isnowxy", "nwfa"} <= set(added) or not all((data[name][:] == AUX_VALUE).all() for name in added):
                raise ValueError(f"{case}: the checkpoint has not the fields it was given")
        written = [path for path in (trial / RESTART_PHASE).glob("*.nc") if not path.is_symlink() and path.name != plan["input_restart"]]
        for path in written:
            with nc.Dataset(path) as data:
                if set(added) & set(data.variables):
                    raise ValueError(f"{case}: {path.name} has {sorted(set(added) & set(data.variables))}")
        if not any(path.name.startswith("restart.") for path in written):
            raise ValueError(f"{case}: the restart run wrote no checkpoint")
        print(f"{case}: {len(added)} fields of packages that are off in the checkpoint: {' '.join(added)}")
    if case == "RGSTRSTAMP" and any(not path.is_symlink() for path in (trial / "forecast").glob("*.nc")):
        raise ValueError(f"{case}: more than one output file")
    if case == "RGRREC":
        times = records(trial / "forecast" / plan["input_restart"])
        if times.index(stamp_of(start + timedelta(seconds=again[0] * dt))) != 1 or len(times) < 3:
            raise ValueError(f"{case}: the checkpoint file holds {times}")
    if case in ("RGRSGL", "RGFLT"):
        path = trial / "forecast" / plan["input_restart"] if case == "RGRSGL" else trial / "init" / plan["init_file"]
        with nc.Dataset(path) as data:
            if {v.dtype.itemsize for v in data.variables.values() if v.dtype.kind == "f"} != {4}:
                raise ValueError(f"{case}: {path.name} is not in single precision")
    if case == "RGTSN":
        for phase, n in (("forecast", again[0]), (RESTART_PHASE, again[0] + again[1])):
            held = (trial / phase / FORM_TIMESTAMP).read_text().strip()
            if held != stamp_of(start + timedelta(seconds=n * dt)) or (trial / phase / "restart_timestamp").exists():
                raise ValueError(f"{case} {phase}: {FORM_TIMESTAMP} holds {held}, or restart_timestamp was written")
    if case in FORM_TASKS:
        with nc.Dataset(sorted((trial / "forecast").glob("history.*.nc"))[0]) as data:
            if (str(data.config_pio_num_iotasks), str(data.config_pio_stride)) != FORM_TASKS[case]:
                raise ValueError(f"{case}: the history file names other I/O tasks")
    if case in IO_TASK_CASES:
        wanted = io_tasks(*IO_TASK_CASES[case][1:], plan["mpi_ranks"])
        for phase in ("forecast", RESTART_PHASE):
            log = (trial / phase / "log.atmosphere.0000.out").read_text()
            found = tuple(int(x) for x in re.findall(r"I/O task (?:count|stride) += +(\d+)", log))
            if found != wanted:
                raise ValueError(f"{case} {phase}: MPAS has I/O tasks and stride {found}, expected {wanted}")
    if case == "RGDIR":
        for phase in ("forecast", RESTART_PHASE):
            for place in ("out/history/history.*.nc", "out/diag.*.nc", "rst/restart.*.nc"):
                if not [p for p in (trial / phase).glob(place) if not p.is_symlink()]:
                    raise ValueError(f"{case} {phase}: nothing at {place}")
    if case == "RGUSRP3":
        check_user_streams(trial, form_start(trial), 6 * int(plan["dt_seconds"]))
    if case == "RGOVW":
        written = [p for p in (trial / RESTART_PHASE).glob("*.nc") if not p.is_symlink() and not p.name.startswith("restart") and (trial / "forecast" / p.name).is_file()]
        if len(written) < 2:
            raise ValueError(f"{case}: the restart run found {[p.name for p in written]} of the forecast")
        for path in written:
            with nc.Dataset(path) as data, nc.Dataset(trial / "forecast" / path.name) as first:
                real = [n for n, v in data.variables.items() if v.dtype in ("f4", "f8") and np.any(first[n][:])]
                if not real or not all(np.any(data[n][:]) for n in real):
                    raise ValueError(f"{case}: {path.name} was not written over")
    if case == "RGABS":
        for phase in ("forecast", RESTART_PHASE):
            for place in ("absolute/out/history/history.*.nc", "absolute/diag.*.nc"):
                if not list((trial / phase).glob(place)):
                    raise ValueError(f"{case} {phase}: nothing at {place}")
    if case == "RGMON":
        start = form_start(trial)
        hour = lambda n: stamp_of(start + timedelta(seconds=6 * n * int(plan["dt_seconds"])))
        turn = start + timedelta(seconds=6 * int(plan["dt_seconds"]))
        names = [f"history.{stamp_of(turn.replace(year=turn.year - back)).replace(':', '.')}.nc" for back in (1, 0)]
        month = f"diagnostics.{start:%Y-%m}.nc"
        for phase, files in (("forecast", {names[0]: [0], names[1]: [1, 2], month: [0, 1, 2]}), (RESTART_PHASE, {names[1]: [2, 3], month: [0, 1, 2, 3]})):
            found = {p.name: records(p) for p in (trial / phase).glob("*.nc") if not p.is_symlink() and p.name.startswith(("history.", "diagnostics."))}
            if found != {name: [hour(n) for n in at] for name, at in files.items()}:
                raise ValueError(f"{case} {phase}: the files hold {found}")
    if case == "RGAPH":
        with nc.Dataset(trial / RESTART_PHASE / "history.nc") as data, nc.Dataset(trial / "forecast" / "history.nc") as first:
            for d in (data, first):
                d.set_auto_mask(False)
            if len(data["hfx"]) != 4 or np.any(data["hfx"][3:]) or not np.array_equal(data["hfx"][:3], first["hfx"][:]) or not np.any(data["t2m"][3]):
                raise ValueError(f"{case}: hfx was written, or t2m was not")
    if case == "RGAPX":
        with nc.Dataset(trial / RESTART_PHASE / "history.nc") as data:
            data.set_auto_mask(False)
            extra = data["user_field"][:]
            if not np.all(extra[:3] == 7.0) or len(extra) < 4 or np.any(extra[3:]):
                raise ValueError(f"{case}: user_field holds {[(x.min(), x.max()) for x in extra]}")
    if case == "RGRATT":
        with nc.Dataset(sorted(p for p in (trial / RESTART_PHASE).glob("restart.*") if p.name != plan["input_restart"])[-1]) as data:
            held = [v for v in ("ru_p", "rw_p", "rt_diabatic_tend", "rthdynten") if v in data.variables]
            if len(held) != 4 or any(data[v].long_name != f"{v} of the checkpoint" for v in held):
                raise ValueError(f"{case}: the new restart file has other attributes")


def prepare_one(case, downloads, build, trial):
    init_case, _, mesh = CASES[case]
    package = trial / "package"
    package.mkdir(parents=True)
    stage_package(case, downloads, package)

    init = trial / "init"
    init.mkdir()
    init_input = mesh
    if case in STATIC_CASES:
        # static: init_atmosphere's static and GWDO stages on the grid file; the init then reads its static file.
        static = trial / "static"
        static.mkdir()
        (static / mesh).symlink_to(Path("..") / "package" / mesh)
        static_text = (package / ("namelist.init_atmosphere" + STATIC_SUFFIX)).read_text()
        for key, value in (("config_static_interp", "true"), ("config_native_gwd_static", "true"),
                           ("config_vertical_grid", "false"), ("config_met_interp", "false"),
                           ("config_geog_data_path", str(GEOG_DIR) + "/")):
            found = nml_value(static_text, key)
            if (found if key == "config_geog_data_path" else found.lower().strip(".")) != value:
                raise ValueError(f"{case} static namelist must set {key} = {value}")
        for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
            shutil.copyfile(package / (name + STATIC_SUFFIX), static / name)
        static_streams = ET.parse(static / "streams.init_atmosphere").getroot()
        if flat_name(stream(static_streams, "input").get("filename_template")) != mesh:
            raise ValueError(f"{case} static input is not {mesh}")
        init_input = flat_name(stream(static_streams, "output").get("filename_template"))
        (init / init_input).symlink_to(Path("..") / "static" / init_input)
        extract_geog(downloads)
    else:
        (init / mesh).symlink_to(Path("..") / "package" / mesh)
    init_text = (package / "namelist.init_atmosphere").read_text()
    if int(nml_value(init_text, "config_init_case")) != init_case:
        raise ValueError(f"{case} package does not select init case {init_case}")
    for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
        shutil.copyfile(package / name, init / name)
    if case in RG_CASES:
        (init / met_name(case)).symlink_to(Path("..") / "package" / met_name(case))
        if nml_value(init_text, "config_met_prefix") + ":" + nml_value(init_text, "config_start_time")[:13] \
                != met_name(case):
            raise ValueError("RG init namelist does not read " + met_name(case))
    if case in GOCART_CASES:
        if not (nml_value(init_text, "config_met_interp").lower().strip(".") in {"true", "t"}):
            raise ValueError(f"{case} init must interpolate the first guess (mp_thompson_aers_in needs met_stage_out)")
        (init / GOCART_FILE).symlink_to(Path("..") / "package" / GOCART_FILE)
    init_streams = ET.parse(init / "streams.init_atmosphere").getroot()
    if flat_name(stream(init_streams, "input").get("filename_template")) != init_input:
        raise ValueError(f"{case} init input is not {init_input}")
    init_file = flat_name(stream(init_streams, "output").get("filename_template"))

    atm_text = (package / "namelist.atmosphere").read_text()
    if case in SUPERCELL_CASES and nml_value(atm_text, "config_microp_scheme") != "mp_kessler":
        raise ValueError(f"{case} requires the package's Kessler microphysics")
    suite = nml_value(atm_text, "config_physics_suite") if case in RG_CASES else None
    if suite is not None and suite != ("convection_permitting" if case in CP_CASES else "mesoscale_reference"):
        raise ValueError(f"{case} namelist selects the physics suite {suite!r}")
    if assignment(atm_text, "config_stop_time") or assignment(atm_text, "config_do_restart") is None \
            or nml_value(atm_text, "config_do_restart").lower().strip(".") not in {"false", "f"}:
        raise ValueError(f"{case} namelist must be a cold start that ends by config_run_duration")
    dt = Decimal(nml_value(atm_text, "config_dt").lower().replace("d", "e"))
    if dt <= 0 or dt != dt.to_integral_value():
        raise ValueError(f"{case} requires a positive whole-second config_dt")
    dt = int(dt)
    timestamp_file = "restart_timestamp"
    if assignment(atm_text, "config_restart_timestamp_name"):
        timestamp_file = flat_name(nml_value(atm_text, "config_restart_timestamp_name"))

    package_streams = ET.parse(package / "streams.atmosphere").getroot()
    if flat_name(stream(package_streams, "input").get("filename_template")) != init_file:
        raise ValueError(f"{case} atmosphere input is not the init output {init_file}")
    history = stream(package_streams, "output")
    flat_name(history.get("filename_template"))
    history_seconds = interval(history.get("output_interval"))
    if history_seconds <= 0 or (history_seconds % dt and case not in LONG_CASES):  # LONG_CASES have their own
        raise ValueError(f"{case} history interval {history_seconds} s is not a multiple of {dt} s")
    restart_template = stream(package_streams, "restart").get("filename_template")
    if any(token not in restart_template for token in STAMP.split(".")) or flat_name(restart_template) in {
            history.get("filename_template"), BISECTION_TEMPLATE}:
        raise ValueError(f"{case} restart template {restart_template!r} must be timestamped and distinct")
    # Two history intervals; one checkpoint, one step after the midpoint, so it is not at a history time.
    forecast_seconds = max(2 * history_seconds, (STEPS + 1) * dt)
    if case in LONG_CASES:
        forecast_seconds, history_seconds = LONG_CASES[case]
        # RG60H, RGCP60H and SHORT_CASES end before their second history time
        if (forecast_seconds % history_seconds and case not in ("RG60H", "RGCP60H", *SHORT_CASES)) or history_seconds % dt:
            raise ValueError(f"{case} forecast {forecast_seconds} s, history {history_seconds} s, dt {dt} s disagree")
    restart_seconds = (forecast_seconds // (2 * dt) + 1) * dt
    if case in GENERATED and not GENERATED[case].run.checkpoint:
        restart_seconds = 0
    elif case in FORECAST_RESTART_SECONDS:
        restart_seconds = FORECAST_RESTART_SECONDS[case]
        if restart_seconds % dt or not 0 < restart_seconds <= forecast_seconds:
            raise ValueError(f"{case} restart {restart_seconds} s does not fit the {forecast_seconds} s forecast")
    if case in DEFAULT_STREAM_CASES:
        restart_seconds = interval(stream(package_streams, "restart").get("output_interval"))
        if restart_seconds % dt or not 0 < restart_seconds <= forecast_seconds \
                or interval(history.get("output_interval")) != history_seconds:
            raise ValueError(f"{case} package restart {restart_seconds} s or history does not fit the forecast")
        if nml_value(atm_text, "config_run_duration") != duration(forecast_seconds):
            raise ValueError(f"{case} package config_run_duration is not the {forecast_seconds} s forecast")
    plan = {
        "case": case, "init_case": init_case, "mesh": mesh, "init_file": init_file, "dt_seconds": dt,
        "bisection_steps": STEPS, "bisection_template": BISECTION_TEMPLATE,
        "bisection_fields": list(BISECTION_FIELDS) + ["scalars"],
        "initdump_template": INITDUMP_TEMPLATE, "initdump_fields": list(INITDUMP_FIELDS),
        "history_template": history.get("filename_template"), "history_interval_seconds": history_seconds,
        "forecast_seconds": forecast_seconds, "forecast_steps": forecast_seconds // dt,
        "restart_template": restart_template, "restart_seconds": restart_seconds,
        "restart_timestamp_file": timestamp_file,
    }
    if case in LAYER_CASES:
        plan["layers"] = list(LAYER_CASES[case][1])
        levels.write_heights(init / levels.HEIGHTS, plan["layers"])
    if case in UGWP_CASES:
        options = dict(UGWP_CASES[case])
        init_streams_root = ET.parse(init / "streams.init_atmosphere").getroot()
        oro = flat_name(stream(init_streams_root, "ugwp_oro_data").get("filename_template"))
        oro_in = stream(package_streams, "ugwp_oro_data_in")
        if (oro_in.get("filename_template") != oro or oro_in.get("input_interval") != "initial_only"
                or nml_value(init_text, "config_native_gwd_gsl_static").lower().strip(".") not in {"true", "t"}):
            raise ValueError(f"{case} model runs do not read the init's {oro}")
        ugwp = {"oro_file": oro, "oro_fields": list(UGWP_ORO_FIELDS), "topo": UGWP_TOPO[0],
                "geog_data_path": str(GEOG_DIR) + "/", "ngw": options.get("config_ngw_scheme") == "true",
                "diags": options.get("config_ugwp_diags") == "true"}
        if ugwp["ngw"]:
            ngw_in = stream(package_streams, "ugwp_ngw_in")
            if ngw_in.get("filename_template") != UGWP_NGW_FILE or ngw_in.get("input_interval") != "initial_only":
                raise ValueError(f"{case} model runs do not read {UGWP_NGW_FILE}")
            ugwp["ngw_file"] = UGWP_NGW_FILE
        if ugwp["diags"]:
            diag = stream(package_streams, "diag_ugwp")
            ugwp.update(diag_template=flat_name(diag.get("filename_template")),
                        diag_interval_seconds=interval(diag.get("output_interval")))
        plan["ugwp"] = ugwp
        extract_ugwp(downloads)
    if case in SOUNDING_CASES:
        every = interval(nml_value((package / "namelist.atmosphere").read_text(), "config_sounding_interval"))
        if every <= 0 or every % dt:
            raise ValueError(f"{case} sounding interval {every} s is not a multiple of {dt} s")
        plan["soundings"] = {"interval_seconds": every, "stations": list(SOUNDING_CASES[case][1]),
                             "locations": SOUNDING_LOCATIONS}
    if case in GOCART_CASES:
        plan["gocart"] = {"file": GOCART_FILE, "log": list(GOCART_LOG)}
        if case in ZERO_AEROSOL:
            zero = ZERO_AEROSOL[case]
            plan["gocart"].update(zero=zero, log=[PROFILE_LOG[zero] if f" {zero} " in line else line for line in GOCART_LOG])
    if case in THOMPSON_CASES:
        plan.update(phases=list(CP_PHASES), thompson_tables=list(THOMPSON_TABLES))
        (trial / "tables").mkdir()
    if case in STATIC_CASES:
        # RGCPV48: the tables phase first, then static
        plan.update(phases=(["tables"] if case in THOMPSON_CASES else []) + list(STATIC_PHASES), static_file=init_input,
                    geog_datasets=list(GEOG_DATASETS), geog_data_path=str(GEOG_DIR) + "/")
    diagnostics = stream(package_streams, "diagnostics") if case in RESTART_CASES else None
    if case in RESTART_CASES:
        run_seconds, every, checkpoint_seconds = RESTART_CASES[case]
        if checkpoint_seconds is None:
            checkpoint_seconds = (run_seconds // (2 * dt) + 1) * dt
        if (every > run_seconds or every % dt or run_seconds % dt or checkpoint_seconds % dt
                or not 0 < checkpoint_seconds <= run_seconds):
            raise ValueError(f"{case} restart run {run_seconds} s, output {every} s, dt {dt} s disagree")
        if forecast_seconds < restart_seconds:
            raise ValueError(f"{case} forecast ends before its checkpoint")
        start_stamp = nml_value(atm_text, "config_start_time")
        restart_start = datetime.strptime(start_stamp, "%Y-%m-%d_%H:%M:%S") + timedelta(seconds=restart_seconds)
        plan.update(phases=list(plan_phases(plan)) + [RESTART_PHASE],
                    restart_run={"start_seconds": restart_seconds, "run_seconds": run_seconds,
                                 "output_interval_seconds": every,
                                 "restart_seconds": checkpoint_seconds,
                                 "diagnostics_template": flat_name(diagnostics.get("filename_template")),
                                 "start_time": stamp_of(restart_start),
                                 "input_restart": expand(restart_template, restart_start)})
    if case in TINY_CASES:
        name = MESH_CASES[case][0]
        plan.update(phases=[OPERATORS_PHASE] + list(plan_phases(plan)), operators={"source": tiny_source(case), "output": f"{name}.jw.nc"})
        operators = trial / OPERATORS_PHASE
        operators.mkdir()
        for path in ("namelist.init_atmosphere", "streams.init_atmosphere"):
            (operators / path).write_text((CI_DIR / "rg12" / path).read_text().replace("x1.12.", f"{name}."))
        icosahedron("grid", package / tiny_source(case), package / f"{name}.grid.nc", TINY_CASES[case], *([STRETCHED[case]] if case in STRETCHED else []))
        (operators / f"{name}.grid.nc").symlink_to(Path("..") / "package" / f"{name}.grid.nc")
    if case in LBC_CASES:
        phases = ["init", LBC_PHASE] + [p for p in plan_phases(plan) if p != "init"]
        if case in STATIC_CASES or case in TINY_CASES:  # the init reads what a phase before it makes, so the lbc phase follows it in place
            phases = [q for p in plan_phases(plan) for q in ((p, LBC_PHASE) if p == "init" else (p,))]
        plan.update(phases=phases,
                    lbc=stage_lbc(case, trial, package, init_file, atm_text, package_streams, forecast_seconds))
    if case in SFC_CASES:
        plan.update(phases=["init", SFC_PHASE] + [p for p in plan_phases(plan) if p != "init"],
                    sfc=stage_sfc(case, trial, package, atm_text, package_streams, forecast_seconds))
    if case in IAU_CASES:
        plan.update(phases=["init", IAU_PHASE] + [p for p in plan_phases(plan) if p != "init"],
                    iau=stage_iau(case, trial, package, init_input, init_file, atm_text, package_streams))
    if case in OFF_CASES:
        plan.update(phases=sorted(plan_phases(plan), key=("tables", "static", "init", LBC_PHASE, SFC_PHASE, IAU_PHASE, "steps", "forecast",
                                                          RESTART_PHASE).index))
        del plan["initdump_template"], plan["initdump_fields"]  # the mesh's own case has it: it is written before the first step
    if case in NOAHMP_TABLES:
        (package / NOAHMP_TABLE).write_text(table_text((build / "tables" / NOAHMP_TABLE).read_text(), NOAHMP_TABLES[case]))
    if case in SWDNB_CASES:
        (package / "stream_list.atmosphere.output").write_text("xtime\nswdnb\n")
    if "top" in INIT_CHANGES.get(case, {}):
        listed = package / "stream_list.atmosphere.output"
        listed.write_text(listed.read_text().rstrip("\n") + "\nplrad\n")
    one_phase = case in SET_FORMS or case in NEW_STEPS or case in ONE_RUNS or case in TWELVE_STEPS or case in JW_SPHERES or (case in OFF_CASES and case not in (*OFF_ALL_PHASES, *YE_DAY))
    if case in GENERATED:
        one_phase = case in RETAINED
    if case in NO_STEPS_CASES or one_phase:
        plan.update(phases=[phase for phase in plan_phases(plan) if phase != "steps"])
        for key in ("bisection_steps", "bisection_template", "bisection_fields", "initdump_template",
                    "initdump_fields"):
            plan.pop(key, None)
    if one_phase:
        plan.update(state_steps=list(RETAINED[case] if case in GENERATED else OFF_STATES[:2] if case in THREE_STEPS else OFF_STATES), bisection_template=BISECTION_TEMPLATE, bisection_fields=[*BISECTION_FIELDS, "scalars"])

    restart_run = plan.get("restart_run")
    for phase, seconds in (("steps", STEPS * dt), ("forecast", forecast_seconds),
                           (RESTART_PHASE, restart_run and restart_run["run_seconds"])):
        if phase not in plan_phases(plan):
            continue
        run = trial / phase
        run.mkdir()
        (run / init_file).symlink_to(Path("..") / "init" / init_file)
        if phase == RESTART_PHASE:
            # The restart stream reads the forecast's checkpoint (mpas_atm_core.F:129-149); a restart run does not
            # read the input stream, whose file is linked as in the other phases.
            (run / restart_run["input_restart"]).symlink_to(Path("..") / "forecast" / restart_run["input_restart"])
        for name in plan.get("lbc", {}).get("files", []):
            # the lbc_in stream reads the lbc phase's files (filename_interval = input_interval)
            (run / name).symlink_to(Path("..") / LBC_PHASE / name)
        if plan.get("sfc"):
            # the 'surface' stream reads the sfc phase's file (filename_interval none: one file)
            (run / plan["sfc"]["file"]).symlink_to(Path("..") / SFC_PHASE / plan["sfc"]["file"])
        if plan.get("iau"):
            # the 'iau' stream reads the file named after the run's start time (IAU_CASES); make_increments writes it
            # in iau/ before the first model run
            name = plan["iau"]["restart_name" if phase == RESTART_PHASE else "name"]
            (run / name).symlink_to(Path("..") / IAU_PHASE / plan["iau"]["file"])
        for table in sorted((build / "tables").iterdir()):
            (run / table.name).symlink_to(table.resolve())
        for name in plan.get("thompson_tables", []):
            # build_tables writes them in this trial's tables/ before the model runs.
            (run / name).symlink_to(Path("..") / "tables" / name)
        if case in SOUNDING_CASES:
            shutil.copyfile(package / SOUNDING_LOCATIONS, run / SOUNDING_LOCATIONS)
        if plan.get("ugwp"):
            # ugwp_oro_data_in reads the init's file; ugwp_ngw_in the package's copy of NCAR's file
            (run / plan["ugwp"]["oro_file"]).symlink_to(Path("..") / "init" / plan["ugwp"]["oro_file"])
            if plan["ugwp"].get("ngw_file"):
                (run / UGWP_NGW_FILE).symlink_to(Path("..") / "package" / UGWP_NGW_FILE)
        for item in sorted(package.iterdir()):
            if item.name.endswith(".TBL") or item.name.startswith("stream_list.atmosphere."):
                (run / item.name).unlink(missing_ok=True)
                shutil.copyfile(item, run / item.name)
        text = set_nml(atm_text, "config_run_duration", f"'{duration(seconds)}'")
        if phase == RESTART_PHASE:
            text = set_nml(text, "config_do_restart", "true")
            text = set_nml(text, "config_start_time", f"'{restart_run['start_time']}'")
            if case == "RGR24TS":
                text = set_nml(text, "config_start_time", "'file'")
            if case == "RGTUTR":
                text = set_nml(text, "config_sounding_interval", "'3:00:00'")
                shutil.copyfile(CI_DIR / "rgtut" / SOUNDING_LOCATIONS, run / SOUNDING_LOCATIONS)
            if case in CYCLE_CASES:
                text = add_nml(text, "config_do_restart", "config_do_DAcycling", "true")
        if case in SHORT_ENDS:
            length = seconds - SHORT_ENDS[case]
            if not seconds - dt < length < seconds:
                raise ValueError(f"{case} ends {SHORT_ENDS[case]} s before a step of {dt} s: not inside the last step")
            text = set_nml(text, "config_run_duration", f"'{duration(length)}'")
            if case == "RGSTP":
                begin = datetime.strptime(nml_value(atm_text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
                text = add_nml(text, "config_run_duration", "config_stop_time", f"'{stamp_of(begin + timedelta(seconds=length))}'")
                text = set_nml(text, "config_run_duration", "'none'")
        if case in STOP_CASES:
            begin = datetime.strptime(nml_value(atm_text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
            text = add_nml(text, "config_run_duration", "config_stop_time", f"'{stamp_of(begin + timedelta(seconds=seconds))}'")
            text = set_nml(text, "config_run_duration", "'none'")
        if case in CLOCK_CASES and phase in ("forecast", RESTART_PHASE):
            begin = restart_run["start_time"] if phase == RESTART_PHASE else nml_value(atm_text, "config_start_time")
            stop = datetime.strptime(begin, "%Y-%m-%d_%H:%M:%S") + timedelta(seconds=seconds)
            text = add_nml(text, "config_run_duration", "config_stop_time", f"'{stamp_of(stop)}'")
            if phase == "forecast":
                text = set_nml(text, "config_run_duration", "'none'")
            else:
                text = set_nml(text, "config_start_time", "'file'")
            plan.setdefault("clock", {})[phase] = {"start_time": begin, "stop_time": stamp_of(stop)}
        (run / "namelist.atmosphere").write_text(text)

        tree = ET.parse(package / "streams.atmosphere",
                        parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
        root = tree.getroot()
        restart = stream(root, "restart")
        if case == "RGINTOK":
            stream(root, "input").set("filename_template", "x1.$M242.init.nc")
        if phase == "forecast":
            restart.set("output_interval", duration(restart_seconds) if restart_seconds else "none")
            if case in LONG_CASES:
                stream(root, "output").set("output_interval", duration(history_seconds))
            if case in OFF_CASES or one_phase:
                stream(root, "diagnostics").set("output_interval", duration(forecast_seconds))
            if "state_steps" in plan:
                add_bisection(root, dt)
            if case in SHORT_CASES:
                stream(root, "diagnostics").set("output_interval", duration(forecast_seconds))
                add_stream(root, "fin", FIN_FIELDS, duration(forecast_seconds))
                plan["end_streams"] = {"fin": list(FIN_FIELDS), "diag": []}
            if case in SHORT_ENDS:
                add_stream(root, "end", END_ONLY, "final_only")
                del stream(root, "end").attrib["filename_interval"]  # MPAS refuses "output_interval" there (xml_stream_parser.c:433)
                plan["final_stream"] = {"end": list(END_ONLY)}
            if case in NCA_CASES:
                add_stream(root, "nca", ("nca",), duration(NCA_CASES[case]))
                plan["nca_interval_seconds"] = NCA_CASES[case]
            if case in WARM_CASES:
                add_stream(root, "warm", WARM_STREAM, duration(dt))
                plan["warm_fields"] = list(WARM_FIELDS)
        elif phase == RESTART_PHASE:
            restart.set("output_interval", duration(restart_run["restart_seconds"]))
            if case in LBC_CASES:
                stream(root, "lbc_in").set("reference_time", nml_value(atm_text, "config_start_time"))
            if case == "RGTUTR":  # as the tutorial writes it: minutes and seconds, no xtime
                winds = ET.SubElement(root, "stream", {"name": "sfc_winds", "type": "output", "filename_template": "surface_winds.$Y-$M-$D_$h.nc",
                                                       "filename_interval": "output_interval", "output_interval": "60:00"})
                for field in ("u10", "v10"):
                    ET.SubElement(winds, "var", {"name": field})
            for name in ("output", "diagnostics"):
                stream(root, name).set("output_interval", duration(restart_run["output_interval_seconds"]))
        else:
            restart.set("output_interval", "none")
            # The forecast writes the package history; the short run writes only the bisection stream.
            for item in root:
                if (isinstance(item.tag, str) and item.get("name") != "restart"
                        and "output" in item.get("type", "").split(";")):
                    item.set("output_interval", "none")
            add_bisection(root, dt)
            if case in OFF_CASES:
                tree.write(run / "streams.atmosphere", encoding="unicode")
                continue
            initdump = ET.SubElement(root, "stream", {
                "name": "initdump", "type": "output", "filename_template": INITDUMP_TEMPLATE,
                "output_interval": "initial_only", "precision": STREAM_PRECISION,
            })
            for field in INITDUMP_FIELDS:
                ET.SubElement(initdump, "var", {"name": field})
        if phase == "forecast" and case in DEFAULT_STREAM_CASES:
            shutil.copyfile(package / "streams.atmosphere", run / "streams.atmosphere")  # as generated
            continue
        tree.write(run / "streams.atmosphere", encoding="unicode")
    (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")


def add_stream(root, name, fields, every):
    """One more output stream, a file a time, named <name>.<time>.nc. MPAS knows qc and the others only as parts of the array `scalars`."""
    item = ET.SubElement(root, "stream", {"name": name, "type": "output", "filename_template": f"{name}.{STAMP}.nc",
                                          "filename_interval": "output_interval", "output_interval": every})
    for field in ("xtime", *fields):
        ET.SubElement(item, "var_array" if field == "scalars" else "var", {"name": field})


def add_bisection(root, dt):
    """The state after every step."""
    bisection = ET.SubElement(root, "stream", {
        "name": "bisection", "type": "output", "filename_template": BISECTION_TEMPLATE,
        "filename_interval": "output_interval", "output_interval": duration(dt),
        "precision": STREAM_PRECISION,
    })
    for field in BISECTION_FIELDS:
        ET.SubElement(bisection, "var", {"name": field})
    ET.SubElement(bisection, "var_array", {"name": "scalars"})


def state_names(trial, phase, plan):
    """The files of the state after steps 0, 1, 2, ... of a run."""
    text = nml_value((trial / phase / "namelist.atmosphere").read_text(), "config_start_time")
    start = time_value(text)  # 400 years later: the idealized cases start in year 0
    names = []
    for n in range(plan["forecast_steps"] + 1):
        moment = start + timedelta(seconds=n * plan["dt_seconds"])
        names.append(expand(plan["bisection_template"].replace("$Y", f"{moment.year - 400:04}"), moment))
    return names


def drop_states(trial, phase):
    """While a DROP_STATES case runs: deletes the states that are not kept, each once MPAS has begun the second file after it."""
    plan = json.loads((trial / "plan.json").read_text())
    if phase != "forecast" or plan["case"] not in DROP_STATES or "state_steps" not in plan:
        return
    names = state_names(trial, phase, plan)
    for n, name in enumerate(names[:-2]):
        path = trial / phase / name
        if n not in plan["state_steps"] and path.is_file() and (trial / phase / names[n + 2]).is_file():
            path.unlink()
            DROPPED.add(path)


def after_phase(trial, phase):
    """A case of OFF_CASES keeps the state after the steps of plan["state_steps"]: MPAS's streams have one interval, so it wrote every step."""
    plan = json.loads((trial / "plan.json").read_text())
    if phase != "forecast" or "state_steps" not in plan:
        return
    names = state_names(trial, phase, plan)
    dropped = {name for name in names if trial / phase / name in DROPPED}
    found = [path.name for path in files_at(trial / phase, plan["bisection_template"])]
    if sorted([*found, *dropped]) != sorted(names):
        raise ValueError(f"{phase}/ wrote {found}, expected the state of steps 0 to {plan['forecast_steps']}")
    for n, name in enumerate(names):
        if n not in plan["state_steps"] and name not in dropped:
            (trial / phase / name).unlink()


def stage_lbc(case, trial, package, init_file, atm_text, package_streams, forecast_seconds):
    """The lbc phase of a limited-area case: init_atmosphere case 9 on the trial's init file and the first-guess files
    every config_fg_interval seconds (mpas_init_atm_cases.F:301-361), writing the 'lbc' stream at the same interval.
    Checks that its times cover the forecast and that the forecast's lbc_in stream reads exactly those files."""
    every, mets = LBC_CASES[case]
    lbc_seconds = -(-forecast_seconds // every) * every  # the boundary time at or after the forecast's end
    run = trial / LBC_PHASE
    run.mkdir()
    (run / init_file).symlink_to(Path("..") / "init" / init_file)
    for _, name in mets:
        (run / flat_name(name)).symlink_to(Path("..") / "package" / name)
    for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
        shutil.copyfile(package / (name + LBC_SUFFIX), run / name)
    text = (run / "namelist.init_atmosphere").read_text()
    start = datetime.strptime(nml_value(atm_text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
    stop = datetime.strptime(nml_value(text, "config_stop_time"), "%Y-%m-%d_%H:%M:%S")
    if (int(nml_value(text, "config_init_case")) != 9 or int(nml_value(text, "config_fg_interval")) != every
            or nml_value(text, "config_start_time") != stamp_of(start)
            or stop != start + timedelta(seconds=lbc_seconds)):
        raise ValueError(f"{case} lbc namelist must be case 9 every {every} s from the forecast start to its end")
    times = [start + timedelta(seconds=s) for s in range(0, lbc_seconds + 1, every)]
    if [name for _, name in mets] != [nml_value(text, "config_met_prefix") + ":" + stamp_of(m)[:13] for m in times]:
        raise ValueError(f"{case} first-guess files do not match the lbc times")
    streams = ET.parse(run / "streams.init_atmosphere").getroot()
    if flat_name(stream(streams, "input").get("filename_template")) != init_file:
        raise ValueError(f"{case} lbc phase does not read {init_file}")
    output = stream(streams, "lbc")
    template = output.get("filename_template")
    if interval(output.get("output_interval")) != every or output.get("filename_interval") != "output_interval":
        raise ValueError(f"{case} lbc stream does not write one file every {every} s")
    lbc_in = stream(package_streams, "lbc_in")
    if (lbc_in.get("filename_template") != template or interval(lbc_in.get("input_interval")) != every
            or lbc_in.get("filename_interval") != "input_interval"
            or nml_value(atm_text, "config_apply_lbcs").lower().strip(".") not in {"true", "t"}):
        raise ValueError(f"{case} forecast does not apply the LBCs of the lbc phase")
    return {"template": template, "interval_seconds": every, "files": [expand(template, m) for m in times],
            "first_guess": [name for _, name in mets]}


def stage_sfc(case, trial, package, atm_text, package_streams, forecast_seconds):
    """The sfc phase of an SST-update case: init_atmosphere case 8 on the static file and the surface files every
    config_fg_interval seconds (init_atm_case_sfc, mpas_init_atm_surface.F:29-101), writing the 'surface' stream at the
    same interval to one file. Checks that its times cover the forecast and that the forecast reads that file every
    interval with config_sst_update = true (RGTUT, RGTUTR, RGTUTMV: false, and MPAS reads it all the same)."""
    every, sfcs = SFC_CASES[case]
    run = trial / SFC_PHASE
    run.mkdir()
    for name in ("namelist.init_atmosphere", "streams.init_atmosphere"):
        shutil.copyfile(package / (name + SFC_SUFFIX), run / name)
    streams = ET.parse(run / "streams.init_atmosphere").getroot()
    static = flat_name(stream(streams, "input").get("filename_template"))
    (run / static).symlink_to(Path("..") / ("static" if case in STATIC_CASES else "package") / static)
    for _, name in sfcs:
        (run / flat_name(name)).symlink_to(Path("..") / "package" / name)
    text = (run / "namelist.init_atmosphere").read_text()
    start = datetime.strptime(nml_value(atm_text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
    stop = datetime.strptime(nml_value(text, "config_stop_time"), "%Y-%m-%d_%H:%M:%S")
    if (int(nml_value(text, "config_init_case")) != 8 or int(nml_value(text, "config_fg_interval")) != every
            or nml_value(text, "config_start_time") != stamp_of(start)
            or stop != start + timedelta(seconds=forecast_seconds // every * every)):
        raise ValueError(f"{case} sfc namelist must be case 8 every {every} s from the forecast start to its end")
    times = [start + timedelta(seconds=s) for s in range(0, forecast_seconds + 1, every)]
    if [name for _, name in sfcs] != [nml_value(text, "config_sfc_prefix") + ":" + stamp_of(m)[:13] for m in times]:
        raise ValueError(f"{case} surface files do not match the sfc times")
    output = stream(streams, "surface")
    template = flat_name(output.get("filename_template"))
    if interval(output.get("output_interval")) != every or output.get("filename_interval") != "none":
        raise ValueError(f"{case} surface stream does not write one file every {every} s")
    surface = stream(package_streams, "surface")
    if (surface.get("filename_template") != template or interval(surface.get("input_interval")) != every
            or surface.get("filename_interval") != "none"
            or (nml_value(atm_text, "config_sst_update").lower().strip(".") in {"true", "t"}) != ("config_sst_update" in SURFACE_CASES.get(case, () if case == "RGTUTMV" else ("config_sst_update",)))):
        raise ValueError(f"{case} forecast does not read the sfc phase's surface file")
    return {"file": template, "interval_seconds": every, "records": len(times), "static_file": static,
            "first_guess": [name for _, name in sfcs]}


def stage_iau(case, trial, package, init_input, init_file, atm_text, package_streams):
    """The iau phase of an IAU case: init_atmosphere case 7 with the package's namelist at the analysis time of
    IAU_CASES (its first-guess file), writing the same init file name in iau/. Checks that the model runs read the
    'iau' stream with IAU on, and returns the plan entry: the increment file (in iau/, named after the start time) and
    the names the model runs read it under."""
    spec = IAU_CASES[case]
    release_name, analysis = spec["analysis"]
    run = trial / IAU_PHASE
    run.mkdir()
    (run / init_input).symlink_to(Path("..") / ("static" if case in STATIC_CASES else "package") / init_input)
    (run / flat_name(analysis)).symlink_to(Path("..") / "package" / analysis)
    text = (package / "namelist.init_atmosphere").read_text()
    moment = datetime.strptime(analysis.split(":", 1)[1], "%Y-%m-%d_%H")
    if nml_value(text, "config_met_prefix") != analysis.split(":", 1)[0]:
        raise ValueError(f"{case} init namelist does not read {analysis}")
    for key in ("config_start_time", "config_stop_time"):
        text = set_nml(text, key, f"'{stamp_of(moment)}'")
    (run / "namelist.init_atmosphere").write_text(text)
    shutil.copyfile(package / "streams.init_atmosphere", run / "streams.init_atmosphere")
    iau = stream(package_streams, "iau")
    if (nml_value(atm_text, "config_IAU_option") != "on" or iau.get("packages") != "iau"
            or iau.get("input_interval") != "initial_only" or iau.get("filename_interval") != "none"
            or float(nml_value(atm_text, "config_IAU_window_length_s").lower().replace("d", "e")) != 21600.0):
        raise ValueError(f"{case} forecast does not read the 'iau' stream with config_IAU_option = 'on' and the 6 h window")
    template = iau.get("filename_template")
    start = datetime.strptime(nml_value(atm_text, "config_start_time"), "%Y-%m-%d_%H:%M:%S")
    entry = {"analysis": analysis, "first_guess": [analysis], "analysis_seconds": int((moment - start).total_seconds()),
             "scale": spec["scale"], "template": template, "file": expand(template, start),
             "name": expand(template, start), "fields": [f for f, _, _ in IAU_FIELDS]}
    if case in RESTART_CASES:
        entry["restart_name"] = expand(template, start + timedelta(seconds=FORECAST_RESTART_SECONDS[case]))
    return entry


def make_increments(trial):
    """The increment file of an IAU case (IAU_CASES), from the trial's init and the iau phase's initial state at the
    analysis time: for each field of IAU_FIELDS, scale * (later - earlier) in double precision (a field that is not in
    both files is zero), one record with the init's xtime, written as CDF-5 like MPAS's own files, so that SMIOL /
    PnetCDF reads it. parent_id names both initial files, then the init's own parent_id, as an MPAS output would.
    The single flavour writes the increments as 4-byte floats (each the double rounded to the nearest float, the value
    the single-precision build would make of a double variable when it reads it), so that every float of the case
    is the build's precision."""
    import netCDF4 as nc
    import numpy as np

    plan = json.loads((trial / "plan.json").read_text())
    iau = plan["iau"]
    earlier, later = trial / "init" / plan["init_file"], trial / IAU_PHASE / plan["init_file"]
    out = trial / IAU_PHASE / iau["file"]
    with nc.Dataset(earlier) as a, nc.Dataset(later) as b, nc.Dataset(out, "w", format="NETCDF3_64BIT_DATA") as o:
        for data in (a, b):
            data.set_auto_maskandscale(False)
            data.set_auto_chartostring(False)
        o.set_fill_off()
        for dim in ("nCells", "nEdges", "nVertLevels", "StrLen"):
            if len(a.dimensions[dim]) != len(b.dimensions[dim]):
                raise ValueError(f"{IAU_PHASE}/{plan['init_file']} has another {dim}")
        o.setncattr("parent_id", "\n".join([a.getncattr("file_id"), b.getncattr("file_id"), a.getncattr("parent_id")]))
        o.createDimension("Time", None)
        for dim in ("nCells", "nEdges", "nVertLevels", "StrLen"):
            o.createDimension(dim, len(a.dimensions[dim]))
        xtime = o.createVariable("xtime", "S1", ("Time", "StrLen"))
        xtime[0] = a.variables["xtime"][0]
        scale = np.float64(iau["scale"])
        for name, source, element in IAU_FIELDS:
            variable = o.createVariable(name, "f8" if FLAVOUR == "double" else "f4", ("Time", element, "nVertLevels"))
            if source in a.variables and source in b.variables:
                x, y = (np.asarray(d.variables[source][0], dtype=np.float64) for d in (a, b))
                if x.shape != (len(a.dimensions[element]), len(a.dimensions["nVertLevels"])) or x.shape != y.shape:
                    raise ValueError(f"{source} has the shape {x.shape} / {y.shape}")
                variable[0] = (y - x) * scale
            else:
                variable[0] = np.zeros((len(a.dimensions[element]), len(a.dimensions["nVertLevels"])))


def icosahedron(*args):
    # numpy takes other sines and tangents on a CPU with AVX-512, with other last digits: the mesh must not depend on the runner
    wide = "AVX512F AVX512CD AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL AVX512_SPR"
    subprocess.run([sys.executable, str(CI_DIR / "rg12" / "icosahedron.py"), *map(str, args)], check=True, env={**os.environ, "NPY_DISABLE_CPU_FEATURES": wide})


def before_phase(trial, phase):
    """Staging that needs an earlier phase's output, done just before `phase` runs: an IAU case's increment file
    (make_increments) before the run after the iau phase; the restart phase of a clock case
    reads its start time from restart_timestamp in its run directory (config_start_time = 'file',
    mpas_atm_core.F:329-334), a copy of the one the forecast wrote last (:893-902). A copy, not a link: the restart
    run's own checkpoint replaces the file (status='replace')."""
    plan = json.loads((trial / "plan.json").read_text())
    phases = plan_phases(plan)
    if plan.get("operators") and phase == "init":
        icosahedron("static", trial / "package" / plan["operators"]["source"], trial / OPERATORS_PHASE / plan["operators"]["output"],
                    trial / "package" / (f"{MESH_CASES[plan['case']][0]}.static.nc" if plan["case"] in REGION_CASES else plan["mesh"]))
        if plan["case"] in REGION_CASES:
            cut_made(trial / "package", plan["case"])
    if plan.get("iau") and IAU_PHASE in phases and phases.index(phase) == phases.index(IAU_PHASE) + 1:
        make_increments(trial)  # after the iau phase's init, before the first model run
    if plan["case"] in FORM_CASES and phase in ("forecast", RESTART_PHASE):
        stage_forms(trial, phase)
    if plan["case"] in ABSOLUTE_PARTITION and phase in ("steps", "forecast", RESTART_PHASE):
        link_partition(trial)
    if plan["case"] in INIT_CHANGES and phases.index(phase) == phases.index("init") + 1:
        change = INIT_CHANGES[plan["case"]]
        (scale_columns if "top" in change else rewrite_init)(trial / "init" / plan["init_file"], **change)
    if "layers" in plan and phases.index(phase) == phases.index("init") + 1:
        levels.check_file(trial / "init" / plan["init_file"], plan["layers"])
    if plan.get("base_case", plan["case"]) in RAIN_CASES and phases.index(phase) == phases.index("init") + 1:
        make_rain(trial / "init" / plan["init_file"], RAIN_RADIUS.get(plan.get("base_case", plan["case"]), 300.0e3))
        check_rain(trial / "init" / plan["init_file"], plan["dt_seconds"], plan["case"])
    if plan.get("base_case", plan["case"]) in ZERO_AEROSOL and phases.index(phase) == phases.index("init") + 1:
        zero_field(trial / "init" / plan["init_file"], ZERO_AEROSOL[plan.get("base_case", plan["case"])])
        if plan["case"] in RANK0_AEROSOL:
            keep_on_rank0(trial / "init" / plan["init_file"], RANK0_AEROSOL[plan["case"]], trial / "package" / plan["partition_file"])
    if phase == RESTART_PHASE and plan["case"] in STREAM_FORMS and plan["case"] != "RGSTRP48":
        # the restart run in a directory that holds every file of the first run
        for path in sorted((trial / STREAMS_PHASE).iterdir()):
            if path.is_file() and not path.is_symlink() and not (trial / phase / path.name).exists() and (
                    path.suffix == ".nc" or path.name == plan["restart_timestamp_file"]):
                shutil.copyfile(path, trial / phase / path.name)
    if phase == RESTART_PHASE and (plan["case"] in CLOCK_CASES or plan["case"] == "RGR24TS"):
        name = plan["restart_timestamp_file"]
        shutil.copyfile(trial / "forecast" / name, trial / RESTART_PHASE / name)


def stamp_of(moment):
    """An MPAS time string of a real-data case (year >= 1000, so no calendar shift)."""
    return moment.strftime("%Y-%m-%d_%H:%M:%S")


def expand(template, moment):
    """filename_template with $Y $M $D $h $m $s of a real-data time (mpas_expand_string)."""
    for token, value in (("$Y", f"{moment.year:04}"), ("$M", f"{moment.month:02}"), ("$D", f"{moment.day:02}"),
                         ("$h", f"{moment.hour:02}"), ("$m", f"{moment.minute:02}"), ("$s", f"{moment.second:02}")):
        template = template.replace(token, value)
    return flat_name(template)


def files_at(directory, template):
    pattern = re.escape(template)
    for token in ("Y", "M", "D", "h", "m", "s"):
        pattern = pattern.replace(re.escape("$" + token), r"[0-9]+")
    return [path for path in sorted(directory.iterdir())
            if path.is_file() and not path.is_symlink() and re.fullmatch(pattern, path.name)]


def time_value(stamp):
    # The idealized cases start in year 0; a 400-year shift keeps the Gregorian calendar.
    return datetime.strptime(f"{int(stamp[:4]) + 400:04}" + stamp[4:], "%Y-%m-%d_%H:%M:%S")


def records(path):
    import netCDF4 as nc

    with nc.Dataset(path) as data:
        xtime = data.variables["xtime"]
        xtime.set_auto_chartostring(False)
        xtime.set_auto_maskandscale(False)
        return [record.tobytes().decode("ascii").rstrip(" \0") for record in xtime[:]]


def offsets(paths, start):
    return [time_value(stamp) - start for path in paths for stamp in records(path)]


def validate_gocart(trial, plan, cold):
    """init_atmosphere read the climatology (the package's copy) and wrote nwfa and nifa, finite and not all zero, so the cold-start
    model runs `cold` log the GOCART branch of init_thompson_aerosols_forMPAS for both aerosols (a restart run returns before it,
    mpas_atmphys_init_microphysics.F:142). In a ZERO_AEROSOL case one of them is zero everywhere and has the profile's branch."""
    import netCDF4 as nc
    import numpy as np

    gocart = plan["gocart"]
    if (trial / "init" / gocart["file"]).resolve() != (trial / "package" / gocart["file"]).resolve():
        raise ValueError(f"init/{gocart['file']} is not the package's copy")
    init_log = (trial / "init" / "log.init_atmosphere.0000.out").read_text()
    if "was not found in local directory" in init_log:
        raise ValueError(f"init_atmosphere did not find {gocart['file']}")
    with nc.Dataset(trial / "init" / plan["init_file"]) as data:
        data.set_auto_maskandscale(False)
        for name in ("nwfa", "nifa"):
            if name not in data.variables:
                raise ValueError(f"{plan['init_file']} lacks {name}")
            values = np.asarray(data.variables[name][...])
            if values.any() == (name == gocart.get("zero")) or not np.isfinite(values).all() or (values < 0).any():
                raise ValueError(f"{plan['init_file']} {name} is zero, negative or not finite, or not zero in a case that needs it")
    for phase in (p for p in plan_phases(plan) if p in cold):
        text = (trial / phase / "log.atmosphere.0000.out").read_text()
        missing = [line for line in gocart["log"] if line not in text]
        if missing:
            raise ValueError(f"{phase}/log.atmosphere.0000.out lacks {missing}")


def validate_first_record(trial, plan):
    """RGPOG, RGPOGP4, RGPOHG, RGPOHR: the restarted run wrote its pool stream at the restart itself, before the first shortwave call, and the optical
    depths of the aerosols are there at the end of both runs. The first record is printed: the restart file does not hold them."""
    import netCDF4 as nc
    import numpy as np

    begin = datetime.strptime(nml_value((trial / RESTART_PHASE / "namelist.atmosphere").read_text(), "config_start_time"),
                              "%Y-%m-%d_%H:%M:%S")
    for phase in (STREAMS_PHASE, RESTART_PHASE):
        path, = (p for p in (trial / phase).glob("pool.*.nc") if not p.is_symlink())
        end, = (p for p in (trial / phase).glob("fin.*.nc") if not p.is_symlink())  # a run's length need not be a multiple of pool's interval
        stamps = records(path)
        with nc.Dataset(path) as data, nc.Dataset(end) as last:
            data.set_auto_maskandscale(False)
            last.set_auto_maskandscale(False)
            for name in ("taod5502d", "taod5503d"):
                values = np.asarray(data.variables[name][:])
                if not np.isfinite(values).all() or not all(record.any() for record in values[1:]):
                    raise ValueError(f"{phase}/{path.name} {name} is not finite, or zero after the first record")
                if name not in last.variables or not np.isfinite(last.variables[name][-1]).all() or not last.variables[name][-1].any():
                    raise ValueError(f"{phase}/{end.name} {name} is missing, not finite or zero")
                print(f"{plan['case']} {phase} {name}: first record {stamps[0]} {values[0].min():.6g} to {values[0].max():.6g}, "
                      f"last {values[-1].min():.6g} to {values[-1].max():.6g}", flush=True)
        if phase == RESTART_PHASE and stamps[0] != stamp_of(begin):
            raise ValueError(f"{phase}/{path.name} begins at {stamps[0]}, not at the restart")


GREEN_LINE = "--- time to update background surface albedo, greeness fraction."


def validate_set(trial, plan):
    """The option of a SET_CASES case did something (SET_EVIDENCE), or the run is no evidence for it."""
    import netCDF4 as nc
    import numpy as np

    def read(path, name):
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            return np.asarray(data.variables[name][-1])

    case, evidence = plan["case"], plan["set_evidence"]
    if SUITE_EVIDENCE & set(evidence):
        without = files_at(trial / SUITE_PHASE, plan["bisection_template"])[-1]
        with_option = files_at(trial / ("forecast" if "state_steps" in plan else "steps"), plan["bisection_template"])[-1]
        if records(with_option) != records(without):
            raise ValueError(f"{without.name} is not the state after step {STEPS}")
        with nc.Dataset(without) as a, nc.Dataset(with_option) as b:
            names = [n for n, v in a.variables.items() if v.dtype.kind == "f" and n in b.variables]
        cells = {n: int((read(without, n) != read(with_option, n)).any(axis=-1).sum()) for n in names}
        print(f"{case}: cells (u: edges) whose state after step {STEPS} is not the suite's:",
              *(f"{n} {k}" for n, k in cells.items()), flush=True)
        if not {"u", "qv"} <= cells.keys() or any(cells.values()) == ("same" in evidence):
            raise ValueError(f"{case}: the option set {'changed' if 'same' in evidence else 'did not change'} the state")
    for name in [x for x in evidence if x in ("sst", "tmn", "vegfra")]:
        # the start, the checkpoint in the middle, the end of the restarted run (OFF_CASES at 60 km have none)
        paths = [trial / "init" / plan["init_file"], files_at(trial / "forecast", plan["restart_template"])[0]]
        if plan.get("restart_run") or case not in OFF_CASES:
            paths.append(files_at(trial / RESTART_PHASE, plan["restart_template"])[-1])
        pairs = list(zip(paths, paths[1:]))
        if "state_steps" in plan and plan.get("restart_run"):  # both runs read a later time of the file
            pairs[0] = (paths[0], files_at(trial / "forecast", plan["restart_template"])[-1])
        changed = [int((read(a, name) != read(b, name)).sum()) for a, b in pairs]
        print(f"{case}: columns whose {name} changed in the forecast (to its last checkpoint), after the first checkpoint:", *changed, flush=True)
        if not all(changed):
            raise ValueError(f"{case}: {name} did not change in both halves of the run")
    if {"tlag", "snoalb"} & set(evidence):
        last = files_at(trial / "forecast", plan["restart_template"])[-1]
    if "tlag" in evidence:
        # the first step starts a day, so the lagged skin temperatures move up by one; all of them are the init file's tmn without the option.
        # tmn itself follows at the second midnight, which these runs do not reach
        ends = [last] + (files_at(trial / RESTART_PHASE, plan["restart_template"])[-1:] if plan.get("restart_run") else [])
        moved = [int((read(path, "tlag").max(axis=-1) != read(path, "tlag").min(axis=-1)).sum()) for path in ends]
        print(f"{case}: columns with a new lagged skin temperature:", *moved, flush=True)
        if not all(moved):
            raise ValueError(f"{case}: the deep-soil temperature's lags did not move")
    if {"year", "no year"} & set(evidence):  # the last step of the year has run: its mean is written and the days are counted from 0 again
        # 0 / 0 on x86-64 is one value: the quiet NaN with the sign bit set and no payload
        bits, invalid = ("u8", 0xFFF8000000000000) if FLAVOUR == "double" else ("u4", 0xFFC00000)
        for phase in ("forecast", *([RESTART_PHASE] if plan.get("restart_run") else [])):
            path = files_at(trial / phase, plan["restart_template"])[-1]
            mean, days, first = read(path, "tyear_mean"), read(path, "ndays_accum"), read(trial / "init" / plan["init_file"], "tmn")
            undefined, new = int(np.isnan(mean).sum()), int((mean != first).sum())
            print(f"{case} {phase}: tyear_mean of {mean.size} columns: {undefined} NaN, {new} not the init file's tmn; days counted: {days.max()}", flush=True)
            patterns = [int(x) for x in np.unique(mean[np.isnan(mean)].astype(mean.dtype.newbyteorder("=")).view(bits))]
            if patterns:
                print(f"{case} {phase}: bits of the NaN: {' '.join(map(hex, patterns))}", flush=True)
            if days.any() or undefined != (mean.size if "no year" in evidence else 0) or not new \
                    or patterns != ([invalid] if "no year" in evidence else []):
                raise ValueError(f"{case} {phase}: the deep-soil temperature's year did not end as expected")
    if "snoalb" in evidence:
        changed = int((read(last, "snoalb") != read(trial / "init" / plan["init_file"], "snoalb")).sum())
        print(f"{case}: columns whose snoalb is not the init file's: {changed}", flush=True)
        if not changed:
            raise ValueError(f"{case}: snoalb is the init file's")
    if "urban" in evidence:
        cells = int((read(trial / "init" / plan["init_file"], "ivgtyp") == 13).sum())  # MODIS's urban category
        print(f"{case}: urban cells: {cells}", flush=True)
        if not cells:
            raise ValueError(f"{case}: no urban cell")
    if "reference" in evidence:
        print(f"{case}: no field here shows that the option acts; {OFF_CASES[case][0]}'s own runs do", flush=True)
    if "green" in evidence and plan.get("restart_run"):
        print(f"{case}: greenness updates in the restarted run:",
              sum(path.read_text(errors="replace").count(GREEN_LINE) for path in (trial / RESTART_PHASE).glob("log.atmosphere.*.out")), flush=True)
    if "green" in evidence:
        # the values are the day's, so the alarm changes no field before midnight: MPAS's log says that it rang
        found = sum(path.read_text(errors="replace").count(GREEN_LINE) for path in (trial / "forecast").glob("log.atmosphere.*.out"))
        print(f"{case}: greenness updates in the forecast: {found}", flush=True)
        if found != 2:
            raise ValueError(f"{case}: {found} greenness updates, expected those of 00:00 and 05:00")
    if {"buckets", "buckets printed"} & set(evidence):
        for phase in ("forecast", RESTART_PHASE) if plan.get("restart_run") or case not in OFF_CASES else ("forecast",):
            path = files_at(trial / phase, plan["restart_template"])[-1]
            filled = {n: int((read(path, n) > 0).sum()) for n in ("i_rainc", "i_rainnc", "i_acswdnt")}
            print(f"{case} {phase}: columns with a bucket emptied at least once:", *(f"{n} {k}" for n, k in filled.items()), flush=True)
            if "buckets" in evidence and not all(filled.values()):
                raise ValueError(f"{case} {phase}: a bucket was never emptied")


WARM_FIELDS = ("theta", "pressure", "qc", "qr", "qs", "qg")
WARM_STREAM = ("theta", "pressure", "scalars")  # what holds them


def validate_warm(forecast, plan, start):
    """The branch `dt > 120` of the Thompson scheme moves the cloud water that snow and graupel collect above 0 C to the rain. The states
    between the steps must have cells it works in: above 0.5 C, with at least 1e-6 kg/kg of cloud water and of snow or graupel. Without
    one the run is no evidence for the branch. The exact count of cells needs a counting build (ci/kcount/README.md)."""
    import netCDF4 as nc
    import numpy as np

    found = files_at(forecast, f"warm.{STAMP}.nc")
    if offsets(found, start) != [timedelta(seconds=n * plan["dt_seconds"]) for n in range(plan["forecast_steps"] + 1)]:
        raise ValueError(f"forecast/ {[p.name for p in found]} do not hold the state of every step")
    cells = []
    for path in found:
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            theta, pressure, qc, _, qs, qg = (np.asarray(data.variables[name][0], "f8") for name in WARM_FIELDS)
        warm = theta * (pressure / 1.0e5) ** (287.0 / 1004.5) > 273.65
        cells.append(int((warm & (qc >= 1.0e-6) & (np.maximum(qs, qg) >= 1.0e-6)).sum()))
    print(f"{plan['case']}: cells above 0 C with cloud water and snow or graupel, by step:", *cells, flush=True)
    if not any(cells[:-1]):  # the state after the last step enters no call
        raise ValueError(f"{plan['case']}: no cell had cloud water with snow or graupel above 0 C")


def validate_fall(path, layers, case):
    """The rain of a case whose fall Kessler does not split: there is some in the thinnest layer and in the layer above it at the start, and it
    reaches the ground, more at every record of the history."""
    import netCDF4 as nc

    thin = layers.index(min(layers))
    with nc.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        rain = data.variables["qr"][0]
        wet = int(((rain[:, thin] > 0) & (rain[:, thin + 1] > 0)).sum())
        ground = [float(record.max()) for record in data.variables["rainnc"][:]]
    print(f"{case}: {wet} columns with rain in and above the layer of {layers[thin]} m; most rain on the ground at the records: {ground} mm", flush=True)
    if not wet or len(ground) < 2 or any(b <= a for a, b in zip(ground, ground[1:])):
        raise ValueError(f"{case}: no rain falls through the layer of {layers[thin]} m")


def validate_cloud(path, case):
    """The history has cloud water at a time after the start: without it Kessler's scheme has had nothing to do."""
    import netCDF4 as nc

    with nc.Dataset(path) as data:
        data.set_auto_maskandscale(False)
        cells = {name: [int((record > 0).any(axis=-1).sum()) for record in data.variables[name][1:]] for name in ("qc", "qr")}
    print(f"{case}: columns with cloud water and with rain at each time after the start: {cells['qc']}, {cells['qr']}", flush=True)
    if not any(cells["qc"]):
        raise ValueError(f"{case}: no cloud water after the start")


def validate_nca(forecast, plan, start):
    """Kain-Fritsch must have triggered: a run without convection is no evidence for the scheme. The time steps its tendencies still
    last are printed (columns by number of steps); right after a trigger that is the closure time itself."""
    import netCDF4 as nc
    import numpy as np

    every, dt = plan["nca_interval_seconds"], plan["dt_seconds"]
    found = files_at(forecast, f"nca.{STAMP}.nc")
    if offsets(found, start) != [timedelta(seconds=s) for s in range(0, plan["forecast_seconds"] + 1, every)]:
        raise ValueError(f"forecast/ {[p.name for p in found]} do not hold nca every {every} s")
    steps = []
    for path in found:
        with nc.Dataset(path) as data:
            data.set_auto_maskandscale(False)
            values = np.asarray(data.variables["nca"][:])
        steps.append(np.rint(values[values > 0.5 * dt] / dt).astype(int))
    steps = np.concatenate(steps)
    if not steps.size:
        raise ValueError(f"{plan['case']}: no column has active convection at any output of nca")
    numbers, columns = np.unique(steps, return_counts=True)
    print(f"{plan['case']}: columns by time steps of convection left:", *(f"{n}:{c}" for n, c in zip(numbers, columns)), flush=True)


def validate(trial):
    """Check the files of one finished trial against its plan. Raises ValueError on any mismatch."""
    import netCDF4 as nc

    plan = json.loads((trial / "plan.json").read_text())
    if plan["case"] in FORM_CASES:
        validate_forms(trial)
        return
    if plan["case"] in STREAMS_CASES:
        validate_streams(trial)
        if plan["case"] in ("RGPOG", "RGPOGP4", "RGPOHG", "RGPOHR"):
            if plan["case"] != "RGPOHR":  # the profiles
                validate_gocart(trial, plan, (STREAMS_PHASE,))
            validate_first_record(trial, plan)
        return
    dt = plan["dt_seconds"]
    if plan.get("thompson_tables"):
        tables = trial / "tables"
        written = sorted(path.name for path in tables.iterdir())
        if written != sorted(plan["thompson_tables"] + [TABLES_LOG]):
            raise ValueError(f"tables/ holds {written}, expected the Thompson tables and {TABLES_LOG}")
        for name in plan["thompson_tables"]:
            if (tables / name).is_symlink() or not (tables / name).stat().st_size:
                raise ValueError(f"tables/{name} is empty or a link")
            # every model run of the trial (RGCPR has no steps phase; its restart phase reads the tables too)
            for phase in (p for p in plan_phases(plan) if p in ("steps", "forecast", RESTART_PHASE)):
                if (trial / phase / name).resolve() != (tables / name).resolve():
                    raise ValueError(f"{phase}/{name} does not read tables/{name}")
    if plan.get("static_file"):
        static = trial / "static"
        written = sorted(p.name for p in static.glob("*.nc") if p.is_file() and not p.is_symlink())
        if written != [plan["static_file"]]:
            raise ValueError(f"static/ wrote {written}, expected {plan['static_file']}")
        if (trial / "init" / plan["static_file"]).resolve() != (static / plan["static_file"]).resolve():
            raise ValueError(f"init/ does not read static/{plan['static_file']}")
        with nc.Dataset(static / plan["static_file"]) as data:
            static_id = data.getncattr("file_id")
            missing = [f for f in ("ter", "ivgtyp", "isltyp", "var2d", "con", "oa1", "ol1", "albedo12m",
                                   "greenfrac", "soiltemp", "soilcomp", "soilcl1") if f not in data.variables]
        if missing:
            raise ValueError(f"static/{plan['static_file']} lacks {missing}")
    init_path = trial / "init" / plan["init_file"]
    with nc.Dataset(init_path) as data:
        init_id = data.getncattr("file_id")
        init_parent = data.getncattr("parent_id").split("\n")
    start_stamps = records(init_path)
    # In the static cases the init file descends from the trial's static file, so its parent_id starts with
    # that file's file_id, and every model output's parent_id with init's file_id and then the static one.
    chain = [init_id]
    if "static" in plan_phases(plan):
        if init_parent[0].strip() != static_id:
            raise ValueError(f"{plan['init_file']} does not descend from static/{plan['static_file']}")
        chain.append(static_id)
    if len(start_stamps) != 1:
        raise ValueError(f"Init file has {len(start_stamps)} records")
    start = time_value(start_stamps[0])

    lbc = plan.get("lbc")
    if lbc:
        # init_atmosphere case 9 wrote one file per interval, each one record at its time, descending from init; the
        # model runs read those files
        written = files_at(trial / LBC_PHASE, lbc["template"])
        if [p.name for p in written] != lbc["files"]:
            raise ValueError(f"{LBC_PHASE}/ wrote {[p.name for p in written]}, expected {lbc['files']}")
        if offsets(written, start) != [timedelta(seconds=n * lbc["interval_seconds"]) for n in range(len(written))]:
            raise ValueError(f"{LBC_PHASE}/ files do not hold one record every {lbc['interval_seconds']} s")
        for path in written:
            with nc.Dataset(path) as data:
                if data.getncattr("parent_id").split("\n")[0].strip() != init_id:
                    raise ValueError(f"{LBC_PHASE}/{path.name} does not descend from {plan['init_file']}")
                missing = [f for f in ("lbc_u", "lbc_w", "lbc_rho", "lbc_theta", "lbc_qv") if f not in data.variables]
            if missing:
                raise ValueError(f"{LBC_PHASE}/{path.name} lacks {missing}")
        for phase in plan_phases(plan):
            if phase in INIT_CORE_PHASES + ("tables",):  # build_tables reads no lbc file (RGCPL, RGCPLR)
                continue
            for name in lbc["files"]:
                if (trial / phase / name).resolve() != (trial / LBC_PHASE / name).resolve():
                    raise ValueError(f"{phase}/{name} does not read {LBC_PHASE}/{name}")

    sfc = plan.get("sfc")
    if sfc:
        # init_atmosphere case 8 wrote one file with one record every interval from the start, sst and xice; every
        # model run reads that file
        path = trial / SFC_PHASE / sfc["file"]
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"{SFC_PHASE}/ did not write {sfc['file']}")
        written = sorted(p.name for p in (trial / SFC_PHASE).glob("*.nc") if p.is_file() and not p.is_symlink())
        if written != [sfc["file"]]:
            raise ValueError(f"{SFC_PHASE}/ wrote {written}, expected {sfc['file']}")
        if offsets([path], start) != [timedelta(seconds=n * sfc["interval_seconds"]) for n in range(sfc["records"])]:
            raise ValueError(f"{SFC_PHASE}/{sfc['file']} does not hold one record every {sfc['interval_seconds']} s")
        with nc.Dataset(path) as data:
            missing = [f for f in ("sst", "xice") if f not in data.variables]
        if missing:
            raise ValueError(f"{SFC_PHASE}/{sfc['file']} lacks {missing}")
        for phase in plan_phases(plan):
            # the model runs read it; the tables phase (build_tables) does not
            if phase not in INIT_CORE_PHASES + ("tables",) \
                    and (trial / phase / sfc["file"]).resolve() != path.resolve():
                raise ValueError(f"{phase}/{sfc['file']} does not read {SFC_PHASE}/{sfc['file']}")
    if plan["case"] in DAILY_SURFACE:
        validate_daily_surface(trial, plan, start)

    iau = plan.get("iau")
    if iau:
        # init_atmosphere wrote the initial state at the analysis time in iau/, make_increments the increment file (one
        # record at the start, every field of IAU_FIELDS in double precision), and every model run reads that file
        written = sorted(p.name for p in (trial / IAU_PHASE).glob("*.nc") if p.is_file() and not p.is_symlink())
        if written != sorted([plan["init_file"], iau["file"]]):
            raise ValueError(f"{IAU_PHASE}/ wrote {written}, expected {plan['init_file']} and {iau['file']}")
        if offsets([trial / IAU_PHASE / plan["init_file"]], start) != [timedelta(seconds=iau["analysis_seconds"])]:
            raise ValueError(f"{IAU_PHASE}/{plan['init_file']} is not valid at {iau['analysis']}")
        path = trial / IAU_PHASE / iau["file"]
        if offsets([path], start) != [timedelta(0)]:
            raise ValueError(f"{IAU_PHASE}/{iau['file']} does not hold one record at the start")
        with nc.Dataset(path) as data:
            if data.data_model != "NETCDF3_64BIT_DATA" or [f for f in iau["fields"] if f not in data.variables]:
                raise ValueError(f"{IAU_PHASE}/{iau['file']} is not CDF-5 with the fields {iau['fields']}")
            if not any(data.variables[f][...].any() for f in iau["fields"]):
                raise ValueError(f"{IAU_PHASE}/{iau['file']} holds only zero increments")
        for phase in plan_phases(plan):
            if phase in INIT_CORE_PHASES + ("tables",):
                continue
            name = iau["restart_name" if phase == RESTART_PHASE else "name"]
            if (trial / phase / name).resolve() != path.resolve():
                raise ValueError(f"{phase}/{name} does not read {IAU_PHASE}/{iau['file']}")

    if plan.get("mpi_ranks", 1) > 1:
        # the model runs read the package's partition (the init stays on one rank)
        if "phase_ranks" in plan:
            check_blocks(trial, plan)
        if plan["case"] in ABSOLUTE_PARTITION:
            check_absolute_partition(trial, plan)
        for phase in ("steps", "forecast", RESTART_PHASE) if plan["case"] not in ABSOLUTE_PARTITION else ():
            if "phase_ranks" not in plan and phase in plan_phases(plan) and (trial / phase / plan["partition_file"]).resolve() != (
                    trial / "package" / plan["partition_file"]).resolve():
                raise ValueError(f"{phase}/ does not read package/{plan['partition_file']}")
            # a partition in a directory: the run directory has no file of the bare name MPAS could have read instead
            if plan["base_case"] in PARTITION_DIR_CASES and phase in plan_phases(plan) and (
                    [p.name for p in (trial / phase / PARTITION_DIR).iterdir()] != [Path(plan["partition_file"]).name]
                    or list((trial / phase).glob("*.graph.info*"))):
                raise ValueError(f"{phase}/ must hold the partition file in {PARTITION_DIR}/ only")

    has_steps = "steps" in plan_phases(plan)
    if not has_steps and (trial / "steps").exists():
        raise ValueError("A case without the steps phase has a steps directory")
    if has_steps:
        steps = files_at(trial / "steps", plan["bisection_template"])
        expected = [timedelta(seconds=n * dt) for n in range(plan["bisection_steps"] + 1)]
        if offsets(steps, start) != expected or len(steps) != len(expected):
            raise ValueError(
                f"Bisection files {[p.name for p in steps]} do not hold steps 0..{plan['bisection_steps']}")

    if plan["case"] in RANK0_AEROSOL:
        check_rank0(trial, plan)

    if has_steps and "initdump_template" in plan:
        dump = trial / "steps" / plan["initdump_template"]
        if not dump.is_file() or offsets([dump], start) != [timedelta(0)]:
            raise ValueError(f"steps/{plan['initdump_template']} must hold one record at the initial time")
        with nc.Dataset(dump) as data:
            missing = [f for f in plan["initdump_fields"] if f not in data.variables]
        if missing:
            raise ValueError(f"steps/{plan['initdump_template']} lacks {missing}")

    forecast = trial / "forecast"
    if "state_steps" in plan:
        states = files_at(forecast, plan["bisection_template"])
        if offsets(states, start) != [timedelta(seconds=n * dt) for n in plan["state_steps"]] or len(states) != len(plan["state_steps"]):
            raise ValueError(f"forecast/ {[p.name for p in states]} do not hold the state after steps {plan['state_steps']}")
    history = files_at(forecast, plan["history_template"])
    every = plan["history_interval_seconds"]
    if offsets(history, start) != [timedelta(seconds=s) for s in range(0, plan["forecast_seconds"] + 1, every)]:
        raise ValueError(f"History {[p.name for p in history]} does not hold every {every} s")
    case = plan["case"]
    if case == "RGR24TS":
        for phase, stamp in (("forecast", "2026-10-12_12:10:00"), (RESTART_PHASE, "2026-10-13_00:00:00")):
            if (trial / phase / "last_restart").read_bytes() != f" {stamp}\n".encode() or (trial / phase / "restart_timestamp").exists():
                raise ValueError(f"{phase}: expected last_restart for {stamp} only")
    if case in COLUMN_FIELDS:
        with nc.Dataset(history[-1]) as data:
            data.set_auto_maskandscale(False)
            levels_wanted = 55 if case == "RGTH" else 101
            if len(data.dimensions["nVertLevels"]) != levels_wanted:
                raise ValueError(f"{case}: expected {levels_wanted} levels")
            for key in COLUMN_FIELDS[case]:
                if not data[key][:].any():
                    raise ValueError(f"{case}: no activity in {key}")
            if case == "RGTH":
                for key in ("qv", "qc", "qr", "qi", "qs", "qg", "ni", "nr"):
                    if key not in data.variables or not data[key][:].any():
                        raise ValueError(f"{case}: scalar {key} is missing or zero everywhere")
    if case in ("RGSCA", "RGVEL"):
        log = (forecast / "log.atmosphere.0000.out").read_text()
        stamps = re.findall(r"Begin timestep (\S+)", log)
        fields = re.findall(r"global min, max (scalar +[0-9]+|w|u) ", log)
        want = [f"scalar {i}" for i in range(1, 7)] if case == "RGSCA" else ["w", "u"]
        if stamps != ["2026-10-12_00:00:00", "2026-10-12_00:10:00"] or [" ".join(f.split()) for f in fields] != want * 2:
            raise ValueError(f"{case}: extrema {fields} at {stamps}")
    if plan["case"] in INIT_CHANGES or plan["case"] in SWDNB_CASES:
        validate_change(trial / "init" / plan["init_file"], history, files_at(forecast, plan["restart_template"])[-1], plan["case"])
    if plan["case"] in WEATHER_CASES:
        ends = [files_at(trial / phase, plan["restart_template"])[-1] for phase in ("forecast", RESTART_PHASE) if phase in plan_phases(plan)]
        validate_weather(trial / "init" / plan["init_file"], history, ends, plan["case"])
    if plan["case"] in RAIN_WHOLE:
        validate_fall(history[-1], plan["layers"], plan["case"])
    if plan["case"] in CLOUD_CASES:
        validate_cloud(history[-1], plan["case"])
    # one checkpoint every restart interval (the cases other than RGSST have one: their interval is more than half
    # the forecast); restart_timestamp names the last
    restarts = files_at(forecast, plan["restart_template"])
    checkpoint = timedelta(seconds=plan["restart_seconds"])
    if not checkpoint:
        if restarts or (forecast / plan["restart_timestamp_file"]).exists():
            raise ValueError("Unexpected forecast checkpoint")
    else:
        checkpoints = [checkpoint * k for k in range(1, plan["forecast_seconds"] // plan["restart_seconds"] + 1)]
        marker = (forecast / plan["restart_timestamp_file"]).read_text().strip()
        if (offsets(restarts, start) != checkpoints or len(restarts) != len(checkpoints)
                or time_value(marker) - start != checkpoints[-1]):
            raise ValueError(f"Expected restarts at {[str(c) for c in checkpoints]}, found {[p.name for p in restarts]}, "
                             f"{marker!r}")
    if has_steps and files_at(trial / "steps", plan["restart_template"]):
        raise ValueError("The short run wrote a restart file")

    for name, fields in plan.get("end_streams", {}).items():  # SHORT_CASES: at the start and after the last step
        found = files_at(forecast, f"{name}.{STAMP}.nc")
        if offsets(found, start) != [timedelta(0), timedelta(seconds=plan["forecast_seconds"])]:
            raise ValueError(f"forecast/ {[p.name for p in found]} do not hold the start and the end")
        with nc.Dataset(found[-1]) as data:
            if missing := [f for f in fields if f not in data.variables]:
                raise ValueError(f"forecast/{found[-1].name} lacks {missing}")
    for name, fields in plan.get("final_stream", {}).items():  # one record, after the step that passed the clock's end
        found = files_at(forecast, f"{name}.{STAMP}.nc")
        if len(found) != 1:
            raise ValueError(f"forecast/ {[p.name for p in found]}: expected one file of the stream {name}")
        with nc.Dataset(found[0]) as data:
            stamps = ["".join(c.decode() for c in row).strip() for row in data.variables["xtime"][:]]
            if len(stamps) != 1 or time_value(stamps[0]) - start != timedelta(seconds=plan["forecast_seconds"]):
                raise ValueError(f"forecast/{found[0].name} holds {stamps}, not the last step's state alone")
            if missing := [f for f in fields if f not in data.variables]:
                raise ValueError(f"forecast/{found[0].name} lacks {missing}")
    if plan.get("nca_interval_seconds"):
        validate_nca(forecast, plan, start)
    if plan.get("warm_fields"):
        validate_warm(forecast, plan, start)

    if plan.get("set_evidence"):
        validate_set(trial, plan)

    ugwp = plan.get("ugwp")
    if ugwp:
        # the init wrote the orographic statistics (every field of UGWP_ORO_FIELDS, one record, finite, not all
        # zero); every model run reads that file, and NCAR's ugwp_limb_tau.nc with the non-stationary drag
        oro = trial / "init" / ugwp["oro_file"]
        if not oro.is_file() or oro.is_symlink():
            raise ValueError(f"init/ did not write {ugwp['oro_file']}")
        with nc.Dataset(oro) as data:
            data.set_auto_maskandscale(False)
            missing = [f for f in ugwp["oro_fields"] if f not in data.variables]
            if missing:
                raise ValueError(f"init/{ugwp['oro_file']} lacks {missing}")
            if not data.variables["var2dls"][...].any() or not data.variables["var2dss"][...].any():
                raise ValueError(f"init/{ugwp['oro_file']} holds a zero standard deviation field")
        model_phases = [p for p in plan_phases(plan) if p not in INIT_CORE_PHASES + ("tables",)]
        for phase in model_phases:
            if (trial / phase / ugwp["oro_file"]).resolve() != oro.resolve():
                raise ValueError(f"{phase}/{ugwp['oro_file']} does not read init/{ugwp['oro_file']}")
            if ugwp.get("ngw_file") and (trial / phase / ugwp["ngw_file"]).resolve() != (
                    trial / "package" / ugwp["ngw_file"]).resolve():
                raise ValueError(f"{phase}/{ugwp['ngw_file']} does not read package/{ugwp['ngw_file']}")
        diag_files = files_at(forecast, ugwp["diag_template"]) if ugwp["diags"] else []
        if ugwp["diags"]:
            every = ugwp["diag_interval_seconds"]
            if offsets(diag_files, start) != [timedelta(seconds=s)
                                              for s in range(0, plan["forecast_seconds"] + 1, every)]:
                raise ValueError(f"forecast/ {[p.name for p in diag_files]} do not hold every {every} s")
            if plan.get("restart_run") and not files_at(trial / RESTART_PHASE, ugwp["diag_template"]):
                raise ValueError(f"{RESTART_PHASE}/ wrote no {ugwp['diag_template']}")
    elif any(path.name.startswith("diag_ugwp.") for phase in plan_phases(plan) for path in (trial / phase).iterdir()):
        raise ValueError("A case without the UGWP diagnostics wrote a diag_ugwp file")

    if plan.get("gocart"):
        validate_gocart(trial, plan, tuple(p for p in ("steps", "forecast") if p in plan_phases(plan)))
    elif (trial / "init" / GOCART_FILE).exists():
        raise ValueError(f"A case without GOCART_CASES has init/{GOCART_FILE}")

    soundings = plan.get("soundings")
    if soundings:
        # soundings_compute wrote one file per station at the start and every interval after it, to the end; the
        # forecast read the stations from its own copy of the locations file
        if (forecast / soundings["locations"]).is_symlink() or not (forecast / soundings["locations"]).is_file():
            raise ValueError(f"forecast/{soundings['locations']} is not a copied file")
        first = datetime.strptime(start_stamps[0], "%Y-%m-%d_%H:%M:%S")  # a real-data time: no year shift
        expected = sorted(f"{name}.{(first + timedelta(seconds=s)):%Y%m%d%H%M}.snd"
                          for s in range(0, plan["forecast_seconds"] + 1, soundings["interval_seconds"])
                          for name in soundings["stations"])
        found = sorted(path.name for path in forecast.glob("*.snd"))
        if found != expected:
            raise ValueError(f"forecast/ holds {len(found)} sounding files, expected {len(expected)}: "
                             f"{sorted(set(found) ^ set(expected))[:8]}")
        for name in found:
            if not (forecast / name).read_text().startswith("  SNPARM = PRES;HGHT;TMPC;DWPC;DRCT;SPED;\n"):
                raise ValueError(f"forecast/{name} is not a sounding")
    elif any(path.name.endswith(".snd") for phase in plan_phases(plan) if (plan["case"], phase) != ("RGTUTR", RESTART_PHASE) for path in (trial / phase).iterdir()):
        raise ValueError("A case without soundings wrote a .snd file")

    clock = plan.get("clock")
    if clock:
        # the forecast ended by config_stop_time, and the restart run took its start time from restart_timestamp
        for phase, run_duration, start_time in (("forecast", "none", None), (RESTART_PHASE, None, "file")):
            text = (trial / phase / "namelist.atmosphere").read_text()
            if (nml_value(text, "config_stop_time") != clock[phase]["stop_time"]
                    or (run_duration and nml_value(text, "config_run_duration") != run_duration)
                    or (start_time and nml_value(text, "config_start_time") != start_time)):
                raise ValueError(f"{phase}/namelist.atmosphere does not set the clock as planned")
        if (time_value(clock[RESTART_PHASE]["start_time"]) - start
                != timedelta(seconds=plan["restart_run"]["start_seconds"])):
            raise ValueError("The restart phase does not start at the forecast's last checkpoint")

    restart_run = plan.get("restart_run")
    restart_chain = None
    if restart_run:
        # The restart run: history and diagnostics every output interval after its start (none at the start), one
        # checkpoint and its restart_timestamp; every output descends from the forecast's checkpoint, then init.
        run = trial / RESTART_PHASE
        source = run / restart_run["input_restart"]
        if not source.is_symlink() or source.resolve() != (forecast / restart_run["input_restart"]).resolve():
            raise ValueError(f"{RESTART_PHASE}/ does not read forecast/{restart_run['input_restart']}")
        if offsets([source], start) != [checkpoint]:
            raise ValueError(f"{restart_run['input_restart']} is not the forecast's checkpoint")
        first, every = restart_run["start_seconds"], restart_run["output_interval_seconds"]
        expected = [timedelta(seconds=first + s) for s in range(every, restart_run["run_seconds"] + 1, every)]
        for template in (plan["history_template"], restart_run["diagnostics_template"]):
            found = files_at(run, template)
            if offsets(found, start) != expected or len(found) != len(expected):
                raise ValueError(f"{RESTART_PHASE}/ {[p.name for p in found]} do not hold every {every} s after "
                                 f"the restart")
        restarts = files_at(run, plan["restart_template"])
        again = timedelta(seconds=first + restart_run["restart_seconds"])
        marker = (run / plan["restart_timestamp_file"]).read_text().strip()
        if len(restarts) != 1 or offsets(restarts, start) != [again] or time_value(marker) - start != again:
            raise ValueError(f"Expected one restart at +{again} in {RESTART_PHASE}/, found "
                             f"{[p.name for p in restarts]}, {marker!r}")
        with nc.Dataset(source) as data:
            restart_chain = [data.getncattr("file_id")] + chain

    # Every float written by the double-precision build is 8 bytes (the single-precision build's 4 bytes: its
    # bisection and initdump streams are written in single precision too) and finite, and every model output names
    # the trial's own initial file as its parent.
    import numpy as np

    for phase in plan_phases(plan):
        allowed = {PARTITION_DIR} if plan.get("base_case") in PARTITION_DIR_CASES else set()
        if any(path.is_dir() and path.name not in allowed for path in (trial / phase).iterdir()):
            raise ValueError(f"{phase} holds a subdirectory; outputs must be flat")
        for path in sorted((trial / phase).glob("*.nc")):
            if path.is_symlink():
                continue
            with nc.Dataset(path) as data:
                data.set_auto_maskandscale(False)
                for name, variable in data.variables.items():
                    if variable.dtype.kind != "f":
                        continue
                    if variable.dtype.itemsize != FLOAT_BYTES:
                        raise ValueError(f"{phase}/{path.name} {name} is {variable.dtype}, not {FLAVOUR}")
                    if name == "tyear_mean" and "no year" in plan.get("set_evidence", ()):
                        continue  # 0 / 0 in MPAS: validate_set requires it
                    if variable.size and not np.isfinite(variable[...]).all():
                        raise ValueError(f"{phase}/{path.name} {name} holds NaN or infinity")
                parent = [line.strip() for line in data.getncattr("parent_id").split("\n")]
                expected_chain = restart_chain if phase == RESTART_PHASE else chain
                if phase not in INIT_CORE_PHASES and parent[:len(expected_chain)] != expected_chain:
                    raise ValueError(f"{phase}/{path.name} does not descend from {plan['init_file']}"
                                     + (" through the forecast's checkpoint" if phase == RESTART_PHASE else ""))


def continuity(trial):
    """Restart cases: the restart run's history against the forecast's (the run without the restart) at every time
    both wrote, and its checkpoint against the forecast's history at the checkpoint's time, as lines for
    continuity.txt. A difference is recorded, not an error: MPAS's restart need not continue the uninterrupted run bit
    for bit (its alarms start again at the checkpoint, RESTART_CASES)."""
    import netCDF4 as nc
    import nc_same
    import numpy as np

    plan = json.loads((trial / "plan.json").read_text())
    lines = []
    restart_files = {p.name: p for p in files_at(trial / RESTART_PHASE, plan["history_template"])}
    for path in files_at(trial / "forecast", plan["history_template"]):
        if path.name not in restart_files:
            continue
        differences = list(nc_same.compare(path, restart_files[path.name]))
        lines += [f"DIFF forecast/{path.name} vs {RESTART_PHASE}/{path.name}: {d}" for d in differences]
        # The global attributes always differ (the namelist options config_do_restart, config_start_time and
        # config_run_duration, and parent_id's extra file of the chain); the verdict is on the variables.
        variables = [d for d in differences if not d.startswith("global attributes")]
        with nc.Dataset(path) as data:
            total = len(data.variables)
        lines.append(f"{'SAME' if not variables else 'DIFFERENT'} forecast/{path.name} vs {RESTART_PHASE}/{path.name}: "
                     f"{len(variables)} of {total} variables differ")
    # The restart run's checkpoint against the forecast's history at the same time (RGR24's at 24:00), in the
    # variables both files hold: their raw values, type and shape.
    history_files = {p.name: p for p in files_at(trial / "forecast", plan["history_template"])}
    for path in files_at(trial / RESTART_PHASE, plan["restart_template"]):
        moment = re.fullmatch(r".*?([0-9]{4})-([0-9]{2})-([0-9]{2})_([0-9]{2})\.([0-9]{2})\.([0-9]{2}).*", path.name)
        if not moment:
            continue
        name = expand(plan["history_template"], datetime(*(int(x) for x in moment.groups())))
        if name not in history_files:
            continue
        with nc.Dataset(history_files[name]) as left, nc.Dataset(path) as right:
            for data in (left, right):
                data.set_auto_maskandscale(False)
                data.set_auto_chartostring(False)
            common = [v for v in left.variables if v in right.variables]
            differ = [v for v in common
                      if left[v].dtype != right[v].dtype or left[v].shape != right[v].shape
                      or np.asarray(left[v][...]).tobytes() != np.asarray(right[v][...]).tobytes()]
        lines += [f"DIFF forecast/{name} vs {RESTART_PHASE}/{path.name}: variable {v}" for v in differ]
        lines.append(f"{'SAME' if not differ else 'DIFFERENT'} forecast/{name} vs {RESTART_PHASE}/{path.name}: "
                     f"{len(differ)} of {len(common)} common variables differ")
    if not lines:
        raise ValueError("The restart run wrote no history or checkpoint at a time of the forecast's history")
    return lines


def check_job(cases):
    """A case of DISK_GIB has its job to itself: neither the disk nor the time of a runner holds a second one."""
    large = [case for case in cases if case in DISK_GIB]
    if large and len(cases) > 1:
        raise ValueError(f"{' '.join(large)}: one such case a job, got {' '.join(cases)}")


def parse_cases(value):
    cases = [x for x in re.split(r"[\s,]+", value.strip()) if x]
    if not cases or len(cases) != len(set(cases)) or set(cases) - CASES.keys():
        raise ValueError(f"Expected distinct case IDs from {', '.join(CASES)}, got {value!r}")
    check_job(cases)
    return cases


from spec import spec
RETAINED = {}
WRITTEN = frozenset(CASES)
GENERATED = spec.load(sys.modules[__name__])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    select = cli.add_subparsers(dest="mode", required=True)
    select.add_parser("inputs").add_argument("ids", nargs="+")
    select.add_parser("list").add_argument("cases")
    select.add_parser("swap").add_argument("cases")
    select.add_parser("disk", help="GiB of files beside the swap file; 0: not known, no check").add_argument("cases")
    select.add_parser("one-trial", help="the cases whose release needs a second one (ci/acceptance.py)").add_argument("cases")
    cut = select.add_parser("region")
    cut.add_argument("case")
    cut.add_argument("downloads", type=Path)
    cut.add_argument("out", type=Path)
    prep = select.add_parser("prepare")
    prep.add_argument("case", choices=CASES)
    prep.add_argument("downloads", type=Path)
    prep.add_argument("build", type=Path)
    prep.add_argument("trial", type=Path)
    select.add_parser("validate").add_argument("trial", type=Path)
    args = cli.parse_args()
    if args.mode == "inputs":
        print(" ".join(spec.input_id(sys.modules[__name__], x) for x in args.ids))
    elif args.mode == "list":
        print(" ".join(parse_cases(args.cases)))
    elif args.mode == "swap":
        print(max(SWAP_GIB.get(case, 0) for case in parse_cases(args.cases)))
    elif args.mode == "disk":
        print(max(DISK_GIB.get(case, 0) for case in parse_cases(args.cases)))
    elif args.mode == "one-trial":
        print(" ".join(case for case in parse_cases(args.cases) if case in ONE_TRIAL_CASES))
    elif args.mode == "region":
        region_facts(args.case, args.downloads, args.out)
    elif args.mode == "prepare":
        prepare(args.case, args.downloads, args.build, args.trial)
    else:
        validate(args.trial)
