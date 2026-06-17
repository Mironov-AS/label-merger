import fitz
import re
import io
from pathlib import Path
from typing import List, Dict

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


# Размер итоговой этикетки: 120 x 75 мм
_LABEL_WIDTH_PT = 120 * 72 / 25.4
_LABEL_HEIGHT_PT = 75 * 72 / 25.4


def _fit_text_full(
    text: str,
    font: fitz.Font,
    max_width: float,
    max_height: float,
    max_fontsize: int = 16,
    min_fontsize: int = 7,
    line_spacing: float = 1.3,
) -> tuple[int, List[str]]:
    """Подбирает максимальный размер шрифта и переносит текст в заданную область
    так, чтобы весь текст поместился полностью без сокращений."""
    for fs in range(max_fontsize, min_fontsize - 1, -1):
        line_h = fs * line_spacing
        wrapped = _wrap_text_to_lines(text, font, fs, max_width)
        total_h = len(wrapped) * line_h
        if total_h <= max_height:
            return fs, wrapped
    # Если ничего не подошло — возвращаем минимальный шрифт с переносом
    fs = min_fontsize
    line_h = fs * line_spacing
    wrapped = _wrap_text_to_lines(text, font, fs, max_width)
    return fs, wrapped


def merge_labels(assembly_path: str, tickets_path: str) -> io.BytesIO:
    """Основной pipeline: парсит лист подбора, сопоставляет и генерирует PDF
    с итоговыми этикетками размером 120 x 75 мм.

    Оригинальная этикетка с QR-кодом (58 x 40 мм) вписывается слева без
    изменения масштаба. Справа добавляется полный артикул и наименование
    товара, подобранные по размеру области.
    """

    assembly_items = parse_assembly_list(assembly_path)
    matches = match_tickets(tickets_path, assembly_items)

    src_doc = fitz.open(tickets_path)
    out_doc = fitz.open()

    font_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
    font_bold_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    font = fitz.Font(fontfile=font_path)
    font_bold = fitz.Font(fontfile=font_bold_path)

    # Отступы внутри большой этикетки
    margin = 8

    for match in matches:
        if not match["matched"]:
            continue

        new_page = out_doc.new_page(width=_LABEL_WIDTH_PT, height=_LABEL_HEIGHT_PT)
        new_page.insert_font(fontname="liberation", fontfile=font_path)
        new_page.insert_font(fontname="liberation_bold", fontfile=font_bold_path)

        src_page = src_doc.load_page(match["page"])
        src_rect = src_page.rect

        # Создаём временную страницу, на которой исходная этикетка
        # повёрнута влево на 90°. После поворота ширина/высота меняются местами.
        rot_doc = fitz.open()
        rot_page = rot_doc.new_page(width=src_rect.height, height=src_rect.width)
        rot_page.show_pdf_page(rot_page.rect, src_doc, match["page"], rotate=90)

        # Вписываем повёрнутую этикетку слева, по вертикали по центру
        rot_w = src_rect.height
        rot_h = src_rect.width
        target_rect = fitz.Rect(
            margin,
            (_LABEL_HEIGHT_PT - rot_h) / 2,
            margin + rot_w,
            (_LABEL_HEIGHT_PT + rot_h) / 2,
        )
        new_page.show_pdf_page(target_rect, rot_doc, 0)
        rot_doc.close()

        # Область для текста справа от этикетки
        text_x = target_rect.x1 + margin
        text_w = _LABEL_WIDTH_PT - text_x - margin
        text_y = margin
        text_h = _LABEL_HEIGHT_PT - 2 * margin

        article = match["article"]
        name = match["name"]
        article_label = f"Артикул: {article}"

        # Подбираем размер шрифта, чтобы артикул и название поместились полностью
        fs = 8
        line_h = fs * 1.3
        name_lines = _wrap_text_to_lines(name, font, fs, text_w)
        for candidate_fs in range(24, 7, -1):
            candidate_line_h = candidate_fs * 1.3
            candidate_name_lines = _wrap_text_to_lines(name, font, candidate_fs, text_w)
            total_lines = 1 + len(candidate_name_lines)
            if font_bold.text_length(article_label, candidate_fs) > text_w:
                continue
            if total_lines * candidate_line_h <= text_h:
                fs = candidate_fs
                line_h = candidate_line_h
                name_lines = candidate_name_lines
                break

        current_y = text_y + fs

        # Первая строка — артикул жирным
        new_page.insert_text(
            (text_x, current_y),
            article_label,
            fontsize=fs,
            fontname="liberation_bold",
            color=(0, 0, 0),
        )
        current_y += line_h

        # Остальные строки — название товара
        for line in name_lines:
            new_page.insert_text(
                (text_x, current_y),
                line,
                fontsize=fs,
                fontname="liberation",
                color=(0, 0, 0),
            )
            current_y += line_h

    output = io.BytesIO()
    out_doc.save(output)
    out_doc.close()
    src_doc.close()
    output.seek(0)
    return output
