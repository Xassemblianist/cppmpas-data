// SPDX-License-Identifier: GPL-3.0-or-later
// The launcher can load this library even if its children do not.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unistd.h>

__attribute__((constructor)) static void report_preload() {
    char path[4096];
    auto n = readlink("/proc/self/exe", path, sizeof(path));
    if (n <= 0 || n == sizeof(path)) return;
    path[n] = 0;
    const char *rank = getenv("OMPI_COMM_WORLD_RANK");
    dprintf(2, "pair-preload %s %s\n", strrchr(path, '/') + 1, rank ? rank : "serial");
}
