/* SPDX-License-Identifier: GPL-3.0-or-later */
/* PRO42: LD_PRELOAD that gives memory nobody set a chosen content, without a compiler and without changing the executable.
   DIRTY_STACK=hex64  after every malloc and free, DIRTY_BYTES (default 262144) below the caller's frame hold this word,
                      so the frames of the routines called next start with it wherever they do not write.
   DIRTY_HEAP=hex64   every block from malloc is filled with this word (as MALLOC_PERTURB_, but any word: also NaN and Inf).
   DIRTY_PROGRAM=name only in the program of this name, so that mpiexec stays as it is.
   DIRTY_REPORT=1     at the end, one line on stderr: how often the stack was filled.
   gcc -O2 -fPIC -shared -o dirty.so dirty.c */
#define _GNU_SOURCE
#include <errno.h>
#include <alloca.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/syscall.h>
extern void *__libc_malloc(size_t);
extern void __libc_free(void *);
static int stack_on, heap_on;
static uint64_t stack_word, heap_word;
static size_t bytes = 262144;
static long calls;
static int report;
__attribute__((constructor)) static void start(void)
{
    const char *s = getenv("DIRTY_STACK"), *h = getenv("DIRTY_HEAP"), *n = getenv("DIRTY_BYTES");
    const char *only = getenv("DIRTY_PROGRAM");
    if (only && strcmp(only, program_invocation_short_name)) return;
    report = getenv("DIRTY_REPORT") != 0;
    if (n) bytes = strtoull(n, 0, 0);
    if (s) stack_word = strtoull(s, 0, 16);
    if (h) heap_word = strtoull(h, 0, 16);
    heap_on = h != 0;
    stack_on = s != 0;
}
__attribute__((destructor)) static void stop(void)
{
    if (report) {
        char t[64] = "dirty: stack filled ", d[24]; int i = 24; long c = calls;
        do d[--i] = '0' + c % 10; while (c /= 10);
        size_t l = strlen(t); memcpy(t + l, d + i, 24 - i); l += 24 - i; memcpy(t + l, " times\n", 7);
        if (write(2, t, l + 7) < 0) {}
    }
}
/* the main thread only: other threads may have small stacks */
__attribute__((noinline)) static void dirty(void)
{
    if (!stack_on || syscall(SYS_gettid) != getpid()) return;
    calls++;
    volatile uint64_t *p = alloca(bytes);
    for (size_t i = 0; i < bytes / 8; i++) p[i] = stack_word;
}
void *malloc(size_t n)
{
    uint64_t *p = __libc_malloc(n);
    if (heap_on && p) {
        for (size_t i = 0; i < n / 8; i++) p[i] = heap_word;
        memcpy(p + n / 8, &heap_word, n % 8);
    }
    dirty();
    return p;
}
void free(void *p) { __libc_free(p); dirty(); }
