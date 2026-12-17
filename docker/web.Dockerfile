# Exercise 4: the React front end, built with Node and served by nginx.
#   deps  -> node_modules + source
#   test  -> runs type check + vitest
#   build -> produces dist/ with VITE_API_URL baked in
#   serve -> nginx with only the built files (no Node in the final image)
# Build context is the repo root.

# ---- deps -----------------------------------------------------------------
# TODO: FROM node:22-alpine, stage name "deps", workdir /app
# TODO: copy frontend/package.json and frontend/package-lock.json first, then run npm ci
# TODO: copy the rest of frontend/

# ---- test -----------------------------------------------------------------
# TODO: stage "test" FROM deps; CMD runs: npm run typecheck && npm test
# Gotcha: if this stage inherits VITE_API_URL, one test fails. Where must the ENV line go?

# ---- build ----------------------------------------------------------------
# TODO: stage "build" FROM deps
# TODO: ARG VITE_API_URL with default /api, then ENV VITE_API_URL=${VITE_API_URL}
#       (Vite reads it at BUILD time, not at run time)
# TODO: RUN npm run build   (output goes to /app/dist)

# ---- serve ----------------------------------------------------------------
# TODO: stage "serve" FROM nginx:1.27-alpine
# TODO: copy docker/nginx.conf to /etc/nginx/conf.d/default.conf
# TODO: copy /app/dist from the build stage to /usr/share/nginx/html   (COPY --from=...)
# TODO: document port 80
