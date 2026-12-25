"""Ансамблевый поиск: TF-IDF + BM25 + Word2Vec (если установлен) + фразы."""
from __future__ import annotations

import math
import os
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence

from backend.common.nlp_processor import analyze_user_question, clean_text, tokenize_text


def _cosine(left: Dict[str, float], right: Dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(value * right.get(key, 0.0) for key, value in left.items())
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


class SearchEngine:
    """Индексирует компоненты поиска один раз и переиспользуется между запросами."""

    def __init__(self, index: Dict[str, Any], weights: Optional[Dict[str, float]] = None):
        self.index = index or {"chunks": [], "documents": []}
        self.chunks = self.index.get("chunks") or []
        self.weights = weights or {
            # Стартовые конфигурируемые веса. Они НЕ выдаются за коэффициенты старой версии.
            "tfidf": float(os.getenv("SEARCH_WEIGHT_TFIDF", "0.30")),
            "bm25": float(os.getenv("SEARCH_WEIGHT_BM25", "0.35")),
            "word2vec": float(os.getenv("SEARCH_WEIGHT_WORD2VEC", "0.15")),
            "phrase": float(os.getenv("SEARCH_WEIGHT_PHRASE", "0.20")),
        }
        total = sum(max(0.0, value) for value in self.weights.values()) or 1.0
        self.weights = {key: max(0.0, value) / total for key, value in self.weights.items()}
        self._tokens: List[List[str]] = [
            chunk.get("lemmas") or chunk.get("tokens") or tokenize_text(chunk.get("text", ""))
            for chunk in self.chunks
        ]
        self._lengths = [max(1, len(tokens)) for tokens in self._tokens]
        self._avg_length = sum(self._lengths) / max(1, len(self._lengths))
        self._document_frequency: Counter = Counter()
        for tokens in self._tokens:
            self._document_frequency.update(set(tokens))
        self._idf: Dict[str, float] = {
            token: math.log(1.0 + (len(self._tokens) - freq + 0.5) / (freq + 0.5))
            for token, freq in self._document_frequency.items()
        }
        self._word2vec = self._build_word2vec()

    def _build_word2vec(self):
        if not self._tokens:
            return None
        try:
            from gensim.models import Word2Vec
            return Word2Vec(
                sentences=[tokens for tokens in self._tokens if tokens],
                vector_size=80,
                window=5,
                min_count=1,
                workers=1,
                sg=1,
                seed=42,
                epochs=12,
            )
        except Exception:
            return None

    def _tfidf_scores(self, query_tokens: Sequence[str]) -> List[float]:
        query_counts = Counter(query_tokens)
        query_vector = {
            term: (1.0 + math.log(count)) * self._idf.get(term, 0.0)
            for term, count in query_counts.items()
        }
        scores: List[float] = []
        for tokens in self._tokens:
            counts = Counter(tokens)
            vector = {
                term: (1.0 + math.log(count)) * self._idf.get(term, 0.0)
                for term, count in counts.items()
            }
            scores.append(_cosine(query_vector, vector))
        return scores

    def _bm25_scores(self, query_tokens: Sequence[str], k1: float = 1.5, b: float = 0.75) -> List[float]:
        query_counts = Counter(query_tokens)
        scores: List[float] = []
        for tokens, length in zip(self._tokens, self._lengths):
            counts = Counter(tokens)
            score = 0.0
            for term, query_count in query_counts.items():
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                idf = self._idf.get(term, 0.0)
                denominator = frequency + k1 * (1.0 - b + b * length / max(1.0, self._avg_length))
                score += idf * (frequency * (k1 + 1.0) / denominator) * min(query_count, 2)
            scores.append(score)
        return scores

    def _word2vec_scores(self, query_tokens: Sequence[str]) -> List[float]:
        if self._word2vec is None:
            return [0.0] * len(self.chunks)
        model = self._word2vec.wv
        query_vectors = [model[token] for token in query_tokens if token in model]
        if not query_vectors:
            return [0.0] * len(self.chunks)
        query_mean = sum(query_vectors) / len(query_vectors)
        query_norm = float((query_mean @ query_mean) ** 0.5)
        scores: List[float] = []
        for tokens in self._tokens:
            vectors = [model[token] for token in tokens if token in model]
            if not vectors:
                scores.append(0.0)
                continue
            mean_vector = sum(vectors) / len(vectors)
            norm = float((mean_vector @ mean_vector) ** 0.5)
            score = float(query_mean @ mean_vector) / (query_norm * norm) if query_norm and norm else 0.0
            scores.append(max(0.0, score))
        return scores

    def _phrase_scores(self, query: str, query_tokens: Sequence[str]) -> List[float]:
        normalized_query = " ".join(query_tokens)
        if not normalized_query:
            return [0.0] * len(self.chunks)
        query_bigrams = [
            " ".join(query_tokens[i:i + 2])
            for i in range(max(0, len(query_tokens) - 1))
        ]
        raw: List[float] = []
        for chunk, tokens in zip(self.chunks, self._tokens):
            text = " ".join(tokens)
            if normalized_query and normalized_query in text:
                raw.append(1.0)
                continue
            token_set = set(tokens)
            coverage = len(set(query_tokens) & token_set) / max(1, len(set(query_tokens)))
            bigram_hits = sum(1 for phrase in query_bigrams if phrase and phrase in text)
            bigram_ratio = bigram_hits / max(1, len(query_bigrams))
            raw.append(min(1.0, 0.75 * coverage + 0.25 * bigram_ratio))
        return raw

    @staticmethod
    def _scale(values: Sequence[float]) -> List[float]:
        if not values:
            return []
        maximum = max(values)
        if maximum <= 0:
            return [0.0] * len(values)
        return [max(0.0, value / maximum) for value in values]

    def search(self, query: str, top_k: int = 10, min_score: Optional[float] = None) -> List[Dict[str, Any]]:
        if not clean_text(query) or not self.chunks:
            return []
        analysis = analyze_user_question(query)
        query_tokens = analysis.get("lemmas") or analysis.get("tokens") or tokenize_text(query)
        if not query_tokens:
            return []

        raw_components = {
            "tfidf": self._tfidf_scores(query_tokens),
            "bm25": self._bm25_scores(query_tokens),
            "word2vec": self._word2vec_scores(query_tokens),
            "phrase": self._phrase_scores(query, query_tokens),
        }
        components = {key: self._scale(values) for key, values in raw_components.items()}
        results: List[Dict[str, Any]] = []
        for i, chunk in enumerate(self.chunks):
            parts = {key: values[i] for key, values in components.items()}
            score = sum(self.weights.get(key, 0.0) * value for key, value in parts.items())
            heading_tokens = set(tokenize_text(chunk.get("heading", "")))
            query_set = set(query_tokens)
            heading_bonus = 0.03 if heading_tokens and heading_tokens.intersection(query_set) else 0.0
            score = min(1.0, score + heading_bonus)
            if min_score is not None and score < min_score:
                continue
            item = dict(chunk)
            item.update({
                "score": round(score, 6),
                "component_scores": {key: round(value, 6) for key, value in parts.items()},
                "heading_bonus": heading_bonus,
            })
            results.append(item)

        results.sort(key=lambda item: item.get("score", 0.0), reverse=True)
        return results[:max(1, int(top_k))]


def search_documents(query: str, index: Dict[str, Any], top_k: int = 10) -> List[Dict[str, Any]]:
    """Удобная совместимая функция; для API следует переиспользовать SearchEngine."""
    return SearchEngine(index).search(query, top_k=top_k)
