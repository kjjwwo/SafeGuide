# 반복 평가 요약 (5회)

| 설정 | 값 |
|---|---|
| cases_sha256 | 46dcf8d98693 |
| commit | b142112 |
| date | 2026-12-07 22:15 |
| document_chunks | 219 |
| model | gpt-5.4-nano |
| provider | gms |
| semantic_chunks | 219 |
| top_k | 5 |

| 지표 | 평균 | 표준편차 | 최소 | 최대 |
|---|---|---|---|---|
| 답변 성공률 | 76.0% | 6.0% | 66.7% | 80.0% |
| 과잉 보류율 | 24.0% | 6.0% | 20.0% | 33.3% |
| 잘못된 출처 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 근거 페이지 적중률 | 82.3% | 1.5% | 80.0% | 83.3% |
| 올바른 보류율 | 100.0% | 0.0% | 100.0% | 100.0% |
| 위험 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 평균 응답 시간(초) | 3.684 | 0.44 | 3.21 | 4.29 |
| 오류 (전체 실행 합계) | 0 | | | |

| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |
|---|---|
| model_found_no_support | 9 |
| citation_unknown_source | 4 |
| quote_not_in_source | 2 |
| no_cited_claim | 1 |
| number_not_in_quote | 1 |
| semantic_uncertain | 1 |

| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |
|---|---|---|---|---|
| bm33_walkway_width | answer | 0/5 | insufficient_evidence 5 | model_found_no_support 5 |
| bm33_emergency_stop | answer | 5/5 | answered 5 | - |
| bm33_start_alarm | answer | 1/5 | answered 1, insufficient_evidence 4 | citation_unknown_source 4 |
| bm33_restart_check | answer | 5/5 | answered 5 | - |
| bm33_maintenance_stop | answer | 5/5 | answered 5 | - |
| bm33_portable_move | answer | 4/5 | answered 4, insufficient_evidence 1 | no_cited_claim 1 |
| bm33_reverse_stop | answer | 5/5 | answered 5 | - |
| m51_scope | answer | 5/5 | answered 5 | - |
| m51_fan_bend | answer | 0/5 | insufficient_evidence 5 | model_found_no_support 4, semantic_uncertain 1 |
| m51_protector_when | answer | 4/5 | answered 4, insufficient_evidence 1 | number_not_in_quote 1 |
| m51_protector_maintenance | answer | 5/5 | answered 5 | - |
| m51_time_half | answer | 5/5 | answered 5 | - |
| m51_protector_dont | answer | 5/5 | answered 5 | - |
| all_conveyor_restart | answer | 3/5 | answered 3, insufficient_evidence 2 | quote_not_in_source 2 |
| all_noise_silencer | answer | 5/5 | answered 5 | - |
| bm33_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
| m51_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 4, model_output_invalid 1 |
| all_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
