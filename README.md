# Сборка этикеток

Веб-сервис для объединения листа подбора Ozon и PDF с этикетками.

## Что делает

1. Пользователь загружает два PDF-файла:
   - **Лист подбора** — список заказов с номером отправления, названием товара и артикулом.
   - **Этикетки** — PDF, где каждая страница — этикетка с QR-кодом и номером заказа.
2. Сервис сопоставляет страницы этикеток с заказами из листа подбора по полю **номер отправления**.
3. Исходная этикетка с QR-кодом (58×40 мм) вписывается в итоговую этикетку размером **120×75 мм**, поворачивается влево на 90° (чтобы весь текст был горизонтальным).
4. В свободное место добавляется полный **артикул** и полное **наименование товара** без сокращений.
5. Пользователь видит итоговый PDF в браузере и может скачать его.

## Стек

- Backend: Python 3 + FastAPI + PyMuPDF
- Frontend: React + Vite
- Контейнеризация: Docker + Docker Compose

## Структура

```
label-merger/
├── backend/
│   ├── main.py           # FastAPI endpoints
│   ├── merger.py         # Обработка PDF
│   └── requirements.txt  # Python-зависимости
├── frontend/
│   ├── src/              # React-приложение
│   ├── dist/             # Собранный фронтенд (генерируется при сборке)
│   ├── package.json
│   └── vite.config.js
├── Dockerfile            # Docker-образ
├── docker-compose.yml    # Docker Compose конфигурация
└── README.md
```

## Запуск через Docker Desktop (Windows)

### Вариант 1: Docker Compose (рекомендуется)

1. Установите [Docker Desktop для Windows](https://www.docker.com/products/docker-desktop/) и запустите его.
2. Откройте PowerShell или CMD в папке проекта.
3. Выполните:

```powershell
docker-compose up --build
```

4. Откройте в браузере: http://localhost:8080

### Вариант 2: Сборка и запуск вручную

```powershell
# Сборка образа
docker build -t label-merger .

# Запуск контейнера
docker run -p 8080:8080 label-merger
```

Откройте в браузере: http://localhost:8080

## Запуск для разработки (без Docker)

```bash
# Backend
cd backend
python -m venv ../venv
source ../venv/bin/activate  # Windows: ..\venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8081

# Frontend (в другом терминале)
cd frontend
npm install
npm run dev -- --host 0.0.0.0 --port 5175
```

Frontend доступен на порту `5175`, API проксируется с `/api` на `localhost:8081`.

## Переменные окружения

- `ENV` — `development` или `production`. В production CORS отключён, фронтенд раздаётся как статика.
- `ALLOWED_ORIGINS` — список разрешённых origins для CORS через запятую (только в development).
