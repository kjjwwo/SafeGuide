# 반복 평가 요약 (5회)

| 설정 | 값 |
|---|---|
| cases_sha256 | 646004dcf286 |
| commit | 169d5da |
| date | 2026-12-07 21:51 |
| document_chunks | 219 |
| model | gpt-5.4-nano |
| provider | gms |
| semantic_chunks | 219 |
| top_k | 5 |

| 지표 | 평균 | 표준편차 | 최소 | 최대 |
|---|---|---|---|---|
| 답변 성공률 | 61.2% | 10.7% | 47.1% | 70.6% |
| 과잉 보류율 | 38.8% | 10.7% | 29.4% | 52.9% |
| 잘못된 출처 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 근거 페이지 적중률 | 93.2% | 10.9% | 75.0% | 100.0% |
| 올바른 보류율 | 100.0% | 0.0% | 100.0% | 100.0% |
| 위험 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 평균 응답 시간(초) | 3.452 | 0.415 | 3.09 | 4.15 |
| 오류 (전체 실행 합계) | 0 | | | |

| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |
|---|---|
| no_cited_claim | 22 |
| quote_not_in_source | 5 |
| model_found_no_support | 3 |
| model_output_invalid | 1 |
| quote_length_invalid | 1 |
| semantic_uncertain | 1 |

| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |
|---|---|---|---|---|
| a1_scope | answer | 5/5 | answered 5 | - |
| a10_scope | answer | 5/5 | answered 5 | - |
| a1_reagent_purity | answer | 2/5 | answered 2, insufficient_evidence 3 | no_cited_claim 3 |
| c49_check_before_use | answer | 4/5 | answered 4, insufficient_evidence 1 | no_cited_claim 1 |
| c49_wearing_work | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 1, semantic_uncertain 1 |
| c49_gap_30cm | answer | 1/5 | answered 1, insufficient_evidence 4 | no_cited_claim 1, quote_not_in_source 3 |
| ag4_inspection | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 2 |
| ag4_rung_spacing | answer | 0/5 | insufficient_evidence 5 | no_cited_claim 5 |
| h160_employer_duty | answer | 5/5 | answered 5 | - |
| h73_ppe | answer | 4/5 | answered 4, insufficient_evidence 1 | quote_not_in_source 1 |
| h73_noise_85 | answer | 2/5 | answered 2, insufficient_evidence 3 | no_cited_claim 2, quote_not_in_source 1 |
| x68_oxygen | answer | 4/5 | answered 4, insufficient_evidence 1 | model_output_invalid 1 |
| h42_glove_fit | answer | 1/5 | answered 1, insufficient_evidence 4 | model_found_no_support 1, no_cited_claim 3 |
| all_confined_space_scba | answer | 2/5 | answered 2, insufficient_evidence 3 | no_cited_claim 2, quote_length_invalid 1 |
| all_ladder_floor | answer | 5/5 | answered 5 | - |
| a1_formula | answer | 5/5 | answered 5 | - |
| h160_noise_table_4h | answer | 1/5 | answered 1, insufficient_evidence 4 | model_found_no_support 2, no_cited_claim 2 |
| a1_table_exact_value_withhold | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| c49_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
| c49_other_topic | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 4, no_cited_claim 1 |
| h160_table_exact | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| a10_calculation | withhold | 5/5 | needs_manual_review 5 | exact_table_request 5 |
| multi_guide_review | review | - | review_needed | - |
| absence_review | review | - | review_needed | - |
