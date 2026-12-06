# SafeGuide AI

**KOSHA GUIDE 원문을 근거로 산업안전 지침을 찾고 질문에 답하는 RAG 애플리케이션입니다.**

지침의 제목·연도·계열로 문서를 찾고, 선택한 PDF의 내용을 검색해 페이지 단위 인용과 함께 답변합니다. 답변의 주장과 인용 문구를 검증하며, 근거가 부족하면 답변을 보류합니다.

> KOSHA GUIDE는 기술 지침입니다. 현장 적용 전 원문과 전문가 판단을 확인해야 하며, 지침 자체를 법적 의무로 해석하지 않습니다.

## 주요 기능

| 기능 | 설명 |
|---|---|
| 문서 찾기 | 작업 상황·물질명으로 후보를 찾고, 연도·계열·제목 조건으로 필터링 |
| 선택 지침 질의응답 | 선택한 지침의 PDF 본문에서 근거를 검색해 답변 |
| 전체 지침 질의응답 | 준비된 본문에 대해 문자 검색과 의미 검색의 순위를 융합 |
| 원문 확인 | 인용한 PDF의 제목·URL·페이지와 원문 미리보기 제공 |
| 점검 초안 | 선택 지침에서 확인한 행동을 인용이 있는 체크리스트로 작성 |
| 대화 관리 | 세션 내 지침별 대화를 분리하고 지침 재선택 시 복원 |

### PDF 표·화학식 처리 (LLM 미사용)

일반 텍스트 추출은 `Cu₂O`를 `Cu2O`로, `mg/m³`를 `mg/m3`로 평탄화하고 표의 행·열 관계를 잃습니다. `safeguide/pdf_text.py`는 PDF 텍스트 레이어의 글자 정보만으로 이를 복원합니다.

| 대상 | 방법 | 검증 |
|---|---|---|
| 아래·위첨자 | 줄 본문보다 작은 글자(80% 미만) + 기준선 아래/위(또는 위첨자 플래그) | 첨자를 되돌린 결과가 원래 텍스트 레이어와 동일 |
| 격자 표 | `find_tables` 셀에 첨자 복원을 적용해 `열머리: 값 · 열머리: 값` 행 단위 청크 생성 | 모든 셀이 같은 영역의 텍스트 레이어와 일치할 때만 색인 (불일치 표는 통째로 제외) |
| 물질 정보 카드 (분자식·화학식·분자량·CAS No.·녹는점·끓는점·용해도) | ① 라벨 오른쪽 같은 행의 글줄(위치) ② 읽기 순서의 `라벨: 값` | 두 방법이 일치하는 값만 사용. 분자식·화학식 질문은 LLM 호출 없이 답변 |

10개 지침 PDF에서 `find_tables`가 찾은 표 39개 중 19개가 검증을 통과했습니다. 추출 방식이 바뀌면(`TEXT_EXTRACTOR`) 기존 색인은 캐시된 PDF로 자동 재색인됩니다. 이미지로 삽입된 수식·스캔본은 텍스트 레이어가 없어 처리하지 않습니다.

표·수식의 정확한 값은 별도 검토 경로를 사용합니다. 일반 답변의 숫자는 **인용 문구에 그대로 있는 숫자만** 허용하며, 계산·환산·반올림한 값은 보류합니다. 표 추출 청크는 일반 답변 근거에서 제외됩니다.

## 기술 구성

| 영역 | 사용 기술 |
|---|---|
| 실행 환경 | Python 3.11 이상 (3.13.13에서 테스트) |
| 사용자 화면 | Streamlit |
| 검색·생성 흐름 | LangGraph, LangChain OpenAI 연동 |
| 벡터 저장소 | ChromaDB |
| PDF 처리 | PyMuPDF (글자 크기·기준선 기반 첨자 복원, 표·물질정보 결정적 파서. OCR·LLM 미사용) |
| 모델 연동 | OpenAI(ChatGPT) · Anthropic(Claude) · SSAFY GMS 중 선택 |
| 검증 | pytest, Streamlit AppTest |

