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
FROM nginxinc/nginx-unprivileged:1.30.6-alpine3.24 AS runtime

# Only ${API_KEY} may be substituted into the config template; nginx's own
# $variables (and any other env var) are left untouched.
ENV NGINX_ENVSUBST_FILTER=^API_KEY$ \
    API_KEY_FILE=/run/gauntlet/api_key

USER root
# Package changes come first, before our files are copied in: installing or
# upgrading the nginx package rewrites /usr/share/nginx/html/index.html.
#
# TEMPORARY: the base image pins nginx=1.30.6-r1, which has fixable HIGH CVEs
# (CVE-2026-113425, -121810, -123007, -123633, -123634). Install nginx.org's
# 1.30.7-r1 build from nginx.org's own repo, signed by the key the base image
# already trusts; its sha512 is checked against the same KEY_SHA512 the base
# image's own build verifies. The "-r1" release is nginx.org's build (Alpine's
# own nginx package is "-r0" and is laid out differently).
# Remove this block and bump FROM once nginx-unprivileged:1.30.7-alpine3.24 exists.
ARG NGINX_VERSION=1.30.7
ARG NGINX_PKG_REL=r1
ARG NJS_VERSION=1.0.2
RUN echo "e09fa32f0a0eab2b879ccbbc4d0e4fb9751486eedda75e35fac65802cc9faa266425edf83e261137a2f4d16281ce2c1a5f4502930fe75154723da014214f0655  /etc/apk/keys/nginx_signing.rsa.pub" | sha512sum -c - \
 && apk add --no-cache --repository https://nginx.org/packages/alpine/v3.24/main \
      "nginx=${NGINX_VERSION}-${NGINX_PKG_REL}" \
      "nginx-module-geoip=${NGINX_VERSION}-${NGINX_PKG_REL}" \
      "nginx-module-image-filter=${NGINX_VERSION}-${NGINX_PKG_REL}" \
      "nginx-module-xslt=${NGINX_VERSION}-${NGINX_PKG_REL}" \
      "nginx-module-njs=${NGINX_VERSION}.${NJS_VERSION}-${NGINX_PKG_REL}" \
 # The base image's customised nginx.conf/default.conf are kept; drop the
 # stock copies apk saves beside them.
 && rm -f /etc/nginx/nginx.conf.apk-new /etc/nginx/conf.d/default.conf.apk-new \
 # Apply Alpine security updates (base images lag behind them) and drop curl,
 # which nothing uses (the health check uses busybox wget).
 && apk upgrade --no-cache \
 && apk del --no-cache curl

COPY docker/default.conf.template /etc/nginx/templates/default.conf.template
COPY docker/proxy_params.inc /etc/nginx/proxy_params.inc
COPY docker/15-load-api-key.envsh /docker-entrypoint.d/15-load-api-key.envsh
COPY --from=build /app/dist /usr/share/nginx/html
# Explicit modes (COPY --chmod would also apply to the created directories).
# Everything is root-owned and read-only for the nginx user.
RUN chmod 0755 /etc/nginx/templates \
 && chmod 0644 /etc/nginx/templates/default.conf.template /etc/nginx/proxy_params.inc \
 && chmod 0755 /docker-entrypoint.d/15-load-api-key.envsh \
 && find /usr/share/nginx/html -type d -exec chmod 0755 {} + \
 && find /usr/share/nginx/html -type f -exec chmod 0644 {} +

USER 101
EXPOSE 3000

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:3000/healthz || exit 1
