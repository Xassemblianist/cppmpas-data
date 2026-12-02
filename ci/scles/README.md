# SCLES and SCTKE: MPAS's LES dissipation models on the supercell

SCLES and SCTKE are SC (NCAR's supercell package: the doubly periodic supercell mesh, 40 levels, Kessler
microphysics, `config_physics_suite = 'none'`, dt 3 s, `config_horiz_mixing = '2d_fixed'`, `config_mix_full =
false`) with one of the LES models of `src/core_atmosphere/dynamics/mpas_atm_dissipation_models.F` in
`namelist.atmosphere` (`ci/cases.py` `LES_CASES`; each option on a new line after `config_horiz_mixing`):

- SCLES: `config_les_model = '3d_smagorinsky'`. Every other LES option keeps its Registry default
  (`config_les_surface = 'none'`, `config_mix_scalars = false`, `config_smagorinsky_coef = 0.125`).
- SCTKE: `config_les_model = 'prognostic_1.5_order'`, `config_les_surface = 'specified'`,
  `config_surface_heat_flux = 0.1`, `config_surface_moisture_flux = 0.0001`, `config_surface_drag_coefficient =
  0.0013` and `config_mix_scalars = true`.

With a model other than `'none'` the `les` package (Registry.xml:485-487) adds the scalar `tke` (array group
`turbulence`, after `qv`, `qc`, `qr`) to the model runs' `scalars`; the init file of case 5 holds `tke`, zero
everywhere, so both cases start from SC's initial file. `atm_compute_dyn_tend` then takes the eddy viscosities from
`calculate_n2` and `les_models` instead of the `2d_fixed` values (`mpas_atm_time_integration.F:6344-6388`), and the
dissipation routines add the LES vertical fluxes (`u_dissipation_3d`, `w_dissipation_3d`,
`scalar_dissipation_3d_les`). The 2nd-order vertical mixing of the perturbation (`config_v_*_eddy_visc2 = 500`,
`config_mix_full = false`) stays on, and the 4th-order horizontal filter is on with
`config_visc4_2dsmag * config_len_disp**3`.

The phases are SC's: init, steps 0-10 (the bisection stream with every scalar, `tke` included) and the forecast of
two history intervals (output.nc at 00:30 and 01:00) with the checkpoint `restart.0000-01-01_00.30.03.nc` one step
after the midpoint, which holds `tke` (the `scalars` of the restart stream). The inputs are SC's.
