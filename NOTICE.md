# Notices

The original data recipes and CI scripts are licensed under GPL-3.0-or-later. See [LICENSE](LICENSE).
Upstream code, tables and inputs retain their own terms. This notice follows the component inventory and
upstream texts in [CPPMPAS's third-party notices](https://github.com/Xassemblianist/CPPMPAS/blob/main/THIRD_PARTY.md).

| Material | Source and terms |
| --- | --- |
| MPAS-Atmosphere v8.4.2 reference binaries and associated material | LANS/UCAR BSD-style terms below. |
| MMM-physics and UGWP used in the reference build | NCAR MMM-physics (BSD-3-Clause, below) and NOAA-GSL UGWP (Apache-2.0, below). See the upstream materials and the build asset's `licenses/` directory. |
| RRTMG and Noah-MP material | Legacy AER RRTMG and UCAR Noah-MP terms below, including their restrictions on sale. |
| Meshes, static inputs and forcing | NCAR MPAS case packages, WPS geographic inputs and public NOAA GFS analyses. Check the applicable terms for each upstream input. |
| Vendored glibc math and vector-math headers | GNU C Library 2.41, Debian 13 x86-64. See below. |

## Reference model and physics

### MPAS v8.4.2

```text
Copyright (c) 2013-2019,  Los Alamos National Security, LLC (LANS) (Ocean: LA-CC-13-047;
Land Ice: LA-CC-13-117) and the University Corporation for Atmospheric Research (UCAR).

All rights reserved. 

LANS is the operator of the Los Alamos National Laboratory under Contract No.
DE-AC52-06NA25396 with the U.S. Department of Energy.  UCAR manages the National
Center for Atmospheric Research under Cooperative Agreement ATM-0753581 with the
National Science Foundation.  The U.S. Government has rights to use, reproduce,
and distribute this software.  NO WARRANTY, EXPRESS OR IMPLIED IS OFFERED BY
LANS, UCAR OR THE GOVERNMENT AND NONE OF THEM ASSUME ANY LIABILITY FOR THE USE
OF THIS SOFTWARE.  If software is modified to produce derivative works, such
modified software should be clearly marked, so as not to confuse it with the
version available from LANS and UCAR.

Additionally, redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1) Redistributions of source code must retain the above copyright notice, this
list of conditions and the following disclaimer.

2) Redistributions in binary form must reproduce the above copyright notice,
this list of conditions and the following disclaimer in the documentation and/or
other materials provided with the distribution.

3) None of the names of LANS, UCAR or the names of its contributors, if any, may
be used to endorse or promote products derived from this software without
specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### NCAR MMM-physics

```text
BSD 3-Clause License

Copyright (c) 2022, National Center for Atmospheric Research
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### NOAA-GSL UGWP

The reference build compiles [NOAA-GSL/UGWP](https://github.com/NOAA-GSL/UGWP) tag `MPAS_20241223` (`c1c893e`, the
pin of MPAS v8.4.2's `Externals.cfg`; `ugwp-c1c893e.tar.gz` in [ci/upstream.tsv](ci/upstream.tsv)). That tag predates
the licence file, which the copyright holders added upstream in
[4108d49](https://github.com/NOAA-GSL/UGWP/commit/4108d491470c2576a7c1e97cc6a38bf454590193) (2026-11-04, now
`LICENSE.md`) for the repository: the UGWP code is licensed under the Apache License, Version 2.0. The upstream
repository has no NOTICE file.

```text
Copyright 2026, NOAA, UCAR/NCAR CU/CIRES

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```

The build assets' `licenses/NOTICE.txt` (written by `ci/build.sh`) says that the pinned UGWP tree contains no
license file. That remains true of the pinned tarball, but the statement is superseded by the upstream licence above:
the UGWP code in those assets is Apache-2.0. `ci/build.sh` is part of the build asset's recipe hash, so the line is
left unchanged in the published assets and corrected here.

### WRF Public Domain Notice as supplied with MPAS v8.4.2

```text
------------------------
WRF PUBLIC DOMAIN NOTICE
------------------------

WRF was developed at the National Center for Atmospheric Research
(NCAR) which is operated by the University Corporation for
Atmospheric Research (UCAR). NCAR and UCAR make no proprietary
claims, either statutory or otherwise, to this version and
release of WRF and consider WRF to be in the public domain for
use by any person or entity for any purpose without any fee or
charge. UCAR requests that any WRF user include this notice on
any partial or full copies of WRF. WRF is provided on an "AS
IS" basis and any warranties, either express or implied,
including but not limited to implied warranties of
non-infringement, originality, merchantability and fitness for a
particular purpose, are disclaimed. In no event shall
UCAR be liable for any damages, whatsoever, whether direct,
indirect, consequential or special, that arise out of or in
connection with the access, use or performance of WRF, including
infringement actions.
```

### UCAR Noah-MP as supplied with MPAS v8.4.2

```text
USE OF THIS SOFTWARE IS SUBJECT TO THE FOLLOWING TERMS AND CONDITIONS:

1. License. Subject to these terms and conditions, University Corporation for Atmospheric Research (UCAR)
grants you a non-exclusive, royalty-free license to use, create derivative works, publish, distribute,
disseminate, transfer, modify, revise and copy the Noah-MP software, in both object and source code
(the "Software"). You shall not sell, license or transfer for a fee the Software, or any work that in any
manner contains the Software.

2. Disclaimer of Warranty on Software. Use of the Software is at your sole risk. The Software is provided
"AS IS" and without warranty of any kind and UCAR EXPRESSLY DISCLAIMS ALL WARRANTIES AND/OR CONDITIONS OF
ANY KIND, EXPRESS OR IMPLIED, INCLUDING, BUT NOT LIMITED TO, ANY WARRANTIES OR CONDITIONS OF TITLE,
NON-INFRINGEMENT OF A THIRD PARTY'S INTELLECTUAL PROPERTY, MERCHANTABILITY OR SATISFACTORY QUALITY AND
FITNESS FOR A PARTICULAR PURPOSE. THE PARTIES EXPRESSLY DISCLAIM THAT THE UNIFORM COMPUTER INFORMATION
TRANSACTIONS ACT (UCITA) APPLIES TO OR GOVERNS THIS AGREEMENT. No oral or written information or advice
given by UCAR or a UCAR authorized representative shall create a warranty or in any way increase the scope
of this warranty. Should the Software prove defective, you (and neither UCAR nor any UCAR representative)
assume the cost of all necessary correction.

3. Limitation of Liability. UNDER NO CIRCUMSTANCES, INCLUDING NEGLIGENCE, SHALL UCAR BE LIABLE FOR ANY
DIRECT, INCIDENTAL, SPECIAL, INDIRECT OR CONSEQUENTIAL DAMAGES INCLUDING LOST REVENUE, PROFIT OR DATA,
WHETHER IN AN ACTION IN CONTRACT OR TORT ARISING OUT OF OR RELATING TO THE USE OF OR INABILITY TO USE THE
SOFTWARE, EVEN IF UCAR HAS BEEN ADVISED OF THE POSSIBILITY OF SUCH DAMAGES.

4. Compliance with Law. All Software and any technical data delivered under this Agreement are subject to
U.S. export control laws and may be subject to export or import regulations in other countries. You agree
to comply strictly with all applicable laws and regulations in connection with use and distribution of the
Software, including export control laws, and you acknowledge that you have responsibility to obtain any
required license to export, re-export, or import as may be required.

5. No Endorsement/No Support. The names UCAR/NCAR, National Center for Atmospheric Research and the
University Corporation for Atmospheric Research may not be used in any advertising or publicity to endorse
or promote any products or commercial entity unless specific written permission is obtained from UCAR. The
Software is provided without any support or maintenance, and without any obligation to provide you with
modifications, improvements, enhancements, or updates of the Software.

6. Controlling Law and Severability. This Agreement shall be governed by the laws of the United States and the
State of Colorado. If for any reason a court of competent jurisdiction finds any provision, or portion
thereof, to be unenforceable, the remainder of this Agreement shall continue in full force and effect. This
Agreement shall not be governed by the United Nations Convention on Contracts for the International Sale of
Goods, the application of which is hereby expressly excluded.

7. Termination. Your rights under this Agreement will terminate automatically without notice from UCAR if you
fail to comply with any term(s) of this Agreement. You may terminate this Agreement at any time by destroying
the Software and any related documentation and any complete or partial copies thereof. Upon termination, all
rights granted under this Agreement shall terminate. The following provisions shall survive termination:
Sections 2, 3, 6 and 9.

8. Complete Agreement. This Agreement constitutes the entire agreement between the parties with respect to the
use of the Software and supersedes all prior or contemporaneous understandings regarding such subject matter. 
No amendment to or modification of this Agreement will be binding unless in a writing and signed by UCAR.

9. Notices and Additional Terms. Copyright in Software is held by UCAR. You must include, with each copy of the
Software and associated documentation, a copy of this Agreement and the following notice: 

"The source of this material is the Research Applications Laboratory at the National Center for Atmospheric
Research, a program of the University Corporation for Atmospheric Research (UCAR) pursuant to a Cooperative
Agreement with the National Science Foundation; ©2007 University Corporation for Atmospheric Research. All
Rights Reserved." 

The following notice shall be displayed on any scholarly works associated with, related to or derived from
the Software: 

"The Noah-MP modeling system was developed at the National Center for Atmospheric Research (NCAR) with collaborations 
from university partners. NCAR is sponsored by the United States National Science Foundation."

BY USING OR DOWNLOADING THIS SOFTWARE, YOU AGREE TO BE BOUND BY THE TERMS AND CONDITIONS OF THIS AGREEMENT.
```

### Legacy AER RRTMG

2002–2008 modules

```text
Copyright 2002-2008, Atmospheric & Environmental Research, Inc. (AER).
This software may be used, copied, or redistributed as long as it is
not sold and this copyright notice is reproduced on each copy made.
This model is provided as is without any express or implied warranties.
(http://www.rtweb.aer.com/)
```

Longwave cloud optical properties and optical depth

```text
Copyright 2002-2009, Atmospheric & Environmental Research, Inc. (AER).
This software may be used, copied, or redistributed as long as it is
not sold and this copyright notice is reproduced on each copy made.
This model is provided as is without any express or implied warranties.
(http://www.rtweb.aer.com/)
```

McICA cloud subcolumns

```text
Copyright 2006-2008, Atmospheric & Environmental Research, Inc. (AER).
This software may be used, copied, or redistributed as long as it is
not sold and this copyright notice is reproduced on each copy made.
This model is provided as is without any express or implied warranties.
(http://www.rtweb.aer.com/)
```

## GNU C Library

The glibc-derived headers in `ci/mvec_intel/core/` are `glibc_math.hpp`, `glibc_math_tables.hpp`,
`libmvec_x86.hpp` and `libmvec_tables.hpp`. They carry `GPL-3.0-or-later AND LGPL-2.1-or-later`
identifiers and supply algorithms and tables for the Intel-equivalent vector math preload.

The GNU C Library is Copyright (C) the Free Software Foundation, Inc. and its contributors.
The glibc portions carry the GNU Lesser General Public License, version 2.1 or later.
See the [LGPL 2.1 text](https://github.com/bminor/glibc/blob/glibc-2.41/COPYING.LIB)
and [glibc third-party notices](https://github.com/bminor/glibc/blob/glibc-2.41/LICENSES).

### Sun fdlibm

```text
Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.

Developed at SunPro, a Sun Microsystems, Inc. business.
Permission to use, copy, modify, and distribute this
software is freely granted, provided that this notice
is preserved.
```
