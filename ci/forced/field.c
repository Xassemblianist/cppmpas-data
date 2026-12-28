/* SPDX-License-Identifier: GPL-3.0-or-later */
/* field FILE WIDTH CELLS SECOND LEVELS TIME: absnxt(Time, nCells, cam_dim1, nVertLevels), one record at TIME with pattern.h's values, as an input
 * stream of MPAS wants it (CDF-5, with xtime). Written with NetCDF-C in parts of 64 MiB. */
#include <netcdf.h>
#include <stdio.h>
#include <stdlib.h>
#include "pattern.h"

#define NC(call) do { int e_ = (call); if (e_) { fprintf(stderr, "%s: %s\n", #call, nc_strerror(e_)); return 2; } } while (0)

int main(int argc, char **argv)
{
	int f, dt, dc, d2, dk, ds, vx, va, fill;
	if (argc != 7) return 2;
	const int width = atoi(argv[2]);
	const size_t cells = strtoull(argv[3], NULL, 10), second = strtoull(argv[4], NULL, 10), levels = strtoull(argv[5], NULL, 10), inner = second * levels;
	if ((width != 4 && width != 8) || !cells || !inner) return 2;
	NC(nc_create(argv[1], NC_CLOBBER | NC_64BIT_DATA, &f));
	NC(nc_set_fill(f, NC_NOFILL, &fill));
	NC(nc_def_dim(f, "Time", NC_UNLIMITED, &dt));
	NC(nc_def_dim(f, "StrLen", 64, &ds));
	NC(nc_def_dim(f, "nCells", cells, &dc));
	NC(nc_def_dim(f, "cam_dim1", second, &d2));
	NC(nc_def_dim(f, "nVertLevels", levels, &dk));
	NC(nc_def_var(f, "xtime", NC_CHAR, 2, (int[]){dt, ds}, &vx));
	NC(nc_def_var(f, "absnxt", width == 8 ? NC_DOUBLE : NC_FLOAT, 4, (int[]){dt, dc, d2, dk}, &va));
	NC(nc_enddef(f));
	char time[65];
	snprintf(time, sizeof time, "%-64s", argv[6]);
	NC(nc_put_vara_text(f, vx, (size_t[]){0, 0}, (size_t[]){1, 64}, time));
	size_t most = (64u << 20) / (inner * width);
	if (!most) most = 1;
	char *buf = malloc(most * inner * width);
	if (!buf) return 2;
	for (size_t at = 0; at < cells; at += most) {
		const size_t n = cells - at < most ? cells - at : most, start[4] = {0, at, 0, 0}, count[4] = {1, n, second, levels};
		char *p = buf;
		for (size_t i = 0; i < n; i++)
			for (size_t k = 0; k < inner; k++, p += width) forced_value((int64_t)(at + i + 1), (int64_t)k, (int64_t)inner, width, p);
		if (width == 8) NC(nc_put_vara_double(f, va, start, count, (double *)buf));
		else NC(nc_put_vara_float(f, va, start, count, (float *)buf));
	}
	NC(nc_close(f));
	return 0;
}
