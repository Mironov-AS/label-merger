# Сборка этикеток

Веб-сервис для объединения листа подбора Ozon и PDF с этикетками.

## Что делает

1. Пользователь загружает два PDF-файла:
   - **Лист подбора** — список заказов с номером отправления, названием товара и артикулом.
   - **Этикетки** — PDF, где каждая страница — этикетка с QR-кодом и номером заказа.
2. Сервис сопоставляет страницы этикеток с заказами из листа подбора по полю **номер отправления**.
3. На каждую этикетку добавляется белый блок в правом нижнем углу с артикулом и названием товара.
4. Размер страниц этикеток остаётся неизменным.
5. Пользователь видит итоговый PDF в браузере и может скачать его.

## Стек

- Backend: Python 3 + FastAPI + PyMuPDF
- Frontend: React + Vite

## Структура

```
label-merger/
├── backend/
│   ├── main.py           # FastAPI endpoints
│   ├── merger.py         # Обработка PDF
│   └── requirements.txt  # Python-зависимости
├── frontend/
│   ├── src/
│   │   ├── App.jsx       # Интерфейс
│   │   ├── App.css
│   │   ├── main.jsx
│   │   └── index.css
│   ├── package.json
│   └── vite.config.js
├── venv/                 # Python virtual environment
└── pyrightconfig.json
```

## Запуск для разработки

```bash
# Backend
cd backend
source ../venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8081

# Frontend (в другом процессе)
cd frontend
npm run dev -- --host 0.0.0.0 --port 5175
```

Frontend доступен на порту `5175`, API проксируется с `/api` на `localhost:8081`.

## Переменные окружения

- `ALLOWED_ORIGINS` — список разрешённых origins для CORS через запятую. По умолчанию настроены адреса dev-сервера Vite.
