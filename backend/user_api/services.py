"""Оркестрация ответа СДО: NLP -> Q&A (опционально) -> поиск -> LLM -> вложения."""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from backend.common.answer_builder import build_answer_prompt, build_document_answer
from backend.common.model_client import OpenAICompatibleModelClient
from backend.common.nlp_processor import analyze_user_question
from backend.common.qa_matcher import match_qa_pair
from backend.common.search_engine import SearchEngine


class SDOChatService:
    def __init__(
        self,
        index: Dict[str, Any],
        *,
        search_engine: Optional[SearchEngine] = None,
        model_client: Optional[OpenAICompatibleModelClient] = None,
        top_k: int = 8,
        qa_threshold: float = 0.75,
        qa_pairs_provider=None,
    ):
        self.index = index or {"documents": [], "chunks": []}
        self.search_engine = search_engine or SearchEngine(self.index)
        self.model_client = model_client or OpenAICompatibleModelClient()
        self.top_k = int(top_k)
        self.qa_threshold = float(qa_threshold)
        self.qa_pairs_provider = qa_pairs_provider

    def ask(self, question: str, history: Optional[Sequence[Dict[str, str]]] = None) -> Dict[str, Any]:
        question = str(question or "").strip()
        if not question:
            raise ValueError("Вопрос не может быть пустым")

        nlp = analyze_user_question(question)
        qa_pairs = self.qa_pairs_provider() if callable(self.qa_pairs_provider) else []
        qa_match = match_qa_pair(question, qa_pairs, threshold=self.qa_threshold) if qa_pairs else None
        if qa_match:
            result = build_document_answer(
                question, [], self.index, answer_text=qa_match["answer"], history=history
            )
            result.update({
                "method": "database_qa",
                "qa_pair_id": qa_match.get("id"),
                "qa_score": qa_match.get("score"),
                "nlp": nlp,
            })
            return result

        search_results = self.search_engine.search(question, top_k=self.top_k)
        if not search_results:
            result = build_document_answer(question, [], self.index)
            result["nlp"] = nlp
            return result

        system_prompt, user_prompt = build_answer_prompt(question, search_results, history)
        model_result = self.model_client.chat_completion([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ])
        result = build_document_answer(
            question,
            search_results,
            self.index,
            answer_text=model_result.get("answer", ""),
            history=history,
        )
        result.update({
            "method": "ensemble_search_llm",
            "nlp": nlp,
            "model": model_result.get("model"),
            "usage": model_result.get("usage", {}),
            "processing_time_ms": model_result.get("latency_ms"),
        })
        return result
