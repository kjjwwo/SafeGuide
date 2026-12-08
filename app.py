"""SafeGuide AI Streamlit app: guide discovery, grounded Q&A, source preview and checklist draft."""

from __future__ import annotations

import json

import streamlit as st
from dotenv import load_dotenv

from safeguide.answer import answer_all_guides
from safeguide.checklist import draft_checklist
from safeguide.explore import explore_guides
from safeguide.index import index_metadata, open_collections
from safeguide.llm import chat_key_name, has_chat_key
from safeguide.metadata import collect
from safeguide.pdf_preview import load_pdf_preview
from safeguide.recommend import recommend_guides
from safeguide.service import answer_for_guide, prepare_guide, switch_guide
from safeguide.semantic_index import semantic_index_coverage


@st.cache_data(show_spinner=False)
def load_guides() -> tuple[list[dict[str, str]], int, str]:
    return collect("auto")


# One PDF preview is open at a time.  ``slot`` names where it is drawn: under
# the citation, search result or guide header whose button opened it.  Opening
# another slot closes the previous preview; pressing the same button closes it.
def toggle_preview(slot: str, guide_no: str, page: int = 1) -> None:
    current = st.session_state.get("preview")
    if current and current["slot"] == slot:
        st.session_state.preview = None
        return
    st.session_state.preview = {"slot": slot, "guide_no": guide_no, "page": page}
    st.session_state.scroll_to = f"preview-{slot}"


def preview_is_open(slot: str) -> bool:
    return (st.session_state.get("preview") or {}).get("slot") == slot


def move_preview_page(step: int) -> None:
    st.session_state.preview["page"] += step


def preview_button(label: str, *, key: str, slot: str, guide_no: str, page: int = 1) -> None:
    st.button("미리보기 닫기" if preview_is_open(slot) else label, key=key, on_click=toggle_preview, args=(slot, guide_no, page))


def anchor(name: str) -> None:
    # The margin keeps the target clear of Streamlit's fixed top bar.
    st.html(f'<div id="{name}" style="scroll-margin-top: 4rem"></div>')


def scroll_to_pending_anchor() -> None:
    """Scroll to the anchor a click or a new answer asked for, once."""
    target = st.session_state.pop("scroll_to", None)
    if target:
        scroll_now(target)


def scroll_now(target: str) -> None:
    # The nonce makes every request a new script, so the same target can be
    # scrolled to again.  The element may render after this script, and
    # Streamlit's chat layout pulls the view to the bottom while content is
    # still growing, so the scroll is repeated for about 1.5 s.  The newest
    # request wins, and the user's own wheel, touch or key input stops it.
    st.session_state.scroll_nonce = st.session_state.get("scroll_nonce", 0) + 1
    st.html(
        f"""<script>
(function () {{
  const id = {st.session_state.scroll_nonce};
  window.__safeguideScroll = id;
  const stop = () => {{ if (window.__safeguideScroll === id) window.__safeguideScroll = null; }};
  ["wheel", "touchstart", "keydown"].forEach((name) => window.addEventListener(name, stop, {{once: true, passive: true}}));
  let found = 0;
  (function go(tries) {{
    if (window.__safeguideScroll !== id || tries > 60) return;
    const el = document.getElementById({json.dumps(target)});
    if (el) {{ el.scrollIntoView({{block: "start"}}); found += 1; }}
    if (found < 10) setTimeout(() => go(tries + 1), 150);
  }})(0);
}})();
</script>""",
        unsafe_allow_javascript=True,
    )


def show_citations(citations: list[dict], *, key_prefix: str) -> None:
    if not citations:
        st.info("검증되어 인용된 PDF 근거가 없습니다.")
        return
    with st.expander("원문 근거", expanded=False):
        for citation in citations:
            st.write(f"[{citation['number']}] {citation['title']} · PDF {citation['page']}쪽")
            st.caption(f"KOSHA 원문 URL: {citation['url']}")
            preview_button(
                "이 페이지 미리보기",
                key=f"{key_prefix}_{citation['number']}",
                slot=f"{key_prefix}_{citation['number']}",
                guide_no=citation["guide_no"],
                page=citation["page"],
            )
    # Drawn under the expander rather than inside it, so the page image is not
    # squeezed into the citation list.
    for citation in citations:
        show_preview_slot(f"{key_prefix}_{citation['number']}")


