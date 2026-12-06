# SafeGuide AI

KOSHA GUIDE PDF에서 근거를 검색하고 주장별 인용을 검증하는 산업안전 RAG 애플리케이션.

> 공개용 README 초안. 명령은 `Portfolio/`가 아닌 **프로젝트 루트**에서 실행합니다. 기존 [README](../README.md)의 설치·사용·주의사항을 보존해 재구성했습니다. 분석일: 2026-12-06.

## 프로젝트 개요

산업안전 지침을 제목·연도·계열 또는 작업 상황으로 찾고, 선택 문서의 PDF 본문으로 질문에 답합니다. 모델이 생성한 주장마다 인용 문구의 원문 존재 여부와 의미적 지지를 검사하며 검증 실패 시 답변을 보류합니다. KOSHA GUIDE는 기술 지침이므로 현장 적용 전 원문과 전문가 판단이 필요하며 지침 자체를 법적 의무로 해석하지 않습니다.

## 주요 기능

- 실제 메타데이터에 기반한 문서 추천과 조건 탐색
- 선택 PDF 다운로드·캐시·페이지별 청킹·색인 재사용
- 선택 지침 질의응답, 페이지 인용 및 PDF 미리보기
- 준비된 문서의 문자·의미 검색 순위 융합을 이용한 전체 지침 질의 경로
- 인용 검증을 적용한 점검 체크리스트 초안
- 지침별 세션 대화 분리 및 복원
- 표 셀의 이미지·텍스트 대조와 사람 승인, 분자식·화학식의 제한된 교차 확인

전체 지침 검색은 전체 KOSHA 문헌 수록을 의미하지 않습니다. 현재 의미 색인은 비어 있어 별도 구축이 필요합니다. 표 검토 후보 생성만으로 수치 답변이 승인되지는 않습니다.

## 기술 스택

| 영역 | 실제 의존성·설정 |
|---|---|
| 언어 | Python 3.11 이상; 확인 환경 3.13.13 |
| UI | Streamlit `>=1.40,<2` |
| 흐름·모델 연동 | LangGraph `>=1,<2`, langchain-openai `>=1,<2`, anthropic `>=2,<3` |
| 저장·검색 | ChromaDB `>=1,<2`, 자체 384차원 문자 n-gram 해시 |
| PDF | PyMuPDF `>=1.24,<2` |
| 통신·설정 | requests `>=2.31,<3`, python-dotenv `>=1,<2` |
| 모델 설정 | `LLM_PROVIDER`로 선택: OpenAI·SSAFY GMS `gpt-5.4-nano`, Claude `claude-opus-5-5` (`LLM_MODEL`로 변경). 임베딩 `text-embedding-3-small`(OpenAI 또는 GMS) |
| 검증 | pytest `>=8,<10`, Streamlit AppTest |

모델명과 공급자 선택은 `safeguide/llm.py`의 설정값입니다. 현재 공급자 제공 여부는 이번 작업에서 호출해 확인하지 않았습니다. 자체 모델 학습·파인튜닝 코드는 없습니다.

## 시스템 아키텍처

```mermaid
flowchart TD
    U[Streamlit 사용자] --> M[메타데이터 탐색·선택]
    K[KOSHA API] --> J[metadata.json]
    J --> M
    M --> P[PDF URL 검증·다운로드·캐시]
    P --> C[페이지별 1200자 청크 / 200자 겹침]
    C --> D[(Chroma documents / 문자 해시)]
    J --> I[(Chroma metadata)]
    D --> E[임베딩 별도 실행]
    E --> S[(semantic_documents v2)]
    U --> Q[질문]
    Q --> R[선택 지침 검색 또는 전체 지침 RRF]
    D --> R
    I --> R
    S --> R
    R --> G[LangGraph retrieve → generate]
    G --> V[인용 문구·출처·주장 의미 검증]
    V --> A[검증 주장과 페이지 인용 / 답변 보류]
    P --> T[표 후보·이미지 검토]
    T --> H[이미지 대조·사람 승인·PDF 해시 확인]
    H --> A
```

## 주요 구현

| 구현 | 처리 방식과 근거 |
|---|---|
| 출처 보존 | `pdf_index.py:chunk_pdf/index_pdf`: 페이지·지침 번호·URL·청크 번호를 유지하고 오래된 청크 제거 |
| 검색 분리 | `index.py:open_collections`: 목록과 PDF 본문 컬렉션 분리; `answer.py:_source_records`는 목록을 답변 근거에서 제외 |
| 순위 융합 | `retrieval.py:retrieve_all_guides_evidence`: 문자 1.0·의미 1.5 가중치로 `weight/(60+rank)` 합산, 지침당 최대 2청크 |
| 주장 검증 | `answer.py:_parse_answer/_verify_claims_semantically`: 인용 문자열 확인 후 LLM 의미 검증, 검증된 주장만 렌더링 |
| 재개 가능한 색인 | `semantic_index.py:index_semantic_chunks`: 정규화 SHA-256·모델 버전·벡터 존재 여부로 재사용, 실패 항목 재처리 |
| 표 검증 | `table_pipeline.py:approve_cell`, `table_qa.py:answer_verified_table_cell`: 행·열·값·단위 대조, 현재 PDF 해시에 결합된 승인만 사용 |
| 화면 정보 보호 | `app.py`의 일반 오류 안내와 `.streamlit/config.toml` 상세 오류 억제 |

