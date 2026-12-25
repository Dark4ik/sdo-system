"""Дополнительный поиск по парам вопрос-ответ из PostgreSQL (не из Excel)."""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, Optional

from backend.common.nlp_processor import analyze_user_question, clean_text


def _value(item: Any, key: str, default=""):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def match_qa_pair(question: str, qa_pairs: Iterable[Any], threshold: float = 0.75) -> Optional[Dict[str, Any]]:
    """Ищет наиболее похожую пару; структура записи может быть dict или ORM-объект."""
    question_clean = clean_text(question).lower()
    if not question_clean:
        return None
    question_analysis = analyze_user_question(question_clean)
    question_tokens = set(question_analysis.get("lemmas") or question_analysis.get("tokens") or [])
    best = None
    best_score = 0.0

    for pair in qa_pairs or []:
        stored_question = clean_text(_value(pair, "question")).lower()
        answer = clean_text(_value(pair, "answer"))
        if not stored_question or not answer:
            continue
        stored_analysis = analyze_user_question(stored_question)
        stored_tokens = set(stored_analysis.get("lemmas") or stored_analysis.get("tokens") or [])
        union = question_tokens | stored_tokens
        token_score = len(question_tokens & stored_tokens) / max(1, len(union))
        sequence_score = SequenceMatcher(None, question_clean, stored_question).ratio()
        if question_clean == stored_question:
            score = 1.0
        elif question_clean in stored_question or stored_question in question_clean:
            score = max(0.90, sequence_score)
        else:
            score = 0.65 * token_score + 0.35 * sequence_score
        if score > best_score:
            best_score = score
            best = {
                "id": _value(pair, "id", None),
                "question": stored_question,
                "answer": answer,
                "score": round(score, 4),
            }

    if best and best_score >= float(threshold):
        return best
    return None
