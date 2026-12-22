# frontend/Dockerfile
# Kaam: React app ko build karke nginx (web server) me daalna.
# 2 stage hain:
#   Stage 1 (build): Node se "npm run build" -> dist/ folder me plain HTML/CSS/JS banta hai
#   Stage 2 (serve): sirf dist/ ko chhote nginx image me daalo (Node ki zaroorat nahi -> image chhota)
# Kahan use: docker-compose.yml ka "frontend" service.

# ---------- Stage 1: build ----------
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# ---------- Stage 2: serve ----------
FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
