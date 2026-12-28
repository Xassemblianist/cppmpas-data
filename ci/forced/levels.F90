! SPDX-License-Identifier: GPL-3.0-or-later
! MPAS 8.4.2's own interpolation between pressure levels (libdycore.a), without a model: levels OUT
!   P1  mpas_isobaric_diagnostics.F:1027-1110  interp_tofixed_pressure, which counts the matches of all columns of a block together
!   P2  mpas_isobaric_diagnostics.F:1113-1243  compute_slp, which gives up a whole block for one column
!   P3  module_ra_rrtmg_vinterp.F:20-176       vinterp_ozn, which counts as P1 does
! The first two are private: drivers.sh makes their names global in a copy of the object, the code stays the published one.
! OUT holds every call's input and output; CPPMPAS's tests/forced/test_forced_levels.cpp repeats the calls and compares the bits.
program levels
   use iso_c_binding, only : c_int
   use mpas_kind_types, only : RKIND, StrKIND
   use mpas_derived_types
   use mpas_dmpar
   use mpas_log
   use module_ra_rrtmg_vinterp, only : vinterp_ozn
   implicit none
   interface
      subroutine tofixed(ncol, nlev_in, nlev_out, pres_in, field_in, pres_out, field_out) &
         bind(C, name='__mpas_isobaric_diagnostics_MOD_interp_tofixed_pressure')
         import
         integer(c_int), intent(in) :: ncol, nlev_in, nlev_out
         real(RKIND), intent(in) :: pres_in(ncol, nlev_in), field_in(ncol, nlev_in), pres_out(ncol, nlev_out)
         real(RKIND), intent(out) :: field_out(ncol, nlev_out)
      end subroutine
      subroutine slp_of(ncol, nlev_in, nscalars, t, height, p, index_qv, scalars, slp) &
         bind(C, name='__mpas_isobaric_diagnostics_MOD_compute_slp')
         import
         integer(c_int), intent(in) :: ncol, nlev_in, nscalars, index_qv
         real(RKIND), intent(in) :: t(nlev_in, ncol), height(nlev_in + 1, ncol), p(nlev_in, ncol), scalars(nscalars, nlev_in, ncol)
         real(RKIND), intent(out) :: slp(ncol)
      end subroutine
   end interface
   integer, parameter :: N = 257, NL = 55, NO = 8
   character(len=StrKIND) :: out
   integer :: unit, seed_size
   type (domain_type), pointer :: domain

   call get_command_argument(1, out)
   call random_seed(size=seed_size)
   call random_seed(put=spread(48, 1, seed_size))
   allocate(domain); allocate(domain % core); allocate(domain % dminfo)       ! compute_slp writes to the log
   domain % core % coreName = 'levels'; domain % domainID = 0
   call mpas_dmpar_init(domain % dminfo)
   call mpas_log_init(domain % logInfo, domain)
   call mpas_log_open()
   open(newunit=unit, file=trim(out), access='stream', form='unformatted', status='replace')
   call isobaric()
   call sea_level()
   call ozone()
   write(unit) 0, 0, 0, 0
   close(unit)
   call mpas_dmpar_finalize(domain % dminfo)

