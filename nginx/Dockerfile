FROM node:16-bullseye AS build
WORKDIR /ui
COPY . .
RUN npm install --legacy-peer-deps --no-audit --no-fund && npm run build:prod
FROM nginx:1.28-otel
RUN set -eu; mod="$(find /usr/lib/nginx/modules -name '*otel*so' | head -1)"; test -n "$mod"; \
    if ! grep -Eq '^[[:space:]]*load_module.*otel' /etc/nginx/nginx.conf; then sed -i "1iload_module $mod;" /etc/nginx/nginx.conf; fi; nginx -t
COPY --from=build /ui/dist/ /usr/share/nginx/html/
