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
        match = ASSEMBLY_ORDER_PATTERN.search(line)
        if match:
            # В строках вида "10 80088573-0133-5" номер позиции и номер
            # отправления могут идти подряд, поэтому ищем порядковый
            # номер заказа поиском по подстроке, а не полным совпадением.
            order_id = match.group(0)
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


def _detect_ozone_fontsize(page: fitz.Page, default: float = 10.0) -> float:
    """Определяет размер шрифта текста Ozon/Ozone/Озон на исходной этикетке.

    Берёт максимальный размер среди найденных вхождений, чтобы попасть
    на логотип, а не на мелкий повторяющийся текст.
    """
    candidates: List[float] = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "")
                if "ozon" in text.lower() or "озон" in text.lower():
                    size = span.get("size")
                    if size:
                        candidates.append(float(size))
    if candidates:
        return max(candidates)
    return default


def merge_labels(assembly_path: str, tickets_path: str) -> io.BytesIO:
    """Основной pipeline: парсит лист подбора, сопоставляет и генерирует PDF
    с итоговыми этикетками размером 120 x 75 мм.

    Итоговая этикетка разделена вертикальной линией пополам. В левую
    половину вписана исходная этикетка со штрихкодом/QR-кодом, повёрнутая
    на 90° влево и масштабированная с сохранением пропорций на всю
    левую область. В правую половину добавлены горизонтальный артикул
    и наименование товара, подобранные по размеру области.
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
    # Толщина разделительной линии (пт)
    divider_width = 0.75
    # Разрешение рендера повернутой исходной этикетки (dpi)
    sticker_dpi = 300

    for match in matches:
        if not match["matched"]:
            continue

        new_page = out_doc.new_page(width=_LABEL_WIDTH_PT, height=_LABEL_HEIGHT_PT)
        new_page.insert_font(fontname="liberation", fontfile=font_path)
        new_page.insert_font(fontname="liberation_bold", fontfile=font_bold_path)

        src_page = src_doc.load_page(match["page"])
        src_rect = src_page.rect

        # Используем размер шрифта логотипа Ozon как единый размер для
        # артикула и наименования, чтобы шрифт в правом блоке был
        # одинаковым на всех итоговых этикетках.
        fs = _detect_ozone_fontsize(src_page, default=10.0)
        # Ограничиваем разумными пределами, если распознавание дало выброс.
        fs = max(7.0, min(18.0, fs))

        # Поворачиваем исходную этикетку на 90° влево через /Rotate
        # и рендерим её в pixmap. В новых версиях PyMuPDF атрибут /Rotate
        # не учитывается при show_pdf_page(), поэтому используем явный
        # pixmap-рендер, а затем вставляем результат как изображение.
        src_page.set_rotation(-90)
        rot_pix = src_page.get_pixmap(dpi=sticker_dpi, alpha=False)

        # Размеры повёрнутой этикетки (для contain-фита)
        rot_w = src_rect.height
        rot_h = src_rect.width

        # Линия раздела — ровно посередине итоговой этикетки, от края до края.
        half_x = _LABEL_WIDTH_PT / 2
        new_page.draw_line(
            (half_x, 0),
            (half_x, _LABEL_HEIGHT_PT),
            color=(0, 0, 0),
            width=divider_width,
        )

        # Левая область: вписанная повёрнутая этикетка со штрихкодом
        left_x0 = margin
        left_x1 = half_x - margin
        left_y0 = margin
        left_y1 = _LABEL_HEIGHT_PT - margin
        left_w = left_x1 - left_x0
        left_h = left_y1 - left_y0

        # Масштабируем повёрнутую этикетку так, чтобы она целиком
        # помещалась в левую область с сохранением пропорций
        # (contain-режим). Этикетка центрируется внутри области.
        scale = min(left_w / rot_w, left_h / rot_h)
        fit_w = rot_w * scale
        fit_h = rot_h * scale
        fit_x = left_x0 + (left_w - fit_w) / 2
        fit_y = left_y0 + (left_h - fit_h) / 2
        new_page.insert_image(
            fitz.Rect(fit_x, fit_y, fit_x + fit_w, fit_y + fit_h),
            pixmap=rot_pix,
            keep_proportion=False,
        )

        # Правая область: горизонтальный текст (артикул + наименование)
        text_x = half_x + margin
        text_y_top = margin
        text_w = _LABEL_WIDTH_PT - text_x - margin

        article = match["article"]
        name = match["name"]
        article_label = f"Артикул: {article}"

        # Размер шрифта уже зафиксирован по логотипу Ozon.
        line_h = fs * 1.3

        # Переносим артикул и название по ширине, но размер шрифта
        # остаётся неизменным — такой же, как у логотипа Ozon.
        article_lines = _wrap_text_to_lines(article_label, font_bold, fs, text_w)
        name_lines = _wrap_text_to_lines(name, font, fs, text_w)

        current_y = text_y_top + fs

        # Артикул — жирным
        for line in article_lines:
            new_page.insert_text(
                (text_x, current_y),
                line,
                fontsize=fs,
                fontname="liberation_bold",
                color=(0, 0, 0),
            )
            current_y += line_h

        # Название товара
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
