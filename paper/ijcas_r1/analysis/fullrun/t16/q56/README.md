# 태그 16 Q5·Q6 단계 점검 자료 (2026-11-28)

점검 서술은 [ADR-0051 D30](../../../../../../docs/handover/decisions/0051-ijcas-r1-revision-scope.md) "태그 16 Q5·Q6 결과". run `ijcas_r1_fullrun12`(gpt-4o 통합 스택 840 · 하한 검증 80) · `adr0051_s7_t16`(gpt-4o S7 90).

| 파일 | 내용 |
|---|---|
| `extract.sh` | Mac mini 별도 컨테이너(`nice -n 19`, 수집 뒤라 CPU 3) 추출 명령 — `extract_per_trial.py`·`extract_t14.py`·`early_z.py`·`scan_silent_nodes.py`·`scan_llm_fallback.py`·`scan_tier0_activation.py`·`expo_near.py`. 기호 링크로 gpt-4o 폴더만 훑는다 |
| `per_trial.csv` · `t14_trials.csv` · `latency.csv` · `timing_excluded.csv` | 추출 출력(complete 968 · t14 1,010 · 호출 4,988) |
| `manifest_sha.txt` | 두 run 의 manifest 커밋·미커밋 변경 여부 |
| `fna_count.txt` | `fault_not_applicable` 셀 분포와 대체 보관 67 개의 사유(크레딧 소진 53 · 시각 무결성 미달 14) |
| `timing_reasons.txt` | 시각 무결성 미달 경고 15 줄(1 개는 크레딧 소진 53 과 겹침) |
| `silent_nodes.txt` · `llm_fallback.txt` · `jsonl_gt_bag.txt` | 침묵 노드 · LLM 오류 대체 · JSONL 이 bag 보다 많은 셀(대상 바꿔치기 주입 셀과 B4 체인 호출) |
| `tier0_scan.txt` · `tier0_compare.txt` | tier0 고도 상한 초과·Hold — 태그 16 gemma·llama, 태그 9 gpt-4o 와 대조 |
| `expo_gpt4o.csv` | offboard 결함 흔적 `hold_desc_frac`(fullrun_plan §9 공통 항목) — 1,010 시행 최대 0 |
| `early_z_*.csv` · `shell_age_*.csv` · `sag_by_shell_age.txt` | 시행 시작 고도와 셸 경과, `../q1/sag_by_shell_age.py` 출력 — 처짐 15/1,010 |
| `q56_check.py` · `q56_check.txt` · `q56_check_tag9.txt` | 원고 §8 GPT-4o 주장 대조(표 5(a)·5(b)·6·7·8). 같은 스크립트로 태그 9 정본(`../../final`, `ijcas_r1_fullrun6`·`adr0051_s7`) |
| `gate_decomp.py` · `gate_decomp.txt` | B4 게이트 결정을 시나리오 × 채널 × 결정 × 행동(σ) × 사유 × 신뢰도 구간으로 분해(태그 16·태그 9 bag) |

실행 로그: Mac mini `results/runs/_logs_t16/` — 첫 실행(11-27 09:31 – 11-28 14:04)의 2–9 번째 패스 로그와 래퍼 로그는 `q5_run1_20261127/`. 첫 실행 1 번째 패스 로그는 재개가 덮어써 없다(시행 데이터는 그대로).
