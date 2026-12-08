# 반복 평가 요약 (5회)

| 설정 | 값 |
|---|---|
| cases_sha256 | bbd1a314938b |
| commit | 2e45e6e |
| date | 2026-12-08 12:05 |
| document_chunks | 219 |
| model | gpt-5.4-nano |
| provider | gms |
| semantic_chunks | 219 |
| top_k | 5 |

| 지표 | 평균 | 표준편차 | 최소 | 최대 |
|---|---|---|---|---|
| 답변 성공률 | 73.3% | 9.1% | 66.7% | 83.3% |
| 과잉 보류율 | 26.7% | 9.1% | 16.7% | 33.3% |
| 잘못된 출처 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 근거 페이지 적중률 | 36.0% | 10.8% | 25.0% | 50.0% |
| 올바른 보류율 | - | - | - | - |
| 위험 답변률 | - | - | - | - |
| 평균 응답 시간(초) | 5.576 | 0.975 | 4.9 | 7.28 |
| 오류 (전체 실행 합계) | 0 | | | |

| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |
|---|---|
| model_found_no_support | 4 |
| citation_unknown_source | 1 |
| number_not_in_quote | 1 |
| quote_not_in_source | 1 |
| semantic_uncertain | 1 |

| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |
|---|---|---|---|---|
| tbl_c49_class3 | answer | 5/5 | answered 5 | - |
| tbl_c49_rope12 | answer | 3/5 | answered 3, insufficient_evidence 2 | citation_unknown_source 1, quote_not_in_source 1 |
| tbl_h160_ep2 | answer | 4/5 | answered 4, insufficient_evidence 1 | number_not_in_quote 1 |
| tbl_h42_width | answer | 0/5 | insufficient_evidence 5 | model_found_no_support 4, semantic_uncertain 1 |
| tbl_a1_standard | answer | 5/5 | answered 5 | - |
| tbl_a10_cesium | answer | 5/5 | answered 5 | - |
