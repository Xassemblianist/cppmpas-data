/* SPDX-License-Identifier: GPL-3.0-or-later */
/* A few cells and edges of a scalar transport whose edges lie at the high end of a mesh of up to 12,288,000 edges (ci/forced/README.md, A1).
 * The operands depend on the edge's place in the windows, never on its global number, so that the same case at low numbers must give the same
 * bits. The same file is tests/forced/advance_case.h in CPPMPAS. Define REAL before including it. */
#ifndef FORCED_ADVANCE_CASE_H
#define FORCED_ADVANCE_CASE_H
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include "pattern.h"

enum { LEVELS = 55, CELLS = 80, WINDOW = 60, MAX_WINDOWS = 4, MAX_EDGES = 7, ADV = 15 };

/* zero pages that exist only where they are touched */
static inline void *forced_sparse(size_t bytes)
{
	void *p = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
	if (p == MAP_FAILED) { perror("mmap"); exit(2); }
	return p;
}

/* a number in [lo, hi) for item i of array `tag` */
static inline REAL forced_real(int tag, int64_t i, double lo, double hi)
{
	const double x = (double)(forced_mix(((uint64_t)tag << 48) + (uint64_t)i) >> 11) / 9007199254740992.0;
	return (REAL)(lo + (hi - lo) * x);
}
static inline int forced_int(int tag, int64_t i, int n) { return (int)(forced_mix(((uint64_t)tag << 48) + (uint64_t)i) % (uint64_t)n); }

/* the first edges (from 1) of the windows for this many scalars and edges: the first edges of the mesh, those around element 2^31 and 2^32 of
 * the flux array (scalars, 55, edges + 1), the last of the mesh. Returns their number. */
static inline int forced_windows(int scalars, int edges, int *first)
{
	int n = 0;
	first[n++] = 1;
	for (int p = 31; p <= 32; p++) {
		const int64_t e = ((int64_t)1 << p) / ((int64_t)scalars * LEVELS) + 1;
		if (e + WINDOW < edges - WINDOW) first[n++] = (int)e - WINDOW / 2;
	}
	first[n++] = edges - WINDOW + 1;
	return n;
}

/* the edge fields of window w; e: the edge's index from 0 in the arrays */
static inline void forced_edge(int w, int i, int64_t e, int *nadv, int *advcells, REAL *coef, REAL *coef3, REAL *uh, REAL *dv, int *coe)
{
	const int64_t at = (int64_t)w * WINDOW + i;
	nadv[e] = at % 7 == 3 ? 9 : at % 7 == 5 ? 8 : 10;
	for (int j = 0; j < ADV; j++) {
		advcells[e * ADV + j] = 1 + forced_int(1, at * ADV + j, CELLS);
		coef[e * ADV + j] = forced_real(2, at * ADV + j, -1000., 6000.);
		coef3[e * ADV + j] = forced_real(3, at * ADV + j, -900., 900.);
	}
	for (int k = 0; k < LEVELS; k++) uh[e * LEVELS + k] = forced_real(4, at * LEVELS + k, -30., 30.);
	dv[e] = forced_real(5, at, 6000., 9000.);
	coe[2 * e] = 1 + forced_int(6, 2 * at, CELLS);
	coe[2 * e + 1] = 1 + forced_int(6, 2 * at + 1, CELLS);
}

/* the cell fields; cell CELLS + 1 is the garbage element */
static inline void forced_cells(int scalars, int windows, const int *first, int *neoc, int *eoc, REAL *sign, REAL *invarea, REAL *old, REAL *new_,
                                REAL *tend, REAL *rho1, REAL *rho2, REAL *ww, REAL *fnm, REAL *fnp, REAL *rdnw)
{
	for (int64_t c = 0; c < CELLS; c++) {
		neoc[c] = c % 11 == 4 ? 5 : c % 13 == 6 ? 7 : 6;
		for (int j = 0; j < MAX_EDGES; j++) {
			const int w = (int)((c + j) % windows);
			eoc[c * MAX_EDGES + j] = first[w] + forced_int(7, c * MAX_EDGES + j, WINDOW);
			sign[c * MAX_EDGES + j] = forced_int(8, c * MAX_EDGES + j, 2) ? 1 : -1;
		}
		invarea[c] = forced_real(9, c, 4e-9, 8e-9);
		for (int64_t k = 0; k < LEVELS; k++) {
			for (int64_t s = 0; s < scalars; s++) {
				const int64_t at = (c * LEVELS + k) * scalars + s;
				old[at] = forced_real(10, at, 0., 0.02);
				new_[at] = at % 17 == 0 ? 0 : forced_real(11, at, 0., 0.02);
				tend[at] = at % 5 == 0 ? 0 : forced_real(12, at, -1e-7, 1e-7);
			}
			rho1[c * LEVELS + k] = forced_real(13, c * LEVELS + k, 0.1, 1.2);
			rho2[c * LEVELS + k] = forced_real(14, c * LEVELS + k, 0.1, 1.2);
		}
		for (int64_t k = 0; k <= LEVELS; k++) ww[c * (LEVELS + 1) + k] = forced_real(15, c * (LEVELS + 1) + k, -0.5, 0.5);
	}
	for (int64_t k = 0; k < LEVELS; k++) {
		fnm[k] = forced_real(16, k, 0.4, 0.6);
		fnp[k] = 1 - fnm[k];
		rdnw[k] = forced_real(17, k, 0.001, 0.01);
	}
}

/* The fluxes of the windows and the new scalars, appended to `out`; *stray counts non-zero values in the three edges on each side of every
 * window and in the garbage edge, where nothing may be written. Plain 64-bit addresses, neither program's own. */
static inline void forced_result(FILE *out, int scalars, int edges, int windows, const int *first, const REAL *flux, const REAL *new_, long *stray)
{
	const size_t per = (size_t)scalars * LEVELS;
	for (int w = 0; w < windows; w++) {
		fwrite(flux + (size_t)(first[w] - 1) * per, sizeof(REAL), per * WINDOW, out);
		for (int64_t e = first[w] - 4; e < (int64_t)first[w] + WINDOW + 2; e++) {
			if ((e >= first[w] - 1 && e < first[w] - 1 + WINDOW) || e < 0 || e > edges) continue;
			int inside = 0;
			for (int v = 0; v < windows; v++) inside |= e >= first[v] - 1 && e < first[v] - 1 + WINDOW;
			for (size_t q = 0; !inside && q < per; q++) *stray += flux[(size_t)e * per + q] != 0;
		}
	}
	for (size_t q = 0; q < per; q++) *stray += flux[(size_t)edges * per + q] != 0;
	fwrite(new_, sizeof(REAL), per * CELLS, out);
}
#endif
