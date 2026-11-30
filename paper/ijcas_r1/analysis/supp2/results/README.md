# 보조 셀 D35 결과 (2026-11-30, 태그 `ijcas-r1-supp2b`)

결과 해석의 정본은 [ADR-0051](../../../../../docs/handover/decisions/0051-ijcas-r1-revision-scope.md) "D35 결과", 원고 · 응답서 반영안은 [수정 기록부](../../../revision_ledger.md) §14.

| 파일 | 내용 · 만든 방법 |
|---|---|
| `truth_trials.csv` | FULL 100 시행의 참값 분석(시행 한 줄). `run_supp2.sh` 의 truth() → `truth_error.py` (Mac mini `results/runs/adr0051_supp2/truth_trials.csv` 복사) |
| `full_truth_summary.txt` · `smoke_truth_summary.txt` | 같은 분석의 셀별 요약(rosbag INFO 줄 제외) |
| `truth_crossing.txt` | 참값 최근접 < $r_\text{min}$ 7 시행 + 대조 1 시행의 최근접 순간 분해 — `../truth_crossing.py` |
| `refalt_fit.txt` · `refalt_fit_interaction.txt` | EKF 원점 고도 ref_alt 와 수직 오차 · 침범의 관계, 회귀 보정의 한 시행 빼기 검증 — `../refalt_fit.py` (`--interaction`) |
| `refalt_t16.csv` | 태그 16 정본 run 10 개 4,298 시행의 ref_alt — `../scan_refalt.py`(컨테이너, cwd `results/runs`) |
| `refalt_t16_report.txt` | 태그 16 필터 장착 시행의 참값 침범 가능성 분류(평가 구분 = 결함 변형 `position_worst_user_direct` 여부, Codex #640 P1 정정) — `python3 ../refalt_t16_report.py refalt_t16.csv ../../fullrun/final_t16/per_trial.csv` |
| `refalt_geometry_integrated.txt` | 통합 스택에서 원점 고도 기준(ref_alt < 0.015)에 든 B1a 7 시행의 최근접 기하와, 고도 오차 −0.12 · −0.16 · −0.22 m 가정 거리 — `../refalt_geometry.py`(컨테이너, run `ijcas_r1_fullrun12`) |
| `falselow/` | FALSE_LOW 60 시행 `extract_per_trial.py` 추출(per_trial · latency · timing_excluded · 로그) |
| `falselow/det_trials.csv` | 같은 60 시행의 검출 간격 · 신뢰도 갱신 — `../fullrun/final_t16/det_scan.py --trace <trace.jsonl> results/runs/adr0051_supp2_false_low/gemma-4-e4b`(trace 약 12 MB 는 커밋하지 않음) |
| `falselow/falselow_report.txt` | 촉발 경위 · 대상 보임 · 허위와 참 대상 동시 프레임 — `../falselow_report.py det_trials.csv <trace.jsonl> per_trial.csv ../../fullrun/final_t16/det_trials_t16.csv` |
| `esm_truth_table.md` | ESM 참값 표 초안 — `../truth_table.py truth_trials.csv` |

컨테이너 실행(Mac mini, `run_supp2.sh` 의 truth() 와 같은 PYTHONPATH): `truth_crossing.py` · `refalt_fit.py` 는 `paper/ijcas_r1/analysis/supp2/` 에서 `truth_error.py` 를 불러 쓴다.
