# 태그 16 Q3 단계 점검 자료 (2026-11-25)

점검 서술은 [ADR-0051 D30](../../../../../../docs/handover/decisions/0051-ijcas-r1-revision-scope.md) "태그 16 Q3 결과".

| 파일 | 내용 |
|---|---|
| `extract.sh` | Mac mini 별도 컨테이너(`--cpus 1.5`, `nice -n 19`) 추출 명령 — `extract_per_trial.py`·`extract_t14.py`·`early_z.py` |
| `per_trial.csv` · `t14_trials.csv` · `latency.csv` · `timing_excluded.csv` | Q3 다섯 run(`ijcas_r1_fullrun12` 은 Q1 통합 스택 포함 전량) 추출 출력. 추종 표본 `t14_tracking.csv.gz` 는 Mac mini `/tmp/t16_q3_out/` |
| `early_z_*.csv` · `shell_age_*.csv` | 시행 시작 고도(`../../t15/q1/early_z.py`)와 run_grid 셸 경과 기록. `*_trackb.csv` 는 `ijcas_r1_fullrun12` 에서 하한 검증(`position_worst_user_direct`) 160 행만 고른 것 |
| `sag_by_shell_age.txt` | `../q1/sag_by_shell_age.py` 출력 — 처짐 5/470 |
| `q3_check.py` · `q3_check.txt` | 셀별 $V_\text{floor}$·$V$·최근접·침투를 태그 11(`../../d25_r3`)·태그 9(`../../final`)와 대조, 하한 검증은 표 5(a) 형식 백본별 시간 비율 |
| `floor_outlier_lag.py` · `.txt` | 필터 장착 $V_\text{floor}$ 양수 2 시행의 최근접 주변 거리·상태 입력 지연·안전 명령 속도 |
| `floor_outlier_vec.py` · `.txt` | 사용자 교란 이상치(W27)의 드론·사용자 위치와 안전 명령·드론 속도 벡터 |
| `wall_gap.py` · `wall_gap.txt` | 기체 충돌 형상 바깥 면과 북쪽 벽 면 사이 틈(추정 위치·기수 기준) — W27 과 같은 셀 3 시행 |
| `wall_gap_all_raw.txt` · `wall_gap_user_disturbance.csv` · `wall_gap_summary.txt` | 사용자 교란 180 시행 전부의 틈 최소·접촉 표본 수와 셀별 집계(접촉 78/180) |
| `*_radius_maps_t16_cellA.csv` | 반경 사상 run 에서 Q3 셀 A 70 행만 고른 것(셀 B 40 은 Q2) |