def show_search_summary(result: dict, *, top_k: int) -> None:
    if isinstance(result.get("retrieved_count"), int) and isinstance(result.get("usable_pdf_count"), int):
        st.caption(
            f"Top-k {top_k}: 검색 후보 {result['retrieved_count']}건 중 "
            f"답변에 사용할 수 있는 PDF 발췌 {result['usable_pdf_count']}건 · "
            f"실제 인용 {len(result['citations'])}건"
        )
        st.caption("답변은 PDF에서 추출한 텍스트와 원문 페이지를 대조해 인용합니다. 표·수식·스캔본·복잡한 다단 레이아웃은 추출 순서나 글자가 달라질 수 있어 정확한 값의 근거로 쓰지 않습니다.")


WITHHOLD_REASONS = {
    "no_usable_sources": "질문과 가까운 PDF 발췌를 찾지 못했습니다.",
    "exact_table_request": "표·수식의 정확한 값 요청은 일반 답변 경로에서 다루지 않습니다.",
    "model_error": "답변 모델 호출에 실패했습니다.",
    "model_output_invalid": "모델 응답이 요구한 형식이 아니었습니다.",
    "model_found_no_support": "제공된 PDF 발췌에서 질문에 답하는 내용을 찾지 못했습니다.",
    "citation_without_evidence": "인용 번호는 있지만 근거 문구가 없는 주장이 있었습니다.",
    "no_cited_claim": "인용이 달린 주장이 하나도 없었습니다.",
    "citation_unknown_source": "제공되지 않은 출처를 인용한 주장이 있었습니다.",
    "quote_length_invalid": "인용 문구가 너무 짧거나 길었습니다.",
    "quote_not_in_source": "인용 문구가 해당 PDF 쪽에 없었습니다.",
    "number_not_in_quote": "인용 문구에 없는 숫자가 답변에 있었습니다.",
    "unverified_url": "검증되지 않은 URL이 답변에 있었습니다.",
    "unverified_guide_number": "검증되지 않은 지침 번호가 답변에 있었습니다.",
    "semantic_contradicted": "인용 문구가 주장과 반대되는 내용이었습니다.",
    "semantic_uncertain": "인용 문구가 주장을 직접 뒷받침하는지 확인되지 않았습니다.",
    "claim_off_topic": "원문으로 확인된 문장이 질문에 대한 답이 아니었습니다.",
    "semantic_invalid": "근거 검증 응답을 해석하지 못했습니다.",
    "semantic_check_error": "근거 검증 모델 호출에 실패했습니다.",
    "semantic_index_unavailable": "의미 색인이 준비되지 않았습니다.",
    "formula_card_unverified": "물질 정보 표의 값을 두 방식으로 읽은 결과가 일치하지 않았습니다.",
}


def show_withhold_reason(message: dict) -> None:
    reason = WITHHOLD_REASONS.get(message.get("withhold_reason", ""))
    if reason and message.get("status") != "answered":
        st.caption(f"보류 사유: {reason}")
    if message.get("status") == "answered" and message.get("dropped_uncited_claims"):
        st.caption(f"인용이 없는 문장 {message['dropped_uncited_claims']}개는 검증할 수 없어 답변에서 제외했습니다.")


def show_claim_evidence(claims: list[dict]) -> None:
    for claim in claims:
        for evidence in claim.get("evidence", []):
            st.caption(f"[{evidence['number']}] PDF {evidence['page']}쪽 발췌: {evidence['quote']}")


def show_preview_slot(slot: str) -> None:
    """Draw the open preview here if this is the slot whose button opened it."""
    if not preview_is_open(slot):
        return
    preview = st.session_state.preview
    item = {item["techGdlnNo"]: item for item in load_guides()[0]}.get(preview["guide_no"])
    if item is None:
        st.error("미리보기할 지침 정보를 찾지 못했습니다.")
        return
    with st.container(border=True):
        anchor(f"preview-{slot}")
        show_pdf_preview(item, key_prefix=f"preview_{slot}")


