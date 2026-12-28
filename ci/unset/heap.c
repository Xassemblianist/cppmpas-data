/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Do the malloc settings act? Prints a byte of a fresh block, a byte of a block taken again after free, and the number of mmapped blocks. */
#include <malloc.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(void)
{
    size_t n = 48u << 20;
    volatile unsigned char *a = malloc(n); void *volatile guard = malloc(64);
    unsigned fresh = a[n / 2];
    memset((void *)a, 0x11, n);
    if (a[n / 2] != 0x11) return 1;
    free((void *)a);
    unsigned char *volatile b = malloc(n);
    printf("fresh %02x reused %02x mmapped %zu\n", fresh, b[n / 2], (size_t)mallinfo2().hblks);
    free(b);
    free(guard);
    return 0;
}
