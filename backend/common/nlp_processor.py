"""Русскоязычная NLP-предобработка на Natasha с безопасным fallback."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Dict, List

TOKEN_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9]+(?:[-'][А-Яа-яЁёA-Za-z0-9]+)*", re.UNICODE)

try:  # Natasha необязательна для запуска: при отсутствии работает fallback.
    from natasha import (
        Doc,
        MorphVocab,
        NewsEmbedding,
        NewsMorphTagger,
        NewsNERTagger,
        Segmenter,
    )
    NATASHA_AVAILABLE = True
except Exception:  # pragma: no cover - зависит от окружения
    Doc = MorphVocab = NewsEmbedding = NewsMorphTagger = NewsNERTagger = Segmenter = None
    NATASHA_AVAILABLE = False


@lru_cache(maxsize=1)
def _get_natasha_pipeline():
    if not NATASHA_AVAILABLE:
        return None
    segmenter = Segmenter()
    morph_vocab = MorphVocab()
    embedding = NewsEmbedding()
    morph_tagger = NewsMorphTagger(embedding)
    ner_tagger = NewsNERTagger(embedding)
    return segmenter, morph_vocab, morph_tagger, ner_tagger


def clean_text(value: Any) -> str:
    """Нормализует пробелы, типографские кавычки и тире, не меняя смысл."""
    if value is None:
        return ""
    text = str(value).replace("\u00a0", " ")
    text = text.replace("ё", "е").replace("Ё", "Е")
    text = text.replace("—", "-").replace("–", "-")
    text = text.replace("«", '"').replace("»", '"').replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


def tokenize_text(value: Any) -> List[str]:
    """Быстрая токенизация; используется также для корпуса документов."""
    return [token.lower() for token in TOKEN_RE.findall(clean_text(value))]


def analyze_user_question(question: str) -> Dict[str, Any]:
    """Возвращает нормализованный вопрос, токены, леммы и найденные сущности.

    Контракт результата сохранён совместимым с прежней логикой:
    normalized, tokens, lemmas, entities, natasha_success.
    """
    normalized = clean_text(question)
    basic_tokens = tokenize_text(normalized)
    result: Dict[str, Any] = {
        "original": str(question or ""),
        "normalized": normalized,
        "tokens": basic_tokens,
        "lemmas": basic_tokens[:],
        "entities": [],
        "natasha_success": False,
    }
    if not normalized:
        return result

    pipeline = _get_natasha_pipeline()
    if pipeline is None:
        return result

    try:
        segmenter, morph_vocab, morph_tagger, ner_tagger = pipeline
        doc = Doc(normalized)
        doc.segment(segmenter)
        doc.tag_morph(morph_tagger)

        tokens: List[str] = []
        lemmas: List[str] = []
        for token in doc.tokens:
            token_text = (token.text or "").lower()
            if not token_text.strip():
                continue
            tokens.append(token_text)
            try:
                token.lemmatize(morph_vocab)
                lemma = (token.lemma or token_text).lower()
            except Exception:
                lemma = token_text
            lemmas.append(lemma)

        entities: List[Dict[str, str]] = []
        try:
            doc.tag_ner(ner_tagger)
            for span in doc.spans:
                span.normalize(morph_vocab)
                entities.append({
                    "text": span.text,
                    "type": span.type,
                    "normal": getattr(span, "normal", None) or span.text,
                })
        except Exception:
            # Ошибка NER не должна отменять успешную морфологию.
            entities = []

        result.update({
            "tokens": tokens or basic_tokens,
            "lemmas": lemmas or basic_tokens,
            "entities": entities,
            "natasha_success": bool(tokens),
        })
    except Exception:
        # Fallback оставляет приложение работоспособным при проблеме модели Natasha.
        pass

    return result


def normalize_for_search(value: Any) -> str:
    """Строка для лексического поиска: леммы Natasha, если она доступна."""
    analysis = analyze_user_question(str(value or ""))
    return " ".join(analysis.get("lemmas") or analysis.get("tokens") or [])
