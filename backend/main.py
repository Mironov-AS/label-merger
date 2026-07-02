import os
import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.merger import merge_labels, parse_assembly_list

UPLOAD_DIR = Path(tempfile.gettempdir()) / "label_merger"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    yield
    # при завершении сервера можно почистить директорию
    if UPLOAD_DIR.exists():
        shutil.rmtree(UPLOAD_DIR, ignore_errors=True)


app = FastAPI(title="Label Merger", lifespan=lifespan)

# В production (Docker) фронтенд раздаётся как статика с того же origin,
# поэтому CORS не нужен. В dev-режиме разрешаем Vite dev-сервер.
if os.getenv("ENV", "development") == "development":
    _default_origins = [
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://0.0.0.0:5175",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://0.0.0.0:5173",
    ]
    _allowed_origins = [
        origin.strip()
        for origin in os.getenv("ALLOWED_ORIGINS", ",".join(_default_origins)).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def _save_upload(upload: UploadFile, name: str) -> Path:
    job_id = uuid.uuid4().hex
    dest_dir = UPLOAD_DIR / job_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(upload.filename or "file.pdf").suffix or ".pdf"
    dest = dest_dir / f"{name}{suffix}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(upload.file, f)
    return dest


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/process")
async def process_pdfs(
    assembly_pdf: UploadFile = File(...),
    tickets_pdf: UploadFile = File(...),
):
    if not assembly_pdf.filename or not assembly_pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(400, detail="Лист подбора должен быть PDF")
    if not tickets_pdf.filename or not tickets_pdf.filename.lower().endswith(".pdf"):
        raise HTTPException(400, detail="Этикетки должны быть PDF")

    assembly_path = _save_upload(assembly_pdf, "assembly")
    tickets_path = _save_upload(tickets_pdf, "tickets")

    try:
        # Проверим, что лист подбора вообще парсится
        items = parse_assembly_list(str(assembly_path))
        output = merge_labels(str(assembly_path), str(tickets_path))
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, detail=f"Ошибка обработки PDF: {exc}") from exc
    finally:
        # временные файлы больше не нужны
        try:
            shutil.rmtree(assembly_path.parent, ignore_errors=True)
        except Exception:
            pass

    filename = Path(tickets_pdf.filename).stem + "_merged.pdf"
    return StreamingResponse(
        output,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}"
        },
    )


# В production раздаём собранный фронтенд. В development StaticFiles не мешает,
# потому что dev-сервер Vite обращается напрямую к своему origin.
_static_dir = Path(__file__).parent.parent / "frontend" / "dist"
if _static_dir.exists():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")
