"""Optional JSON-constrained pairwise ordering through a local OpenAI-compatible API."""

from __future__ import annotations

import json

import httpx
from loguru import logger
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import settings
from app.models.ast_schema import DocumentAST


class OrderingDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_before_second: bool
    rationale: str


class LocalLLMTiebreaker:
    @property
    def enabled(self) -> bool:
        return bool(settings.enable_llm_tiebreaker and settings.ollama_base_url)

    def compare(self, first: DocumentAST, second: DocumentAST) -> OrderingDecision | None:
        if not settings.enable_llm_tiebreaker or not settings.ollama_base_url:
            return None
        schema = OrderingDecision.model_json_schema()
        prompt = (
            "Determine which study document should be taught first. Use prerequisites and conceptual progression, "
            "not filenames. Return only JSON matching the schema.\n"
            f"Document A title: {first.title}\nOutline A: "
            f"{[item.text for item in first.headings[:20]]}\n"
            f"Document B title: {second.title}\nOutline B: "
            f"{[item.text for item in second.headings[:20]]}"
        )
        endpoint = settings.ollama_base_url.rstrip("/") + "/chat/completions"
        try:
            response = httpx.post(
                endpoint,
                json={
                    "model": settings.ollama_model,
                    "temperature": 0,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_schema", "json_schema": {"name": "ordering", "schema": schema}},
                },
                timeout=20.0,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return OrderingDecision.model_validate(json.loads(content))
        except (httpx.HTTPError, KeyError, ValueError, ValidationError) as exc:
            logger.warning("Local LLM tie-break request failed: {}", exc)
            return None