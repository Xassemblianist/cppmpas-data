/* SPDX-License-Identifier: GPL-3.0-or-later */
/* advance SCALARS EDGES OUT: advance.F90 on the case of advance_case.h for rk_step 1 and 2, at the high edges and at low ones, whose results
 * must be the same bits; OUT holds the high ones, for CPPMPAS's tests/forced/test_forced_advance. */
#include "advance_case.h"

void forced_dims(int);
void forced_advance(int, int, int, int, REAL, int, int, int, int, void *, void *, void *, void *, void *, void *, void *, void *, void *, void *,
                    void *, void *, void *, void *, void *, void *, void *, void *, void *, void *, void *, void *, void *);

static size_t run(int scalars, int edges, int windows, const int *first, char **text, long *stray)
{
	const size_t n = (size_t)edges + 1, c = CELLS + 1, r = sizeof(REAL), i = sizeof(int);
	int *nadv = forced_sparse(n * i), *adv = forced_sparse(n * ADV * i), *coe = forced_sparse(n * 2 * i), *maske = forced_sparse(n * i);
	REAL *coef = forced_sparse(n * ADV * r), *coef3 = forced_sparse(n * ADV * r), *uh = forced_sparse(n * LEVELS * r), *dv = forced_sparse(n * r);
	size_t bytes;
	FILE *out = open_memstream(text, &bytes);
	for (int w = 0; w < windows; w++)
		for (int j = 0; j < WINDOW; j++) forced_edge(w, j, (int64_t)first[w] - 1 + j, nadv, adv, coef, coef3, uh, dv, coe);
	for (int rk = 1; rk <= 2; rk++) {
		REAL *flux = forced_sparse(n * LEVELS * (size_t)scalars * r);
		int *neoc = calloc(c, i), *eoc = calloc(c * MAX_EDGES, i), *maskc = calloc(c, i);
		REAL *sign = calloc(c * MAX_EDGES, r), *inv = calloc(c, r), *old = calloc(c * LEVELS * scalars, r), *new_ = calloc(c * LEVELS * scalars, r),
		     *tend = calloc(c * LEVELS * scalars, r), *rho1 = calloc(c * LEVELS, r), *rho2 = calloc(c * LEVELS, r), *ww = calloc(c * (LEVELS + 1), r);
		REAL fnm[LEVELS], fnp[LEVELS], rdnw[LEVELS];
		forced_cells(scalars, windows, first, neoc, eoc, sign, inv, old, new_, tend, rho1, rho2, ww, fnm, fnp, rdnw);
		for (int w = 0; w <= windows; w++)   /* the edges window by window, then the cells */
			forced_advance(CELLS, edges, scalars, rk, 90, w < windows ? first[w] : 1, w < windows ? first[w] + WINDOW - 1 : 0, 1,
			               w < windows ? 0 : CELLS, old, new_, rho1, rho2, uh, ww, dv, coe, eoc, neoc, sign, inv, tend, fnm, fnp, rdnw, maskc,
			               maske, nadv, adv, coef, coef3, flux);
		forced_result(out, scalars, edges, windows, first, flux, new_, stray);
		munmap(flux, n * LEVELS * (size_t)scalars * r);
	}
	fclose(out);
	return bytes;
}

int main(int argc, char **argv)
{
	if (argc != 4) return 2;
	const int scalars = atoi(argv[1]), edges = atoi(argv[2]);
	int first[MAX_WINDOWS], low[MAX_WINDOWS];
	const int windows = forced_windows(scalars, edges, first);
	for (int w = 0; w < windows; w++) low[w] = 1 + w * WINDOW;
	char *a, *b;
	long stray = 0;
	forced_dims(scalars);
	const size_t na = run(scalars, edges, windows, first, &a, &stray), nb = run(scalars, windows * WINDOW, windows, low, &b, &stray);
	size_t differ = 0, nonzero = 0;
	for (size_t q = 0; q < na && na == nb; q += sizeof(REAL)) {
		differ += memcmp(a + q, b + q, sizeof(REAL)) != 0;
		nonzero += *(REAL *)(a + q) != 0;
	}
	FILE *f = fopen(argv[3], "wb");
	if (!f || fwrite(a, 1, na, f) != na || fclose(f)) return 2;
	printf("advance: %d scalars, %d edges, last flux element %.3f x 2^31, windows at", scalars, edges, (double)(edges + 1.) * LEVELS * scalars / 2147483648.);
	for (int w = 0; w < windows; w++) printf(" %d", first[w]);
	printf(": %zu values (%zu not 0), %zu differ from the low edges, %ld outside the windows\n", na / sizeof(REAL), nonzero, differ, stray);
	return na != nb || differ || stray || nonzero < na / sizeof(REAL) / 2;
}
