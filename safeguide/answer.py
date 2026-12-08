"""Grounded answers with claim-to-source and semantic verification."""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .documents import _trusted_kosha_url
from .retrieval import retrieve_all_guides_evidence, retrieve_evidence
from .llm import chat_model

INSUFFICIENT = "확인된 원문 근거가 부족하여 답변을 보류합니다."
MAX_DOCUMENT_DISTANCE = 0.85
# Explicit requests for a table cell, formula or exact value.  "표" must start a
# word so that 대표·발표·표시·표준 do not trigger a withhold.
EXACT_TABLE_REQUEST = re.compile(r"(?<![가-힣])표\s*\d|(?<![가-힣])표(?:의|에서|에)(?=\s|$)|수식|계산|정확한\s*(?:수치|값)")


# Opt-in record of each generation step (sources, raw model output, verdicts)
# for offline failure analysis.  Only the evaluation CLI enables it and writes
# the records to a git-ignored file; results shown in the UI never carry it.
_diagnostics: ContextVar[list | None] = ContextVar("safeguide_answer_diagnostics", default=None)


@contextmanager
def collect_diagnostics():
    records: list[dict] = []
    token = _diagnostics.set(records)
    try:
        yield records
    finally:
        _diagnostics.reset(token)


def _record(entry: dict) -> None:
    records = _diagnostics.get()
    if records is not None:
        records.append(entry)


