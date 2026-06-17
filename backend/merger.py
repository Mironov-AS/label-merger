import fitz
import re
import io
from pathlib import Path
from typing import List, Dict, Optional, Tuple

ASSEMBLY_ORDER_PATTERN = re.compile(r"\d{5,}-\d{3,}-\d+")
ARTICLE_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+$")


def parse_assembly_list(pdf_path: str) -> List[Dict[str, str]]:
    """Извлекает из листа подбора номер отправления, название товара и артикул."""
    doc = fitz.open(pdf_path)
    text = ""
    for page in doc:
        text += page.get_text()
    doc.close()

    lines = [ln.strip() for ln in text.splitlines()]
    items: List[Dict[str, str]] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        if ASSEMBLY_ORDER_PATTERN.fullmatch(line):
            order_id = line
            i += 1

            # пропускаем пустые строки / ячейку "Фото"
            while i < len(lines) and lines[i] == "":
                i += 1

            name_lines: List[str] = []
            article = ""
            while i < len(lines):
                candidate = lines[i]
                if ARTICLE_PATTERN.fullmatch(candidate):
                    article = candidate
                    i += 1
                    break
                name_lines.append(candidate)
                i += 1

            # количество
            while i < len(lines) and lines[i] == "":
                i += 1
            qty = lines[i] if i < len(lines) else ""
            i += 1

            # номер этикетки
            while i < len(lines) and lines[i] == "":
                i += 1
            label_num = lines[i] if i < len(lines) else ""
            i += 1

            items.append(
                {
                    "order_id": order_id,
                    "name": " ".join(name_lines),
                    "article": article,
                    "qty": qty,
                    "label_num": label_num,
                }
            )
        else:
            i += 1

    if not items:
        raise ValueError("Не удалось распознать таблицу в листе подбора.")
    return items


def _normalize_order_id(text: str) -> str:
    """Убирает из текста всё, кроме цифр и дефисов."""
    return re.sub(r"[^\d\-]", "", text)


def match_tickets(tickets_path: str, assembly_items: List[Dict[str, str]]) -> List[Dict]:
    """Сопоставляет каждую страницу PDF с этикетками с заказом из листа подбора."""
    doc = fitz.open(tickets_path)
    matches = []
    unmatched_pages = []

    for page_idx in range(len(doc)):
        page = doc.load_page(page_idx)
        text = page.get_text()
        clean = _normalize_order_id(text)

        matched_item = None
        for item in assembly_items:
            order_id_clean = _normalize_order_id(item["order_id"])
            if order_id_clean and order_id_clean in clean:
                matched_item = item
                break

        if matched_item:
            matches.append(
                {
                    "page": page_idx,
                    "order_id": matched_item["order_id"],
                    "article": matched_item["article"],
                    "name": matched_item["name"],
                    "matched": True,
                }
            )
        else:
            unmatched_pages.append(page_idx)
            matches.append(
                {
                    "page": page_idx,
                    "order_id": None,
                    "article": None,
                    "name": None,
                    "matched": False,
                }
            )

    doc.close()

    if all(not m["matched"] for m in matches):
        raise ValueError(
            "Не удалось сопоставить ни одну этикетку с листом подбора. "
            "Проверьте, что номера заказов в обоих файлах совпадают."
        )

    return matches


def _wrap_text_to_lines(text: str, font: fitz.Font, fontsize: float, max_width: float) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = ""
    for w in words:
        trial = current + (" " if current else "") + w
        if font.text_length(trial, fontsize=fontsize) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = w
    if current:
        lines.append(current)
    return lines


def _add_info_to_page(
    page: fitz.Page,
    article: str,
    name: str,
    order_id: str,
) -> None:
    """Добавляет на страницу этикетки блок с артикулом и названием товара."""
    # Область в правом нижнем углу, ниже QR-кода и не перекрывающая основные элементы.
    margin_x = 72
    end_x = 160
    top_y = 92
    bottom_y = 110
    width = end_x - margin_x
    height = bottom_y - top_y

    bg_rect = fitz.Rect(margin_x, top_y, end_x, bottom_y)
    page.draw_rect(bg_rect, color=(1, 1, 1), fill=(1, 1, 1))
    page.draw_rect(bg_rect, color=(0, 0, 0), fill=None, width=0.5)

    font_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
    font_bold_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    font = fitz.Font(fontfile=font_path)
    font_bold = fitz.Font(fontfile=font_bold_path)

    page.insert_font(fontname="liberation", fontfile=font_path)
    page.insert_font(fontname="liberation_bold", fontfile=font_bold_path)

    max_fontsize = 7
    min_fontsize = 4
    chosen_fs = min_fontsize
    chosen_lines: List[str] = []

    for fs in range(max_fontsize, min_fontsize - 1, -1):
        line_height = fs + 1
        article_line = f"Артикул: {article}"
        name_lines = _wrap_text_to_lines(name, font, fs, width - 4)
        lines = [article_line] + name_lines[:2]
        total_h = len(lines) * line_height
        if total_h <= height - 2:
            chosen_fs = fs
            chosen_lines = lines
            break

    if not chosen_lines:
        fs = min_fontsize
        article_line = f"Артикул: {article}"
        name_lines = _wrap_text_to_lines(name, font, fs, width - 4)
        lines = [article_line] + name_lines[:2]
        chosen_lines = []
        for line in lines:
            if font.text_length(line, fontsize=fs) <= width - 4:
                chosen_lines.append(line)
            else:
                lo, hi = 0, len(line)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if font.text_length(line[:mid] + "…", fontsize=fs) <= width - 4:
                        lo = mid
                    else:
                        hi = mid - 1
                chosen_lines.append(line[:lo] + "…")
    else:
        fs = chosen_fs

    line_height = fs + 1
    total_h = len(chosen_lines) * line_height
    start_y = top_y + (height - total_h) / 2 + fs

    for idx, line in enumerate(chosen_lines):
        fn = "liberation_bold" if idx == 0 else "liberation"
        page.insert_text(
            (margin_x + 2, start_y + idx * line_height),
            line,
            fontsize=fs,
            fontname=fn,
            color=(0, 0, 0),
        )


def merge_labels(assembly_path: str, tickets_path: str) -> io.BytesIO:
    """Основной pipeline: парсит лист подбора, сопоставляет и генерирует PDF."""
    assembly_items = parse_assembly_list(assembly_path)
    matches = match_tickets(tickets_path, assembly_items)

    doc = fitz.open(tickets_path)
    for page_idx, match in enumerate(matches):
        if match["matched"]:
            _add_info_to_page(
                doc.load_page(page_idx),
                match["article"],
                match["name"],
                match["order_id"],
            )

    output = io.BytesIO()
    doc.save(output)
    doc.close()
    output.seek(0)
    return output
