# Tiny reverse proxy that gives the whole stack one public port (see nginx.conf). Config is baked in,
# so the stack needs no host bind mounts (the KVL hosting panel refuses them).
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/nginx.conf
USER nginx
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=10 CMD wget -qO- http://127.0.0.1:8080/edge-health >/dev/null || exit 1