class Rejected(ValueError):
    """A deliberate withhold with a short, safe reason code.

    Codes never contain model output or request details, so they can be shown
    in the UI and stored in evaluation reports.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _rejection_code(error: Exception, default: str) -> str:
    if isinstance(error, Rejected):
        return error.code
    if isinstance(error, json.JSONDecodeError):
        return "model_output_invalid"
    return default


class QAState(TypedDict, total=False):
    question: str
    retrieval_query: str
    guide_no: str | None
    top_k: int
    mode: str
    evidence: list[dict]
    answer: str
    citations: list[dict]
    claims: list[dict]
    status: str
    withhold_reason: str
    dropped_uncited_claims: int


def _source_records(evidence: list[dict]) -> list[dict]:
    """Keep only page-addressable local PDF text, never metadata or table candidates."""
    sources: list[dict] = []
    for hit in evidence:
        info, page, text = hit["metadata"], hit["metadata"].get("page"), hit["text"]
        if (
            info.get("source_type") == "document"
            and not info.get("table_candidate")
            and isinstance(page, int) and page > 0
            and _trusted_kosha_url(str(info.get("source_url", "")))
            and (hit.get("retrieval_mode") == "rank_fusion" or hit["distance"] <= MAX_DOCUMENT_DISTANCE)
            and len(text.strip()) >= 100
        ):
            sources.append({"id": hit["id"], "guide_no": info["guide_no"], "title": info["title"], "url": info["source_url"], "page": page, "text": text})
    return sources


def _json(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    # Parse the first JSON value and ignore stray trailing characters (models
    # sometimes close a bracket twice).  The schema is still validated after.
    value, _ = json.JSONDecoder().raw_decode(text)
    if not isinstance(value, dict):
        raise Rejected("model_output_invalid", "Model response must be a JSON object")
    return value


def _normal(value: str) -> str:
    return "".join(value.split())


MIN_FRAGMENT = 8
MAX_FRAGMENTS = 3
ELLIPSIS = " … "
OPENING = "([{<“‘「『〈《"


def _quote_fragments(quote: str, source_text: str) -> list[str] | None:
    """Return the source text the quote copies, as 1-3 verbatim fragments in page order.

    Models often join a section heading and one of its items, leaving out the
    items in between.  Every fragment must appear verbatim (whitespace aside)
    on the cited page, after the previous one, and be at least 8 characters,
    so nothing outside the page can enter.  The fragments are returned as they
    are written in the source and shown joined by an ellipsis.  ``None`` means
    the quote does not come from this page.
    """
    wanted = _normal(quote)
    positions = [index for index, character in enumerate(source_text) if not character.isspace()]
    compact = "".join(source_text[index] for index in positions)
    fragments: list[str] = []
    cursor = start = 0
    while start < len(wanted):
        end = start + MIN_FRAGMENT
        if end > len(wanted) or compact.find(wanted[start:end], cursor) < 0:
            return None
        while end < len(wanted) and compact.find(wanted[start:end + 1], cursor) >= 0:
            end += 1
        # An opening bracket belongs to the next item, not to this fragment.
        while end < len(wanted) and end - start > MIN_FRAGMENT and wanted[end - 1] in OPENING:
            end -= 1
        found = compact.find(wanted[start:end], cursor)
        fragments.append(source_text[positions[found]:positions[found + end - start - 1] + 1])
        if len(fragments) > MAX_FRAGMENTS:
            return None
        cursor, start = found + end - start, end
    return fragments


GUIDE_NUMBER = re.compile(r"\b[A-Z]-\d+-\d{4}\b")
CITATION_MARK = re.compile(r"\[\d+\]")
# Models sometimes write "[출처:2]" or "[source 2]" for "[2]".  Left as is, the
# mark is not seen as a citation and its digit fails the number check.
CITATION_VARIANT = re.compile(r"\[\s*(?:출처|source)\s*[:：]?\s*(\d+)\s*\]", re.IGNORECASE)


def _numeric_tokens(text: str) -> set[str]:
    """Numbers as written, ignoring citation marks, guide numbers and thousands separators."""
    text = GUIDE_NUMBER.sub(" ", CITATION_MARK.sub(" ", text))
    return {token.replace(",", "") for token in re.findall(r"\d+(?:[.,]\d+)*", text)}


def _check_claim_numbers(text: str, quotes: list[str]) -> None:
    """A claim may state a number only if a cited quote contains that exact number.

    The quote itself is already verified verbatim against the PDF page, so a
    copied number is grounded; a computed, converted or invented one is not.
    Table chunks never reach this path (``_source_records`` drops them).
    """
    unsupported = _numeric_tokens(text) - set().union(*(_numeric_tokens(quote) for quote in quotes))
    if unsupported:
        raise Rejected("number_not_in_quote", "Claim states a number absent from its cited quotes")


# A checklist is a list of independent items, so an item whose quote or numbers
# cannot be confirmed is left out instead of discarding every verified item
# with it.  The item is never shown.  An unknown source or a missing citation
# still withholds the whole draft: those suggest the model lost track of the
# excerpts, not that one item was worded loosely.
CHECKLIST_DROPPABLE = {"quote_length_invalid", "quote_not_in_source", "number_not_in_quote"}


def _checked_evidence(text: str, evidence: list, numbers: set[int], sources: list[dict]) -> list[dict]:
    """Verify one claim's quotes against the cited pages and its numbers against the quotes."""
    checked: list[dict] = []
    for item in evidence:
        if not isinstance(item, dict):
            raise Rejected("model_output_invalid", "Evidence must be an object")
        number, quote = item.get("number"), item.get("quote")
        if type(number) is not int or number not in numbers or not 1 <= number <= len(sources):
            raise Rejected("citation_unknown_source", "Claim cites an unknown source")
        if not isinstance(quote, str) or not 8 <= len(_normal(quote)) <= 400:
            raise Rejected("quote_length_invalid", "Evidence quote is missing or too short")
        source = sources[number - 1]
        fragments = _quote_fragments(quote, source["text"])
        if fragments is None:
            raise Rejected("quote_not_in_source", "Evidence quote is absent from the cited page")
        quote = fragments[0] if len(fragments) == 1 else ELLIPSIS.join(fragments)
        checked.append({"number": number, "quote": quote, "guide_no": source["guide_no"], "title": source["title"], "url": source["url"], "page": source["page"]})
    if numbers != {item["number"] for item in checked}:
        raise Rejected("citation_without_evidence", "Every inline citation needs evidence")
    _check_claim_numbers(text, [item["quote"] for item in checked])
    return checked


