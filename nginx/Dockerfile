FROM node:16-bullseye AS build
WORKDIR /ui
COPY . .
RUN npm install --legacy-peer-deps --no-audit --no-fund && npm run build:prod
FROM nginx:1.28-alpine
COPY --from=build /ui/dist/ /usr/share/nginx/html/
