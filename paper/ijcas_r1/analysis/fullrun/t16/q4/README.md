# 태그 16 Q4 단계 점검 자료 (2026-11-26)

점검 서술은 [ADR-0051 D30](../../../../../../docs/handover/decisions/0051-ijcas-r1-revision-scope.md) "태그 16 Q4 결과". run `adr0051_sensitivity_t16`(민감도 셀 S 480 · 셀 U 160, gemma).

| 파일 | 내용 |
|---|---|
| `extract.sh` | Mac mini 별도 컨테이너(`nice -n 19`) 추출 명령 — `extract_per_trial.py`·`extract_t14.py`·`early_z.py`·`spd.py`·`pkU.py`·`scan_tier0_activation.py` |
| `per_trial.csv` · `t14_trials.csv` · `latency.csv` · `timing_excluded.csv` | 추출 출력. 추종 표본 `t14_tracking.csv.gz` 는 Mac mini `/tmp/t16_q4_out/` |
| `pen_ratio.py` · `pen_ratio.csv` | 추종 표본에서 시행별 침투/집행 반경 최대(`../../d25_r4/table4.py` 의 `ratio()` 와 같은 식) |
| `q4_check.py` · `q4_check.txt` | 구성·신뢰도 조건별 $V$·$V_\text{floor}$·침투 비율·최소 마진 위 여유·SR·$\bar r$ 를 태그 11(`../../d25_r4`)·태그 9(`../../final`)와 대조, 셀 U $\bar r$ 차를 D19 1 차 근사와 대조 |
| `closest_geom.py` · `closest_geom_t16.csv` · `closest_geom_t11.csv` · `closest_geom_summary.py` · `closest_geom_summary.txt` | 셀 S 최근접 순간의 고도·수평 거리와 시행 후반 고도 진동 — 태그 16 대 태그 11(`adr0051_sensitivity_d25`) |
| `spd.py` · `safe_speed_max.txt` | 셀·구성별 안전 명령 속도 최댓값(구성 적용 확인) |
| `pkU.py` · `cellU_peak_speed.txt` | 셀 U 최고 속도 시각·신뢰도·집행 경계 여유, 출발 여유(W26) |
| `tier0_scan.txt` | `scripts/scan_tier0_activation.py` 출력(시행 640 · 상한 초과 340 · Hold 0, 셀 U 0) |
| `early_z_*.csv` · `shell_age_*.csv` · `sag_by_shell_age.txt` | 시행 시작 고도와 셸 경과, `../q1/sag_by_shell_age.py` 출력 — 처짐 5/640 |