def _parse_answer(content: str, sources: list[dict], *, mode: str = "answer", question: str | None = None) -> tuple[str, list[dict], list[dict], int]:
    """Verify quote existence and provenance; semantic support is checked separately.

    A sentence with no inline citation at all (typically framing such as "다음과
    같습니다") is dropped and counted rather than failing the whole answer.  A
    sentence that *does* cite a source must verify completely: a mismatched
    quote or unknown source still withholds everything, because it suggests
    fabricated evidence.  Returns ``(answer, citations, claims, dropped)``.
    """
    payload = _json(content)
    answer, claims = payload.get("answer"), payload.get("claims")
    if claims == []:
        # The model itself found nothing in the excerpts that answers the question.
        raise Rejected("model_found_no_support", "Model returned no claims")
    if not isinstance(answer, str) or not answer.strip() or not isinstance(claims, list) or not claims:
        raise Rejected("model_output_invalid", "Answer needs structured claims")
    checked_claims: list[dict] = []
    dropped = 0
    used_numbers: set[int] = set()
    rendered: list[str] = []
    for claim in claims:
        if not isinstance(claim, dict):
            raise Rejected("model_output_invalid", "Claim must be an object")
        text, evidence = claim.get("text"), claim.get("evidence")
        if not isinstance(text, str) or not text.strip():
            raise Rejected("model_output_invalid", "Claim needs text")
        text = CITATION_VARIANT.sub(r"[\1]", text)
        bare = _normal(CITATION_MARK.sub("", text)).rstrip(".")
        if bare.endswith("?") or (question and bare == _normal(question).rstrip(".?")):
            dropped += 1  # a question or an echo of the user's question is not a claim
            continue
        numbers = {int(number) for number in re.findall(r"\[(\d+)\]", text)}
        if not numbers and isinstance(evidence, list) and evidence and all(isinstance(item, dict) and type(item.get("number")) is int for item in evidence):
            # Evidence given but the inline mark forgotten: cite the evidence
            # sources.  The quotes below are verified exactly as for marked claims.
            numbers = {item["number"] for item in evidence}
            text = text.rstrip() + "".join(f"[{number}]" for number in sorted(numbers))
        if not numbers:
            dropped += 1  # uncited sentence: never shown, never fails the answer
            continue
        if not isinstance(evidence, list) or not evidence:
            raise Rejected("citation_without_evidence", "Every inline citation needs evidence")
        try:
            checked_evidence = _checked_evidence(text, evidence, numbers, sources)
        except Rejected as error:
            if mode != "checklist" or error.code not in CHECKLIST_DROPPABLE:
                raise
            dropped += 1
            continue
        used_numbers.update(numbers)
        rendered.append(text.strip())
        checked_claims.append({"text": text.strip(), "evidence": checked_evidence})
    if not checked_claims:
        raise Rejected("no_cited_claim", "No claim carries an inline citation")
    # Only checked claims are rendered.  The model's separate answer field may
    # paraphrase them; never show that unverified free-form text to the user.
    answer = "\n".join(rendered)
    if re.search(r"https?://", answer):
        raise Rejected("unverified_url", "Answer contains an unverified inline URL")
    known_numbers = {source["guide_no"] for source in sources}
    if any(number not in known_numbers for number in GUIDE_NUMBER.findall(answer)):
        raise Rejected("unverified_guide_number", "Answer contains an unverified guide number")
    if mode == "checklist":
        lines = [line.strip() for line in answer.splitlines() if line.strip()]
        if not lines or any(not line.startswith("- [ ]") for line in lines):
            raise Rejected("checklist_format", "Each checklist claim must be an action item")
    citations = [{"number": index, "guide_no": source["guide_no"], "title": source["title"], "url": source["url"], "page": source["page"]} for index, source in enumerate(sources, start=1) if index in used_numbers]
    return answer.strip(), citations, checked_claims, dropped


