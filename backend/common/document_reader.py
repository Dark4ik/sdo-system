
import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.table import Table


# ============================================================
# РЕГУЛЯРНЫЕ ВЫРАЖЕНИЯ
# ============================================================

NUMBER_PATTERN = r"\d+(?:\.\d+)*"

TABLE_CAPTION_PATTERN = re.compile(
    r"^\s*таблица\b",
    re.IGNORECASE
)

IMAGE_CAPTION_PATTERN = re.compile(
    r"^\s*(?:рисунок|рис\.?|схема|диаграмма)\b",
    re.IGNORECASE
)

CAPTION_NUMBER_PATTERN = re.compile(
    r"(?<!\d)(" + NUMBER_PATTERN + r")(?!\d)"
)

TOC_LINE_PATTERN = re.compile(
    r"^\s*.{2,}(\.{3,}|_{3,})\s*\d+\s*$"
)


# ============================================================
# ТЕКСТ И АБЗАЦЫ
# ============================================================

def get_paragraph_text(paragraph: Paragraph) -> str:
    """Получение текста обычного абзаца."""
    try:
        return paragraph.text.strip()
    except Exception:
        return ""


def get_paragraph_style(paragraph: Paragraph) -> str:
    try:
        return paragraph.style.name if paragraph.style else ""
    except Exception:
        return ""


def is_heading_paragraph(paragraph: Paragraph) -> bool:
    """Определение заголовка по стилю Word."""
    style = get_paragraph_style(paragraph).lower()

    if style.startswith("heading"):
        return True

    if style.startswith("заголовок"):
        return True

    try:
        outline = paragraph._p.pPr
        if outline is not None and outline.outlineLvl is not None:
            return True
    except Exception:
        pass

    return False


def is_toc_style(paragraph: Paragraph) -> bool:
    style = get_paragraph_style(paragraph).lower()

    return (
        "toc" in style
        or "оглавление" in style
        or "содержание" in style
    )


def is_toc_line(text: str) -> bool:
    if not text:
        return False

    text_lower = text.lower().strip()

    if TOC_LINE_PATTERN.match(text):
        return True

    if (
        text_lower in ("содержание", "оглавление")
        or text_lower.startswith("содержание ")
    ):
        return True

    return False


def is_service_text(text: str) -> bool:
    """Простая фильтрация служебных строк."""
    if not text:
        return True

    cleaned = text.strip()

    if re.fullmatch(r"\d+", cleaned):
        return True

    if re.fullmatch(r"стр\.\s*\d+", cleaned, re.IGNORECASE):
        return True

    return False


# ============================================================
# TEXTBOX
# ============================================================

def extract_textboxes(paragraph: Paragraph) -> List[str]:
    """
    Извлечение текста из текстовых блоков Word.
    Обычный paragraph.text не всегда содержит текст из textbox.
    """
    result = []

    try:
        nodes = paragraph._p.xpath(".//w:txbxContent")

        for node in nodes:
            texts = node.xpath(".//w:t")
            value = "".join(
                item.text or ""
                for item in texts
            ).strip()

            if value:
                result.append(value)

    except Exception:
        pass

    return result


# ============================================================
# ПОДПИСИ ТАБЛИЦ И РИСУНКОВ
# ============================================================

def parse_caption(text: str) -> Dict[str, Optional[str]]:
    """
    Примеры:
        Таблица 3.1.1 Роли пользователей
        Таблица - Термины
        Таблица – Таблица 3.1.1 Роли пользователей
        Рисунок 3.2.1 Схема взаимодействия
    """
    text = (text or "").strip()

    result = {
        "caption": text or None,
        "caption_number": None,
        "caption_name": text or None
    }

    if not text:
        return result

    match = CAPTION_NUMBER_PATTERN.search(text)

    if match:
        number = match.group(1)
        result["caption_number"] = number

        name = text[match.end():].strip()
        name = re.sub(r"^[\s:–—-]+", "", name)

        if name:
            result["caption_name"] = name

    else:
        # Ненумерованная подпись сохраняется.
        name = re.sub(
            r"^\s*(?:таблица|рисунок|рис\.?|схема|диаграмма)\s*",
            "",
            text,
            flags=re.IGNORECASE
        )
        name = re.sub(r"^[\s:–—-]+", "", name)

        if name:
            result["caption_name"] = name

    return result


def is_table_caption(text: str) -> bool:
    return bool(TABLE_CAPTION_PATTERN.match(text or ""))


def is_image_caption(text: str) -> bool:
    return bool(IMAGE_CAPTION_PATTERN.match(text or ""))