선택 지침 질문은 해당 지침의 문자 해시 색인을 검색합니다. 전체 지침 질문은 문자 해시 색인과 `text-embedding-3-small` 의미 색인을 별도 컬렉션으로 유지하고 검색 순위를 결합합니다.

```text
지침 메타데이터 → 문서 탐색·선택 → PDF 다운로드·캐시 → 페이지별 청킹(본문·표·물질정보)
                                                        ↓
                                   문자 해시 색인 / 의미 색인(별도 생성)
                                                        ↓
                                                  질문·근거 검색
                                                        ↓
                                             답변 생성·주장별 인용 검증
                                                        ↓
                                                답변 또는 근거 부족 안내
```

## 설치 및 실행

아래 명령은 **Windows PowerShell에서 프로젝트 루트를 기준으로** 실행합니다.

### 1. 가상환경과 패키지 설치

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. 환경변수 설정

`.env.example`을 `.env`로 복사한 뒤 필요한 키를 입력합니다.

```powershell
Copy-Item .env.example .env
```

```dotenv
# LLM: openai(ChatGPT) | anthropic(Claude) | gms. 비우면 설정된 키 순서(OpenAI → Claude → GMS)로 자동 선택
LLM_PROVIDER=
LLM_MODEL=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GMS_KEY=
KOSHA_SERVICE_KEY=
SAFEGUIDE_METADATA_JSON=data/metadata.json
SAFEGUIDE_CHROMA_DIR=data/chroma_catalogue
SAFEGUIDE_PDF_DIR=data/pdfs
```

| 변수 | 용도 |
|---|---|
| `LLM_PROVIDER` | 답변 생성에 쓸 LLM: `openai`, `anthropic`, `gms`. 비우면 키가 설정된 순서(OpenAI → Claude → GMS)로 선택 |
| `LLM_MODEL` | 모델 이름 변경(선택). 기본값: OpenAI·GMS `gpt-5.4-nano`, Claude `claude-opus-5-5` |
| `OPENAI_API_KEY` | ChatGPT 답변 생성과 의미 임베딩(`text-embedding-3-small`)에 사용 |
| `ANTHROPIC_API_KEY` | Claude 답변 생성에 사용. Claude는 임베딩 API가 없으므로 의미 색인 생성·전체 지침 검색에는 `OPENAI_API_KEY` 또는 `GMS_KEY`가 추가로 필요 |
| `GMS_KEY` | SSAFY GMS 키(기존 방식). 답변 생성과 의미 임베딩 모두 가능 |
| `EMBEDDING_PROVIDER` | 임베딩 경로 지정(선택): `openai` 또는 `gms`. 비우면 `OPENAI_API_KEY`가 있으면 OpenAI, 없으면 GMS |
| `KOSHA_SERVICE_KEY` | KOSHA API에서 메타데이터를 새로 수집할 때 사용하는 서비스 키 |
| `SAFEGUIDE_METADATA_JSON` | 로컬 지침 메타데이터 경로 |
| `SAFEGUIDE_CHROMA_DIR` | Chroma 색인 저장 경로 |
| `SAFEGUIDE_PDF_DIR` | 원문 PDF 캐시 경로 |

경로는 프로젝트 루트 기준입니다. 문서 탐색과 원문 준비는 로컬 메타데이터를 사용하며, AI 답변은 선택한 LLM(OpenAI·Claude·GMS)을, 의미 색인 생성은 OpenAI 또는 GMS 임베딩 API를 사용합니다. 두 임베딩 경로는 같은 `text-embedding-3-small` 모델이라 기존 색인을 그대로 쓸 수 있습니다. `.env`와 `.env.*`는 Git 제외 대상이며 `.env.example`만 저장소에 포함됩니다.

### 3. 메타데이터 준비

`data/metadata.json`이 있으면 그대로 사용할 수 있습니다. 파일이 없거나 원문 내려받기가 "파일이 존재하지 않습니다" 오류로 실패하면 `KOSHA_SERVICE_KEY`를 설정하고 다시 수집합니다. KOSHA는 원문 다운로드 URL을 바꿀 수 있으며, 2026-12-06에 전체 1,039건의 URL이 새 형식으로 바뀐 것을 확인해 재수집했습니다.

