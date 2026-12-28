/* SPDX-License-Identifier: GPL-3.0-or-later */
/* pattern_test: no value of pattern.h comes twice. 4 bytes: the first N positions of a field, N from the command line, one bit for every number
 * (512 MiB). 8 bytes: the mix is undone for as many positions of three fields, and what is mixed again or is special is counted. Exit status 1
 * if a value comes twice or is not finite. */
#include <stdio.h>
#include <stdlib.h>
#include "pattern.h"

static uint64_t undo_shift(uint64_t x, int n)
{
	uint64_t r = x;
	for (int i = n; i < 64; i += n) r = x ^ (r >> n);
	return r;
}
static uint64_t inverse(uint64_t a)  /* of an odd number, modulo 2^64 */
{
	uint64_t x = a;
	for (int i = 0; i < 6; i++) x *= 2 - a * x;
	return x;
}

int main(int argc, char **argv)
{
	const uint64_t n = argc > 1 ? strtoull(argv[1], NULL, 10) : 1000000;
	const uint64_t m1 = inverse(0x94d049bb133111ebull), m2 = inverse(0xbf58476d1ce4e5b9ull);
	uint64_t twice = 0, not_finite = 0, wrong = 0, again = 0;
	uint8_t *seen = calloc(1u << 29, 1);
	if (!seen) return 2;
	for (uint64_t at = 0; at < n; at++) {
		uint32_t v;
		forced_value((int64_t)at + 1, 0, 1, 4, &v);
		not_finite += ((v >> 23) & 0xff) == 0xff;
		twice += seen[v >> 3] >> (v & 7) & 1;
		seen[v >> 3] |= (uint8_t)(1u << (v & 7));
	}
	free(seen);
	for (int f = 0; f < 3; f++)
		for (uint64_t i = 0; i < n / 3; i++) {
			const uint64_t at = ((uint64_t)f << 42) + i;
			uint64_t v, x;
			forced_value((int64_t)at + 1, 0, 1, 8, &v);
			not_finite += ((v >> 52) & 0x7ff) == 0x7ff;
			x = undo_shift(v, 31) * m1;
			x = undo_shift(x, 27) * m2;
			x = undo_shift(x, 30) - 0x9e3779b97f4a7c15ull;
			if (x == at) continue;
			again++;
			if (((x >> 52) & 0x7ff) != 0x7ff && at > 2) wrong++;  /* mixed again only from what was not finite */
		}
	printf("pattern: %llu positions: %llu values of 4 bytes come twice; 8 bytes: %llu not undone, %llu mixed again; %llu not finite\n",
	       (unsigned long long)n, (unsigned long long)twice, (unsigned long long)wrong, (unsigned long long)again, (unsigned long long)not_finite);
	return twice || wrong || not_finite;
}