# ============================================================
# ИЗВЛЕЧЕНИЕ ИЗОБРАЖЕНИЙ
# ============================================================

def extract_images_from_paragraph(
    paragraph: Paragraph,
    document_part,
    output_dir: Path,
    image_counter: Dict[str, int]
) -> List[Dict[str, Any]]:
    """
    Извлекает изображения из абзаца.

    Важно: функция вызывается даже тогда, когда paragraph.text пустой.
    Это необходимо для абзацев, содержащих только изображение.
    """
    images = []

    try:
        blips = paragraph._p.xpath(".//a:blip")
    except Exception:
        blips = []

    for blip in blips:
        relationship_id = (
            blip.get(qn("r:embed"))
            or blip.get(qn("r:link"))
        )

        if not relationship_id:
            continue

        try:
            image_part = document_part.related_parts.get(
                relationship_id
            )

            if image_part is None:
                continue

            image_bytes = image_part.blob

            if not image_bytes:
                continue

            image_hash = hashlib.sha1(image_bytes).hexdigest()

            extension = (
                image_part.content_type.split("/")[-1]
                if image_part.content_type
                else "png"
            )

            if extension == "jpeg":
                extension = "jpg"

            image_counter["value"] += 1

            filename = (
                "image_{}.{}".format(
                    image_counter["value"],
                    extension
                )
            )

            output_dir.mkdir(
                parents=True,
                exist_ok=True
            )

            image_path = output_dir / filename

            image_path.write_bytes(image_bytes)

            images.append({
                "filename": filename,
                "path": str(image_path),
                "caption": None,
                "caption_number": None,
                "caption_name": None,
                "ocr_text": "",
                "image_hash": image_hash
            })

        except Exception as error:
            print(
                "Ошибка извлечения изображения:",
                str(error)
            )

    return images


# ============================================================
# ТАБЛИЦЫ WORD
# ============================================================

def extract_table_rows(table: Table) -> List[List[str]]:
    """Извлекает таблицу как массив строк и ячеек."""
    rows = []

    for row in table.rows:
        cells = []

        for cell in row.cells:
            value = "\n".join(
                paragraph.text.strip()
                for paragraph in cell.paragraphs
                if paragraph.text.strip()
            )

            cells.append(value)

        rows.append(cells)

    return rows


def extract_table_cells(table: Table) -> List[List[str]]:
    return extract_table_rows(table)


def table_to_text(rows: List[List[str]]) -> str:
    """Преобразует таблицу в поисковый текст."""
    lines = ["[[TABLE_START]]"]

    for row in rows:
        lines.append(
            "\t".join(str(cell) for cell in row)
        )

    lines.append("[[TABLE_END]]")

    return "\n".join(lines)


# ============================================================
# ПРИВЯЗКА ПОДПИСЕЙ К ОБЪЕКТАМ
# ============================================================

def find_nearby_caption(
    elements: List[Dict[str, Any]],
    element_index: int,
    caption_type: str,
    distance: int = 3
) -> Optional[Dict[str, Optional[str]]]:
    """
    Ищет подпись рядом с таблицей или рисунком.

    Проверяет несколько элементов до и после объекта.
    """
    start = max(0, element_index - distance)
    end = min(len(elements), element_index + distance + 1)

    candidates = []

    for position in range(start, end):
        if position == element_index:
            continue

        element = elements[position]

        if element.get("type") != "paragraph":
            continue

        text = (element.get("text") or "").strip()

        if not text:
            continue

        if caption_type == "table" and is_table_caption(text):
            candidates.append((position, text))

        elif caption_type == "image" and is_image_caption(text):
            candidates.append((position, text))

    if not candidates:
        return None

    # Ближайшая подпись к объекту.
    candidates.sort(
        key=lambda item: abs(item[0] - element_index)
    )

    return parse_caption(candidates[0][1])


# ============================================================
# ОСНОВНОЕ ЧТЕНИЕ DOCX
# ============================================================

