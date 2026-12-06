"""F2003: generate KOSHA title search terms with the configured LLM (GMS, OpenAI or Claude)."""

from __future__ import annotations

import json

from .llm import chat_model

# Backward-compatible name: now returns the model of the configured provider.
gms_model = chat_model


def parse_search_terms(content: str) -> list[str]:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    payload = json.loads(text)
    values = payload.get("queries") if isinstance(payload, dict) else payload
    if not isinstance(values, list):
        raise ValueError("LLM search terms must be a JSON list")
    result: list[str] = []
    for value in values:
        if isinstance(value, str):
            term = " ".join(value.split())
            if 2 <= len(term) <= 80 and term not in result:
                result.append(term)
    if not result:
        raise ValueError("LLM returned no valid search terms")
    return result[:3]


def include_selected_title(title: str, terms: list[str]) -> list[str]:
    """Keep the selected local KOSHA title in the three-term API budget."""
    selected = " ".join(title.split())
    if not selected:
        raise ValueError("A selected guide title is required")
    result = [selected]
    for term in terms:
        clean = " ".join(term.split())
        if clean and clean not in result:
            result.append(clean)
        if len(result) == 3:
            break
    return result


def generate_search_terms(title: str, question: str, *, model=None) -> list[str]:
    if not title.strip() or not question.strip():
        raise ValueError("A selected guide title and question are required")
    llm = model or chat_model()
    messages = [
        ("system", "You generate search terms for the KOSHA GUIDE title API. Return only JSON: {\"queries\":[\"Korean term\",...]}. Use 1 to 3 concise Korean phrases found in the supplied title or question. Do not invent guide numbers, URLs or claims."),
        ("human", f"선택한 지침 제목: {title}\n질문: {question}"),
    ]
    try:
        response = llm.invoke(messages)
        return include_selected_title(title, parse_search_terms(str(response.content)))
    except Exception:
        # Provider errors can carry request details. Keep credentials out of UI/logs.
        raise RuntimeError("LLM search term generation failed") from None
