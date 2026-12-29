# Backend image (mrp-be-api): API, worker and migrations. Build context: services/api.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

# WeasyPrint (FR-DOC-01) needs Pango; the fonts are for names that IBM Plex Sans Thai cannot write.
# Another mirror only where this one is slow; the packages are signed.
ARG DEBIAN_MIRROR=http://deb.debian.org
RUN sed -i "s#http://deb.debian.org#${DEBIAN_MIRROR}#" /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install --yes --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-droid-fallback fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    PATH=/app/.venv/bin:${PATH}

RUN useradd --uid 10001 --no-create-home app
USER app
# This user has no home, where the list of fonts would be kept.
ENV XDG_CACHE_HOME=/tmp/cache
EXPOSE 8000
# Exec form: the process itself receives SIGTERM and SIGUSR1 (FR-PLAT-08).
# --no-access-log: app.access writes JSON records that carry the request ID.
# --timeout-keep-alive: longer than Caddy keeps an idle connection (30 s, see Caddyfile).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log", "--timeout-keep-alive", "75", "--timeout-graceful-shutdown", "30"]
