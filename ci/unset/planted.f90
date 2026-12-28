! SPDX-License-Identifier: GPL-3.0-or-later
! A read of memory that was never set, on purpose: ci/unset/run.py must find it, or its other answers are worth nothing.
program planted
  implicit none
  real(8), allocatable :: used(:), field(:)
  integer :: n
  character(8) :: arg
  call get_command_argument(1, arg)
  read (arg, *) n
  allocate (used(n)); used = 3.25d0
  print '(z16.16)', used(n/2)
  deallocate (used)
  allocate (field(n)); field(1) = 1.d0
  if (field(n/2) > 1.d0) print '(a)', 'large'   ! line 14: a branch on the element that was not set
  open (10, file='planted.bin', access='stream', form='unformatted', status='replace')
  write (10) field(n/2); flush (10)              ! line 16: and an output of it
  print '(z16.16)', field(n/2)
end program