def show_pdf_preview(item: dict[str, str], *, key_prefix: str) -> None:
    preview = st.session_state.preview
    try:
        with st.spinner(f"{item['techGdlnNo']} 원문 PDF {preview['page']}쪽을 렌더링하는 중..."):
            image, pdf_bytes, total_pages = load_pdf_preview(item, max(1, preview["page"]))
    except Exception:
        st.error("원문 PDF를 가져오지 못했습니다. 네트워크 상태 또는 KOSHA 원문 주소를 확인해 주세요.")
        return
    page = preview["page"] = min(max(1, preview["page"]), total_pages)
    left, _ = st.columns([1, 1])
    with left:
        st.image(image, caption=f"{item['techGdlnNm']} · PDF {page}/{total_pages}쪽", width="stretch")
        previous, number, following = st.columns([1, 2, 1], vertical_alignment="center")
        previous.button("\\<", key=f"{key_prefix}_prev", help="이전 페이지", disabled=page <= 1, on_click=move_preview_page, args=(-1,), width="stretch")
        number.markdown(f"<div style='text-align:center'>{page} / {total_pages}</div>", unsafe_allow_html=True)
        following.button("\\>", key=f"{key_prefix}_next", help="다음 페이지", disabled=page >= total_pages, on_click=move_preview_page, args=(1,), width="stretch")
    st.caption("미리보기 이미지는 원문 PDF 페이지를 그대로 렌더링한 것입니다. 표와 수치 확인은 이 이미지 또는 내려받은 원문을 기준으로 하세요.")
    st.download_button("원문 PDF 다운로드", data=pdf_bytes, file_name=f"{item['techGdlnNo']}.pdf", mime="application/pdf", key=f"{key_prefix}_download")


def select_for_question(guide_no: str) -> None:
    st.session_state.guide_select = guide_no
    st.session_state.active_section = "지침 질의응답"


def cache_guide_for_later(item: dict[str, str]) -> None:
    """Download and build the local text index without asking a question."""
    with st.status(f"{item['techGdlnNo']} 원문을 준비하는 중...", expanded=True) as progress:
        try:
            count, reused = prepare_guide(item, on_progress=st.write)
            state = "기존 색인을 사용했습니다" if reused else "PDF를 내려받아 새로 색인했습니다"
            progress.update(label=f"원문 청크 {count}건 준비 완료", state="complete")
            st.session_state["guide_cache_notice"] = f"{item['techGdlnNo']} · {state}"
        except Exception:
            progress.update(label="원문 준비 중 오류가 발생했습니다.", state="error")


def run_grounded_action(item: dict[str, str], *, question: str, top_k: int) -> dict:
    with st.status(f"{item['techGdlnNo']} 원문에서 답변 근거를 찾는 중...", expanded=True) as progress:
        try:
            st.write(f"1/4 · 선택한 파일: {item['techGdlnNo']} · {item['techGdlnNm']}")
            count, reused = prepare_guide(item, on_progress=st.write)
            st.write(f"2/4 · 원문 청크 {count}건 준비 완료" + (" (기존 색인 사용)" if reused else ""))
            if not has_chat_key():
                progress.update(label="LLM 키 설정이 필요합니다.", state="error")
                return {"answer": f"{chat_key_name()}가 설정되지 않아 답변을 생성할 수 없습니다.", "citations": [], "status": "error"}
            st.write("3/4 · 선택 지침의 PDF 발췌에서 질문과 가까운 근거를 검색합니다.")
            result = answer_for_guide(item, question, top_k=top_k, on_progress=st.write)
            st.write("4/4 · 모델의 인용 문구가 PDF 추출 발췌에 실제로 있는지 검사했습니다.")
            if result["status"] == "error":
                progress.update(label="답변 생성 중 오류가 발생했습니다.", state="error")
            else:
                progress.update(label="근거 확인을 마쳤습니다.", state="complete")
            return result
        except Exception:
            # Provider exceptions can include request details or credentials.
            progress.update(label="원문 처리 중 오류가 발생했습니다.", state="error")
            return {"answer": "원문을 가져오거나 색인하지 못했습니다. 잠시 후 다시 시도하거나 다른 지침을 선택해 주세요.", "citations": [], "status": "error"}