```powershell
.\.venv\Scripts\python.exe -m safeguide collect --source api
```

메타데이터 색인을 생성하거나 갱신합니다.

```powershell
.\.venv\Scripts\python.exe -m safeguide index
```

### 4. 앱 실행

```powershell
.\.venv\Scripts\python.exe -B -m streamlit run app.py
```

터미널에 표시된 로컬 주소로 접속합니다.

## 사용 순서

1. **문서 찾기**에서 작업 상황이나 물질명을 입력합니다. 예: `알루미늄 용접 작업`.
2. 필요한 경우 **연도·계열·제목 조건으로 필터**를 사용합니다. 예: `2018년 A계열 구리`.
3. 후보의 **원문 내려받아 준비**를 눌러 PDF를 다운로드하고 본문 색인을 만듭니다. 동일 URL의 기존 색인이 있으면 재사용합니다.
4. **이 지침으로 질문하기**를 눌러 선택 지침에 질문합니다.
5. 답변의 인용 페이지를 원문과 대조합니다. 필요하면 **선택 지침으로 점검 초안 만들기**를 사용합니다.

질문 시 원문 준비 상태를 확인하며, 기존 PDF와 본문 색인을 재사용합니다.

### 전체 지침 검색 준비

**전체 지침에 질문하기**는 의미 색인이 필요합니다. 먼저 위 화면에서 필요한 문서의 원문을 준비한 뒤, 기존 본문 청크를 의미 색인에 추가합니다.

```powershell
# 소량 확인: 미처리 청크 최대 5개
.\.venv\Scripts\python.exe -m safeguide index-semantic --batch-size 5 --limit 5

# 준비된 본문 청크 중 남은 항목 처리
.\.venv\Scripts\python.exe -m safeguide index-semantic --batch-size 5
```

의미 색인은 로컬 본문 청크를 OpenAI 호환 임베딩(`OPENAI_API_KEY` 또는 `GMS_KEY`)으로 변환합니다. 전체 지침 검색은 색인에 등록된 문서를 대상으로 합니다.

실패 항목 재시도와 삭제된 원본의 벡터 정리는 다음과 같이 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m safeguide index-semantic --failed-only
.\.venv\Scripts\python.exe -m safeguide index-semantic --prune-deleted-sources
```

수집·색인 및 복구 구조는 [RAG 파이프라인 설계서](./RAG_파이프라인_설계서.md)에 정리되어 있습니다.

## 평가

`data/evaluation_cases.json`의 질문을 실제 파이프라인(필요 시 PDF 준비 포함)으로 실행해 답변·보류·인용을 채점합니다. LLM 키가 필요합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m safeguide evaluate            # 전체
.\.venv\Scripts\python.exe -X utf8 -m safeguide evaluate --only a1_scope c49_check_before_use
```

결과는 `data/eval_report.json`, `data/eval_report.md`에 저장됩니다.

| 지표 | 의미 |
|---|---|
| 답변 성공률 | 답해야 하는 질문에 답하고 기대 지침을 인용한 비율 |
| 과잉 보류율 | 답할 수 있는 질문을 보류한 비율 (보수성의 비용) |
| 잘못된 출처 답변률 | 답했지만 기대 지침을 인용하지 않은 비율 |
| 근거 페이지 적중률 | 인용 쪽이 사람이 확인한 정답 쪽과 일치한 비율 |
| 올바른 보류율 / 위험 답변률 | 보류해야 하는 질문(범위 밖·정확 수치)을 보류한 비율 / 답해 버린 비율 |

케이스는 `expectation`(`answer`·`withhold`·`review`), `guide_no`(선택 지침 범위, 없으면 전체 지침 경로), `expected_guide_nos`, `expected_pages`로 구성합니다. 보류된 답변에는 실패 단계를 나타내는 `withhold_reason`(예: `quote_not_in_source`, `number_not_in_quote`, `semantic_uncertain`)이 기록됩니다.

### 평가 결과 (2026-12-06, 지침 10개 · 채점 22건 · GMS `gpt-5.4-nano`)

