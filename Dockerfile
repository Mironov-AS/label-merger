# syntax=docker/dockerfile:1

# ===========================
# Stage 1: Build frontend
# ===========================
FROM node:22-alpine AS frontend-builder

WORKDIR /app/frontend

# Копируем зависимости и собираем фронтенд
COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ===========================
# Stage 2: Python backend
# ===========================
FROM python:3.14-slim AS backend

# Устанавливаем системные зависимости, нужные для PyMuPDF
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libffi-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Копируем backend
COPY backend/requirements.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/

# Копируем собранный фронтенд из первого stage
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Переменные окружения
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENV=production

EXPOSE 8080

# Запуск FastAPI
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080"]
