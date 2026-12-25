"""Построение и кэширование поискового индекса документов СДО."""
from __future__ import annotations

import hashlib
import json
import pickle
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from backend.common.document_reader import read_docx_document
from backend.common.nlp_processor import analyze_user_question, clean_text

INDEX_VERSION = 2
DEFAULT_CHUNK_SIZE = 1400
DEFAULT_CHUNK_OVERLAP = 180


def _get(value: Any, key: str, default=None):
    return value.get(key, default) if isinstance(value, dict) else default


def _is_toc_item(item: Dict[str, Any]) -> bool:
    if item.get("is_toc") or item.get("is_table_of_contents"):
        return True
    style = str(item.get("style", "")).lower()
    text = clean_text(item.get("text", ""))
    if "toc" in style or "оглавлен" in style:
        return True
    # Содержимое строк оглавления часто состоит из заголовка и номера страницы.
    if text and re.search(r"\.{3,}\s*\d+\s*$", text):
        return True
    return False


def _table_to_text(table: Dict[str, Any]) -> str:
    rows = table.get("rows") or []
    lines: List[str] = []
    for row in rows:
        if isinstance(row, dict):
            cells = row.get("cells") or row.get("values") or []
        else:
            cells = row if isinstance(row, (list, tuple)) else [row]
        lines.append(" | ".join(clean_text(cell) for cell in cells))
    if lines:
        return "\n".join(lines)
    return clean_text(table.get("text", ""))


def _split_long_text(text: str, max_chars: int, overlap: int) -> List[str]:
    text = clean_text(text)
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    sentences = re.split(r"(?<=[.!?;])\s+", text)
    pieces: List[str] = []
    buffer = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if buffer:
                pieces.append(buffer)
                buffer = ""
            start = 0
            while start < len(sentence):
                end = min(len(sentence), start + max_chars)
                pieces.append(sentence[start:end].strip())
                if end >= len(sentence):
                    break
                start = max(start + 1, end - overlap)
            continue
        candidate = (buffer + " " + sentence).strip()
        if len(candidate) <= max_chars:
            buffer = candidate
        else:
            if buffer:
                pieces.append(buffer)
            tail = buffer[-overlap:] if overlap and buffer else ""
            buffer = (tail + " " + sentence).strip()
    if buffer:
        pieces.append(buffer)
    return [piece for piece in pieces if piece]


def _document_elements(document: Dict[str, Any]) -> List[Dict[str, Any]]:
    elements = document.get("elements")
    if isinstance(elements, list) and elements:
        return elements
    # Fallback для старой структуры, где элементы хранились раздельно.
    result: List[Dict[str, Any]] = []
    for paragraph in document.get("paragraphs") or []:
        item = dict(paragraph) if isinstance(paragraph, dict) else {"text": str(paragraph)}
        item.setdefault("type", "paragraph")
        result.append(item)
    for table_index, table in enumerate(document.get("tables") or []):
        item = dict(table) if isinstance(table, dict) else {"text": str(table)}
        item.setdefault("type", "table")
        item.setdefault("table_index", table_index)
        result.append(item)
    return result


