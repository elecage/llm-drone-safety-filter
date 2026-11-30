# 태그 16 Q1–Q4 전체 검토 자료 (2026-11-26)

서술은 [ADR-0051 D30](../../../../../../docs/handover/decisions/0051-ijcas-r1-revision-scope.md) "태그 16 Q1–Q4 전체 검토". gpt-4o(Q5·Q6) 전 점검.

| 파일 | 내용 |
|---|---|
| `review_scan.sh` | Mac mini 별도 컨테이너(`nice -n 19`) 명령 — manifest 커밋, `scan_silent_nodes.py`, `scan_llm_fallback.py`, `../../offboard_holdz/expo/expo_near.py` |
| `manifest_sha.txt` | run 10 개 manifest 의 git sha·미커밋 여부 집계(`ijcas_r1_fullrun12` 는 `manifest.yaml` — 7 기록 모두 `b16235a`·dirty false, ADR 에 따로 적음) |
| `silent_nodes.txt` · `llm_fallback.txt` | 침묵 노드 0/3,330 · LLM 오류 대체 0 |
| `expo_t16.csv` | 시행별 결함 흔적(`hold_desc_frac` 등) 3,330 시행 |
| `hold_episodes.py` · `hold_ep_*.csv` | 위치 유지 구간별 고도 변화 — 민감도 γ 8 의 1 % 초과가 결함인지 진동인지 가름(태그 16 대 태그 11 `adr0051_sensitivity_d25`, γ 8 전체와 $c$ = 1 시행) |