위 파일은 모두 `safeguide/` 아래에 있습니다(`app.py` 제외).

## 확인된 수치와 검증 범위

| 항목 | 근거·해석 |
|---|---|
| 메타데이터 1,039건 | 현재 JSON 항목 수와 SQLite 읽기 전용 집계 일치 |
| PDF 12개 / 본문 158청크 / 의미 0청크 | 현재 파일·SQLite 집계. 수집 범위이며 정확도 지표가 아님 |
| 메타데이터 재색인 2회 후 1,039건 유지 | `docs/증빙2.txt` 기존 실행 기록 |
| A-10-2018 준비 0.761초 → 재사용 0.016초 | `docs/증빙4.txt`의 단일 비교. 다운로드·캐시·실행 조건이 달라 일반 성능 개선율로 주장하지 않음 |
| 안전대 질문 인용 답변 성공 | `docs/증빙7.txt`, `증빙8.txt`: PDF 10쪽, 인용 번호 일치 기록; 이번 실 API 재실행 아님 |
| 근거 부족 보류 | `docs/증빙9.txt`: 도메인 밖 질문의 인용 0건; 알루미늄 질문 실패도 `증빙4.txt`에 존재 |

자동 테스트 결과는 [검증 결과](../검증_결과.md), 보안 감사 범위는 [보안 점검 기록](../docs/security_audit.md)에 기록합니다. 정답률·Recall@k·지연시간 분포·비용 개선율은 측정 자료가 없습니다.

## 디렉터리 구조

```text
프로젝트 루트/
├─ app.py                      # Streamlit UI
├─ safeguide/
│  ├─ metadata.py / documents.py / ingest.py  # 수집·다운로드
│  ├─ index.py / pdf_index.py / semantic_index.py
│  ├─ retrieval.py / answer.py / checklist.py
│  ├─ table_pipeline.py / table_qa.py / pdf_preview.py
│  ├─ explore.py / recommend.py / search_terms.py
│  ├─ service.py / evaluation.py / __main__.py
├─ data/                       # 메타데이터·PDF·Chroma·진행 파일
├─ tests/                      # 단위·통합·AppTest
├─ scripts/                    # 보안 검색·후보 선택 점검
├─ docs/                       # 기존 실험 기록·화면 증거
├─ .streamlit/config.toml
├─ requirements.txt / .env.example
└─ Portfolio/                  # 포트폴리오 문서
```

## 설치 및 환경 변수

Windows PowerShell, 프로젝트 루트 기준입니다. 의존성은 버전 범위만 있고 잠금 파일은 없습니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`.env.example`을 루트 `.env`로 복사해 아래 **변수명**을 설정합니다. 실제 키는 공개하지 않습니다.

```dotenv
LLM_PROVIDER=          # openai | anthropic | gms (비우면 설정된 키로 자동 선택)
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GMS_KEY=
KOSHA_SERVICE_KEY=
SAFEGUIDE_METADATA_JSON=data/metadata.json
SAFEGUIDE_CHROMA_DIR=data/chroma_catalogue
SAFEGUIDE_PDF_DIR=data/pdfs
```

LLM 키(`OPENAI_API_KEY`·`ANTHROPIC_API_KEY`·`GMS_KEY` 중 하나)는 생성·의미 검증에, OpenAI 또는 GMS 키는 임베딩에, `KOSHA_SERVICE_KEY`는 API 신규 수집 및 CLI 검색 수집에 필요합니다. 로컬 목록 탐색은 키 없이 가능합니다. 코드의 Chroma 기본 경로는 `data/chroma`이므로 위 경로를 명시해 기존 데이터와 맞춥니다. `.env.*`는 Git 제외 대상이며 `.env.example`만 예외로 포함합니다.

## 실행과 데이터 준비

```powershell
# 로컬 메타데이터가 없을 때만 API 수집
.\.venv\Scripts\python.exe -m safeguide collect --source api
# 목록 색인 후 앱 실행
.\.venv\Scripts\python.exe -m safeguide index
.\.venv\Scripts\python.exe -B -m streamlit run app.py
```

화면에서 문서 찾기 → 원문 내려받아 준비 → 이 지침으로 질문하기 → PDF 인용 대조 순서로 사용합니다. 같은 URL의 기존 본문 색인은 재사용합니다. 전체 질문에 사용하려면 먼저 원문을 준비한 뒤 다음 명령을 실행합니다(API 사용량 발생).

