# 1. Build the React app.
FROM node:24-slim AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend .
COPY backend/app/terminology.json /backend/app/
RUN npm run build

# 2. Serve it from the Python API.
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY backend/app ./app
COPY backupwrap ./backupwrap
COPY --from=frontend /app/dist ./static
RUN useradd --system app
USER app
ENV PYTHONUNBUFFERED=1
EXPOSE 3000
# Forwarding headers are read by the application, and only from BACKUPWRAP_TRUSTED_PROXIES.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3000", "--no-proxy-headers"]
