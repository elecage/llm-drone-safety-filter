# 안전–유용성 상충 관계 종합 표 (점검표 M11)

`tradeoff_table.py` — 기하 · 장면 × 다섯 방식(고정 0.9 · 1.2 · 1.5 · 1.8 m, 변조)의 SR · 평균 반경 · 결함별 최소 여유, 계산 모델 예측 병기.
현재 `tradeoff_table_nominal.md` = 본 수집(태그 16) + D31(중간 고정 반경), Gemma. 빈칸은 셀 G(새 기하 · 머그컵 · 두 의자 중간 반경)와
셀 C(신뢰도 1 사용자 쪽)가 채운다. 수집 뒤 다시 낸다:

    .venv/bin/python paper/ijcas_r1/analysis/tradeoff/tradeoff_table.py \
      nominal=paper/ijcas_r1/analysis/fullrun/final_t16/per_trial.csv nominal=paper/ijcas_r1/analysis/d31/final/per_trial.csv \
      nominal=<supp8_g23 per_trial> nominal=<supp4_conf_user_c1 per_trial> farther=<supp8_g1 per_trial>

현재 표에서 읽히는 것(소파 명목 기하): 방향 혼동 여유가 반경 순서대로이고 비행이 모델과 맞는다(0.12 · 0.45 · 0.79 · 1.14 · 1.16 대
모델 0.12 · 0.47 · 0.81 · 1.19 · 1.19). 변조는 SR(50/50)에서 작은 고정 반경, 방향 혼동 여유에서 가장 큰 고정 반경과 같다.
머그컵 대상 바꿈에서는 변조 여유가 0.59 m 로 고정 1.8 m(1.15)보다 작다 — 확신 높은 틀린 지시 대상이 마진을 좁히는 경우.
그림 `tradeoff_fig.py`(2026-12-01 밤, 같은 입력 · 출력 `fig/tradeoff_all.{pdf,png}`): (a) 유용성 = 기하별 다섯 방식 과제 성공,
(b) 안전 = 명령 종류(지시 대상 없음 · 확신 높은 틀린 지시 대상 · 신뢰도 1 사용자 쪽)별 최소 마진 위 여유, 빈 원 = 계산 모델.
신뢰도 1 묶음의 고정 마진은 신뢰도를 읽지 않아 방향 혼동 비행을 빗금으로 다시 쓴다. 빈칸("not yet flown") = 셀 G1 · G23.

**2026-12-02 셀 C 반영**: 입력에 `nominal=paper/ijcas_r1/analysis/supp4/per_trial_c/per_trial.csv`(셀 C · C′ · C3 180 시행, `extract_per_trial.py --runs`, 컨테이너에서 `PYTHONPATH=/workspace/sim/scenario_params:/workspace/eval/runner:/workspace/eval/metrics` — 설치본이 낡아 소스 경로를 앞에 둠)를 더했다. 표 · 그림은 Gemma · 명목 B2 · `c_constant_1` 행만 쓰므로 C′(β 0.35) · C3(실제 추정기) · B4 는 들어가지 않는다. 변조 신뢰도 1 사용자 쪽 여유 0.11 m(n 10, 추정 위치) · 모델 0.124 m.
