# Toolchain for the SM-R800 kernel. r800.config was made with clang/lld 19.1.4
# (CONFIG_CLANG_VERSION=190104), which is what Alpine 3.21 ships. Clang 21 builds
# of this tree are reported to hang at the logo (upstream PR #18), so keep 19.
FROM alpine:3.21
RUN apk add --no-cache clang19 llvm19 lld make bash bc bison flex perl python3 \
      git diffutils findutils coreutils gawk grep sed dtc cpio gzip lz4 kmod \
      musl-dev gcc linux-headers openssl-dev elfutils-dev e2fsprogs e2fsprogs-extra \
 && mkdir -p /opt/llvm && ln -s /usr/lib/llvm19/bin /opt/llvm/bin \
 && git config --system --add safe.directory '*' \
 && git config --system advice.detachedHead false
ENV PATH=/opt/llvm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
