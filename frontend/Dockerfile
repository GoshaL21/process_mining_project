# Build stage. Debian-based on purpose: TypeScript 7 ships no musl (Alpine) binary.
FROM node:22-slim AS build

WORKDIR /app

# Dependencies first: this layer is rebuilt only when the lockfile changes.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# The backend URL is compiled into the bundle. "/api" is the same-origin path
# that nginx forwards to the backend (see nginx.conf).
ARG VITE_API_URL=/api
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

# Runtime stage: static files + reverse proxy to the backend.
FROM nginx:stable-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
