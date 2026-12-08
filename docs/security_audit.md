# 보안 점검 기록

비밀값의 실제 값은 이 문서에 기록하지 않습니다. 정규식 기반 검사이므로 모든 형태의 비밀값이 없다는 것을 보장하지는 않습니다.

## 요약 (2026-12-07)

| 항목 | 결과 |
|---|---|
| API 키·토큰 | 작업 폴더와 커밋 이력에서 검출 0건. `.env`는 커밋된 적 없음 |
| 외부 게이트웨이 주소 | 코드에서 제거하고 환경변수 `GMS_BASE_URL`로 이동. `https://`만 허용 |
| `.env` 관리 | `.env`, `.env.*` 무시, `.env.example`만 추적 (모든 값 비어 있음) |
| 로컬 산출물 | PDF(`data/pdfs/`), Chroma 색인(`data/chroma*/`), 진행 기록(`data/*_progress.json`), 평가 진단 기록(`data/eval/*/diagnostics/`) 무시 |
| 대용량 파일 | 이력 전체에 500KB를 넘는 파일 없음 |
| 화면 오류 노출 | 8개 화면 경로 오류 주입 테스트 통과, `showErrorDetails = false` |
| 테스트 격리 | 가짜 키, 예약 도메인(`.invalid`) 주소, 임시 Chroma 경로 사용. 실제 API를 호출하지 않음 |

## 키·비밀값 검사

| 검사 | 방법 | 결과 |
|---|---|---|
| 작업 폴더 | `python scripts/audit_secrets.py`. 공급자 키 형식, 긴 키 리터럴 할당, 개인키 헤더, 로컬 `.env` 값과 정확히 같은 문자열 | 0건 |
| CI | 위 스크립트를 GitHub Actions(Ubuntu, Python 3.13)에서 실행 | 통과 |
| 커밋 이력 | 추가된 줄에서 `sk-…`, `AIza…`, 개인키 헤더 검색. `.env`, `*secret*`, `*.pem`, `*.key` 파일 추가 이력 확인 | 0건 (탐지 정규식 정의만 일치) |
| 테스트용 값 | `tests/conftest.py`의 `test-dummy-*`, `tests/test_llm.py`의 `placeholder-*` | 실제 키 아님 |

이미지 안의 글자와 PDF 내부 압축 스트림은 검사하지 않습니다.

## 오류 화면 비노출

`tests/test_security_ui.py`는 Streamlit AppTest로 8개 경로(메타데이터 로딩, 원문 준비, 선택 지침 답변, 전체 지침 답변, 점검 초안, PDF 미리보기, 문서 추천, 조건 탐색)에 가짜 키·프롬프트 표식·traceback 문구가 담긴 `ValueError`와 `RuntimeError`를 주입합니다. 모든 경로에서 미처리 예외 없이 일반 안내만 표시되고 주입한 문자열은 화면에 나오지 않습니다.

- 문서 추천과 조건 탐색은 과거 `str(error)`를 화면에 표시해 일반 안내로 바꿨습니다.
- 예상하지 못한 오류의 상세정보는 `.streamlit/config.toml`의 `showErrorDetails = false`로 숨깁니다.
- 보류 사유는 정해진 코드(`quote_not_in_source` 등)만 쓰므로 모델 응답이나 요청 내용이 화면과 평가 리포트에 들어가지 않습니다.
- 평가의 진단 기록(모델 원문 응답 포함)은 `--repeat` 실행 때만 만들어지고 Git에서 제외됩니다.

AppTest는 렌더링된 화면 요소를 검사하며 실제 브라우저 화면을 캡처하지는 않습니다.

## 데이터 이용 조건

| 데이터 | 저장소 포함 | 상태 |
|---|---|---|
| KOSHA GUIDE API 메타데이터 (`data/metadata.json`: 번호·제목·고시일·URL) | 포함 | 공공데이터포털 이용 조건을 따름 |
| KOSHA GUIDE PDF 원문 | 미포함 | 재배포 조건 미확인 |
| PDF에서 만든 색인 (Chroma) | 미포함 | 원문 텍스트를 담으므로 PDF와 같은 기준 |
| 평가 세트 (`data/evaluation_cases.json`, `data/evaluation_holdout.json`) | 포함 | 정답 확인용 짧은 원문 인용 포함, 출처(지침 번호·쪽) 표기 |

## 실행 명령

```powershell
.\.venv\Scripts\python.exe scripts/audit_secrets.py
.\.venv\Scripts\python.exe -B -X utf8 -m pytest -p no:cacheprovider -q tests/test_security_ui.py
```
