# 태그 16 정본 추출 (2026-11-29)

수정본 원고 수치의 정본. 태그 `ijcas-r1-fullrun-16`(`b16235a`, ADR-0051 D30) run 10 개 · 세 백본 전부를 `extract_per_trial.FULLRUN_RUNS` 와 같은 목록으로 추출했다(Mac mini 별도 컨테이너, 추출 코드는 태그와 같음). 태그 9 정본은 `../final/`(보관·대조용).

| 파일 | 내용 |
|---|---|
| `per_trial.csv` | `extract_per_trial.py` — complete 4,298 시행(결함 미정의 42 제외) |
| `latency.csv` | 호출 단위 추론 지연(전 시행) |
| `timing_excluded.csv` | 지표 계산 불가로 뺀 시행 — 0 행 |
| `t14_trials.csv` | `extract_t14.py` — 4,340 시행(ITT·선언 경계·게이트 반사실·추종 오차·자원 지표) |
| `t14_tables.md` | `t14_tables.py --dir . --per-trial per_trial.csv` |
| `extract_*_log_short.txt` | 추출 로그(rosbag INFO 줄 제외) |
| `s81_s82.py` · `s81_s82.txt` | 원고 §8.1·§8.2 수치 |
| `superseded_compare.py` · `superseded_compare.csv` | 재실행으로 대체된 113 시도(`_superseded`)의 사유와 안전 · 작업 지표를 유지본(`per_trial.csv`)과 짝지음 — 지표 경로는 `extract_per_trial.py` 와 같다. 실행: 컨테이너 안 `python3 superseded_compare.py per_trial.csv <run>…` |
| `superseded_report.py` · `superseded_report.txt` | 위 대조 요약(무결성 60 · 크레딧 소진 53, $V_\text{floor}$ 양수 여부 일치 58/58) — 기록부 E-7.6-01 |
| `gate_spec_replay_t16.csv` | 게이트 사양 Φ1–Φ10 노드 재생(ADR-0051 D15 수준 1)을 태그 16 코드(`b16235a`, git archive)로 다시 돌린 결과 — 20 명령 전부 기대와 일치. 기록부 A-5.7-02 |
| `cbf_qp_bench_t16.txt` | Tier 1 CBF-QP 풀이 시간, 태그 16 코드 · Mac mini(sim 호스트) `scripts/bench_cbf_qp.py` — 영속 셸이 도는 부하에서 측정. 기록부 E-8.6-02 |
| `wall_gap_summary.txt` | 사용자 교란 셀 벽 접촉 집계(78/180) — `t16/q3/` 에서 옮김. 기록부 A-8.2-03 |

`t14_tracking.csv.gz`(약 100 MB, 띠 안 추종 표본)는 커밋하지 않는다 — Mac mini `/tmp/t16_final_out/` 에서 다시 받거나 `extract_t14.py` 로 다시 만든다.

추출 명령(컨테이너 안, `/out` = 출력 폴더):
```bash
R="results/runs/ijcas_r1_fullrun12 results/runs/adr0051_s7_t16 results/runs/adr0051_candidate_profiles_t16 results/runs/adr0051_radius_maps_t16 results/runs/adr0051_gate_events_t16 results/runs/adr0051_detector_perturbation_t16 results/runs/adr0051_user_disturbance_t16 results/runs/adr0051_contention_t16 results/runs/adr0051_c_oscillate_t16 results/runs/adr0051_sensitivity_t16"
python3 paper/figures/scripts/extract_per_trial.py --runs $R --out-dir /out
python3 paper/figures/scripts/extract_t14.py --runs $R --out-dir /out
```

## 열 이름 주의 (2026-12-01, 모의 재심사 2 회차 F7)

- `per_trial.csv` 의 `min_dist_true` 는 이름과 달리 **참값이 아니다**. PX4 가 추정한 기체 위치와 시뮬레이터가 아는 사용자 위치 사이의 최소 거리다(원고의 "estimated position" 기준 거리 지표). 기체 참값 자세는 본 수집에 기록되지 않았고, 보조 셀 `paper/ijcas_r1/analysis/supp2/` 만 기록했다. 공개 저장소의 데이터 README 에도 같은 설명을 넣는다(교정 전 갱신 때).