def _resolve_table(element: Dict[str, Any], tables: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    direct = element.get("table")
    if isinstance(direct, dict):
        return direct
    for key in ("table_index", "index", "object_index"):
        value = element.get(key)
        if isinstance(value, int) and 0 <= value < len(tables):
            return tables[value]
    return None


def _make_chunk(
    text: str,
    *,
    doc_meta: Dict[str, Any],
    chunk_number: int,
    heading: str = "",
    is_table: bool = False,
    table: Optional[Dict[str, Any]] = None,
    element_index: Optional[int] = None,
) -> Dict[str, Any]:
    table = table or {}
    caption_number = table.get("caption_number") or table.get("number")
    chunk_text = clean_text(text)
    nlp = analyze_user_question(chunk_text)
    return {
        "chunk_id": "{}:{}".format(doc_meta["document_id"], chunk_number),
        "document_id": doc_meta["document_id"],
        "filename": doc_meta["filename"],
        "filepath": doc_meta["filepath"],
        "heading": heading or table.get("heading") or "",
        "text": chunk_text,
        "tokens": nlp.get("tokens", []),
        "lemmas": nlp.get("lemmas", []),
        "is_table": bool(is_table),
        "table_number": caption_number,
        "caption_number": caption_number,
        "table_caption": table.get("caption", "") if is_table else "",
        "table": table if is_table else None,
        "element_index": element_index,
        "source": doc_meta["filename"],
    }


def build_document_index(
    document_paths: Iterable[str | Path],
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> Dict[str, Any]:
    """Читает переданные DOCX и строит индекс; другие каталоги не сканирует."""
    documents: List[Dict[str, Any]] = []
    chunks: List[Dict[str, Any]] = []
    signature_items: List[Dict[str, Any]] = []

    for raw_path in document_paths:
        path = Path(raw_path).expanduser().resolve()
        if not path.exists() or path.suffix.lower() != ".docx":
            continue
        stat = path.stat()
        signature_items.append({"path": str(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns})

        parsed = read_docx_document(str(path))
        document_id = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:16]
        doc_meta = {
            "document_id": document_id,
            "filename": parsed.get("filename") or path.name,
            "filepath": str(path),
            "metadata": parsed.get("metadata") or {},
            "tables": parsed.get("tables") or [],
            "images": parsed.get("images") or [],
            "headings": parsed.get("headings") or [],
            "full_text": parsed.get("full_text") or "",
            "mtime_ns": stat.st_mtime_ns,
        }
        documents.append(doc_meta)

        tables = doc_meta["tables"]
        elements = _document_elements(parsed)
        current_heading = ""
        chunk_number = 0
        paragraph_buffer: List[str] = []
        buffer_heading = ""
        buffer_element_start: Optional[int] = None

        def flush_paragraph_buffer():
            nonlocal chunk_number, paragraph_buffer, buffer_heading, buffer_element_start
            joined = " ".join(x for x in paragraph_buffer if x).strip()
            for part in _split_long_text(joined, chunk_size, chunk_overlap):
                chunk_number += 1
                chunks.append(_make_chunk(
                    part, doc_meta=doc_meta, chunk_number=chunk_number,
                    heading=buffer_heading, element_index=buffer_element_start,
                ))
            paragraph_buffer = []
            buffer_heading = ""
            buffer_element_start = None

        for element_index, raw_element in enumerate(elements):
            element = dict(raw_element) if isinstance(raw_element, dict) else {"text": str(raw_element)}
            kind = str(element.get("type") or element.get("kind") or "paragraph").lower()
            if kind in {"table", "word_table"} or element.get("is_table"):
                flush_paragraph_buffer()
                table = _resolve_table(element, tables)
                if table is None and element.get("rows") is not None:
                    table = element
                if table is None:
                    continue
                table_text = _table_to_text(table)
                caption = clean_text(table.get("caption", ""))
                heading = clean_text(table.get("heading", "")) or current_heading
                searchable = " ".join(x for x in (heading, caption, table_text) if x)
                if searchable:
                    chunk_number += 1
                    chunks.append(_make_chunk(
                        searchable, doc_meta=doc_meta, chunk_number=chunk_number,
                        heading=heading, is_table=True, table=table,
                        element_index=element_index,
                    ))
                continue

            text = clean_text(element.get("text", ""))
            if _is_toc_item(element) or element.get("is_service_text"):
                continue
            is_heading = bool(element.get("is_heading")) or kind in {"heading", "title"}
            if is_heading and text:
                flush_paragraph_buffer()
                current_heading = text
                continue
            if not text:
                continue
            heading = clean_text(element.get("heading", "")) or current_heading
            if paragraph_buffer and heading != buffer_heading:
                flush_paragraph_buffer()
            if not paragraph_buffer:
                buffer_heading = heading
                buffer_element_start = element_index
            candidate = " ".join(paragraph_buffer + [text]).strip()
            if len(candidate) > chunk_size:
                flush_paragraph_buffer()
                buffer_heading = heading
                buffer_element_start = element_index
            paragraph_buffer.append(text)

        flush_paragraph_buffer()

    signature = hashlib.sha256(
        json.dumps(signature_items, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {
        "version": INDEX_VERSION,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "signature": signature,
        "documents": documents,
        "chunks": chunks,
        "metadata": {
            "document_count": len(documents),
            "chunk_count": len(chunks),
            "table_chunk_count": sum(1 for item in chunks if item.get("is_table")),
            "signature_items": signature_items,
        },
    }


def build_index(document_paths: Iterable[str | Path], **kwargs) -> Dict[str, Any]:
    """Совместимый псевдоним для старого имени функции build_index."""
    return build_document_index(document_paths, **kwargs)


def ensure_document_index(
    documents_dir: str | Path,
    cache_path: str | Path,
    *,
    force_rebuild: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> Dict[str, Any]:
    """Загружает актуальный pickle-кэш либо строит индекс при старте сервера."""
    documents_dir = Path(documents_dir)
    cache_path = Path(cache_path)
    paths = sorted(documents_dir.glob("*.docx")) if documents_dir.exists() else []
    signature_items = []
    for path in paths:
        stat = path.stat()
        signature_items.append({"path": str(path.resolve()), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns})
    signature = hashlib.sha256(
        json.dumps(signature_items, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()

    if cache_path.exists() and not force_rebuild:
        try:
            with cache_path.open("rb") as file:
                cached = pickle.load(file)
            if cached.get("version") == INDEX_VERSION and cached.get("signature") == signature:
                return cached
        except Exception:
            pass

    index = build_document_index(paths, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
    with temp_path.open("wb") as file:
        pickle.dump(index, file, protocol=pickle.HIGHEST_PROTOCOL)
    temp_path.replace(cache_path)
    return index
