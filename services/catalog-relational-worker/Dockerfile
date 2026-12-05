FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv
FROM python:3.13.18-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72 AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /worker
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13.18-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72
# Scratch PostgreSQL serves only a private Unix socket inside the worker.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-15 gpgv libnss-wrapper lbzip2=2.5-2.3 zstd=1.5.4+dfsg2-5 \
    && mkdir -p /usr/local/lib/discoveri \
    && cp /usr/lib/*/libnss_wrapper.so /usr/local/lib/discoveri/ \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /worker
COPY --from=build /worker/.venv /worker/.venv
USER 65532:65532
ENV PATH="/usr/lib/postgresql/15/bin:${PATH}" TMPDIR=/tmp
ENTRYPOINT ["/worker/.venv/bin/catalog-relational-worker"]
