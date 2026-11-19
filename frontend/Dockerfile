# ---- build stage: compile the React app ------------------------------------
# glibc (not alpine): Rollup's native parser overflows musl's small thread stack.
# This stage is thrown away, so its size doesn't matter. Vite 8 needs Node >= 22.12.
FROM node:22.23.5-trixie-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# ---- runtime stage: static files served by unprivileged nginx --------------
# nginx-unprivileged runs as uid 101 (non-root) out of the box.
FROM nginxinc/nginx-unprivileged:1.30.6-alpine3.24

# Only ${API_KEY} may be substituted into the config template; nginx's own
# $variables (and any other env var) are left untouched.
ENV NGINX_ENVSUBST_FILTER=^API_KEY$ \
    API_KEY_FILE=/run/gauntlet/api_key

USER root
COPY docker/default.conf.template /etc/nginx/templates/default.conf.template
COPY docker/proxy_params.inc /etc/nginx/proxy_params.inc
COPY docker/15-load-api-key.envsh /docker-entrypoint.d/15-load-api-key.envsh
COPY --from=build /app/dist /usr/share/nginx/html
# Apply Alpine security updates (base images lag behind them) and drop curl,
# which nothing uses (the health check uses busybox wget).
# Explicit modes (COPY --chmod would also apply to the created directories).
# Everything is root-owned and read-only for the nginx user.
RUN apk upgrade --no-cache \
 && apk del --no-cache curl \
 && chmod 0755 /etc/nginx/templates \
 && chmod 0644 /etc/nginx/templates/default.conf.template /etc/nginx/proxy_params.inc \
 && chmod 0755 /docker-entrypoint.d/15-load-api-key.envsh \
 && find /usr/share/nginx/html -type d -exec chmod 0755 {} + \
 && find /usr/share/nginx/html -type f -exec chmod 0644 {} +

USER 101
EXPOSE 3000

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:3000/healthz || exit 1
