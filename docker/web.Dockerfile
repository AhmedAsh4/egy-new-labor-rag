# React front end: build with Node, serve static files with unprivileged nginx. Build context is the repo root.

# ---- deps: packages + source ---------------------------------------------
FROM node:22-alpine AS deps
# Same layout as the repo: the tests (and tsc -b) read fixtures from ../tests/data.
WORKDIR /app/frontend
# Lock file first, so a code change does not reinstall every package.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY tests/data/ /app/tests/data/
COPY frontend/ ./

# ---- test: type check + vitest (`docker compose --profile test run --rm web-test`) ----
FROM deps AS test
CMD ["sh", "-c", "npm run typecheck && npm test"]

# ---- build: static files --------------------------------------------------
FROM deps AS build
# Baked in at build time (Vite). Same-site paths: the gateway routes them.
# public/search-dense.json, if the dense-index job wrote one, ships too (browser fallback).
ARG VITE_API_URL=/api
ARG VITE_RETRIEVAL_URL=/retrieval
ENV VITE_API_URL=${VITE_API_URL} VITE_RETRIEVAL_URL=${VITE_RETRIEVAL_URL}
RUN npm run build

# ---- serve ----------------------------------------------------------------
FROM nginxinc/nginx-unprivileged:1.27-alpine AS serve
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["wget", "-qO", "/dev/null", "http://127.0.0.1:8080/healthz"]
