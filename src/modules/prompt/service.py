"""Prompt builder with compression and token counting."""

from __future__ import annotations

from src.config.logging_config import get_logger
from src.types import GraphContext, RetrievedChunk
from src.utils.token_compare import count_tokens, truncate_to_token_limit

logger = get_logger(__name__)

SYSTEM_PROMPT = """You are a compliance knowledge assistant. Answer ONLY from the provided context.
Rules:
1. Every factual claim must reference a source using [SOURCE:N] notation.
2. If evidence is insufficient, respond with "insufficient evidence to answer".
3. Never invent facts, entities, or relationships not in the context.
4. Be precise and concise for compliance use cases."""

MAX_CONTEXT_TOKENS = 6000


class PromptBuilder:
    def build_answer_prompt(
        self,
        question: str,
        chunks: list[RetrievedChunk],
        graph_context: GraphContext,
    ) -> tuple[str, str]:
        context_parts: list[str] = []
        token_budget = MAX_CONTEXT_TOKENS

        for idx, chunk in enumerate(chunks):
            source_ref = self._format_source_ref(idx, chunk)
            chunk_text = f"[SOURCE:{idx}] {source_ref}\n{chunk.text}"
            chunk_tokens = count_tokens(chunk_text)

            if chunk_tokens > token_budget and idx > 0:
                remaining = max(100, token_budget)
                chunk_text = truncate_to_token_limit(chunk_text, remaining)
                context_parts.append(chunk_text)
                break

            context_parts.append(chunk_text)
            token_budget -= chunk_tokens

        graph_section = self._format_graph_context(graph_context)
        context = "\n\n---\n\n".join(context_parts)

        if count_tokens(context) > MAX_CONTEXT_TOKENS:
            context = truncate_to_token_limit(context, MAX_CONTEXT_TOKENS)

        user_prompt = f"""Question: {question}

Retrieved Context:
{context}

Knowledge Graph Context:
{graph_section}

Provide a JSON response:
{{
  "answer": "your answer with [SOURCE:N] citations inline",
  "confidence": 0.0-1.0,
  "cited_sources": [0, 1],
  "reasoning": ["step 1", "step 2"]
}}"""

        total_tokens = count_tokens(SYSTEM_PROMPT) + count_tokens(user_prompt)
        logger.info("prompt.built", total_tokens=total_tokens, chunk_count=len(chunks))
        return SYSTEM_PROMPT, user_prompt

    def _format_source_ref(self, idx: int, chunk: RetrievedChunk) -> str:
        meta = chunk.metadata
        parts = [f"doc={chunk.document_id}"]
        if meta.file:
            parts.append(f"file={meta.file}")
        if meta.page:
            parts.append(f"page={meta.page}")
        if meta.timestamp_start is not None:
            parts.append(f"time={meta.timestamp_start}-{meta.timestamp_end}")
        if meta.sheet_name:
            parts.append(f"sheet={meta.sheet_name}")
        if meta.row:
            parts.append(f"row={meta.row}")
        return ", ".join(parts)

    def _format_graph_context(self, graph_context: GraphContext) -> str:
        if not graph_context.entities and not graph_context.relationships:
            return "No relevant graph context found."

        lines: list[str] = []
        for entity in graph_context.entities[:20]:
            lines.append(f"Entity: {entity.get('name')} ({entity.get('type')})")
        for rel in graph_context.relationships[:20]:
            lines.append(
                f"Relationship: {rel.get('source')} --[{rel.get('type')}]--> {rel.get('target')}"
            )
        return "\n".join(lines)