contains

   ! the block of n columns in `parts` pieces: 1, 2, 4, or every column by itself
   pure integer function first(part, parts, total)
      integer, intent(in) :: part, parts, total
      first = int(int(part - 1, 8) * total / parts) + 1
   end function

   subroutine ordered(p, low, high)       ! pressures in hPa that rise with k from about low to high
      real(RKIND), intent(out) :: p(:, :)
      real(RKIND), intent(in) :: low, high
      real(RKIND) :: scale
      integer :: i, k
      call random_number(p)
      do i = 1, size(p, 1)
         do k = 2, size(p, 2)
            p(i, k) = p(i, k - 1) + p(i, k)
         end do
         scale = (high - low) / p(i, size(p, 2))
         p(i, :) = low + p(i, :) * scale
      end do
   end subroutine

   subroutine isobaric()
      integer, parameter :: PARTS(4) = [1, 2, 4, N]
      real(RKIND) :: p(N, NL), f(N, NL), po(N, NO), a(N, NO)
      integer :: kind, i, j, k, s, b, e
      do kind = 1, 5
         call ordered(p, 10._RKIND, 1000._RKIND)
         call random_number(f)
         do i = 1, N
            po(i, :) = real([50., 100., 200., 250., 500., 700., 850., 925.], RKIND)
         end do
         select case (kind)
         case (1)                         ! targets exactly on levels, the first and the last level too
            do i = 1, N
               do k = 1, NO
                  j = 1 + mod(i * 7 + k * 9, NL)
                  if (mod(i, 3) == 0) p(i, j) = po(i, k)
               end do
               do k = 2, NL               ! ordered again
                  p(i, k) = max(p(i, k), p(i, k - 1))
               end do
            end do
            p(5, 1) = po(5, 1); p(5, 2:) = max(p(5, 2:), p(5, 1))
            p(6, NL) = po(6, NO); p(6, :NL - 1) = min(p(6, :NL - 1), p(6, NL))
         case (2)                         ! equal levels; columns that start above or end below a target
            p(:, 20:22) = spread(p(:, 20), 2, 3)
            do i = 1, N, 5
               p(i, :) = 60 + p(i, :) * 0.8_RKIND
            end do
            p(3, 10:30) = po(3, 3)
         case (3)                         ! 256 columns that swing around every target, one that never meets one
            do i = 1, N
               do k = 1, NL
                  p(i, k) = merge(20._RKIND, 980._RKIND, mod(k + i, 2) == 0) + p(i, k) * 0.001_RKIND
               end do
            end do
            p(N / 2, :) = 1200
         case (4)                         ! the count is N at a level although column 200 has not met the target: column 100 met it twice
            p(100, 4) = 990; p(100, 5) = 11
            p(200, :) = 5 + 0.01_RKIND * p(200, :)
         case (5)                         ! the count goes past N without being N
            do i = 1, 40
               p(i, 30) = 995; p(i, 31) = 12
            end do
            p(250, :) = 5 + 0.01_RKIND * p(250, :)
         end select
         do s = 1, 4
            do j = 1, PARTS(s)
               b = first(j, PARTS(s), N); e = first(j + 1, PARTS(s), N) - 1
               call tofixed(e - b + 1, NL, NO, p(b:e, :), f(b:e, :), po(b:e, :), a(b:e, :))
               write(unit) 1, e - b + 1, NL, NO, p(b:e, :), f(b:e, :), po(b:e, :), a(b:e, :)
            end do
         end do
      end do
   end subroutine

   subroutine sea_level()
      integer, parameter :: PARTS(3) = [1, 2, 4], BAD(4) = [1, 100, 200, N]
      real(RKIND) :: p(NL, N), t(NL, N), h(NL + 1, N), q(2, NL, N), slp(N), r(N)
      integer :: kind, place, i, j, k, s, b, e
      do kind = 1, 5
         do place = 1, 4
            call random_number(r); call random_number(q)
            q = q * 0.01_RKIND
            do i = 1, N
               do k = 1, NL + 1
                  h(k, i) = 100 * r(i) + 30000 * (real(k - 1, RKIND) / NL)**2
               end do
               do k = 1, NL
                  t(k, i) = 270 + 40 * r(i) - 0.0065_RKIND * min(h(k, i), 11000._RKIND)
                  p(k, i) = (960 + 60 * r(i)) * exp(-0.5_RKIND * (h(k, i) + h(k + 1, i)) / 8000)
               end do
            end do
            j = BAD(place)
            select case (kind)
            case (2); p(:, j) = 900 - [(real(k, RKIND), k = 1, NL)]                               ! never 100 hPa lower
            case (3); p(:, j) = 900 - [(real(k, RKIND), k = 1, NL)]; p(NL, j) = 700               ! only on the last level: klo == khi
            case (4); p(:, j) = 900 - [(real(k, RKIND), k = 1, NL)]; p(NL - 1:, j) = [700, 690]   ! one level lower: allowed
            case (5); p(2:, j) = 0.5_RKIND * p(2:, j)                                             ! on the second level: klo = 1
            end select
            do s = 1, 3
               do k = 1, PARTS(s)
                  b = first(k, PARTS(s), N); e = first(k + 1, PARTS(s), N) - 1
                  slp = -999
                  call slp_of(e - b + 1, NL, 2, t(:, b:e), h(:, b:e), p(:, b:e), 2, q(:, :, b:e), slp(b:e))
                  write(unit) 2, e - b + 1, NL, 2, t(:, b:e), h(:, b:e), p(:, b:e), q(:, :, b:e), slp(b:e)
               end do
            end do
         end do
      end do
   end subroutine

   ! the port has the one-column form; a call with many columns is the same only where the pressures are in order, so the others go one by one
   subroutine ozone()
      integer, parameter :: MANY = 2000, NZ = 59
      real(RKIND) :: p(MANY, NL), table(NZ), oz(MANY, NZ), a(MANY, NL)
      integer :: kind, i, k, each, b, e
      integer, parameter :: ROWS(3) = [1, N, MANY]
      do kind = 1, 5
         call ordered(p, 0.1_RKIND, 1010._RKIND)
         call random_number(oz)
         table = [(0.3_RKIND * 1.147_RKIND**(k - 1), k = 1, NZ)]
         select case (kind)
         case (2); p(:, 20:22) = spread(p(:, 20), 2, 3); table(30) = table(29)
         case (3)
            do i = 1, MANY
               k = 1 + mod(i, NL - 1)
               p(i, k) = table(1 + mod(i * 7, NZ))
               p(i, k:) = max(p(i, k:), p(i, k)); p(i, :k) = min(p(i, :k), p(i, k))
            end do
            p(11, :) = table(NZ); p(12, :) = table(1)
         case (4); p(::7, 30:31) = p(::7, 31:30:-1); p(::7, 5) = p(::7, 9)
         case (5); table = table(NZ:1:-1)
         end select
         p = p(:, NL:1:-1)
         do each = 1, merge(3, 1, kind <= 3)
            do b = 1, MANY, ROWS(each)
               e = min(b + ROWS(each) - 1, MANY)
               call vinterp_ozn(1, e - b + 1, e - b + 1, NL, p(b:e, :), table, NZ, oz(b:e, :), a(b:e, :))
               write(unit) 3, e - b + 1, NL, NZ, p(b:e, :), table, oz(b:e, :), a(b:e, :)
            end do
         end do
      end do
   end subroutine
end program levels
