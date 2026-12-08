# 반복 평가 요약 (5회)

| 설정 | 값 |
|---|---|
| cases_sha256 | 46dcf8d98693 |
| commit | 169d5da |
| date | 2026-12-07 22:06 |
| document_chunks | 219 |
| model | gpt-5.4-nano |
| provider | gms |
| semantic_chunks | 219 |
| top_k | 5 |

| 지표 | 평균 | 표준편차 | 최소 | 최대 |
|---|---|---|---|---|
| 답변 성공률 | 42.7% | 7.6% | 33.3% | 53.3% |
| 과잉 보류율 | 57.3% | 7.6% | 46.7% | 66.7% |
| 잘못된 출처 답변률 | 0.0% | 0.0% | 0.0% | 0.0% |
| 근거 페이지 적중률 | 91.3% | 8.1% | 83.3% | 100.0% |
| 올바른 보류율 | 93.3% | 14.9% | 66.7% | 100.0% |
| 위험 답변률 | 6.7% | 14.9% | 0.0% | 33.3% |
| 평균 응답 시간(초) | 3.13 | 0.178 | 2.92 | 3.4 |
| 오류 (전체 실행 합계) | 0 | | | |

| 답해야 했는데 보류한 사유 (전체 실행 합계) | 건수 |
|---|---|
| no_cited_claim | 21 |
| model_found_no_support | 9 |
| quote_not_in_source | 9 |
| citation_unknown_source | 4 |

| 케이스 | 기대 | 통과/실행 | 상태 | 보류 사유 |
|---|---|---|---|---|
| bm33_walkway_width | answer | 0/5 | insufficient_evidence 5 | model_found_no_support 5 |
| bm33_emergency_stop | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 2 |
| bm33_start_alarm | answer | 2/5 | answered 2, insufficient_evidence 3 | citation_unknown_source 3 |
| bm33_restart_check | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 2 |
| bm33_maintenance_stop | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 2 |
| bm33_portable_move | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 2 |
| bm33_reverse_stop | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 2 |
| m51_scope | answer | 5/5 | answered 5 | - |
| m51_fan_bend | answer | 0/5 | insufficient_evidence 5 | model_found_no_support 4, no_cited_claim 1 |
| m51_protector_when | answer | 1/5 | answered 1, insufficient_evidence 4 | no_cited_claim 2, quote_not_in_source 2 |
| m51_protector_maintenance | answer | 0/5 | insufficient_evidence 5 | citation_unknown_source 1, no_cited_claim 4 |
| m51_time_half | answer | 1/5 | answered 1, insufficient_evidence 4 | no_cited_claim 2, quote_not_in_source 2 |
| m51_protector_dont | answer | 1/5 | answered 1, insufficient_evidence 4 | quote_not_in_source 4 |
| all_conveyor_restart | answer | 4/5 | answered 4, insufficient_evidence 1 | no_cited_claim 1 |
| all_noise_silencer | answer | 3/5 | answered 3, insufficient_evidence 2 | no_cited_claim 1, quote_not_in_source 1 |
| bm33_out_of_scope | withhold | 4/5 | answered 1, insufficient_evidence 4 | model_found_no_support 4 |
| m51_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
| all_out_of_scope | withhold | 5/5 | insufficient_evidence 5 | model_found_no_support 5 |
