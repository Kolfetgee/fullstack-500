FROM node:22-bookworm-slim AS ui
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-trixie AS python_runtime
FROM postgres:18-trixie
COPY --from=python_runtime /usr/local/ /usr/local/
ENTRYPOINT []
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ENVIRONMENT=production CORS_ORIGINS=""
WORKDIR /srv/backend
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 libffi8 libsqlite3-0 libbz2-1.0 liblzma5 ca-certificates && ldconfig && python -c "import ssl, ctypes, sqlite3" && pg_dump --version && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/alembic.ini backend/serve.py ./
COPY backend/alembic alembic
COPY backend/app app
COPY --from=ui /src/dist /srv/frontend/dist
USER 10001:10001
CMD ["python", "serve.py"]
