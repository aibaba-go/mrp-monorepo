# Frontend images (mrp-fe-<APP>). Build context: repository root.
#   docker build -f scripts/docker/frontend.Dockerfile --build-arg APP=web-pc .
FROM node:24-alpine AS build
RUN corepack enable
WORKDIR /repo
# Packages first: this layer is shared by the applications and reused until the lockfile changes.
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
RUN pnpm fetch
COPY . .
ARG APP
RUN test -n "$APP" \
    && pnpm install --offline --frozen-lockfile --filter "@mrp/${APP}..." \
    && pnpm --filter "@mrp/${APP}" build

FROM nginx:stable-alpine
ARG APP
COPY scripts/docker/nginx-static.conf /etc/nginx/conf.d/default.conf
COPY --from=build /repo/apps/${APP}/dist /usr/share/nginx/html
EXPOSE 8080
