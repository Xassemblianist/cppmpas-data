/* SPDX-License-Identifier: GPL-3.0-or-later */
/* verify FILE FIELD...: every value of every record of the FIELDs, and of the integers `after`, against the pattern, read with NetCDF-C (its own
 * CDF-5 code, not PnetCDF) in parts of 64 MiB. Exit status 1 if a value differs. A field whose name ends in a digit has that number in its base. */
#include <netcdf.h>
#include <stdio.h>
#include <stdlib.h>
#include "pattern.h"

#define NC(call) do { int e_ = (call); if (e_) { fprintf(stderr, "%s: %s\n", #call, nc_strerror(e_)); return 2; } } while (0)

static int field(int f, const char *name)
{
	int v, nd, dims[8], unlimited, d0;
	size_t len[8], inner = 1, start[8] = {0}, count[8];
	nc_type type;
	NC(nc_inq_varid(f, name, &v));
	NC(nc_inq_var(f, v, NULL, &type, &nd, dims, NULL));
	NC(nc_inq_unlimdim(f, &unlimited));
	for (int i = 0; i < nd; i++) {
		NC(nc_inq_dimlen(f, dims[i], &len[i]));
		count[i] = len[i];
	}
	d0 = dims[0] == unlimited;
	const size_t n = len[d0], records = d0 ? len[0] : 1;
	for (int i = d0 + 1; i < nd; i++) inner *= len[i];
	const int width = type == NC_DOUBLE ? 8 : type == NC_FLOAT ? 4 : 0;
	if (!width || !n || !records) { fprintf(stderr, "%s: not a real field with values\n", name); return 2; }
	const char last = name[strlen(name) - 1];
	const int64_t number = last >= '0' && last <= '9' ? last - '0' : 0;
	const size_t most = (64u << 20) / (inner * width);
	char *buf = malloc(most * inner * width);
	long long bad = 0, first = -1;
	uint64_t digest = 0;
	for (size_t r = 0; r < records; r++) {
		const int64_t base = number * ((int64_t)1 << 36) + (int64_t)(r * n);
		if (d0) { start[0] = r; count[0] = 1; }
		for (size_t at = 0; at < n; at += most) {
			start[d0] = at;
			count[d0] = n - at < most ? n - at : most;
			if (width == 8) NC(nc_get_vara_double(f, v, start, count, (double *)buf));
			else NC(nc_get_vara_float(f, v, start, count, (float *)buf));
			const char *p = buf;
			for (size_t i = 0; i < count[d0]; i++)
				for (size_t k = 0; k < inner; k++, p += width) {
					char want[8];
					uint64_t bits = 0;
					forced_value(base + (int64_t)(at + i + 1), (int64_t)k, (int64_t)inner, width, want);
					memcpy(&bits, p, (size_t)width);
					digest = forced_mix(digest ^ bits);
					if (memcmp(want, p, (size_t)width)) {
						if (!bad) first = (long long)(((r * n) + at + i) * inner + k);
						bad++;
					}
				}
		}
	}
	free(buf);
	printf("verify %s: %zu records of %zu elements of %zu values of %d bytes, %.3f GiB: %lld wrong", name, records, n, inner, width,
	       (double)records * n * inner * width / 1073741824., bad);
	if (bad) printf(", first at element %lld value %lld (byte %lld of the field)", first / (long long)inner + 1, first % (long long)inner,
	                first * width);
	printf("; digest %016llx\n", (unsigned long long)digest);
	return bad != 0;
}

int main(int argc, char **argv)
{
	int f, v, d, status = 0;
	if (argc < 3) return 2;
	NC(nc_open(argv[1], NC_NOWRITE, &f));
	for (int i = 2; i < argc; i++) {
		const int s = field(f, argv[i]);
		if (s > status) status = s;
	}
	/* MPAS's driver writes `after`, CPPMPAS its own indexToEdgeID: 1, 2, 3, ... */
	if (nc_inq_varid(f, "after", &v) == NC_NOERR || nc_inq_varid(f, "indexToEdgeID", &v) == NC_NOERR) {
		size_t n;
		long long bad = 0;
		NC(nc_inq_vardimid(f, v, &d));
		NC(nc_inq_dimlen(f, d, &n));
		int *ids = malloc(n * sizeof(int));
		NC(nc_get_var_int(f, v, ids));
		for (size_t i = 0; i < n; i++) bad += ids[i] != (int)(i + 1);
		free(ids);
		printf("verify after: %zu integers: %lld wrong\n", n, bad);
		if (bad && !status) status = 1;
	}
	NC(nc_close(f));
	return status;
}
