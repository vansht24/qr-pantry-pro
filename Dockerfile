FROM node:22-bookworm-slim AS frontend
WORKDIR /src
COPY package*.json ./
RUN npm ci --legacy-peer-deps --no-audit
COPY client client
COPY shared shared
COPY vite.config.ts tailwind.config.ts postcss.config.js tsconfig.json ./
RUN npm run build:client

FROM nginx:alpine AS web
COPY --from=frontend /src/dist/public/ /usr/share/nginx/html/
COPY nginx/nginx.conf /etc/nginx/nginx.conf

FROM python:3.13-slim AS api
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=5000
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 pantry
COPY backend backend
COPY alembic.ini ./
COPY --from=frontend /src/dist/public/ dist/public/
USER pantry
EXPOSE 5000
CMD ["sh","-c","exec uvicorn backend.main:app --host 0.0.0.0 --port \"$PORT\" --no-access-log"]
