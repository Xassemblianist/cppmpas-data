# velCellp at the top level from the environment variable PVTOP: a number (all three components) or "fix" (velCellm)
import sys
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
old = "         valm = dotProduct(velCellp, xyzLocal(:,2),3)\n"
assert s.count(old) == 1
s = s.replace(old, """         if (pvtop_mode < 0) call pvtop_read()
         if (pvtop_mode == 1) velCellp(:) = pvtop_value
         if (pvtop_mode == 2) velCellp(:) = velCellm(:)
""" + old)
old = "   subroutine calc_gradxu_cell("
assert s.count(old) == 1
s = s.replace(old, """   subroutine pvtop_read()
      character(len=32) :: text
      call get_environment_variable('PVTOP', text)
      if (trim(text) == 'fix') then
         pvtop_mode = 2
      else
         read(text, *) pvtop_value
         pvtop_mode = 1
      end if
   end subroutine pvtop_read

""" + old)
old = "    logical :: need_ertel_pv,"
assert s.count(old) == 1
s = s.replace(old, "    integer :: pvtop_mode = -1\n    real(kind=RKIND) :: pvtop_value = 0.0_RKIND\n\n" + old)
p.write_text(s)