def read_docx_document(
    docx_path: str,
    cache_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Читает DOCX и возвращает единую структуру документа.

    Результат:
        filename
        filepath
        paragraphs
        headings
        tables
        images
        textboxes
        elements
        full_text
    """
    path = Path(docx_path)

    if not path.exists():
        raise FileNotFoundError(
            "DOCX-файл не найден: {}".format(path)
        )

    if path.suffix.lower() != ".docx":
        raise ValueError(
            "Поддерживаются только файлы .docx"
        )

    document = Document(str(path))

    if cache_dir:
        image_root = Path(cache_dir)
    else:
        image_root = path.parent / "extracted_cache"

    image_dir = image_root / path.stem

    image_counter = {"value": 0}

    paragraphs = []
    headings = []
    tables = []
    images = []
    textboxes = []
    elements = []
    full_text_parts = []

    current_heading = ""

    # --------------------------------------------------------
    # Обходим элементы документа в исходном порядке.
    # Это важно для сохранения контекста и подписей.
    # --------------------------------------------------------

    body = document.element.body

    for child in body.iterchildren():

        # ----------------------------------------------------
        # АБЗАЦ
        # ----------------------------------------------------

        if child.tag == qn("w:p"):
            paragraph = Paragraph(child, document)

            text = get_paragraph_text(paragraph)
            style = get_paragraph_style(paragraph)

            is_heading = is_heading_paragraph(paragraph)
            is_toc = (
                is_toc_style(paragraph)
                or is_toc_line(text)
            )

            # Изображения извлекаются ДО проверки пустого текста.
            paragraph_images = extract_images_from_paragraph(
                paragraph,
                document.part,
                image_dir,
                image_counter
            )

            images.extend(paragraph_images)

            paragraph_textboxes = extract_textboxes(
                paragraph
            )

            for textbox_text in paragraph_textboxes:
                textbox_item = {
                    "text": textbox_text,
                    "heading": current_heading,
                    "source": path.name
                }

                textboxes.append(textbox_item)

                elements.append({
                    "type": "textbox",
                    "text": textbox_text,
                    "heading": current_heading,
                    "source": path.name
                })

                if not is_toc:
                    full_text_parts.append(textbox_text)

            # Абзац с изображением может не иметь текста.
            if not text and not paragraph_images:
                continue

            paragraph_item = {
                "text": text,
                "style": style,
                "is_heading": is_heading,
                "is_toc": is_toc,
                "heading": current_heading,
                "source": path.name
            }

            paragraphs.append(paragraph_item)

            if is_heading and text:
                current_heading = text
                paragraph_item["heading"] = current_heading

                headings.append({
                    "text": text,
                    "style": style,
                    "source": path.name
                })

            elements.append({
                "type": "paragraph",
                "text": text,
                "style": style,
                "is_heading": is_heading,
                "is_toc": is_toc,
                "heading": current_heading,
                "source": path.name,
                "images": paragraph_images
            })

            if text and not is_toc and not is_service_text(text):
                full_text_parts.append(text)

        # ----------------------------------------------------
        # ТАБЛИЦА
        # ----------------------------------------------------

        elif child.tag == qn("w:tbl"):
            table = Table(child, document)

            rows = extract_table_rows(table)

            if not rows:
                continue

            table_text = table_to_text(rows)

            table_item = {
                "rows": rows,
                "text": table_text,
                "caption": None,
                "caption_number": None,
                "caption_name": None,
                "heading": current_heading,
                "source": path.name
            }

            tables.append(table_item)

            elements.append({
                "type": "table",
                "text": table_text,
                "rows": rows,
                "table": table_item,
                "heading": current_heading,
                "source": path.name
            })

            full_text_parts.append(table_text)

    # ========================================================
    # ПРИВЯЗКА ПОДПИСЕЙ К ТАБЛИЦАМ
    # ========================================================

    table_index = 0

    for element_index, element in enumerate(elements):
        if element.get("type") != "table":
            continue

        table_item = tables[table_index]
        table_index += 1

        caption = find_nearby_caption(
            elements,
            element_index,
            "table"
        )

        if caption:
            table_item.update(caption)
            element["table"] = table_item

    # ========================================================
    # ПРИВЯЗКА ПОДПИСЕЙ К ИЗОБРАЖЕНИЯМ
    # ========================================================

    image_index = 0

    for element_index, element in enumerate(elements):
        if element.get("type") != "paragraph":
            continue

        paragraph_images = element.get("images", [])

        for image_item in paragraph_images:
            caption = find_nearby_caption(
                elements,
                element_index,
                "image"
            )

            if caption:
                image_item.update(caption)

            image_index += 1

    # ========================================================
    # РЕЗУЛЬТАТ
    # ========================================================

    return {
        "filename": path.name,
        "filepath": str(path.resolve()),

        "paragraphs": paragraphs,
        "headings": headings,

        "tables": tables,
        "images": images,
        "textboxes": textboxes,

        "elements": elements,
        "full_text": "\n".join(full_text_parts),

        "metadata": {
            "paragraph_count": len(paragraphs),
            "heading_count": len(headings),
            "table_count": len(tables),
            "image_count": len(images),
            "textbox_count": len(textboxes)
        }
    }
