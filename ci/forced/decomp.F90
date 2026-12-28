! SPDX-License-Identifier: GPL-3.0-or-later
! MPAS 8.4.2's own decomposition (libframework.a), without a model:
!   decomp lists OUT              mpas_block_decomp_all_edges_in_block and _partitioned_edge_list with IDs that all fall into one bucket of
!                                 mpas_hash.F's table of 27183 (deeper than any bucket of a 12-km mesh)
!   decomp mesh FILE PREFIX OUT   mpas_bootstrapping.F:165-283 on a mesh file: the block of every rank with its halos, written to OUT.<rank>
! CPPMPAS's tests/forced/test_forced_decomp.cpp makes the same lists and compares them entry by entry, order included.
program decomp
   use iso_c_binding
   use mpi
   use mpas_kind_types, only : StrKIND, I8KIND
   use mpas_derived_types
   use mpas_dmpar
   use mpas_log
   use mpas_io
   use mpas_block_decomp
   use mpas_block_creator
   use mpas_bootstrapping
   use mpas_timer, only : mpas_timer_init
   implicit none
   character(len=StrKIND) :: mode, path, prefix, out, name
   integer :: ierr, unit
   real(c_double) :: t0

   call get_command_argument(1, mode)
   if (mode == 'lists') then
      call get_command_argument(2, out)
      call lists()
   else
      call get_command_argument(2, path); call get_command_argument(3, prefix); call get_command_argument(4, out)
      call mesh()
   end if

