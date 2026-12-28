/* SPDX-License-Identifier: GPL-3.0-or-later */
/* pattern.h for the Fortran driver. base: added to every global ID, another for every field and record of a file. Fill an array of elements, or count the values in it that are not the pattern's */
#include "pattern.h"

void forced_fill(const int *ids, int64_t n, int64_t base, int64_t inner, int width, void *a)
{
	char *p = (char *)a;
	for (int64_t i = 0; i < n; i++)
		for (int64_t k = 0; k < inner; k++, p += width) forced_value(base + ids[i], k, inner, width, p);
}

/* the number of wrong values; *first: the position in a (from 0) of the first, or -1 */
int64_t forced_check(const int *ids, int64_t n, int64_t base, int64_t inner, int width, const void *a, int64_t *first)
{
	const char *p = (const char *)a;
	int64_t bad = 0;
	*first = -1;
	for (int64_t i = 0; i < n; i++)
		for (int64_t k = 0; k < inner; k++, p += width) {
			char want[8];
			forced_value(base + ids[i], k, inner, width, want);
			if (memcmp(want, p, (size_t)width)) {
				if (!bad) *first = i * inner + k;
				bad++;
			}
		}
	return bad;
}
