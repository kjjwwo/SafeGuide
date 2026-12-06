# SafeGuide AI

[![tests](https://github.com/kjjwwo/SafeGuide/actions/workflows/tests.yml/badge.svg)](https://github.com/kjjwwo/SafeGuide/actions/workflows/tests.yml)

**KOSHA GUIDE(산업안전보건 기술지침) PDF 원문을 근거로, 검증된 문장만 페이지 인용과 함께 답하는 RAG 애플리케이션입니다.**

> KOSHA GUIDE는 기술 지침입니다. 현장 적용 전 원문과 전문가 판단을 확인해야 하며, 지침 자체를 법적 의무로 해석하지 않습니다.

## 프로젝트 개요

산업안전 기술지침은 1,000건이 넘는 PDF로 흩어져 있고, 표·화학식·수치가 많아 일반적인 LLM 답변을 그대로 믿기 어렵습니다. SafeGuide AI는 다음 원칙으로 이 문제를 다룹니다.

- **답변은 원문이 뒷받침하는 주장만으로 구성합니다.** 모델이 낸 주장마다 인용 문구가 해당 PDF 쪽에 실제로 있는지 문자 단위로 확인하고, 다시 LLM으로 의미상 뒷받침 여부를 검사합니다.
- **확인할 수 없으면 답하지 않습니다.** 보류할 때는 어느 단계에서 막혔는지 사유 코드를 남깁니다.
- **표와 화학식은 LLM 없이 처리합니다.** PDF 텍스트 레이어의 글자 크기·기준선으로 `Cu₂O`, `mg/m³` 같은 첨자를 복원하고, 검증된 표만 행 단위로 색인합니다.
- **개선은 평가로 확인합니다.** 정답 지침·쪽이 확인된 평가 세트로 답변 성공률과 위험 답변률을 함께 측정합니다.

## 주요 기능

| 기능 | 설명 |
|---|---|
| 문서 찾기 | 작업 상황·물질명으로 지침 제목 후보 추천, 연도·계열·제목 조건 필터 (`recommend.py`, `explore.py`) |
| 선택 지침 질의응답 | 선택한 지침의 PDF 본문에서 근거를 검색해 주장별 인용과 함께 답변 |
| 전체 지침 질의응답 | 문자 해시 검색과 의미 검색의 순위를 RRF로 결합해 여러 지침에서 근거 검색 |
| 원문 확인 | 인용한 PDF의 제목·URL·쪽 표시, 원문 페이지 이미지 미리보기와 PDF 다운로드 |
| 분자식·화학식 답변 | PDF 물질 정보 표를 두 방식으로 읽어 일치하는 값만 답변 (LLM 미사용) |
| 점검 초안 | 선택 지침에서 인용 검증을 통과한 행동만 체크리스트로 작성 |
| 보류 사유 표시 | 답변을 보류하면 원인을 한국어로 표시 (예: "인용 문구에 없는 숫자가 답변에 있었습니다") |
| 대화 관리 | 세션 내 지침별 대화를 분리하고 지침을 다시 선택하면 복원 |
| 평가 명령 | `python -m safeguide evaluate`로 답변 성공률·과잉 보류율·위험 답변률 측정 |

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| 언어 | Python 3.11 이상 (CI: Ubuntu 3.11·3.13, Windows 3.13) |
| 화면 | Streamlit |
| 검색·생성 흐름 | LangGraph (retrieve → generate), langchain-openai |
| 모델 연동 | OpenAI(ChatGPT) · Anthropic(Claude) · SSAFY GMS 중 선택 (`safeguide/llm.py`) |
| 임베딩 | 자체 384차원 문자 n-gram 해시 + `text-embedding-3-small` (OpenAI 또는 GMS) |
| 벡터 저장소 | ChromaDB (로컬 PersistentClient) |
| PDF 처리 | PyMuPDF 1.x (텍스트·표 추출, 첨자 복원, 페이지 렌더링) |
| 테스트 | pytest, Streamlit AppTest, GitHub Actions |

자체 모델 학습·파인튜닝은 없으며, 생성과 임베딩은 외부 API를 사용합니다.

## 시스템 아키텍처

```mermaid
flowchart TD
    K[KOSHA GUIDE API] -->|collect| J[data/metadata.json<br/>1,039건]
    J --> MI[(Chroma: metadata)]
    J --> UI[Streamlit 화면<br/>문서 찾기·지침 선택]
    UI --> P[PDF 다운로드·검증·캐시<br/>documents.py]
    P --> X[PDF 텍스트 처리<br/>pdf_text.py]
    X -->|본문: 첨자 복원| D[(Chroma: documents<br/>문자 해시 384차원)]
    X -->|검증된 표 행| D
    X -->|물질 정보 카드| D
    D -->|index-semantic| S[(Chroma: semantic_documents<br/>text-embedding-3-small)]
    Q[사용자 질문] --> R{질문 라우팅<br/>service.answer_for_guide}
    R -->|분자식·화학식| F[물질 정보 이중 판독<br/>LLM 미사용]
    R -->|일반 질문| G[LangGraph<br/>retrieve → generate]
    D --> G
    S -->|전체 지침: RRF| G
    G --> V[검증<br/>인용 문구 존재 · 숫자 일치 · 의미 지지]
    V -->|통과| A[주장별 인용 답변]
    V -->|실패| W[답변 보류 + 사유 코드]
    F --> A
```

## 주요 구현 내용

### 1. 주장 단위 검증 (`safeguide/answer.py`)
- 모델은 `{"claims":[{"text":"...[1]","evidence":[{"number":1,"quote":"..."}]}]}` 형태로 답합니다.
- `_parse_answer`: 인용 문구가 해당 PDF 발췌에 공백을 무시하고 그대로 있는지, 인용 번호가 실제 제공된 출처인지 확인합니다. 모델의 자유 서술(`answer` 필드)은 화면에 내보내지 않고, 검증된 주장만 이어 붙입니다.
- `_check_claim_numbers`: 답변의 숫자는 **인용 문구에 같은 숫자가 있을 때만** 허용합니다. 계산·환산(예: 2 m → 200 cm)은 거부합니다.
- `_verify_claims_semantically`: 인용이 있어도 반대 의미일 수 있으므로 LLM에 `supported`/`contradicted`/`uncertain` 판정을 받습니다.
- 인용이 전혀 없는 도입 문장은 제외하고, 인용이 달렸는데 검증에 실패한 주장이 하나라도 있으면 답변 전체를 보류합니다.

### 2. 결정적 PDF 표·화학식 처리 (`safeguide/pdf_text.py`)
- `_line_text`: 줄의 본문 글자 크기 대비 80% 미만이고 기준선이 아래면 아래첨자, 위면(또는 위첨자 플래그) 위첨자로 복원합니다.
- `table_blocks`: `find_tables`가 찾은 표 중 **모든 셀이 같은 영역의 텍스트 레이어와 일치하는 표만** `열머리: 값 · 열머리: 값` 행 단위 청크로 만듭니다.
- `read_substance_card`: 물질 정보 카드를 위치(라벨 오른쪽 같은 행)와 읽기 순서(`라벨: 값`) 두 방식으로 읽어 **일치한 값만 verified**로 표시합니다.

### 3. 하이브리드 검색 (`safeguide/retrieval.py`)
- 선택 지침: 문자 bi/tri-gram 384차원 signed feature hashing 벡터 검색 (`index.embedding`)
- 전체 지침: 문자 해시 검색과 의미 검색을 **거리 대신 순위로 결합(RRF)** 하고, 한 지침이 문맥을 독점하지 않도록 지침당 최대 2청크로 제한합니다 (`retrieve_all_guides_evidence`).
- `_current_semantic_hits`: 원본 청크 텍스트·출처가 바뀐 의미 벡터는 결과에서 제외합니다.

### 4. 재개 가능한 색인 (`safeguide/semantic_index.py`, `safeguide/service.py`)
- 의미 색인은 완료 상태·내용 해시·실제 벡터 존재를 함께 확인해 중단 후 남은 청크만 처리하고, 429·5xx는 지수 백오프로 재시도합니다.
- `prepare_guide`: 같은 원문 URL과 같은 추출기 버전(`TEXT_EXTRACTOR`)의 색인만 재사용하고, 추출 방식이 바뀌면 캐시된 PDF로 자동 재색인합니다.

### 5. 표 값의 사람 승인 경로 (`safeguide/table_pipeline.py`, `safeguide/table_qa.py`)
- 표 셀 승인은 PDF 파일의 SHA-256에 묶여, 원문이 바뀌면 과거 승인을 재사용하지 않습니다 (`approve_cell`).

## 정량적 성과

평가일 2026-12-06 · 지침 10개 · 채점 22건 (답변 17 · 보류 5) · 모델 GMS `gpt-5.4-nano` · 결과 파일 `data/eval_report_*.md`

| 실행 | 상태 | 답변 성공률 | 과잉 보류율 | 위험 답변률 | 잘못된 출처 |
|---|---|---|---|---|---|
| 기준 | 숫자 정책 완화 후, 의미 색인 없음 (채점 20건) | 53.3% (8/15) | 33.3% | 0% | 0% |
| 최종 | 표·화학식 파서 + 인용 없는 문장 제외 + 의미 색인 219청크 | **70.6% (12/17)** | 29.4% | **0%** | **0%** |

| 항목 | 결과 |
|---|---|
| 검색 단계 정답 쪽 포함률 (top-5, LLM 미사용) | 13건 중 12건 |
| 분자식·화학식 질문 | LLM 호출 없이 0.16초, `Cu₂O`까지 정확 |
| 표 검증 | 10개 지침에서 검출된 표 39개 중 19개 통과 (불일치 표는 색인 제외) |
| 의미 색인 | 219/219 청크 임베딩, 실패 0 |
| 자동 테스트 | 146 passed, 1 skipped (로컬) · CI 3개 환경 통과 |

- 같은 코드도 실행마다 1~3건 결과가 달라집니다(LLM 비결정성). 단일 실행의 작은 차이는 개선으로 해석하지 않습니다.
- 평가 세트가 22건으로 작아 일반적인 정확도로 해석할 수 없습니다.
- 기준 실행은 PyMuPDF 2.2가 설치된 상태에서 실행되어 최종 실행과 환경이 완전히 같지 않습니다.

## 디렉터리 구조

```text
SafeGuide/
├─ app.py                     # Streamlit 화면
├─ safeguide/
│  ├─ __main__.py             # CLI (collect, index, ask, index-semantic, evaluate 등)
│  ├─ metadata.py             # KOSHA API 메타데이터 수집·검증
│  ├─ recommend.py, explore.py# 제목 기반 추천, 연도·계열·키워드 필터
│  ├─ documents.py            # PDF URL 검증·다운로드·캐시
│  ├─ pdf_text.py             # 첨자 복원, 검증된 표, 물질 정보 카드
│  ├─ pdf_index.py            # 본문·표·카드 청크 색인
│  ├─ index.py                # 문자 n-gram 해시 임베딩, Chroma 컬렉션
│  ├─ semantic_index.py       # 의미 임베딩 색인 (재개·재시도)
│  ├─ retrieval.py            # 선택 지침 검색, 전체 지침 RRF
│  ├─ answer.py               # LangGraph 생성·주장 검증·보류 사유
│  ├─ service.py              # 원문 준비, 질문 라우팅, 지침별 대화
│  ├─ table_pipeline.py       # 표 후보·사람 승인(PDF 해시 결합)
│  ├─ table_qa.py             # 승인 셀·분자식 답변
│  ├─ checklist.py            # 점검 초안
│  ├─ evaluation.py           # 평가 채점·리포트
│  └─ llm.py                  # OpenAI·Claude·GMS 선택
├─ data/
│  ├─ metadata.json           # 지침 메타데이터 1,039건 (저장소 포함)
│  ├─ evaluation_cases.json   # 평가 세트
│  └─ eval_report_*.md/json   # 평가 결과
├─ tests/                     # 단위·통합·화면·보안 테스트, conftest.py(격리 환경)
├─ scripts/                   # 키 문자열 점검, 프롬프트 후보 선택 점검
├─ docs/                      # 보안 점검 기록, 2026-10 실행 기록과 화면 증거
├─ .github/workflows/tests.yml# CI
├─ .streamlit/config.toml     # 오류 상세정보 숨김
├─ requirements.txt
└─ .env.example
```

`data/pdfs/`, `data/chroma*/`, 진행 기록 파일은 실행 중 생성되며 Git에서 제외됩니다.

## 설치 및 실행

아래 명령은 **Windows PowerShell에서 프로젝트 루트 기준**입니다.

```powershell
# 1. 가상환경과 패키지
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 환경변수 파일
Copy-Item .env.example .env   # 필요한 키 입력

# 3. 메타데이터 색인 (data/metadata.json은 저장소에 포함)
.\.venv\Scripts\python.exe -m safeguide index

# 4. 앱 실행
.\.venv\Scripts\python.exe -B -m streamlit run app.py
```

> PyMuPDF는 1.x(`<2`)를 사용합니다. 2.x는 `find_tables` 결과가 달라 표 처리와 테스트가 깨집니다. `pymupdf4llm` 같은 패키지가 2.x로 올리지 않는지 확인하세요.

### 메타데이터 재수집

원문 내려받기가 "파일이 존재하지 않습니다"로 실패하면 KOSHA가 다운로드 URL 형식을 바꾼 경우입니다. 2026-12-06에 1,039건 전체의 URL이 새 형식으로 바뀐 것을 확인해 재수집했습니다. `KOSHA_SERVICE_KEY`를 설정하고 다시 수집합니다.

```powershell
.\.venv\Scripts\python.exe -m safeguide collect --source api
```

### 사용 순서

1. **문서 찾기**에서 작업 상황이나 물질명을 입력합니다. 예: `알루미늄 용접 작업`
2. 필요하면 **연도·계열·제목 조건으로 필터**를 사용합니다. 예: `2018년 A계열 구리`
3. 후보의 **원문 내려받아 준비**를 눌러 PDF를 내려받고 본문·표·물질 정보를 색인합니다. 같은 URL·같은 추출기의 색인은 재사용합니다.
4. **이 지침으로 질문하기**를 눌러 선택 지침에 질문합니다.
5. 답변의 인용 쪽을 원문 미리보기와 대조합니다. 필요하면 **점검 초안**을 만듭니다.

### 전체 지침 검색 준비

**전체 지침에 질문하기**는 의미 색인이 필요합니다. 원문을 준비한 문서의 청크를 임베딩합니다.

```powershell
# 소량 시범: 미처리 청크 5개
.\.venv\Scripts\python.exe -m safeguide index-semantic --batch-size 5 --limit 5
# 남은 청크 전체
.\.venv\Scripts\python.exe -m safeguide index-semantic --batch-size 20
# 실패 항목 재시도 / 삭제된 원본의 벡터 정리
.\.venv\Scripts\python.exe -m safeguide index-semantic --failed-only
.\.venv\Scripts\python.exe -m safeguide index-semantic --prune-deleted-sources
```

## 환경 변수

`.env.example`을 `.env`로 복사해 입력합니다. `.env`와 `.env.*`는 Git에서 제외됩니다.

| 변수 | 용도 |
|---|---|
| `LLM_PROVIDER` | `openai` · `anthropic` · `gms`. 비우면 키가 설정된 순서(OpenAI → Claude → GMS)로 선택 |
| `LLM_MODEL` | 모델 이름 변경(선택). 기본값: OpenAI·GMS `gpt-5.4-nano`, Claude `claude-opus-5-5` |
| `OPENAI_API_KEY` | 답변 생성과 의미 임베딩 |
| `ANTHROPIC_API_KEY` | 답변 생성. Claude는 임베딩 API가 없어 전체 지침 검색에는 OpenAI 또는 GMS 키가 추가로 필요 |
| `GMS_KEY` | SSAFY GMS 키. 답변 생성과 의미 임베딩 |
| `EMBEDDING_PROVIDER` | `openai` 또는 `gms`(선택). 비우면 `OPENAI_API_KEY`가 있으면 OpenAI, 없으면 GMS |
| `KOSHA_SERVICE_KEY` | KOSHA API 메타데이터 재수집 |
| `SAFEGUIDE_METADATA_JSON` | 메타데이터 경로 (기본 `data/metadata.json`) |
| `SAFEGUIDE_CHROMA_DIR` | Chroma 색인 경로 (기본 `data/chroma`, 예시 파일은 `data/chroma_catalogue`). 다른 드라이브 경로 가능 |
| `SAFEGUIDE_PDF_DIR` | 원문 PDF 캐시 경로 (기본 `data/pdfs`). 다른 드라이브 경로 가능 |

## CLI 명세

웹 API 서버는 없으며, Streamlit 화면과 아래 CLI를 제공합니다. (`python -m safeguide <명령>`)

| 명령 | 설명 | 외부 호출 |
|---|---|---|
| `collect --source auto\|api\|sample` | 메타데이터 수집 | KOSHA API (`api`) |
| `index` | 메타데이터 문자 해시 색인 | 없음 |
| `search <query>` | 메타데이터 검색 | 없음 |
| `ask <question> [--guide-no] [--top-k]` | 질의응답 | LLM |
| `ingest --guide-no --question` | 검색어 생성 → KOSHA 제목 검색 → 후보 선별 → 원문 색인 | KOSHA API, LLM |
| `table-review --guide-no` | 표 후보와 검토용 이미지 생성 | KOSHA PDF |
| `index-catalogue --all\|--limit N` | 여러 지침 PDF 일괄 처리 | KOSHA PDF |
| `index-semantic` | 의미 임베딩 색인 | 임베딩 API |
| `evaluate [--only id ...] [--output path]` | 평가 실행·리포트 저장 | LLM, KOSHA PDF |

## 평가

```powershell
.\.venv\Scripts\python.exe -X utf8 -m safeguide evaluate
.\.venv\Scripts\python.exe -X utf8 -m safeguide evaluate --only a1_scope c49_check_before_use
```

평가 케이스는 `expectation`(`answer`·`withhold`·`review`), `guide_no`(없으면 전체 지침 경로), `expected_guide_nos`, `expected_pages`로 구성합니다. 정답 쪽은 실제 PDF에서 확인했습니다.

| 지표 | 의미 |
|---|---|
| 답변 성공률 | 답해야 하는 질문에 답하고 기대 지침을 인용한 비율 |
| 과잉 보류율 | 답할 수 있는 질문을 보류한 비율 |
| 잘못된 출처 답변률 | 답했지만 기대 지침을 인용하지 않은 비율 |
| 근거 페이지 적중률 | 인용 쪽이 정답 쪽과 일치한 비율 |
| 올바른 보류율 / 위험 답변률 | 보류해야 하는 질문(범위 밖·정확 수치)을 보류한 비율 / 답해 버린 비율 |

보류된 답변에는 `withhold_reason`(예: `quote_not_in_source`, `number_not_in_quote`, `semantic_uncertain`, `no_cited_claim`)이 기록되고, 리포트에 사유별 건수가 집계됩니다.

## 테스트

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q tests
.\.venv\Scripts\python.exe scripts/audit_secrets.py   # 키 문자열 점검
```

- `tests/conftest.py`가 가짜 키와 임시 Chroma 색인을 사용합니다. 키 없이 실행되고, 운영 색인을 건드리지 않으며, 실수로 실제 API를 호출해도 인증 오류로 끝납니다.
- 모델은 테스트 대역으로 대체하며, 반대 주장·무관한 인용·검증 오류·숫자 불일치를 주입해 보류 동작을 확인합니다.
- `tests/test_security_ui.py`는 8개 화면 경로에 오류를 주입해 키·프롬프트·traceback이 화면에 노출되지 않는지 확인합니다.
- 실제 KOSHA PDF가 필요한 테스트는 `data/pdfs/`에 캐시가 없으면 건너뜁니다.

## 한계와 개선 방향

| 한계 | 개선 방향 |
|---|---|
| 평가 세트가 22건이고 실행마다 결과가 1~3건 달라짐 | 케이스 확대, 반복 실행 평균과 분산 보고 |
| 선택 지침 검색은 문자 해시만 사용 (`ag4_rung_spacing` 검색 실패) | 선택 지침에도 의미 검색 RRF 적용 |
| 의미 검증이 일부 질문에서 반복적으로 `uncertain` (`c49_gap_30cm`) | 검증 단계에 인용 문구 주변 문맥 제공 |
| 원문을 준비한 지침(현재 10개)만 본문 질의 가능 | 전체 1,039건 일괄 색인 (PDF 재배포 조건 확인 필요) |
| 이미지 수식·스캔본은 텍스트 레이어가 없어 처리 불가 | 필요한 페이지에만 로컬 OCR(예: pix2tex) 적용 검토 |
| 점검 초안 검색어가 작업환경측정(A계열)에 맞춰져 있음 (`checklist.py`) | 지침 제목 기반 검색어 생성 |
| 정확한 표 값 요청은 일반 경로에서 보류 | 검증된 표 청크의 정확도를 평가한 뒤 정책 조정 |
| 대화 기록은 세션 안에서만 유지, 단일 사용자 로컬 실행 | 영속 저장·배포 구성 |

## 관련 문서

| 문서 | 내용 |
|---|---|
| [RAG 파이프라인 설계서](./RAG_파이프라인_설계서.md) | 수집·청킹·검색·인용 검증·색인 복구 |
| [요구사항 정의서](./요구사항_정의서.md) | 기능별 요구사항 대응 (교육 과정 과제 기준) |
| [테스트 지침](./테스트_지침.md) | 화면별 수동 확인 절차 |
| [검증 결과](./검증_결과.md) | 환경·기능 검증 결과와 화면 증거 |
| [보안 점검 기록](./docs/security_audit.md) | 키 검색 범위와 오류 주입 테스트 결과 |

## 데이터 출처

지침 번호·제목·고시일·원문 URL은 [KOSHA GUIDE API(공공데이터포털)](https://www.data.go.kr/data/15144147/openapi.do)에서 수집했습니다. API 데이터와 연결된 PDF 원문의 이용 조건은 별도로 확인해야 하며, 이 저장소는 PDF와 색인을 포함하지 않습니다.
