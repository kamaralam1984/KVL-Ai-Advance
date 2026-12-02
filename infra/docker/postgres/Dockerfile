# PostgreSQL 17 (same Alpine base as before) + pgvector, for the Phase 9 knowledge base
# (ADR-901). Built on the existing image so the data volume's collation stays identical.
FROM postgres:17.6-alpine

ARG PGVECTOR_VERSION=0.8.0

# with_llvm=no: skip JIT bitcode (avoids pinning clang/llvm to the image's build).
# OPTFLAGS="": no -march=native, so the image runs on any x86-64/arm64 host.
RUN apk add --no-cache --virtual .pgvector-build git build-base \
    && git clone --depth 1 --branch "v${PGVECTOR_VERSION}" https://github.com/pgvector/pgvector.git /tmp/pgvector \
    && make -C /tmp/pgvector OPTFLAGS="" with_llvm=no \
    && make -C /tmp/pgvector OPTFLAGS="" with_llvm=no install \
    && rm -rf /tmp/pgvector \
    && apk del .pgvector-build
