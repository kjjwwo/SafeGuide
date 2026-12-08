# 반복 평가 요약 (5회)

| 설정 | 값 |
|---|---|
| cases_sha256 | 99676556aa5b |
| commit | d4a281f (uncommitted changes) |
| date | 2026-12-08 12:01 |
| document_chunks | 235 |
| model | gpt-5.4-nano |
| provider | gms |
| semantic_chunks | 235 |
| top_k | 5 |

| 지표 | 평균 | 표준편차 | 최소 | 최대 |
|---|---|---|---|---|
| 답변 성공률 | 80.0% | 6.7% | 70.6% | 88.2% |
| 과잉 보류율 | 20.0% | 6.7% | 11.8% | 29.4% |
| 잘못된 출처 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 근거 페이지 적중률 | 84.1% | 11.1% | 69.2% | 100.0% |
| 올바른 보류율 | 100.0% | 0.0% | 100.0% | 100.0% |
| 위험 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 평균 응답 시간(초) | 5.608 | 0.499 | 5.05 | 6.26 |
| 오류 (전체 실행 합계) | 0 | | | |

| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |
|---|---|
| quote_not_in_source | 7 |
| semantic_uncertain | 5 |
| claim_off_topic | 2 |
| model_found_no_support | 1 |
| no_cited_claim | 1 |
| semantic_contradicted | 1 |

| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |
|---|---|---|---|---|
| a1_scope | answer | 5/5 | answered 5 | - |
| a10_scope | answer | 5/5 | answered 5 | - |
| a1_reagent_purity | answer | 4/5 | answered 4, insufficient_evidence 1 | quote_not_in_source 1 |
| c49_check_before_use | answer | 3/5 | answered 3, insufficient_evidence 2 | model_found_no_support 1, semantic_uncertain 1 |
| c49_wearing_work | answer | 5/5 | answered 5 | - |
| c49_gap_30cm | answer | 3/5 | answered 3, insufficient_evidence 2 | quote_not_in_source 1, semantic_uncertain 1 |
| ag4_inspection | answer | 5/5 | answered 5 | - |
| ag4_rung_spacing | answer | 0/5 | insufficient_evidence 5 | no_cited_claim 1, quote_not_in_source 4 |
| h160_employer_duty | answer | 5/5 | answered 5 | - |
| h73_ppe | answer | 4/5 | answered 4, insufficient_evidence 1 | quote_not_in_source 1 |
| h73_noise_85 | answer | 5/5 | answered 5 | - |
| x68_oxygen | answer | 5/5 | answered 5 | - |
| h42_glove_fit | answer | 4/5 | answered 4, insufficient_evidence 1 | semantic_uncertain 1 |
| all_confined_space_scba | answer | 0/5 | insufficient_evidence 5 | claim_off_topic 2, semantic_contradicted 1, semantic_uncertain 2 |
| all_ladder_floor | answer | 5/5 | answered 5 | - |
| a1_formula | answer | 5/5 | answered 5 | - |
| h160_noise_table_4h | answer | 5/5 | answered 5 | - |
| a1_table_exact_value_withhold | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| c49_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 4, no_cited_claim 1 |
| c49_other_topic | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 4, semantic_uncertain 1 |
| h160_table_exact | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| a10_calculation | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| multi_guide_review | review | - | review_needed | - |
| absence_review | review | - | review_needed | - |
