# SPDX-License-Identifier: GPL-3.0-or-later
# The image of ci/Dockerfile with valgrind and glibc's debug symbols (valgrind needs those of ld.so), from the same dated snapshot.
ARG BASE
FROM ${BASE}
RUN set -eu; export DEBIAN_FRONTEND=noninteractive; \
    apt-get -o APT::Update::Error-Mode=any update; \
    apt-get install -y --no-install-recommends valgrind "libc6-dbg=$(dpkg-query -W -f='${Version}' libc6)"; \
    rm -rf /var/lib/apt/lists/*
