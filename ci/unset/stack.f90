! SPDX-License-Identifier: GPL-3.0-or-later
! What an unset variable of a called routine (not inlined) on the stack and an unset block of the heap hold (control of dirty.c)
program stack
    implicit none
    integer(8), allocatable :: heap(:)
    integer(8) :: seen
    allocate (heap(1000))
    call look(seen)
    print '(z16.16,1x,z16.16)', seen, heap(500)
end program
subroutine look(seen)
    implicit none
    integer(8), intent(out) :: seen
    integer(8), volatile :: never_set(64)
    seen = never_set(20)
end subroutine
