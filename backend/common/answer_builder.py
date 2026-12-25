"""Подготовка контекста модели и связанных объектов (таблиц/рисунков)."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from backend.common.nlp_processor import clean_text

NUMBER = r"\d+(?:\.\d+)*"
TABLE_REF_RE = re.compile(r"(?:таблиц[аыуеой]|табл\.?)(?:\s*№?\s*|\s+номер\s+)\s*(" + NUMBER + r")", re.IGNORECASE)
IMAGE_REF_RE = re.compile(r"(?:рисунк[а-я]*|рис\.?)(?:\s*№?\s*|\s+номер\s+)\s*(" + NUMBER + r")", re.IGNORECASE)


def _number(value: Any) -> Optional[str]:
    if value is None:
        return None
    match = re.search(NUMBER, str(value))
    return match.group(0) if match else None


def _refs(text: str, pattern: re.Pattern) -> List[str]:
    normalized = clean_text(text)
    return list(dict.fromkeys(match.group(1) for match in pattern.finditer(normalized)))


def _doc_id_from_result(result: Dict[str, Any]) -> Optional[str]:
    return result.get("document_id")


def _matching_documents(index: Dict[str, Any], results: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    documents = index.get("documents") or []
    preferred_ids = list(dict.fromkeys(
        item.get("document_id") for item in results if item.get("document_id")
    ))
    preferred = [doc for doc in documents if doc.get("document_id") in preferred_ids]
    return preferred or list(documents)


def find_referenced_objects(text: str, source_document: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Находит таблицы/рисунки по номеру подписи, а не по порядковому индексу."""
    table_numbers = set(_refs(text, TABLE_REF_RE))
    image_numbers = set(_refs(text, IMAGE_REF_RE))
    tables: List[Dict[str, Any]] = []
    images: List[Dict[str, Any]] = []

    for table in source_document.get("tables") or []:
        number = _number(table.get("caption_number") or table.get("number"))
        if number and number in table_numbers:
            tables.append(table)
    for image_item in source_document.get("images") or []:
        number = _number(image_item.get("caption_number") or image_item.get("number"))
        if number and number in image_numbers:
            images.append(image_item)
    return {"tables": tables, "images": images}


def _source_record(result: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "document_id": result.get("document_id"),
        "filename": result.get("filename") or result.get("source"),
        "heading": result.get("heading", ""),
        "text": result.get("text", ""),
        "score": result.get("score", 0.0),
        "is_table": bool(result.get("is_table")),
        "table_number": result.get("table_number"),
        "chunk_id": result.get("chunk_id"),
    }


def build_answer_prompt(question: str, results: Sequence[Dict[str, Any]], history: Optional[Sequence[Dict[str, str]]] = None) -> Tuple[str, str]:
    """Формирует системные инструкции и контекст для OpenAI-compatible модели."""
    system_prompt = (
        "Ты — помощник по системе дистанционного обучения (СДО). "
        "Отвечай на русском языке и используй только сведения из переданного контекста документов. "
        "Не выдумывай названия разделов, сроки, роли, настройки и последовательности действий. "
        "Если контекст не содержит ответа, прямо сообщи об этом. "
        "Сохраняй точные названия кнопок, пунктов меню и разделов. "
        "Если используешь таблицу или рисунок, обязательно укажи его номер в формате «Таблица 3.1.1» "
        "или «Рисунок 3.2.1», чтобы интерфейс мог показать соответствующий объект. "
        "Не заявляй, что таблица или рисунок приложены, если они не упомянуты в ответе."
    )
    context_parts: List[str] = []
    for i, result in enumerate(results, start=1):
        heading = clean_text(result.get("heading", ""))
        filename = clean_text(result.get("filename") or result.get("source") or "Документ СДО")
        body = clean_text(result.get("text", ""))
        if not body:
            continue
        context_parts.append(
            "[Источник {} | {} | раздел: {} | релевантность: {:.3f}]\n{}".format(
                i, filename, heading or "не указан", float(result.get("score", 0.0)), body
            )
        )
    history_text = ""
    if history:
        safe_history = []
        for item in history[-8:]:
            role = item.get("role")
            content = clean_text(item.get("content", ""))
            if role in {"user", "assistant"} and content:
                safe_history.append("{}: {}".format(role, content[:2000]))
        if safe_history:
            history_text = "\n\nИстория диалога (только для понимания контекста вопроса):\n" + "\n".join(safe_history)
    user_prompt = (
        "Вопрос пользователя:\n" + clean_text(question) +
        "\n\nКонтекст документов СДО:\n" + ("\n\n".join(context_parts) or "Подходящие фрагменты не найдены.") +
        history_text +
        "\n\nСформируй ответ по существу. При недостатке данных не делай предположений."
    )
    return system_prompt, user_prompt


def build_document_answer(
    query: str,
    results: Sequence[Dict[str, Any]],
    index: Optional[Dict[str, Any]] = None,
    *,
    answer_text: Optional[str] = None,
    history: Optional[Sequence[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Собирает API-ответ и подбирает вложения по явно указанным номерам."""
    index = index or {"documents": []}
    clean_results = list(results or [])
    if answer_text:
        answer = str(answer_text).strip()
    elif clean_results:
        excerpts = []
        for result in clean_results[:3]:
            text = clean_text(result.get("text", ""))
            if text:
                excerpts.append(text)
        answer = "\n\n".join(excerpts) if excerpts else "Не удалось сформировать ответ по найденным фрагментам."
    else:
        answer = "В доступных документах СДО не найдено информации, достаточной для ответа на вопрос."

    # Вложения добавляются только если номер таблицы/рисунка явно есть в вопросе или ответе.
    reference_text = "{} {}".format(query or "", answer or "")
    table_numbers = set(_refs(reference_text, TABLE_REF_RE))
    image_numbers = set(_refs(reference_text, IMAGE_REF_RE))
    matching_docs = _matching_documents(index, clean_results)
    related_tables: List[Dict[str, Any]] = []
    related_images: List[Dict[str, Any]] = []

    for document in matching_docs:
        matched = find_referenced_objects(reference_text, document)
        for table in matched["tables"]:
            related_tables.append({**table, "filename": document.get("filename"), "document_id": document.get("document_id")})
        for image_item in matched["images"]:
            related_images.append({**image_item, "filename": document.get("filename"), "document_id": document.get("document_id")})

    sources = []
    seen_sources = set()
    for result in clean_results:
        key = result.get("chunk_id") or (result.get("document_id"), result.get("heading"), result.get("text"))
        if key in seen_sources:
            continue
        seen_sources.add(key)
        sources.append(_source_record(result))

    top_score = max((float(item.get("score", 0.0)) for item in clean_results), default=0.0)
    return {
        "answer": answer,
        "sources": sources,
        "hints": [],
        "confidence": round(top_score, 4),
        "related_tables": related_tables,
        "related_images": related_images,
        "method": "ensemble_search" if clean_results else "no_results",
        "search_results": clean_results,
        "referenced_table_numbers": sorted(table_numbers),
        "referenced_image_numbers": sorted(image_numbers),
    }
