# Build the React app, then serve dist/ from Nginx on port 80. This Nginx only serves
# static files; the host Nginx (deploy/nginx.conf) terminates TLS and proxies to it.
FROM node:24-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
