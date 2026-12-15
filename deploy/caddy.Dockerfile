# 官方 Caddy 沒有內建限流，用 xcaddy 加上 caddy-ratelimit 外掛
FROM caddy:2-builder AS builder
RUN xcaddy build --with github.com/mholt/caddy-ratelimit

FROM caddy:2-alpine
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
