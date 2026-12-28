/* SPDX-License-Identifier: GPL-3.0-or-later */
/* The values of the large fields of ci/forced: a finite number for every (global element ID, value inside the element), made from its 64-bit
 * position in the file alone, so that a value from any other position is seen. The same file is tests/forced/pattern.h in CPPMPAS. */
#ifndef FORCED_PATTERN_H
#define FORCED_PATTERN_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>

static inline uint64_t forced_mix(uint64_t x)
{
	x += 0x9e3779b97f4a7c15ull;
	x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ull;
	x = (x ^ (x >> 27)) * 0x94d049bb133111ebull;
	return x ^ (x >> 31);
}

/* value k (from 0) of the element with global ID g (from 1), inner values an element, width 8 or 4 bytes */
static inline void forced_value(int64_t g, int64_t k, int64_t inner, int width, void *out)
{
	uint64_t at = (uint64_t)(g - 1) * (uint64_t)inner + (uint64_t)k, h = forced_mix(at);
	if (width == 8) {
		uint64_t v = h;
		if (((v >> 52) & 0x7ff) == 0x7ff) v &= ~(1ull << 62);      /* no infinity, no NaN */
		if (at % 1000003 == 0) v = 1ull << 63;                    /* -0 */
		if (at % 1000003 == 1) v = 0x7fefffffffffffffull;         /* the largest */
		if (at % 1000003 == 2) v = 0x8000000000000001ull;         /* the smallest, negative */
		memcpy(out, &v, 8);
	} else {
		uint32_t v = (uint32_t)(h >> 32);
		if (((v >> 23) & 0xff) == 0xff) v &= ~(1u << 30);
		if (at % 1000003 == 0) v = 1u << 31;
		if (at % 1000003 == 1) v = 0x7f7fffffu;
		if (at % 1000003 == 2) v = 0x80000001u;
		memcpy(out, &v, 4);
	}
}
#endif
