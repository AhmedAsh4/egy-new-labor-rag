# React front end: build with Node, serve with nginx. Build context is the repo root.

# ---- deps: packages + source ---------------------------------------------
FROM node:22-alpine AS deps
WORKDIR /app
# Lock file first, so a code change does not reinstall every package.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./

# ---- test: type check + vitest (`docker compose run --rm web-test`) -------
FROM deps AS test
CMD ["sh", "-c", "npm run typecheck && npm test"]

# ---- build: static files --------------------------------------------------
FROM deps AS build
# Baked in at build time (Vite). "/api" means "same site": nginx below forwards it to the api container.
ARG VITE_API_URL=/api
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

# ---- serve ----------------------------------------------------------------
FROM nginx:1.27-alpine AS serve
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