```powershell
.\.venv\Scripts\python.exe -m safeguide index-semantic --batch-size 5 --limit 5
.\.venv\Scripts\python.exe -m safeguide index-semantic --batch-size 5
.\.venv\Scripts\python.exe -m safeguide index-semantic --failed-only
# 삭제 원본의 의미 벡터만 명시적으로 정리
.\.venv\Scripts\python.exe -m safeguide index-semantic --prune-deleted-sources
```

## 인터페이스와 저장 구조

자체 REST 서버·HTTP API·사용자 관계형 DB는 없습니다. Streamlit과 Python CLI를 제공합니다.

| 인터페이스 | 입력 / 출력 |
|---|---|
| `python -m safeguide search "작업환경측정" --limit 5` | 목록 색인 검색 → JSON 후보 |
| `python -m safeguide ingest --guide-no A-1-2018 --question "적용범위"` | LLM 검색어·후보 선택 및 KOSHA 원문 색인 → 청크 수 등 JSON |
| `python -m safeguide ask "적용범위는?" --guide-no A-1-2018 --top-k 5` | 준비된 색인 질문 → answer/citations/claims/status/retrieved_count/usable_pdf_count |
| `python -m safeguide table-review --guide-no A-1-2018` | 검토 후보 JSON·Markdown·이미지 생성; 승인 완료를 뜻하지 않음 |

외부 요청은 KOSHA `getKoshaGuide` GET(`callApiId=1050`, 페이지·제목 조건), 설정한 LLM(OpenAI·Anthropic·GMS) chat 및 OpenAI 호환 embeddings POST입니다. 구현: `llm.py`, `metadata.py`, `documents.py`, `search_terms.py`, `semantic_index.py`.

Chroma는 SQLite/HNSW 파일로 영속화합니다. `metadata`는 지침 번호를 ID로 제목·고시일·URL을 저장하고, `documents`는 `지침번호:p페이지:c청크` ID로 본문·출처를 저장합니다. 의미 컬렉션 `semantic_documents_text_embedding_3_small_v2`는 원본 청크 ID·텍스트 해시·모델 버전을 추가합니다. 대화는 Streamlit 세션 메모리에 있으며 사용자 계정·영속 대화 저장은 없습니다.

## 테스트

운영 DB와 분리해 실행하고 환경 변수를 복원합니다.

```powershell
$previousChromaDir = $env:SAFEGUIDE_CHROMA_DIR
try {
    $env:SAFEGUIDE_CHROMA_DIR = Join-Path $env:TEMP ('safeguide-test-' + [guid]::NewGuid().ToString('N'))
    .\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q tests
} finally {
    if ($null -eq $previousChromaDir) {
        Remove-Item Env:SAFEGUIDE_CHROMA_DIR -ErrorAction SilentlyContinue
    } else { $env:SAFEGUIDE_CHROMA_DIR = $previousChromaDir }
}
.\.venv\Scripts\python.exe -B scripts/audit_secrets.py
```

테스트는 모델·네트워크 대역과 임시 PDF/DB를 사용하므로 실제 API 품질 평가를 대신하지 않습니다. `evaluation.py:evaluate_cases`는 답변 상태·필수 지침 인용 여부를 평가하며 의미적 정답을 판정하지 않습니다. 평가 JSON 4건 중 2건은 `review`여서 채점에서 제외됩니다.

## 한계와 개선 방향

- 현재 의미 색인 0건: 전체 질의는 보류 예상. 일부 본문만 준비되어 전체 지침 완비를 주장할 수 없음.
- 일반 답변에서 인용 번호 외 숫자를 차단해 날짜·지침 번호 등 정상 답변도 보류될 수 있음.
- 생성과 의미 검증이 같은 모델을 사용해 오류가 상관될 가능성. 전문가 정답셋과 독립 검증 필요.
- 1,200/200 청킹, 거리 0.85, RRF 가중치는 코드 설정이며 최적화 실험 근거 부족.
- OCR·범용 복잡 표 해석·다중 사용자 인증·배포 운영 지표는 미구현 또는 미확인.
- 같은 URL 원문의 변경 감지, 재시도 지표 집계 및 색인 버전 검증 강화 필요.

## 관련 문서·데이터 권한

[포트폴리오](./PORTFOLIO.md) · [보안 점검](../docs/security_audit.md) · [요구사항](../요구사항_정의서.md) · [파이프라인](../RAG_파이프라인_설계서.md) · [검증 기록](../검증_결과.md) · [수동 테스트](../테스트_지침.md).

메타데이터 출처는 기존 README의 [KOSHA GUIDE API 안내](https://www.data.go.kr/data/15144147/openapi.do)입니다. PDF·추출 본문·임베딩 재배포 권한과 교육기관·팀 공개 승인은 확인 필요입니다. 이번 분석은 이용 약관을 외부 조회하거나 공개 권한을 확정하지 않았습니다.
