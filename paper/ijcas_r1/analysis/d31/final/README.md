# 보조 셀 D31 최종 추출 (2026-11-30)

run `adr0051_d31_ua`(통합 스택 200) · `adr0051_d31_fs`(격리 220), 420/420 complete. 해석의 정본은 [ADR-0051](../../../../../docs/handover/decisions/0051-ijcas-r1-revision-scope.md) "D31 결과", 반영안은 [수정 기록부](../../../revision_ledger.md) §14.

| 파일 | 내용 |
|---|---|
| `per_trial.csv` · `latency.csv` · `timing_excluded.csv` | `paper/figures/scripts/extract_per_trial.py --runs <두 run>` |
| `t14_trials.csv` | `paper/figures/scripts/extract_t14.py --runs <두 run>` |
| `extract_*_log_short.txt` | 추출 로그(rosbag INFO 줄 제외) |
| `d31_report.txt` | `python3 ../d31_report.py . ../../fullrun/final_t16` — 태그 16 정본과 짝지은 요약 |

`t14_tracking.csv.gz`(띠 안 추종 표본, 약 11 MB)는 커밋하지 않는다 — `extract_t14.py` 로 다시 만든다. 추출 코드는 Mac mini 체크아웃 `ijcas-r1-supp2b`(67558c8).
