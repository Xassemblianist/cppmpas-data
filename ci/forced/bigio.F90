! SPDX-License-Identifier: GPL-3.0-or-later
! Large fields through MPAS 8.4.2's own I/O objects (libframework.a: mpas_io.F; libsmiolf.a, libsmiol.a), as its streams use them:
! MPAS_io_def_var, MPAS_io_set_var_indices, MPAS_io_put_var / MPAS_io_get_var. No mesh and no model; the values are pattern.h's.
!   bigio write|read FILE u|zb EDGES IOTASKS STRIDE ORDER
!   bigio read FILE u|zb EDGES IOTASKS STRIDE ORDER indexToEdgeID     a file of CPPMPAS, whose integers have that name
!   bigio write|read FILE buffers|records 0 IOTASKS STRIDE ORDER
! u: (nVertLevels, nEdges, Time), zb: (nVertLevelsP1, TWO, nEdges), 55 levels, each followed by the integers `after`(nEdges).
! buffers: fields at and around SMIOL's buffer of 128 MiB. records: 140 records of 64 MiB.
! ORDER: round (element g belongs to rank mod(g-1, ranks), each rank's from the last to the first) or block (equal ranges).
! read exits with status 1 if a value is not the pattern's.
program bigio
   use iso_c_binding
   use mpi
   use mpas_kind_types, only : RKIND, StrKIND, I8KIND
   use mpas_derived_types
   use mpas_dmpar
   use mpas_log
   use mpas_io
   implicit none
   interface
      subroutine forced_fill(ids, n, base, inner, width, a) bind(c)
         import
         integer(c_int), intent(in) :: ids(*)
         integer(c_int64_t), value :: n, base, inner
         integer(c_int), value :: width
         type(c_ptr), value :: a
      end subroutine
      integer(c_int64_t) function forced_check(ids, n, base, inner, width, a, first) bind(c)
         import
         integer(c_int), intent(in) :: ids(*)
         integer(c_int64_t), value :: n, base, inner
         integer(c_int), value :: width
         type(c_ptr), value :: a
         integer(c_int64_t), intent(out) :: first
      end function
   end interface
   integer, parameter :: LEVELS = 55, WIDTH = storage_size(1.0_RKIND) / 8, WIDE = 512 / WIDTH
   type (domain_type), pointer :: domain
   type (MPAS_IO_Handle_type) :: file
   character(len=StrKIND) :: mode, path, field, order, behind
   integer :: edges, iotasks, stride, ierr, me, ranks, rec
   integer(I8KIND) :: wrong, all_wrong
   logical :: writing
   real(c_double) :: t0

   call text(1, mode); call text(2, path); call text(3, field); call number(4, edges)
   call number(5, iotasks); call number(6, stride); call text(7, order)
   behind = 'after'
   if (command_argument_count() > 7) call text(8, behind)
   writing = mode == 'write'
   allocate(domain); allocate(domain % core); allocate(domain % dminfo); allocate(domain % ioContext)
   domain % core % coreName = 'bigio'
   domain % domainID = 0
   call mpas_dmpar_init(domain % dminfo)
   call mpas_log_init(domain % logInfo, domain)
   domain % ioContext % dminfo => domain % dminfo
   me = domain % dminfo % my_proc_id; ranks = domain % dminfo % nprocs
   if (iotasks == 0) iotasks = ranks / stride         ! as mpas_framework.F:131-133 for config_pio_num_iotasks = 0
   call MPAS_io_init(domain % ioContext, iotasks, stride, ierr=ierr); call ok('MPAS_io_init')
   t0 = MPI_Wtime()
   wrong = 0
   if (writing) then
      file = MPAS_io_open(trim(path), MPAS_IO_WRITE, MPAS_IO_PNETCDF5, domain % ioContext, clobber_file=.true., truncate_file=.true., ierr=ierr)
   else
      file = MPAS_io_open(trim(path), MPAS_IO_READ, MPAS_IO_PNETCDF5, domain % ioContext, ierr=ierr)
   end if
   call ok('MPAS_io_open')
   select case (field)
   case ('u')
      call define([character(StrKIND) :: 'nVertLevels', 'nEdges', 'Time'], [LEVELS, edges, MPAS_IO_UNLIMITED_DIM], 'u', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nEdges'], [edges], trim(behind), MPAS_IO_INT)
      call begin()
      call real_field('u', LEVELS, 0, edges, 0_I8KIND)
      call integers(edges)
   case ('zb')
      call define([character(StrKIND) :: 'nVertLevelsP1', 'TWO', 'nEdges'], [LEVELS + 1, 2, edges], 'zb', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nEdges'], [edges], trim(behind), MPAS_IO_INT)
      call begin()
      call real_field('zb', LEVELS + 1, 2, edges, 0_I8KIND)
      call integers(edges)
   case ('buffers')          ! 512 bytes an element: 262144 elements are the buffer, one more goes round it
      call define([character(StrKIND) :: 'nWide', 'nExact'], [WIDE, 262144], 'b1', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nWide', 'nSmall'], [WIDE, 100000], 'b2', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nWide', 'nSmall'], [WIDE, 100000], 'b3', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nWide', 'nSmall'], [WIDE, 100000], 'b4', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nWide', 'nAbove'], [WIDE, 262145], 'b5', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nWide', 'nSmall'], [WIDE, 100000], 'b6', MPAS_IO_REAL)
      call begin()
      call real_field('b2', WIDE, 0, 100000, base_of(2))
      call real_field('b1', WIDE, 0, 262144, base_of(1))
      call real_field('b3', WIDE, 0, 100000, base_of(3))
      call real_field('b4', WIDE, 0, 100000, base_of(4))
      call real_field('b5', WIDE, 0, 262145, base_of(5))
      call real_field('b6', WIDE, 0, 100000, base_of(6))
   case ('records')
      call define([character(StrKIND) :: 'nWide', 'nCells', 'Time'], [WIDE, 131072, MPAS_IO_UNLIMITED_DIM], 'r1', MPAS_IO_REAL)
      call define([character(StrKIND) :: 'nWide', 'nFew', 'Time'], [WIDE, 1000, MPAS_IO_UNLIMITED_DIM], 'r2', MPAS_IO_REAL)
      call begin()
      do rec = 1, 140
         call MPAS_io_set_frame(file, rec, ierr); call ok('MPAS_io_set_frame')
         call real_field('r1', WIDE, 0, 131072, base_of(1) + int(rec - 1, I8KIND) * 131072)
         call real_field('r2', WIDE, 0, 1000, base_of(2) + int(rec - 1, I8KIND) * 1000)
      end do
   case default
      stop 2
   end select
   call MPAS_io_close(file, ierr); call ok('MPAS_io_close')
   call MPI_Allreduce(wrong, all_wrong, 1, MPI_INTEGER8, MPI_SUM, MPI_COMM_WORLD, ierr)
   if (me == 0) write(*, '(5a,i0,a,i0,a,i0,a,i0,a,f0.1,a)') 'bigio ', trim(mode), ' ', trim(field), ': ', edges, ' edges, ', ranks, &
      ' ranks, ', iotasks, ' I/O tasks: ', all_wrong, ' wrong, ', MPI_Wtime() - t0, ' s'
   call MPI_Finalize(ierr)
   if (all_wrong > 0) stop 1

contains

   subroutine text(i, s)
      integer, intent(in) :: i
      character(len=*), intent(out) :: s
      call get_command_argument(i, s)
      if (s == '') stop 2
   end subroutine
   subroutine number(i, n)
      integer, intent(in) :: i
      integer, intent(out) :: n
      character(len=32) :: s
      call get_command_argument(i, s)
      read(s, *) n
   end subroutine
   integer(I8KIND) function base_of(i)
      integer, intent(in) :: i
      base_of = int(i, I8KIND) * 2_I8KIND**36
   end function
   subroutine ok(what)
      character(len=*), intent(in) :: what
      integer :: e
      if (ierr == MPAS_IO_NOERR) return
      write(*, '(3a,i0,a,i0)') 'bigio: ', what, ' failed on rank ', me, ' with ', ierr
      call MPI_Abort(MPI_COMM_WORLD, 3, e)
   end subroutine
   subroutine define(names, sizes, name, kind)
      character(len=StrKIND), intent(in) :: names(:)
      integer, intent(in) :: sizes(:), kind
      character(len=*), intent(in) :: name
      character(len=StrKIND), pointer :: got(:)
      integer, pointer :: lengths(:)
      integer :: i, ftype, nd
      if (writing) then
         do i = 1, size(names)
            call MPAS_io_def_dim(file, trim(names(i)), sizes(i), ierr); call ok('MPAS_io_def_dim')
         end do
         call MPAS_io_def_var(file, name, kind, names, ierr=ierr); call ok('MPAS_io_def_var')
      else
         call MPAS_io_inq_var(file, name, ftype, nd, got, lengths, ierr); call ok('MPAS_io_inq_var')
         if (nd /= size(names)) stop 4
      end if
   end subroutine
   subroutine begin()
      call MPAS_io_set_frame(file, 1, ierr); call ok('MPAS_io_set_frame')
   end subroutine
   ! the global IDs of this rank's elements
   subroutine mine(n, ids)
      integer, intent(in) :: n
      integer, allocatable, intent(out) :: ids(:)
      integer :: i, first, last
      if (order == 'round') then
         last = me + 1 + ranks * ((n - me - 1) / ranks)
         ids = [(last - ranks * (i - 1), i = 1, (last - me - 1) / ranks + 1)]
      else
         first = int(int(n, I8KIND) * me / ranks) + 1
         last = int(int(n, I8KIND) * (me + 1) / ranks)
         ids = [(i, i = first, last)]
      end if
   end subroutine
   subroutine real_field(name, inner, second, n, base)
      character(len=*), intent(in) :: name
      integer, intent(in) :: inner, second, n       ! second: 0, or the middle dimension of a field of three
      integer(I8KIND), intent(in) :: base
      integer, allocatable :: ids(:)
      real(RKIND), allocatable, target :: a2(:, :), a3(:, :, :)
      integer(I8KIND) :: first, bad, values, m
      integer :: e
      call mine(n, ids)
      m = size(ids)
      values = int(inner, I8KIND) * max(second, 1)
      call MPAS_io_set_var_indices(file, name, ids, ierr); call ok('MPAS_io_set_var_indices')
      if (second == 0) then
         allocate(a2(inner, m))
         if (writing) then
            call forced_fill(ids, m, base, values, WIDTH, c_loc(a2))
            call MPAS_io_put_var(file, name, a2, ierr); call ok('MPAS_io_put_var '//name)
            return
         end if
         a2 = -7
         call MPAS_io_get_var(file, name, a2, ierr); call ok('MPAS_io_get_var '//name)
         bad = forced_check(ids, m, base, values, WIDTH, c_loc(a2), first)
      else
         allocate(a3(inner, second, m))
         if (writing) then
            call forced_fill(ids, m, base, values, WIDTH, c_loc(a3))
            call MPAS_io_put_var(file, name, a3, ierr); call ok('MPAS_io_put_var '//name)
            return
         end if
         a3 = -7
         call MPAS_io_get_var(file, name, a3, ierr); call ok('MPAS_io_get_var '//name)
         bad = forced_check(ids, m, base, values, WIDTH, c_loc(a3), first)
      end if
      if (bad > 0) then
         e = ids(first / values + 1)
         write(*, '(3a,i0,a,i0,a,i0,a,i0,a)') 'bigio: ', name, ': rank ', me, ' has ', bad, ' wrong values, the first at element ', e, &
            ' value ', mod(first, values), ' (from 0)'
      end if
      wrong = wrong + bad
   end subroutine
   subroutine integers(n)
      integer, intent(in) :: n
      integer, allocatable :: ids(:), a(:)
      call mine(n, ids)
      call MPAS_io_set_var_indices(file, trim(behind), ids, ierr); call ok('MPAS_io_set_var_indices')
      if (writing) then
         call MPAS_io_put_var(file, trim(behind), ids, ierr); call ok('MPAS_io_put_var after')
      else
         allocate(a(size(ids)))
         a = -7
         call MPAS_io_get_var(file, trim(behind), a, ierr); call ok('MPAS_io_get_var after')
         wrong = wrong + count(a /= ids)
      end if
   end subroutine
end program bigio