def main() -> None:
    load_dotenv()
    st.set_page_config(page_title="SafeGuide AI", page_icon="🦺", layout="wide")
    st.title("SafeGuide AI")
    st.caption("KOSHA GUIDE 원문 근거 기반 산업안전 기술지침 탐색")
    st.warning("KOSHA GUIDE는 기술 지침이며 법적 의무 자체가 아닙니다. 현장 적용 전 원문과 전문가 판단을 확인하세요. 표·수식의 정확한 값은 원문을 직접 확인해야 합니다.")

    try:
        with st.spinner("지침 메타데이터를 확인하는 중..."):
            records, total_count, source = load_guides()
            metadata_collection, _ = open_collections()
            if metadata_collection.count() != len(records):
                index_metadata()
    except Exception:
        st.error("지침 목록을 불러오지 못했습니다. 데이터 파일과 설정을 확인해 주세요.")
        st.stop()
    if not records:
        st.info("사용 가능한 지침 메타데이터가 없습니다.")
        st.stop()

    by_number = {item["techGdlnNo"]: item for item in records}
    with st.sidebar:
        st.header("지침 선택")
        guide_no = st.selectbox("KOSHA GUIDE", options=list(by_number), format_func=lambda number: f"{number} · {by_number[number]['techGdlnNm']}", key="guide_select")
        top_k = st.slider("검색 결과 수 (Top-k)", 3, 10, 5, help="질문과 가까운 검색 결과를 최대 몇 건까지 검토할지 정합니다. 메타데이터도 포함되며, 답변에는 검증된 PDF 원문만 사용합니다. 값을 높여도 답변이 반드시 길어지거나 좋아지지는 않습니다.")
        st.caption("Top-k를 높이면 검토할 후보가 늘어납니다. 답변에 실제 사용된 출처 수는 아래에 별도로 표시됩니다.")
        st.caption(f"로컬 메타데이터 {len(records)}건 · 출처: {source} · API 보고 총 {total_count}건")
        if not has_chat_key():
            st.info(f"답변 생성에는 로컬 .env의 {chat_key_name()}가 필요합니다. (OPENAI_API_KEY, ANTHROPIC_API_KEY, GMS_KEY 중 하나)")

    switch_guide(st.session_state, guide_no)
    item = by_number[guide_no]
    section = st.radio("이용할 기능", ["지침 질의응답", "전체 지침에 질문하기", "문서 찾기"], horizontal=True, key="active_section")

    if section == "전체 지침에 질문하기":
        st.subheader("전체 지침에 질문하기")
        st.caption("의미 색인과 기존 문자 색인에서 PDF 본문 청크를 함께 찾습니다. KOSHA GUIDE는 기술 지침이며 그 자체로 법적 의무를 뜻하지 않습니다.")
        try:
            indexed_chunks, source_chunks = semantic_index_coverage()
            st.caption(f"의미 색인 현황: {indexed_chunks:,}/{source_chunks:,}개 원문 청크")
            if indexed_chunks < source_chunks:
                st.warning("의미 색인이 일부만 완료되었습니다. 아직 색인되지 않은 문서의 의미 검색 결과가 누락될 수 있습니다.")
        except Exception:
            st.warning("의미 색인 현황을 확인할 수 없습니다. 검색 결과를 전체 문서의 검증으로 해석하지 마세요.")
        messages = st.session_state.setdefault("all_guides_messages", [])
        with st.container(border=True):
            if not messages:
                st.info("질문을 입력하면 여러 지침의 검증 가능한 PDF 발췌만 사용해 답변합니다.")
            for index, message in enumerate(messages):
                with st.chat_message(message["role"]):
                    if message["role"] == "assistant":
                        anchor(f"answer-all-{index}")
                    st.markdown(message["content"])
                    if message["role"] == "assistant":
                        show_search_summary(message, top_k=message.get("top_k", top_k))
                        show_withhold_reason(message)
                        if message.get("status") == "semantic_index_unavailable":
                            st.caption("의미 색인이 준비되지 않아 답변을 보류했습니다.")
                        elif message.get("status") == "insufficient_evidence":
                            st.caption("검증 가능한 PDF 근거가 부족하거나 주장과 인용의 대응을 확인하지 못해 답변을 보류했습니다.")
                        show_claim_evidence(message.get("claims", []))
                        show_citations(message.get("citations", []), key_prefix=f"all_chat_{index}")
        question = st.chat_input("전체 KOSHA GUIDE에 대해 질문하세요")
        if question:
            messages.append({"role": "user", "content": question})
            if not has_chat_key():
                result = {"answer": f"{chat_key_name()}가 설정되지 않아 전체 지침 답변을 생성할 수 없습니다.", "citations": [], "claims": [], "status": "error", "retrieved_count": 0, "usable_pdf_count": 0}
            else:
                anchor("answer-pending")
                scroll_now("answer-pending")
                with st.status("전체 지침 PDF 근거를 검색하고 인용을 검증하는 중...", expanded=True) as progress:
                    try:
                        result = answer_all_guides(question, top_k=max(4, top_k))
                        progress.update(label="전체 지침 근거 검증 완료" if result["status"] == "answered" else "답변 보류", state="complete" if result["status"] == "answered" else "error")
                    except Exception:
                        result = {"answer": "전체 지침 검색 또는 근거 검증을 완료하지 못해 답변을 보류합니다.", "citations": [], "claims": [], "status": "error", "retrieved_count": 0, "usable_pdf_count": 0}
                        progress.update(label="전체 지침 처리 오류", state="error")
            messages.append({"role": "assistant", "content": result["answer"], "citations": result["citations"], "claims": result.get("claims", []), "status": result["status"], "withhold_reason": result.get("withhold_reason"), "dropped_uncited_claims": result.get("dropped_uncited_claims"), "retrieved_count": result.get("retrieved_count"), "usable_pdf_count": result.get("usable_pdf_count"), "top_k": max(4, top_k)})
            st.session_state.scroll_to = f"answer-all-{len(messages) - 1}"
            st.rerun()

    elif section == "지침 질의응답":
        with st.container(border=True):
            st.subheader(item["techGdlnNm"])
            st.caption(f"지침 메타데이터 · 번호 {guide_no} · 고시일 {item['techGdlnOfancYmd']}")
            preview_button("지침 원문 보기", key="preview_selected", slot=f"selected_{guide_no}", guide_no=guide_no)
            show_preview_slot(f"selected_{guide_no}")

        st.subheader("지침에 질문하기")
        st.caption("선택한 지침의 원문에서 확인한 내용만 답변합니다. 일반 문단은 PDF 텍스트 발췌와 인용을 대조하지만, 표·수식·스캔본은 글자나 열 순서가 달라질 수 있어 정확한 값 답변을 보류합니다. 원문 보기는 PDF 페이지 이미지와 파일을 제공합니다.")
        with st.container(border=True):
            if not st.session_state.messages:
                st.info("아래 입력창에 질문을 입력하면 대화가 여기에 표시됩니다.")
            for index, message in enumerate(st.session_state.messages):
                with st.chat_message(message["role"]):
                    if message["role"] == "assistant":
                        anchor(f"answer-{guide_no}-{index}")
                    st.markdown(message["content"])
                    if message["role"] == "assistant":
                        show_search_summary(message, top_k=message.get("top_k", top_k))
                        show_withhold_reason(message)
                        if message.get("status") == "insufficient_evidence":
                            st.caption("선택한 지침의 주제와 원문 범위에 맞게 질문을 구체화해 보세요.")
                        show_citations(message.get("citations", []), key_prefix=f"chat_{index}")
                        if message.get("table_location"):
                            location = message["table_location"]
                            st.caption(
                                f"승인된 표 셀 · PDF {location['page']}쪽 표 {location['table_index']} · "
                                f"행: {location['row_header']} · 열: {location['column_header']} · "
                                f"값: {location['value']} {location['unit']}"
                            )
                        if message.get("table_review_reason"):
                            st.caption(f"표 값 보류 사유: {message['table_review_reason']}")
                        if message.get("preview_page"):
                            preview_button("표 원문 페이지 보기", key=f"table_preview_{index}", slot=f"table_{guide_no}_{index}", guide_no=guide_no, page=message["preview_page"])
                            show_preview_slot(f"table_{guide_no}_{index}")
        st.subheader("근거 기반 점검 초안")
        st.caption("원문 PDF 발췌와 인용 검증을 통과한 구체적 항목만 표시합니다. KOSHA GUIDE는 기술 지침이며 법적 의무 자체가 아닙니다.")
        if st.button("선택 지침으로 점검 초안 만들기", key="make_checklist"):
            anchor("checklist-pending")
            scroll_now("checklist-pending")
            st.session_state.scroll_to = "checklist-result"
            with st.status("원문 근거를 확인하는 중…", expanded=True) as progress:
                try:
                    prepare_guide(item, on_progress=st.write)
                    if not has_chat_key():
                        progress.update(label="LLM 키 설정이 필요합니다.", state="error")
                        st.session_state.checklist = {"answer": f"{chat_key_name()}가 설정되지 않아 점검 초안을 만들 수 없습니다.", "citations": [], "status": "error"}
                    else:
                        result = draft_checklist(item)
                        st.session_state.checklist = result
                        progress.update(label="점검 초안 근거 확인 완료", state="complete" if result["status"] == "answered" else "error")
                except Exception:
                    progress.update(label="점검 초안 처리 중 오류가 발생했습니다.", state="error")
                    st.session_state.checklist = {"answer": "원문을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.", "citations": [], "status": "error"}
        checklist_result = st.session_state.get("checklist")
        if checklist_result:
            anchor("checklist-result")
            if checklist_result["status"] == "answered":
                with st.container(border=True):
                    st.markdown(checklist_result["answer"])
                    if checklist_result.get("dropped_uncited_claims"):
                        st.caption(f"원문 인용이나 의미를 확인하지 못한 항목 {checklist_result['dropped_uncited_claims']}개는 초안에서 제외했습니다.")
                    show_citations(checklist_result["citations"], key_prefix="checklist")
            else:
                st.info("원문에서 검증 가능한 구체적 점검 행동을 충분히 찾지 못해 초안을 표시하지 않습니다.")
                show_withhold_reason(checklist_result)
        question = st.chat_input("선택한 지침에 대해 질문하세요")
        if question:
            st.session_state.messages.append({"role": "user", "content": question})
            anchor("answer-pending")
            scroll_now("answer-pending")
            result = run_grounded_action(item, question=question, top_k=top_k)
            st.session_state.messages.append({"role": "assistant", "content": result["answer"], "citations": result["citations"], "status": result["status"], "withhold_reason": result.get("withhold_reason"), "dropped_uncited_claims": result.get("dropped_uncited_claims"), "claims": result.get("claims", []), "table_location": result.get("table_location"), "table_review_reason": result.get("table_review_reason"), "preview_page": result.get("preview_page"), "retrieved_count": result.get("retrieved_count"), "usable_pdf_count": result.get("usable_pdf_count"), "top_k": top_k})
            st.session_state.scroll_to = f"answer-{guide_no}-{len(st.session_state.messages) - 1}"
            st.rerun()

    else:
        st.subheader("상황별 지침 찾기")
        st.caption("작업 상황이나 물질명을 적으면 실제 수집된 지침의 제목에서 관련 후보를 찾습니다. 적합성과 세부 내용은 원문을 확인하세요.")
        if notice := st.session_state.pop("guide_cache_notice", None):
            st.success(notice)
        situation = st.text_input("어떤 작업이나 물질에 관한 지침이 필요한가요?", placeholder="예: 알루미늄 용접 작업장의 노출을 측정하려고 합니다", key="recommend_query")
        if st.button("추천 지침 찾기", key="recommend_button"):
            st.session_state.recommend_searched_query = situation
            try:
                with st.spinner(f"수집된 지침 제목 {len(records)}건에서 '{situation}' 관련 후보를 찾는 중..."):
                    st.session_state.recommend_results = recommend_guides(situation, records)
                st.session_state.recommend_error = None
            except Exception:
                st.session_state.recommend_results = []
                st.session_state.recommend_error = "지침 추천 중 오류가 발생했습니다. 작업 상황이나 물질명을 확인하고 다시 시도해 주세요."
        if "recommend_searched_query" in st.session_state and situation != st.session_state.recommend_searched_query:
            st.info("검색어가 바뀌었습니다. 추천 지침 찾기를 다시 눌러 주세요.")
        elif st.session_state.get("recommend_error"):
            st.info(st.session_state.recommend_error)
        elif "recommend_results" in st.session_state:
            suggestions = st.session_state.recommend_results
            if not suggestions:
                st.info("현재 수집된 지침 제목에서는 분명하게 맞는 후보를 찾지 못했습니다. 물질명이나 작업명을 구체적으로 적어 주세요.")
            for suggestion in suggestions:
                candidate = suggestion["item"]
                with st.container(border=True):
                    st.markdown(f"**{candidate['techGdlnNm']}**")
                    st.caption(f"{candidate['techGdlnNo']} · {candidate['techGdlnOfancYmd']} · {suggestion['reason']}")
                    st.button("이 지침으로 질문하기", key=f"recommend_ask_{candidate['techGdlnNo']}", on_click=select_for_question, args=(candidate["techGdlnNo"],))
                    st.button("원문 내려받아 준비", key=f"recommend_cache_{candidate['techGdlnNo']}", on_click=cache_guide_for_later, args=(candidate,))
                    preview_button("원문 미리보기", key=f"recommend_pdf_{candidate['techGdlnNo']}", slot=f"finder_{candidate['techGdlnNo']}", guide_no=candidate["techGdlnNo"])
                    show_preview_slot(f"finder_{candidate['techGdlnNo']}")

        with st.expander("연도·계열·제목 조건으로 필터", expanded=False):
            st.caption("예: 2018년 이후 A계열 구리 관련 지침")
            condition = st.text_input("탐색 조건", key="explore_condition")
            if st.button("조건 탐색", key="explore_button"):
                st.session_state.explore_query = condition
                try:
                    with st.spinner(f"수집된 지침 제목 {len(records)}건에 조건을 적용하는 중..."):
                        st.session_state.explore_results = explore_guides(condition, records)
                    st.session_state.explore_error = None
                except Exception:
                    st.session_state.explore_results = []
                    st.session_state.explore_error = "조건 탐색 중 오류가 발생했습니다. 제목 키워드, 연도 또는 지침 계열을 확인해 주세요."
            if "explore_query" in st.session_state and condition != st.session_state.explore_query:
                st.info("새 조건을 입력했습니다. 조건 탐색 버튼을 눌러 결과를 확인하세요.")
            elif st.session_state.get("explore_error"):
                st.info(st.session_state.explore_error)
            elif "explore_results" in st.session_state:
                matches = st.session_state.explore_results
                st.write(f"조건에 맞는 지침 {len(matches)}건" + (" (최대 20건 표시)" if len(matches) == 20 else ""))
                for match in matches:
                    st.write(f"{match['techGdlnNo']} · {match['techGdlnNm']} · {match['techGdlnOfancYmd']}")
                    st.button("이 지침으로 질문하기", key=f"explore_ask_{match['techGdlnNo']}", on_click=select_for_question, args=(match["techGdlnNo"],))
                    st.button("원문 내려받아 준비", key=f"explore_cache_{match['techGdlnNo']}", on_click=cache_guide_for_later, args=(match,))

    scroll_to_pending_anchor()


if __name__ == "__main__":
    main()