def _verify_claims_semantically(claims: list[dict], *, llm, question: str | None = None, drop_uncertain: bool = False) -> list[dict]:
    """Use the configured LLM as a conservative checker; error and uncertainty never imply support.

    With ``question``, the same call also judges whether the claim answers it.
    A supported claim that does not is dropped (a true but unrelated sentence
    must not answer the question); if none answers it, the answer is withheld.
    Returns the claims that are both supported and relevant.

    With ``drop_uncertain`` (checklist items), an uncertain item is left out
    instead of withholding the rest; a contradicted one still withholds all.
    """
    relevance = (
        ' Also decide whether the claim answers the QUESTION (gives the information asked for, not merely a related fact).'
        ' Return ONLY JSON: {"verdict":"supported"|"contradicted"|"uncertain","answers_question":true|false}.'
        if question else ' Return ONLY JSON: {"verdict":"supported"|"contradicted"|"uncertain"}.'
    )
    kept: list[dict] = []
    for claim in claims:
        evidence = "\n".join(f"[{item['number']}] guide={item['guide_no']}; page={item['page']}; quote={item['quote']}" for item in claim["evidence"])
        messages = [
            ("system", "You are a conservative entailment checker. Decide whether the supplied source quotes support the claim. A quote merely existing is not support. Reject reversed polarity, added prohibition or obligation, added condition, unrelated statements, and uncertainty. KOSHA GUIDE is technical guidance, not itself a legal obligation. Use supported only when the claim follows directly from the quotes." + relevance),
            ("human", (f"QUESTION:\n{question}\n\n" if question else "") + f"CLAIM:\n{claim['text']}\n\nSOURCE QUOTES:\n{evidence}"),
        ]
        try:
            payload = _json(str(llm.invoke(messages).content))
        except Exception:
            raise Rejected("semantic_check_error", "Semantic checker failed") from None
        verdict = payload.get("verdict")
        # Only an explicit true counts: a missing or malformed field is not relevance.
        answers = payload.get("answers_question") is True if question else True
        _record({"step": "semantic_check", "claim": claim["text"], "quotes": [item["quote"] for item in claim["evidence"]], "verdict": verdict, "answers_question": answers})
        if verdict == "uncertain" and drop_uncertain:
            continue
        if verdict != "supported":
            label = verdict if verdict in {"contradicted", "uncertain"} else "invalid"
            raise Rejected(f"semantic_{label}", "Claim is not semantically supported")
        if answers:
            kept.append(claim)
    if not kept:
        if drop_uncertain:
            raise Rejected("semantic_uncertain", "No item is semantically supported")
        raise Rejected("claim_off_topic", "No supported claim answers the question")
    return kept


def _render(claims: list[dict], sources: list[dict]) -> tuple[str, list[dict]]:
    """Answer text and citation list for the claims that remain after verification."""
    used = {item["number"] for claim in claims for item in claim["evidence"]}
    answer = "\n".join(claim["text"] for claim in claims)
    citations = [{"number": index, "guide_no": source["guide_no"], "title": source["title"], "url": source["url"], "page": source["page"]} for index, source in enumerate(sources, start=1) if index in used]
    return answer, citations


