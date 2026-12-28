/* SPDX-License-Identifier: GPL-3.0-or-later */
/* The values of the large fields of ci/forced: a finite number for every (global element ID, value inside the element), made from its 64-bit
 * position in the file alone. Within a field no value comes twice (pattern_test.c), so that a value from any other position is seen: in 8 bytes
 * everywhere, in 4 bytes for fields of up to 4,278,190,080 values, the finite numbers there are. Different fields of one file (positions 2^36
 * apart or more) can share values in 4 bytes. The same file is tests/forced/pattern.h in CPPMPAS. */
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

/* murmur3's last step: every 32-bit number once */
static inline uint32_t forced_mix32(uint32_t x)
{
	x = (x ^ (x >> 16)) * 0x85ebca6bu;
	x = (x ^ (x >> 13)) * 0xc2b2ae35u;
	return x ^ (x >> 16);
}

/* the finite number of position `at`. Both mixes give every number once; one that is infinite or no number is mixed again, which ends at a
 * finite number that no other position has, because the first argument is itself the bit pattern of a finite number */
static inline uint64_t forced_finite64(uint64_t at)
{
	uint64_t v = at;                                /* at < 2^62: finite */
	do v = forced_mix(v); while (((v >> 52) & 0x7ff) == 0x7ff);
	return v;
}
static inline uint32_t forced_finite32(uint64_t at)
{
	const uint64_t finite = 0xff000000ull;          /* 2^32 less the 2^24 patterns that are not finite */
	uint32_t v = (uint32_t)(((at & 0xfffffffffull) + (at >> 36) * 0x9e3779b1ull) % finite);
	if (v >= 0x7f800000u) v += 0x800000u;           /* over the positive ones that are not finite */
	do v = forced_mix32(v); while (((v >> 23) & 0xff) == 0xff);
	return v;
}

/* value k (from 0) of the element with global ID g (from 1), inner values an element, width 8 or 4 bytes. Positions 0, 1 and 2 hold -0, the
 * largest and the smallest negative number; the positions whose numbers these were get theirs */
static inline void forced_value(int64_t g, int64_t k, int64_t inner, int width, void *out)
{
	const uint64_t at = (uint64_t)(g - 1) * (uint64_t)inner + (uint64_t)k;
	if (width == 8) {
		static const uint64_t special[3] = {1ull << 63, 0x7fefffffffffffffull, 0x8000000000000001ull};
		uint64_t v = forced_finite64(at);
		for (int i = 0; i < 3; i++) {
			if (at == (uint64_t)i) v = special[i];
			else if (v == special[i]) v = forced_finite64((uint64_t)i);
		}
		memcpy(out, &v, 8);
	} else {
		static const uint32_t special[3] = {1u << 31, 0x7f7fffffu, 0x80000001u};
		uint32_t v = forced_finite32(at);
		for (int i = 0; i < 3; i++) {
			if (at == (uint64_t)i) v = special[i];
			else if (v == special[i]) v = forced_finite32((uint64_t)i);
		}
		memcpy(out, &v, 4);
	}
}
#endif
