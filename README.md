# SafeGuide AI

[![tests](https://github.com/kjjwwo/SafeGuide/actions/workflows/tests.yml/badge.svg)](https://github.com/kjjwwo/SafeGuide/actions/workflows/tests.yml)

**KOSHA GUIDE(산업안전보건 기술지침) PDF 원문을 근거로, 검증된 문장만 페이지 인용과 함께 답하는 RAG 애플리케이션입니다.**

> KOSHA GUIDE는 기술 지침입니다. 현장 적용 전 원문과 전문가 판단을 확인해야 하며, 지침 자체를 법적 의무로 해석하지 않습니다.

![SafeGuide 시연: 지침 질의응답, 전체 지침 질문, 범위 밖 질문 보류](docs/demo.gif)

시연 GIF에서 응답을 기다리는 구간은 4배속으로 재생하고 화면에 표시했습니다.

## 프로젝트 개요

산업안전 기술지침은 1,000건이 넘는 PDF로 흩어져 있고, 표·화학식·수치가 많아 일반적인 LLM 답변을 그대로 믿기 어렵습니다. SafeGuide AI는 다음 원칙으로 이 문제를 다룹니다.

- **답변은 원문이 뒷받침하는 주장만으로 구성합니다.** 모델이 낸 주장마다 인용 문구가 해당 PDF 쪽에 실제로 있는지 문자 단위로 확인하고, 다시 LLM으로 의미상 뒷받침 여부를 검사합니다.
- **확인할 수 없으면 답하지 않습니다.** 보류할 때는 어느 단계에서 막혔는지 사유 코드를 남깁니다.
- **표와 화학식은 LLM 없이 처리합니다.** PDF 텍스트 레이어의 글자 크기·기준선으로 `Cu₂O`, `mg/m³` 같은 첨자를 복원하고, 검증된 표만 행 단위로 색인합니다.
- **개선은 반복 평가로 확인합니다.** 정답 지침·쪽이 확인된 평가 세트를 여러 번 실행해 답변 성공률과 위험 답변률의 평균과 편차를 함께 봅니다.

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
| 평가 명령 | `python -m safeguide evaluate --repeat N`으로 답변 성공률·과잉 보류율·위험 답변률의 평균·편차와 케이스별 안정성 측정 |

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| 언어 | Python 3.11 이상 (CI: Ubuntu 3.11·3.13, Windows 3.13) |
| 화면 | Streamlit |
| 검색·생성 흐름 | LangGraph (retrieve → generate), langchain-openai |
| 모델 연동 | OpenAI(ChatGPT) · Anthropic(Claude) · OpenAI 호환 게이트웨이(GMS) 중 선택 (`safeguide/llm.py`) |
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
- 모델은 `{"claims":[{"text":"...[1]","evidence":[{"number":1,"quote":"..."}]}]}` 형태로 답합니다. 화면에는 검증을 통과한 주장만 이어 붙여 보여 주고, 모델의 자유 서술(`answer` 필드)은 내보내지 않습니다.
- `_parse_answer`: 인용 문구가 해당 PDF 쪽 발췌에 공백을 무시하고 그대로 있는지, 인용 번호가 실제 제공된 출처인지 확인합니다. 원문 순서대로 이어지는 조각 1~3개(각 8자 이상)는 허용하고 "…"로 이어 표시합니다(`_quote_fragments`).
- 문장에 `[n]` 표시가 빠져도 evidence 번호가 있으면 그 출처의 인용으로 처리합니다. 인용 문구 대조는 똑같이 적용합니다. 질문 형태이거나 사용자 질문을 반복한 문장은 주장으로 인정하지 않습니다.
- `_check_claim_numbers`: 답변의 숫자는 **인용 문구에 같은 숫자가 있을 때만** 허용합니다. 계산·환산(예: 2 m → 200 cm)은 거부합니다.
- `_verify_claims_semantically`: 인용이 있어도 반대 의미일 수 있으므로 LLM에 `supported`/`contradicted`/`uncertain` 판정을 받습니다. 같은 호출에서 주장이 질문에 답하는지도 판정해, 사실이지만 질문과 관계없는 문장은 제외합니다(`claim_off_topic`).
- 인용이 달린 주장 하나라도 검증에 실패하면 답변 전체를 보류하고 사유 코드를 남깁니다.

### 2. 결정적 PDF 표·화학식 처리 (`safeguide/pdf_text.py`)
- `_line_text`: 줄의 본문 글자 크기 대비 80% 미만이고 기준선이 아래면 아래첨자, 위면(또는 위첨자 플래그) 위첨자로 복원합니다.
- `_spaced`: 글자층에 공백이 없는 PDF(표본 40개 중 31개)에서 단어 사이의 넓은 글자 간격을 공백으로 복원합니다.
- `table_blocks`: `find_tables`가 찾은 표 중 **모든 셀이 같은 영역의 텍스트 레이어와 일치하는 표만** `열머리: 값 · 열머리: 값` 행 단위 청크로 만듭니다. 병합 셀은 덮는 셀의 값으로 채워 모든 행이 행·열 이름을 갖습니다.
- `page_text(tables=...)`: 본문에서도 표는 셀 단위로 읽어, 좌우로 나란한 칸이 줄마다 섞이지 않습니다.
- `read_substance_card`: 물질 정보 카드를 위치(라벨 오른쪽 같은 행)와 읽기 순서(`라벨: 값`) 두 방식으로 읽어 **일치한 값만 verified**로 표시합니다.

### 3. 하이브리드 검색 (`safeguide/retrieval.py`)
- 선택 지침: 문자 bi/tri-gram 384차원 signed feature hashing 벡터 검색(`index.embedding`)과 의미 검색을 지침 범위 안에서 RRF로 결합합니다. held-out 세트에서 정답 쪽 검색 적중이 9/13 → 13/13으로 늘었고, 응답은 평균 약 1.5초 느려집니다. 임베딩 키나 해당 지침의 의미 벡터가 없으면 문자 해시 검색만 씁니다.
- 전체 지침: 문자 해시 검색과 의미 검색을 **거리 대신 순위로 결합(RRF)** 하고, 한 지침이 문맥을 독점하지 않도록 지침당 최대 2청크로 제한합니다 (`retrieve_all_guides_evidence`).
- `_current_semantic_hits`: 원본 청크 텍스트·출처가 바뀐 의미 벡터는 결과에서 제외합니다.

### 4. 재개 가능한 색인 (`safeguide/semantic_index.py`, `safeguide/service.py`)
- 의미 색인은 완료 상태·내용 해시·실제 벡터 존재를 함께 확인해 중단 후 남은 청크만 처리하고, 429·5xx는 지수 백오프로 재시도합니다.
- `prepare_guide`: 같은 원문 URL과 같은 추출기 버전(`TEXT_EXTRACTOR`)의 색인만 재사용하고, 추출 방식이 바뀌면 캐시된 PDF로 자동 재색인합니다.

### 5. 표 값의 사람 승인 경로 (`safeguide/table_pipeline.py`, `safeguide/table_qa.py`)
- 표 셀 승인은 PDF 파일의 SHA-256에 묶여, 원문이 바뀌면 과거 승인을 재사용하지 않습니다 (`approve_cell`).

## 정량적 성과

평가일 2026-12-08 · 지침 10개(235청크) · 모델 GMS 경유 `gpt-5.4-nano` · 각 5회 반복 · 결과 `data/eval/*/summary.md`

**기존 평가 세트** (채점 22건: 답변 17 · 보류 5)

| 실행 | 답변 성공률 (평균 ± 표준편차, 범위) | 과잉 보류율 | 위험 답변률 | 잘못된 출처 |
|---|---|---|---|---|
| 기준선 | 61.2% ± 10.7%p (47.1~70.6%) | 38.8% | 0% | 0% |
| 최종 | **80.0% ± 6.7%p (70.6~88.2%)** | 20.0% | **0%** | **0%** |

**held-out 세트** (개선 규칙 설계에 쓰지 않은 18건: 답변 15 · 보류 3)

| 실행 | 답변 성공률 (평균 ± 표준편차, 범위) | 과잉 보류율 | 위험 답변률 | 잘못된 출처 |
|---|---|---|---|---|
| 기준선 | 42.7% ± 7.6%p (33.3~53.3%) | 57.3% | 6.7% | 0% |
| 최종 | **82.7% ± 7.6%p (73.3~93.3%)** | 17.3% | **0%** | **0%** |

| 항목 | 결과 |
|---|---|
| 개선 내용 | 보류 원인의 대부분이 인용 표시 형식 문제였음 (기준선 보류 33건 중 22건이 `[n]` 표시 누락). 형식은 복구하고 근거 검증은 유지 |
| 분자식·화학식 질문 | LLM 호출 없이 약 0.15초, `Cu₂O`까지 정확 |
| 표 검증 | 10개 지침에서 검출된 표 39개 중 28개 통과 (추출 방식 변경 전 19개, 불일치 표는 색인 제외) |
| 표 질문 6건 | 답변 성공률 73.3% → 86.6%, 근거 쪽 적중 36% → 100% (추출 방식 변경 전후) |
| 자동 테스트 | 171 통과 · 1 건너뜀 · CI 3개 환경 |

- 같은 코드도 실행마다 1~3건 결과가 달라집니다. 이전에 단일 실행으로 보고한 53.3%와 70.6%는 모두 기준선의 반복 측정 범위 안에 있었습니다.
- 추출 방식 변경(띄어쓰기 복원, 표 셀 단위 읽기, 병합 셀 처리)으로 기존 세트는 88.2% → 80.0%, held-out은 78.7% → 82.7%가 되어 세 세트 합계(답변 38건)는 82.1%로 같았습니다. 자세한 내용은 [검증_결과.md](./docs/검증_결과.md)에 있습니다.
- 평가 세트가 작아 일반적인 정확도로 해석할 수 없습니다.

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
│  ├─ retrieval.py            # 선택·전체 지침 검색 (문자 해시 + 의미 검색 RRF)
│  ├─ answer.py               # LangGraph 생성·주장 검증·보류 사유
│  ├─ service.py              # 원문 준비, 질문 라우팅, 지침별 대화
│  ├─ table_pipeline.py       # 표 후보·사람 승인(PDF 해시 결합)
│  ├─ table_qa.py             # 승인 셀·분자식 답변
│  ├─ checklist.py            # 점검 초안
│  ├─ evaluation.py           # 평가 채점·반복 실행 집계·리포트
│  └─ llm.py                  # OpenAI·Claude·GMS 선택
├─ data/
│  ├─ metadata.json           # 지침 메타데이터 1,039건 (저장소 포함)
│  ├─ evaluation_cases.json   # 평가 세트
│  ├─ evaluation_holdout.json # held-out 평가 세트
│  └─ eval/<이름>/            # 반복 평가 결과 (summary.md, run*.json)
├─ tests/                     # 단위·통합·화면·보안 테스트, conftest.py(격리 환경)
├─ scripts/                   # 키 문자열 점검, 프롬프트 후보 선택 점검
├─ docs/                      # 설계서, 요구사항, 검증 결과, 테스트 지침, 보안 점검, 포트폴리오
├─ .github/workflows/tests.yml# CI
├─ .streamlit/config.toml     # 오류 상세정보 숨김
├─ requirements.txt
└─ .env.example
```

`data/pdfs/`, `data/chroma*/`, 진행 기록 파일, 평가 진단 기록(`data/eval/*/diagnostics/`)은 실행 중 생성되며 Git에서 제외됩니다.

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
| `GMS_KEY` | OpenAI 호환 게이트웨이(GMS) 키. 답변 생성과 의미 임베딩 |
| `GMS_BASE_URL` | GMS 게이트웨이 주소 (`https://…/v1/`). `GMS_KEY`와 함께 필요 |
| `EMBEDDING_PROVIDER` | `openai` 또는 `gms`(선택). 비우면 `OPENAI_API_KEY`가 있으면 OpenAI, 없으면 GMS |
| `KOSHA_SERVICE_KEY` | KOSHA API 메타데이터 재수집 |
| `SAFEGUIDE_METADATA_JSON` | 메타데이터 경로 (기본 `data/metadata.json`) |
| `SAFEGUIDE_CHROMA_DIR` | Chroma 색인 경로 (기본 `data/chroma`, 예시 파일은 `data/chroma_full_v2`). 다른 드라이브 경로 가능 |
| `SAFEGUIDE_PDF_DIR` | 원문 PDF 캐시 경로 (기본 `data/pdfs`). 다른 드라이브 경로 가능 |

## 데이터 저장 위치

모두 로컬 디스크에 저장되며 외부 저장소는 쓰지 않습니다. `data/metadata.json`, 평가 케이스, `data/eval/` 결과만 Git에 포함되고, 나머지는 `.gitignore`로 제외됩니다. 크기는 2026-12-08 전체 지침 색인 기준 실측값입니다.

| 경로 | 내용 | 크기 |
|---|---|---|
| `data/metadata.json` | KOSHA 지침 메타데이터 1,039건 (번호·제목·고시일·원문 URL) | 280KB |
| `data/pdfs/` (`SAFEGUIDE_PDF_DIR`) | 내려받은 원문 PDF 캐시 1,037개 (`T-25-2021`, `A-142-2018`은 KOSHA가 빈 파일 반환) | 465MB |
| `data/chroma_full_v2/` (`SAFEGUIDE_CHROMA_DIR`) | Chroma 색인. 텍스트·메타데이터·쓰기 기록은 `chroma.sqlite3`(604MB), 벡터 검색 인덱스는 컬렉션별 HNSW 폴더(약 208MB) | 783MB |
| `data/table_reviews/` | 표 후보 검토 파일(`*.tables.json`, `*.tables.md`)과 표 영역 이미지. 사람 승인 경로용이며 답변 근거로는 쓰지 않음 | 124MB (이미지 108MB) |
| `data/*_progress.json` | 색인·임베딩 진행 기록. 중단 후 이어서 처리할 때 사용 | 수십 KB |
| `data/eval/<이름>/` | 반복 평가 결과(`run*.json`, `summary.*`). `diagnostics/`(모델 원문 응답)는 Git 제외 | 결과당 약 30~60KB |

Chroma 컬렉션:

| 컬렉션 | 건수 | 저장 내용 | 벡터 |
|---|---|---|---|
| `metadata` | 1,039 | 지침 제목·번호·URL | 문자 해시 384차원 (로컬 계산) |
| `documents` | 26,349 | PDF 본문·표·물질정보 청크 텍스트와 출처(지침, 쪽, URL, 추출기 버전) | 문자 해시 384차원 (로컬 계산) |
| `semantic_documents_text_embedding_3_small_v2` | 26,349 | `documents` 청크 ID와 원본 텍스트 해시 | `text-embedding-3-small` 1,536차원 (OpenAI/GMS API로 생성) |

- 의미 임베딩은 API로 한 번 만든 뒤 로컬 Chroma에 저장되므로, 이후 검색에는 질문 1건의 임베딩 호출만 필요합니다. 입력 한도(8,191토큰)를 넘는 표 청크 1개(11,806토큰)는 앞 8,000토큰으로 벡터를 만들고, 저장·인용하는 원문은 자르지 않습니다.
- HNSW 인덱스는 1,000건마다 디스크에 저장됩니다(`index.HNSW_BATCHING`). 예전 값(100,000)에서는 인덱스가 저장되지 않아 프로세스마다 첫 검색에서 컬렉션당 약 16초씩 다시 만들었습니다. 지금은 첫 검색이 약 0.2~0.4초이고, 질문 하나를 새 프로세스에서 처리하는 데 LLM 호출을 포함해 약 13초가 걸립니다.
- 예전 설정으로 만든 색인은 새 코드로 한 번 쓰면(예: `python -m safeguide index`) HNSW 파일이 만들어집니다. 쌓인 쓰기 기록은 앱을 끈 상태에서 `.venv\Scripts\chroma.exe vacuum --path data/chroma_full_v2 --force`로 정리합니다(1.2GB → 783MB).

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
| `evaluate [--cases path] [--only id ...] [--repeat N --label 이름]` | 평가 실행. 반복 시 `data/eval/<이름>/`에 요약 저장 | LLM, KOSHA PDF |

## 평가

```powershell
# 같은 케이스를 5회 실행해 평균·편차·케이스별 통과 횟수 기록
.\.venv\Scripts\python.exe -X utf8 -m safeguide evaluate --repeat 5 --label 이름
# held-out 세트
.\.venv\Scripts\python.exe -X utf8 -m safeguide evaluate --cases data/evaluation_holdout.json --repeat 5 --label 이름
# 일부 케이스만 1회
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

- 반복 실행 요약(`summary.md`)에는 비교 조건(커밋, 모델, 케이스 파일 해시, 색인 크기)이 함께 기록됩니다. 조건이 다른 요약끼리는 비교하지 않습니다.
- 보류된 답변에는 `withhold_reason`(예: `quote_not_in_source`, `number_not_in_quote`, `semantic_uncertain`, `no_cited_claim`)이 기록되고 사유별 건수가 집계됩니다.
- 반복 실행의 진단 기록(검색된 출처, 모델 원문 응답, 의미 판정)은 `data/eval/<이름>/diagnostics/`에 저장되며 Git에서 제외됩니다.

## 테스트

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q tests
.\.venv\Scripts\python.exe scripts/audit_secrets.py   # 키 문자열 점검
```

- `tests/conftest.py`가 가짜 키, 예약 도메인(`.invalid`) 게이트웨이 주소, 임시 Chroma 색인을 사용합니다. 키 없이 실행되고, 운영 색인을 건드리지 않으며, 실수로 실제 API를 호출해도 인증 오류로 끝납니다.
- 모델은 테스트 대역으로 대체하며, 반대 주장·무관한 인용·검증 오류·숫자 불일치를 주입해 보류 동작을 확인합니다.
- `tests/test_security_ui.py`는 8개 화면 경로에 오류를 주입해 키·프롬프트·traceback이 화면에 노출되지 않는지 확인합니다.
- 실제 KOSHA PDF가 필요한 테스트는 `data/pdfs/`에 캐시가 없으면 건너뜁니다.

## 한계와 개선 방향

| 한계 | 개선 방향 |
|---|---|
| 평가 세트가 작음 (지침 10개, 답변 케이스 32건) | 케이스와 지침 범위 확대 |
| 의미 검증이 일부 질문에서 반복적으로 `uncertain` (`c49_wearing_work`) | 검증 단계에 인용 주변 문맥 제공 검토 |
| 원문을 준비한 지침만 본문 질의 가능 | 전체 1,039건 일괄 색인 (`index-catalogue --all`, PDF 재배포 조건 확인 필요) |
| 이미지 수식·스캔본은 텍스트 레이어가 없어 처리 불가 | 필요한 페이지에만 로컬 OCR 적용 검토 |
| 전체 지침 검색은 임베딩 API 키가 필요 | 로컬 임베딩 모델 검토 |
| 정확한 표 값 요청은 일반 경로에서 보류 | 검증된 표 청크의 정확도를 평가한 뒤 정책 조정 |
| 대화 기록은 세션 안에서만 유지, 단일 사용자 로컬 실행 | 영속 저장·배포 구성 |

## 관련 문서

| 문서 | 내용 |
|---|---|
| [RAG 파이프라인 설계서](./docs/RAG_파이프라인_설계서.md) | 수집·청킹·검색·인용 검증·평가 설계와 근거 |
| [요구사항 정의서](./docs/요구사항_정의서.md) | 과제 요구사항 번호별 구현 위치와 판정 |
| [검증 결과](./docs/검증_결과.md) | 환경 확인, 반복 평가 결과, 개선 전후 비교 |
| [테스트 지침](./docs/테스트_지침.md) | 자동 테스트·평가·화면 수동 확인 절차 |
| [보안 점검 기록](./docs/security_audit.md) | 키 검사, 오류 화면 비노출, 데이터 이용 조건 |
| [포트폴리오](./docs/PORTFOLIO.md) | 프로젝트 요약, 의사결정, 문제 해결, 성과 |

## 데이터 출처

지침 번호·제목·고시일·원문 URL은 [KOSHA GUIDE API(공공데이터포털)](https://www.data.go.kr/data/15144147/openapi.do)에서 수집했습니다. API 데이터와 연결된 PDF 원문의 이용 조건은 별도로 확인해야 하며, 이 저장소는 PDF와 색인을 포함하지 않습니다.
