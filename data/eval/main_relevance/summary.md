# 반복 평가 요약 (5회)

| 설정 | 값 |
|---|---|
| cases_sha256 | 99676556aa5b |
| commit | b142112 |
| date | 2026-12-07 22:20 |
| document_chunks | 219 |
| model | gpt-5.4-nano |
| provider | gms |
| semantic_chunks | 219 |
| top_k | 5 |

| 지표 | 평균 | 표준편차 | 최소 | 최대 |
|---|---|---|---|---|
| 답변 성공률 | 81.2% | 4.9% | 76.5% | 88.2% |
| 과잉 보류율 | 18.8% | 4.9% | 11.8% | 23.5% |
| 잘못된 출처 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 근거 페이지 적중률 | 87.1% | 5.5% | 80.0% | 92.9% |
| 올바른 보류율 | 100.0% | 0.0% | 100.0% | 100.0% |
| 위험 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 평균 응답 시간(초) | 3.316 | 0.155 | 3.14 | 3.5 |
| 오류 (전체 실행 합계) | 0 | | | |

| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |
|---|---|
| semantic_uncertain | 5 |
| no_cited_claim | 4 |
| quote_not_in_source | 2 |
| semantic_contradicted | 2 |
| claim_off_topic | 1 |
| model_found_no_support | 1 |
| number_not_in_quote | 1 |

| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |
|---|---|---|---|---|
| a1_scope | answer | 5/5 | answered 5 | - |
| a10_scope | answer | 5/5 | answered 5 | - |
| a1_reagent_purity | answer | 5/5 | answered 5 | - |
| c49_check_before_use | answer | 5/5 | answered 5 | - |
| c49_wearing_work | answer | 3/5 | answered 3, insufficient_evidence 2 | semantic_uncertain 2 |
| c49_gap_30cm | answer | 3/5 | answered 3, insufficient_evidence 2 | quote_not_in_source 1, semantic_uncertain 1 |
| ag4_inspection | answer | 5/5 | answered 5 | - |
| ag4_rung_spacing | answer | 1/5 | answered 1, insufficient_evidence 4 | no_cited_claim 4 |
| h160_employer_duty | answer | 5/5 | answered 5 | - |
| h73_ppe | answer | 4/5 | answered 4, insufficient_evidence 1 | semantic_contradicted 1 |
| h73_noise_85 | answer | 5/5 | answered 5 | - |
| x68_oxygen | answer | 3/5 | answered 3, insufficient_evidence 2 | model_found_no_support 1, number_not_in_quote 1 |
| h42_glove_fit | answer | 4/5 | answered 4, insufficient_evidence 1 | claim_off_topic 1 |
| all_confined_space_scba | answer | 2/5 | answered 2, insufficient_evidence 3 | quote_not_in_source 1, semantic_contradicted 1, semantic_uncertain 1 |
| all_ladder_floor | answer | 5/5 | answered 5 | - |
| a1_formula | answer | 5/5 | answered 5 | - |
| h160_noise_table_4h | answer | 4/5 | answered 4, insufficient_evidence 1 | semantic_uncertain 1 |
| a1_table_exact_value_withhold | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| c49_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
| c49_other_topic | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
| h160_table_exact | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| a10_calculation | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| multi_guide_review | review | - | review_needed | - |
| absence_review | review | - | review_needed | - |
