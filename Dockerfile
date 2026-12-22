# Band Tools — multi-component monorepo (Setlist Loader + Flyer Forge + day schedule + hub UI)
ARG BANDTOOLS_GIT_SHA=unknown
ARG BANDTOOLS_BUILD_NUMBER=dev
ARG BANDTOOLS_BUILD_TIME=
ARG BANDTOOLS_DEPLOY_ENV=local
ARG BANDTOOLS_BUILD_LABEL=dev-unknown

FROM node:20-bookworm-slim AS frontend-build

ARG BANDTOOLS_BUILD_LABEL
ARG BANDTOOLS_BUILD_TIME
ARG BANDTOOLS_DEPLOY_ENV
WORKDIR /app/setloader/setlist-helper
COPY setloader/setlist-helper/package.json setloader/setlist-helper/package-lock.json ./
RUN npm ci

COPY setloader/setlist-helper/ ./
ARG NEXT_PUBLIC_API_SECRET=change-me
ENV NEXT_PUBLIC_API_URL=/api
ENV NEXT_PUBLIC_API_SECRET=${NEXT_PUBLIC_API_SECRET}
ENV NEXT_PUBLIC_BANDTOOLS_BUILD_LABEL=${BANDTOOLS_BUILD_LABEL}
ENV NEXT_PUBLIC_BANDTOOLS_BUILT_AT=${BANDTOOLS_BUILD_TIME}
ENV NEXT_PUBLIC_BANDTOOLS_DEPLOY_ENV=${BANDTOOLS_DEPLOY_ENV}
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

# Flyer Forge (Next.js) served at /forge — replaces the Gig Flyers / Flyer Agent pages
FROM node:22-bookworm-slim AS forge-build
WORKDIR /app/flyer-forge
COPY flyer-forge/package.json flyer-forge/package-lock.json ./
RUN npm ci
COPY flyer-forge/ ./
ENV FLYER_FORGE_BASE_PATH=/forge
ENV NEXT_TELEMETRY_DISABLED=1
RUN npx next build

FROM python:3.12-bookworm

ARG BANDTOOLS_GIT_SHA
ARG BANDTOOLS_BUILD_NUMBER
ARG BANDTOOLS_BUILD_TIME
ARG BANDTOOLS_DEPLOY_ENV
ARG BANDTOOLS_BUILD_LABEL

RUN apt-get update && apt-get install -y --no-install-recommends \
    nginx \
    supervisor \
    curl \
    gcc \
    poppler-utils \
    tesseract-ocr \
    fonts-dejavu-core \
    fonts-liberation2 \
    fontconfig \
    ffmpeg \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && fc-cache -f -v \
    && rm -f /etc/nginx/sites-enabled/default

WORKDIR /app

# Separate venvs keep dependency sets isolated
COPY setloader/requirements.txt /tmp/setloader-requirements.txt
RUN python3 -m venv /opt/setloader-venv \
    && /opt/setloader-venv/bin/pip install --no-cache-dir -r /tmp/setloader-requirements.txt

COPY gig-flyers/requirements.txt /tmp/flyers-requirements.txt
RUN python3 -m venv /opt/flyers-venv \
    && /opt/flyers-venv/bin/pip install --no-cache-dir -r /tmp/flyers-requirements.txt

COPY show-recap/requirements.txt /tmp/show-recap-requirements.txt
RUN python3 -m venv /opt/show-recap-venv \
    && /opt/show-recap-venv/bin/pip install --no-cache-dir -r /tmp/show-recap-requirements.txt

COPY show-analyzer/requirements.txt /tmp/show-analyzer-requirements.txt
RUN python3 -m venv /opt/show-analyzer-venv \
    && /opt/show-analyzer-venv/bin/pip install --no-cache-dir -r /tmp/show-analyzer-requirements.txt

COPY setloader/ ./setloader/
COPY gig-flyers/ ./gig-flyers/
COPY show-recap/ ./show-recap/
COPY show-analyzer/ ./show-analyzer/

RUN /opt/flyers-venv/bin/python /app/gig-flyers/scripts/install_band_logos.py \
    || /opt/flyers-venv/bin/python /app/gig-flyers/scripts/render_band_logo_assets.py

# Next.js standalone output (static assets must live under standalone/.next/static)
COPY --from=frontend-build /app/setloader/setlist-helper/.next/standalone ./setlist-helper/.next/standalone/
COPY --from=frontend-build /app/setloader/setlist-helper/.next/static ./setlist-helper/.next/standalone/.next/static/
COPY --from=frontend-build /app/setloader/setlist-helper/public ./setlist-helper/.next/standalone/public/

COPY --from=forge-build /app/flyer-forge/.next/standalone ./flyer-forge/
COPY --from=forge-build /app/flyer-forge/.next/static ./flyer-forge/.next/static/
COPY --from=forge-build /app/flyer-forge/public ./flyer-forge/public/
COPY --from=forge-build /app/flyer-forge/migrations ./flyer-forge/migrations/
# Band name + logo previews; the logo originals are read from /app/gig-flyers/assets/logos.
COPY --from=forge-build /app/flyer-forge/seed ./flyer-forge/seed/
# PGlite loads its WASM and data files from disk at runtime, which file tracing can miss.
COPY --from=forge-build /app/flyer-forge/node_modules/@electric-sql/pglite ./flyer-forge/node_modules/@electric-sql/pglite/
COPY --from=forge-build /app/flyer-forge/node_modules/pg ./flyer-forge/node_modules/pg/

COPY nginx.conf /app/nginx.conf
COPY supervisord/bandtools.conf /etc/supervisor/conf.d/bandtools.conf
COPY scripts/fly-entrypoint.sh /app/scripts/fly-entrypoint.sh
COPY scripts/write_build_info.py /app/scripts/write_build_info.py
RUN chmod +x /app/scripts/fly-entrypoint.sh

ENV BANDTOOLS_GIT_SHA=${BANDTOOLS_GIT_SHA} \
    BANDTOOLS_BUILD_NUMBER=${BANDTOOLS_BUILD_NUMBER} \
    BANDTOOLS_BUILD_TIME=${BANDTOOLS_BUILD_TIME} \
    BANDTOOLS_DEPLOY_ENV=${BANDTOOLS_DEPLOY_ENV} \
    BANDTOOLS_BUILD_LABEL=${BANDTOOLS_BUILD_LABEL}
RUN python3 /app/scripts/write_build_info.py

ENV PORT=8090
ENV BACKEND_PORT=8002
ENV FRONTEND_PORT=3000
ENV FLYERS_PORT=8080
ENV FLYER_FORGE_PORT=3100
ENV FLYER_FORGE_URL=/forge/
ENV DATA_DIR=/data
ENV NODE_ENV=production
ENV PYTHONUNBUFFERED=1

EXPOSE 8090

ENTRYPOINT ["/app/scripts/fly-entrypoint.sh"]
CMD ["supervisord", "-c", "/etc/supervisor/conf.d/bandtools.conf"]
