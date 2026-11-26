# Build the React app, then serve dist/ from Nginx. The Nginx config is mounted by
# docker-compose.prod.yml from deploy/nginx.conf.
FROM node:24-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:stable-alpine
COPY --from=build /src/dist /usr/share/nginx/html