def build_answer_graph(*, chroma_dir: Path | None = None, model=None, retriever=None):
    search = retriever or retrieve_evidence

    def retrieve_node(state: QAState) -> QAState:
        return {"evidence": search(state.get("retrieval_query") or state["question"], top_k=state.get("top_k", 5), guide_no=state.get("guide_no"), chroma_dir=chroma_dir)}

    def generate_node(state: QAState) -> QAState:
        sources = _source_records(state.get("evidence", []))
        if not sources:
            return {"answer": INSUFFICIENT, "citations": [], "claims": [], "status": "insufficient_evidence", "withhold_reason": "no_usable_sources"}
        if EXACT_TABLE_REQUEST.search(state["question"]):
            return {"answer": "표·수식의 정확한 값은 PDF 텍스트 추출만으로 확인할 수 없어 답변을 보류합니다.", "citations": [], "claims": [], "status": "needs_manual_review", "withhold_reason": "exact_table_request"}
        context = "\n\n".join(f"[{index}] title={source['title']}\nguide_no={source['guide_no']}\npage={source['page']}\nPDF text={source['text'][:1600]}" for index, source in enumerate(sources, start=1))
        checklist = " For checklist mode, every claim must be one '- [ ]' action item. Do not use formulas." if state.get("mode") == "checklist" else ""
        messages = [
            ("system", "Answer Korean safety questions using ONLY supplied PDF excerpts. KOSHA GUIDE is technical guidance, not itself a legal obligation. Do not infer table/formula values. A claim may contain a number only if that exact number appears in its evidence quote; never compute, convert or round numbers. Return ONLY JSON: {\"answer\":\"exact concatenation of claim texts\",\"claims\":[{\"text\":\"one factual claim with [source-number]\",\"evidence\":[{\"number\":1,\"quote\":\"8-400 character contiguous verbatim source quote\"}]}]}. Each factual claim needs its own evidence object for every inline citation. Do not add text outside claims." + checklist),
            ("human", f"Question: {state['question']}\n\nPDF excerpts:\n{context}"),
        ]
        def withhold(reason: str) -> QAState:
            return {"answer": INSUFFICIENT, "citations": [], "claims": [], "status": "insufficient_evidence", "withhold_reason": reason}

        try:
            llm = model or chat_model()
            response = llm.invoke(messages)
        except Exception:
            # Provider errors can carry request details: keep only the category.
            return withhold("model_error")
        _record({
            "step": "generate", "question": state["question"],
            "sources": [{"number": index, "guide_no": source["guide_no"], "page": source["page"], "id": source["id"]} for index, source in enumerate(sources, start=1)],
            "response": str(response.content),
        })
        try:
            answer, citations, claims, dropped = _parse_answer(str(response.content), sources, mode=state.get("mode", "answer"), question=state["question"])
            # A checklist request is an instruction, not a question to answer.
            checklist_mode = state.get("mode", "answer") == "checklist"
            relevant = _verify_claims_semantically(claims, llm=llm, question=None if checklist_mode else state["question"], drop_uncertain=checklist_mode)
            if len(relevant) < len(claims):
                dropped += len(claims) - len(relevant)
                claims = relevant
                answer, citations = _render(claims, sources)
        except Exception as error:
            _record({"step": "rejected", "code": _rejection_code(error, "verification_failed"), "detail": str(error)})
            return withhold(_rejection_code(error, "verification_failed"))
        return {"answer": answer, "citations": citations, "claims": claims, "status": "answered", "dropped_uncited_claims": dropped}

    graph = StateGraph(QAState)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("generate", generate_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    return graph.compile()


def _result(state: QAState) -> dict:
    evidence = state.get("evidence", [])
    result = {"answer": state["answer"], "citations": state["citations"], "claims": state.get("claims", []), "status": state["status"], "retrieved_count": len(evidence), "usable_pdf_count": len(_source_records(evidence))}
    if state.get("withhold_reason"):
        result["withhold_reason"] = state["withhold_reason"]
    if state.get("dropped_uncited_claims"):
        result["dropped_uncited_claims"] = state["dropped_uncited_claims"]
    return result


def answer_question(question: str, *, guide_no: str | None = None, top_k: int = 5, chroma_dir: Path | None = None, model=None, retrieval_query: str | None = None, mode: str = "answer") -> dict:
    if not question.strip():
        raise ValueError("A nonempty question is required")
    if mode not in {"answer", "checklist"}:
        raise ValueError("Unsupported answer mode")
    result = build_answer_graph(chroma_dir=chroma_dir, model=model).invoke({"question": question, "retrieval_query": retrieval_query or question, "guide_no": guide_no, "top_k": top_k, "mode": mode})
    return _result(result)


def answer_all_guides(question: str, *, top_k: int = 8, chroma_dir: Path | None = None, model=None, semantic_embedder=None) -> dict:
    """Answer from the all-guide semantic+character retrieval path only.

    It intentionally does not fall back to a KOSHA API search or to metadata as
    evidence.  A missing semantic index is a safe, explicit hold rather than a
    silently weaker answer.
    """
    if not question.strip():
        raise ValueError("A nonempty question is required")
    def search(query: str, *, top_k: int, guide_no, chroma_dir):
        return retrieve_all_guides_evidence(
            query, top_k=top_k, chroma_dir=chroma_dir, semantic_embedder=semantic_embedder
        )
    try:
        result = build_answer_graph(chroma_dir=chroma_dir, model=model, retriever=search).invoke(
            {"question": question, "retrieval_query": question, "guide_no": None, "top_k": top_k, "mode": "answer"}
        )
    except RuntimeError as error:
        if str(error) == "semantic index is not ready":
            return {"answer": "전체 지침 의미 색인이 준비되지 않아 답변을 보류합니다.", "citations": [], "claims": [], "status": "semantic_index_unavailable", "withhold_reason": "semantic_index_unavailable", "retrieved_count": 0, "usable_pdf_count": 0}
        raise
    return _result(result)