contains

   ! cells of six edges; edge IDs 1 + 27183 k in an order that repeats, the cells' IDs in one bucket too
   subroutine lists()
      integer, parameter :: BUCKET = 27183, DEPTHS(3) = [453, 1024, 5000]
      integer :: deep, n, i, j, ne, start, pass
      integer, allocatable :: count(:), on(:, :), cells(:), conn(:, :)
      integer, pointer :: list(:)
      open(newunit=unit, file=trim(out), access='stream', form='unformatted', status='replace')
      do pass = 1, 3
         deep = DEPTHS(pass)
         n = deep / 2
         allocate(count(n), on(6, n), cells(n))
         do i = 1, n
            count(i) = 6 - merge(1, 0, mod(i, 7) == 0)
            cells(i) = 5 + BUCKET * (i - 1)
            do j = 1, 6
               on(j, i) = 1 + BUCKET * mod((i - 1) * 2 + j * j * 37, deep)
            end do
         end do
         call mpas_block_decomp_all_edges_in_block(6, n, count, on, ne, list)
         write(unit) ne, list
         allocate(conn(2, ne))
         do i = 1, ne           ! owned, not owned but in the same bucket, and a zero first
            conn(1, i) = merge(0, 5 + BUCKET * mod(i * 11, 2 * n), mod(i, 5) == 0)
            conn(2, i) = 5 + BUCKET * mod(i * 7, 2 * n)
         end do
         call mpas_block_decomp_partitioned_edge_list(n, cells, 2, ne, conn, list, start)
         write(unit) start, list
         write(*, '(3(a,i0))') 'decomp lists: depth ', deep, ': ', ne, ' entries, the first ghost at ', start
         deallocate(count, on, cells, conn, list)
      end do
      close(unit)
   end subroutine

   subroutine mesh()
      type (domain_type), pointer :: domain
      type (MPAS_IO_Handle_type) :: file
      type (block_type), pointer :: reading
      type (graph) :: part
      type (field1dInteger), pointer :: idC, idE, idV, nOn, nC, nE, nV, bC, bE, bV, bN
      type (field2dInteger), pointer :: cc, ec, vc, ce, cv, bcc, bvc, bec, bce, bcv
      type (field1dReal), pointer :: x, y, z
      integer, dimension(:), pointer :: cells, block_id, block_start, block_count
      integer, parameter :: HALOS = 2                   ! config_num_halos
      integer :: n(3), maxEdges, degree, first(3), last(3), k
      integer, target :: zero = 0
      integer, pointer :: number_of_blocks
      logical, pointer :: explicit
      character(len=StrKIND), pointer :: blocks, procs
      integer(I8KIND) :: most, all_most

      allocate(domain); allocate(domain % core); allocate(domain % dminfo); allocate(domain % ioContext)
      domain % core % coreName = 'decomp'; domain % domainID = 0
      call mpas_dmpar_init(domain % dminfo)
      call mpas_log_init(domain % logInfo, domain)
      call mpas_log_open(err=ierr)
      call mpas_timer_init(domain)
      domain % ioContext % dminfo => domain % dminfo
      call MPAS_io_init(domain % ioContext, 1, domain % dminfo % nprocs)
      allocate(number_of_blocks, explicit, blocks, procs)
      number_of_blocks = zero; explicit = .false.; blocks = prefix; procs = 'none'
      t0 = MPI_Wtime()
      file = MPAS_io_open(trim(path), MPAS_IO_READ, MPAS_IO_PNETCDF5, domain % ioContext, ierr=ierr)
      if (ierr /= MPAS_IO_NOERR) call MPI_Abort(MPI_COMM_WORLD, 3, ierr)
      call mpas_io_inq_dim(file, 'nCells', n(1), ierr); call mpas_io_inq_dim(file, 'nEdges', n(2), ierr)
      call mpas_io_inq_dim(file, 'nVertices', n(3), ierr); call mpas_io_inq_dim(file, 'maxEdges', maxEdges, ierr)
      call mpas_io_inq_dim(file, 'vertexDegree', degree, ierr)
      do k = 1, 3
         call mpas_dmpar_get_index_range(domain % dminfo, 1, n(k), first(k), last(k))
      end do
      allocate(reading)
      reading % domain => domain; reading % blockID = domain % dminfo % my_proc_id; reading % localBlockID = 0
      call mpas_io_setup_cell_block_fields(file, last(1) - first(1) + 1, first(1), reading, maxEdges, idC, x, y, z, nOn, cc, ec, vc, HALOS)
      call mpas_io_setup_edge_block_fields(file, last(2) - first(2) + 1, first(2), reading, idE, x, y, z, ce, HALOS)
      call mpas_io_setup_vertex_block_fields(file, last(3) - first(3) + 1, first(3), reading, degree, idV, x, y, z, cv, HALOS)
      part % nVertices = last(1) - first(1) + 1; part % nVerticesTotal = n(1); part % maxDegree = maxEdges; part % ghostStart = n(3) + 1
      allocate(part % vertexID(part % nVertices), part % nAdjacent(part % nVertices), part % adjacencyList(maxEdges, part % nVertices))
      part % vertexID = idC % array; part % nAdjacent = nOn % array; part % adjacencyList = cc % array
      call mpas_block_decomp_cells_for_proc(domain % dminfo, part, cells, block_id, block_start, block_count, number_of_blocks, explicit, &
                                            blocks, procs)
      call mpas_block_creator_setup_blocks_and_0halo_cells(HALOS, domain, bC, cells, block_id, block_start, block_count)
      call mpas_block_creator_build_0halo_cell_fields(HALOS, idC, nOn, cc, vc, ec, bC, bN, bcc, bvc, bec)
      call mpas_block_creator_build_0_and_1halo_edge_fields(HALOS, idE, ce, bC, bN, bec, bE, bce, nE)
      call mpas_block_creator_build_0_and_1halo_edge_fields(HALOS, idV, cv, bC, bN, bvc, bV, bcv, nV)
      call mpas_block_creator_build_cell_halos(HALOS, bC, bN, bcc, bvc, bec, nC)
      call mpas_block_creator_build_edge_halos(HALOS, bC, bN, nC, bec, bE, bce, nE)
      call mpas_block_creator_build_edge_halos(HALOS, bC, bN, nC, bvc, bV, bcv, nV)
      write(name, '(2a,i0)') trim(out), '.', domain % dminfo % my_proc_id
      open(newunit=unit, file=trim(name), access='stream', form='unformatted', status='replace')
      call put(bC, nC, HALOS + 1); call put(bE, nE, HALOS + 2); call put(bV, nV, HALOS + 2)
      close(unit)
      ! the largest message of the halo exchanges: all layers of a neighbour together, in entries (mpas_halo.F multiplies them by the
      ! values of a group: 495 or 605 a cell)
      most = max(entries(bC % sendList), entries(bC % recvList))
      call MPI_Allreduce(most, all_most, 1, MPI_INTEGER8, MPI_MAX, MPI_COMM_WORLD, ierr)
      if (domain % dminfo % my_proc_id == 0) write(*, '(4(a,i0),a,f0.1,a)') 'decomp mesh: ', n(1), ' cells, ', n(2), ' edges, ', &
         domain % dminfo % nprocs, ' ranks; the largest list of cells between two ranks: ', all_most, '; ', MPI_Wtime() - t0, ' s'
      call MPI_Finalize(ierr)
   end subroutine

   subroutine put(ids, solve, layers)
      type (field1dInteger), pointer :: ids, solve
      integer, intent(in) :: layers
      write(unit) layers, solve % array(1:layers), size(ids % array), ids % array
   end subroutine

   integer(I8KIND) function entries(list) result(most)
      type (mpas_multihalo_exchange_list), pointer :: list
      type (mpas_exchange_list), pointer :: one
      integer(I8KIND), allocatable :: total(:)
      integer :: k, ranks, e
      call MPI_Comm_size(MPI_COMM_WORLD, ranks, e)
      allocate(total(0:ranks - 1)); total = 0
      do k = 1, size(list % halos)
         one => list % halos(k) % exchList
         do while (associated(one))
            total(one % endPointID) = total(one % endPointID) + one % nList
            one => one % next
         end do
      end do
      most = maxval(total)
   end function
end program decomp
