# RGPOC, RGPOT, RGPOR: the physics pools' other fields in output streams

MPAS's default streams leave out many fields of `diag_physics` (radiation fluxes, `exch_h`, `rre_*`, `taod*`, CAM's `m_hybi`, `m_ps`,
absorptivities) and the var_array `aerosols`. RGSTR (`ci/rgstr`) writes them where they hold 0. Here `streams.atmosphere` writes them in

- RGPOC: RGCAM's namelist (`cam_lw`, `cam_sw`), a cold start only (CAM's absorptivity alarm needs a restart at 12:00);
- RGPOT: RGCPTHA's (`convection_permitting` with the aerosol-aware Thompson scheme);
- RGPOR: RGRE's (`config_microp_re` with `mesoscale_reference`).

`streams`: a cold start of 24 steps, the fields every fourth step in one file, all of `diag_physics` at the end, history, diagnostics and restart every
12 steps. `restart` (RGPOT, RGPOR): 24 steps from the checkpoint of step 12.
