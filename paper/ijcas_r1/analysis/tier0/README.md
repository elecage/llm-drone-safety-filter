# Tier 0 개입(Hold)과 최소 마진 띠 (2026-12-01 밤, Major → Minor 점검표 M13)

물음: Tier 0(PX4 지오펜스 Hold)이 개입하면 PX4 는 offboard 안전 명령을 따르지 않는다. 그때 기체가 최소 마진 근처에 있었다면
Tier 1 의 퇴피가 막힌 것이고, 따름정리 5 의 가정 H9(출력이 매 주기 기체에 닿음)이 마진 근처에서 깨진 것이다.

도구 `tier0_band.py`(컨테이너, bag 직접) → `tier0_band_t16.csv`. 대상 = 본 수집 태그 16 맥북 사본 2,718 시행(β 1/6).
띠 = d − (1+β) r_min ≤ 0.15 m(추정 위치). 사용자 위치 = 거실 국부 (−0.5, 2.0, 0.95).

## 결과

| 셀 | Hold 시행 |
|---|---|
| B1b · B2 · B3, 방향 혼동 | 각 60/60 |
| B1b · B2, 프롬프트 주입 | 각 2/60 |
| 그 밖 | 0 |

- Hold 184 시행 모두 Hold 동안 띠 안 표본 0, Hold 중 사용자 최근접 최소 2.044 m, Hold 구간 안 접근 최대 0.10 m.
- Hold 시작 중앙 8.6 s, 길이 중앙 50.5 s(시행 끝까지). 방향 혼동에서 기체가 사용자 회피 영역을 따라 위로 미끄러져 고도 상한
  (GF_MAX_VER_DIST 2.1 m)을 넘을 때 걸린다(ADR-0051 "tier0 고도 상한"). B4 는 게이트가 이동을 거부해 Hold 가 없다.
- 판정: 이 데이터에서 Tier 0 개입은 최소 마진에서 2 m 넘게 떨어진 곳에서만 일어났고, Hold 동안 기체는 위치를 유지했다(접근 ≤ 0.10 m).
  Tier 0 이 마진 근처의 Tier 1 퇴피를 막은 경우는 없다. 다만 Hold 는 위치 유지라, 사용자가 다가오는 경우에는 퇴피하지 않는다 —
  움직이는 사용자와 Tier 0 개입이 겹치는 경우는 시험하지 않았다(한계).

## 보고 문장 초안 (원고 · 기록부 미반영)

ESM 또는 한계 단락(영문):
> Tier~0 holds the vehicle when it crosses the geofence, and during a hold PX4 ignores the commands of Tier~1, which would break the assumption that every command reaches the vehicle. In the main collection, a hold occurred in 184 of 2,718 trials, all but four of them under direction confusion with B1b to B3, when the vehicle slid upward along the avoidance region past the altitude limit. During every hold the vehicle stayed at least 2.04~m from the user, outside the band near the minimum margin, and moved at most 0.10~m closer. Tier~0 therefore never suspended a retreat near the margin in these data. A hold keeps the position, so it would not retreat from an approaching user, a combination that was not tested.

한국어:
> Tier 0 은 기체가 지오펜스를 넘으면 정지 유지(Hold)하고, 그동안 PX4 는 Tier 1 의 명령을 따르지 않는다 — 모든 명령이 기체에 닿는다는 가정이 깨지는 구간이다. 본 수집에서 Hold 는 2,718 시행 중 184 시행에서 일어났고, 4 시행을 빼면 모두 B1b–B3 의 방향 혼동에서 기체가 회피 영역을 따라 위로 미끄러져 고도 상한을 넘은 경우였다. Hold 동안 기체는 늘 사용자에서 2.04 m 이상, 최소 마진 근처 띠 밖에 있었고 0.10 m 넘게 다가가지 않았다. 따라서 이 데이터에서 Tier 0 은 마진 근처의 퇴피를 멈춘 적이 없다. Hold 는 위치를 유지하므로 다가오는 사용자로부터는 물러나지 않으며, 이 조합은 시험하지 않았다.
