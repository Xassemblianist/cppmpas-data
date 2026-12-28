! SPDX-License-Identifier: GPL-3.0-or-later
! MPAS 8.4.2's own object of atm_advance_scalars_work (mpas_atm_time_integration.F:4671-4939), called by advance.c
! with edges whose fluxes lie above element 2^31 and 2^32 of its array.
subroutine forced_dims(nscalars) bind(c)
   use iso_c_binding
   use mpas_atm_dimensions, only : mpas_atm_set_dims
   use atm_time_integration, only : config_apply_lbcs
   integer(c_int), value :: nscalars
   call mpas_atm_set_dims(55, 7, 14, nscalars)
   config_apply_lbcs = .false.
end subroutine

subroutine forced_advance(ncells, nedges, nscalars, rk_step, dt, e1, e2, c1, c2, old, new, rho1, rho2, uh, ww, dv, coe, eoc, neoc, sgn, &
                          invarea, tend, fnm, fnp, rdnw, maskc, maske, nadv, advcells, coef, coef3, flux) bind(c)
   use iso_c_binding
   use mpas_kind_types, only : RKIND
   use atm_time_integration, only : atm_advance_scalars_work
   integer(c_int), value :: ncells, nedges, nscalars, rk_step, e1, e2, c1, c2
   real(RKIND), value :: dt
   type(c_ptr), value :: old, new, rho1, rho2, uh, ww, dv, coe, eoc, neoc, sgn, invarea, tend, fnm, fnp, rdnw, maskc, maske, nadv, advcells, &
      coef, coef3, flux
   real(RKIND), pointer, dimension(:,:,:) :: p_old, p_new, p_tend, p_flux
   real(RKIND), pointer, dimension(:,:) :: p_rho1, p_rho2, p_uh, p_ww, p_sgn, p_coef, p_coef3
   real(RKIND), pointer, dimension(:) :: p_dv, p_inv, p_fnm, p_fnp, p_rdnw
   integer, pointer, dimension(:,:) :: p_coe, p_eoc, p_adv
   integer, pointer, dimension(:) :: p_neoc, p_maskc, p_maske, p_nadv
   call c_f_pointer(old, p_old, [nscalars, 55, ncells + 1]);  call c_f_pointer(new, p_new, [nscalars, 55, ncells + 1])
   call c_f_pointer(tend, p_tend, [nscalars, 55, ncells + 1]); call c_f_pointer(flux, p_flux, [nscalars, 55, nedges + 1])
   call c_f_pointer(rho1, p_rho1, [55, ncells + 1]); call c_f_pointer(rho2, p_rho2, [55, ncells + 1])
   call c_f_pointer(uh, p_uh, [55, nedges + 1]); call c_f_pointer(ww, p_ww, [56, ncells + 1])
   call c_f_pointer(sgn, p_sgn, [7, ncells + 1]); call c_f_pointer(eoc, p_eoc, [7, ncells + 1])
   call c_f_pointer(coef, p_coef, [15, nedges + 1]); call c_f_pointer(coef3, p_coef3, [15, nedges + 1])
   call c_f_pointer(advcells, p_adv, [15, nedges + 1]); call c_f_pointer(coe, p_coe, [2, nedges + 1])
   call c_f_pointer(dv, p_dv, [nedges + 1]); call c_f_pointer(maske, p_maske, [nedges + 1]); call c_f_pointer(nadv, p_nadv, [nedges + 1])
   call c_f_pointer(invarea, p_inv, [ncells + 1]); call c_f_pointer(neoc, p_neoc, [ncells + 1]); call c_f_pointer(maskc, p_maskc, [ncells + 1])
   call c_f_pointer(fnm, p_fnm, [55]); call c_f_pointer(fnp, p_fnp, [55]); call c_f_pointer(rdnw, p_rdnw, [55])
   call atm_advance_scalars_work(ncells, nscalars, dt, e1, e2, c1, c2, 0.25_RKIND, p_old, p_new, p_rho1, p_rho2, p_uh, p_ww, p_dv, p_coe, p_eoc, &
      p_neoc, p_sgn, p_inv, p_tend, p_fnm, p_fnp, p_rdnw, p_maskc, p_maske, p_nadv, p_adv, p_coef, p_coef3, nedges, p_flux, rk_step, 2, .true.)
end subroutine