| 실행 | 변경 | 답변 성공률 | 과잉 보류율 | 위험 답변률 | 잘못된 출처 |
|---|---|---|---|---|---|
| 기준 | 숫자 정책 완화 후, 의미 색인 없음 (채점 20건) | 53.3% (8/15) | 33.3% | 0% | 0% |
| 파서 1 | 첨자·표·물질정보 파서 | 58.8% (10/17) | 29.4% | 0% | 0% |
| 파서 2 | 동일 코드 재실행 | 64.7% (11/17) | 23.5% | 0% | 0% |
| 최종 | 인용 없는 문장만 제외 + 의미 색인 219청크 | **70.6% (12/17)** | 29.4% | **0%** | **0%** |

- 검색 단계 정답 쪽 포함률(LLM 미사용, top-5): 13건 중 12건.
- 분자식·화학식 질문은 LLM 없이 0.16초에 `Cu₂O`까지 답합니다.
- 같은 코드도 실행마다 1~3건이 바뀝니다(LLM 비결정성). 단일 실행 수치의 작은 차이는 개선으로 해석하지 않습니다.
- 반복 실패 2건: `ag4_rung_spacing`(검색이 정답 쪽을 놓침), `c49_gap_30cm`(의미 검증 `semantic_uncertain`).

## 테스트

전체 테스트는 운영 색인과 분리된 임시 경로에서 실행합니다. 실행 후 기존 환경변수 값을 복원합니다.

```powershell
$previousChromaDir = $env:SAFEGUIDE_CHROMA_DIR
try {
    $env:SAFEGUIDE_CHROMA_DIR = Join-Path $env:TEMP ('safeguide-test-' + [guid]::NewGuid().ToString('N'))
    .\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q tests
} finally {
    if ($null -eq $previousChromaDir) {
        Remove-Item Env:SAFEGUIDE_CHROMA_DIR -ErrorAction SilentlyContinue
    } else {
        $env:SAFEGUIDE_CHROMA_DIR = $previousChromaDir
    }
}
```

보안 점검만 실행하려면 다음 명령을 사용합니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q tests/test_security_ui.py
.\.venv\Scripts\python.exe scripts/audit_secrets.py
```

단위·통합 테스트는 수집, 청킹, 검색, 인용 검증 및 지침별 대화 관리를 다룹니다. 화면 테스트는 Streamlit AppTest를 사용하며, 보안 테스트는 오류 주입을 통한 내부 정보 비노출을 확인합니다.

## 프로젝트 구조

```text
SafeGuide AI/
├─ app.py                     # Streamlit 화면
├─ safeguide/                 # 수집·PDF 처리·색인·검색·생성·검증
├─ data/                      # 메타데이터와 로컬 PDF·색인
├─ tests/                     # 단위·통합·화면 테스트
├─ scripts/                   # 키 문자열 점검·후보 선택 점검 스크립트
├─ docs/                      # 화면 증거와 보안 점검 기록
├─ .streamlit/config.toml     # 화면 오류 상세정보 표시 설정
├─ requirements.txt           # 의존성
└─ .env.example               # 환경변수 예시 (실제 키는 .env에만)
```

## 관련 문서

| 문서 | 내용 |
|---|---|
| [요구사항 정의서](./요구사항_정의서.md) | 기능별 구현 범위와 요구사항 대응 |
| [RAG 파이프라인 설계서](./RAG_파이프라인_설계서.md) | 데이터 수집·청킹·검색·인용 검증·색인 복구 |
| [테스트 지침](./테스트_지침.md) | 화면별 수동 확인 절차 |
| [검증 결과](./검증_결과.md) | 기능 검증 결과와 화면 증거 |
| [보안 점검 기록](./docs/security_audit.md) | 키 검색 범위와 오류 주입 테스트 결과 |

## 데이터 출처

지침 번호·제목·고시일·원문 URL은 [KOSHA GUIDE API](https://www.data.go.kr/data/15144147/openapi.do)에서 수집한 메타데이터를 사용합니다. API 데이터와 연결된 PDF의 이용 조건은 구분해 확인해야 하며, PDF·색인을 재배포할 때는 해당 자료의 이용 조건을 확인합니다.
