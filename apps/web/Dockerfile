# syntax=docker/dockerfile:1
# Build context: repository root (pnpm workspace).
FROM node:22-alpine AS base
ENV PNPM_HOME=/pnpm PATH=/pnpm:$PATH NEXT_TELEMETRY_DISABLED=1
RUN npm install -g pnpm@12.21.0
WORKDIR /repo

FROM base AS deps
COPY pnpm-lock.yaml pnpm-workspace.yaml package.json ./
COPY apps/web/package.json apps/web/
COPY packages/config/package.json packages/config/
RUN pnpm install --frozen-lockfile --filter @kvl/web...

FROM deps AS build
COPY packages/config packages/config
COPY apps/web apps/web
RUN pnpm --filter @kvl/web build

FROM node:22-alpine AS runtime
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app
RUN addgroup -S kvl && adduser -S -G kvl -u 10001 kvl
COPY --from=build --chown=kvl:kvl /repo/apps/web/.next/standalone ./
COPY --from=build --chown=kvl:kvl /repo/apps/web/.next/static ./apps/web/.next/static
COPY --from=build --chown=kvl:kvl /repo/apps/web/public ./apps/web/public
USER kvl
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
