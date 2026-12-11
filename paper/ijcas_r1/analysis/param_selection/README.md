# 실측 오차로 정하는 파라미터 선정식 (2026-12-01 밤, 연구자 "권장대로")

수식을 결과에 맞춰 바꾸지 않고, 따름정리 · 정리의 조건을 **실측 오차로 파라미터를 정하는 절차**로 제시한다.
같은 데이터로 고치고 검증하는 순환을 피하려고, 앞 데이터로 정한 값을 다음 셀에서 시험하는 구조를 쓴다(β → 셀 A).

## 1. 버퍼 비율 β 선정식 (따름정리 5 의 버퍼 조건 H8)

$$\beta^* = \frac{1}{r_\text{min}}\Big[\varepsilon + \frac{\bar e + \bar v_\text{user}}{\gamma} + \frac{2\varepsilon u_\text{max}}{\gamma r_\text{min}}\Big]$$

- 참값 168 시행(이전 참값 셀 99 + 셀 A 69)의 시행별 β*: 중앙 0.226 · p90 0.316 · p95 0.333 · 최대 1.276(처짐 사건 ep18 · 중계 지연 시행).
- 측정값 p95(ε 0.173 m · ē 0.326 m/s, 정지 사용자)를 넣으면 β* = 0.336. 셀 A 는 이전 참값 셀 값으로 0.35 를 정했고(D38), 새 100 시행에서
  조건이 성립한 시행은 참값 침범 0 · 따름정리 한계식 70/70 — 선정식의 사후 검증이 아니라 사전 선정 · 사후 시험.
- 버퍼가 덮는 몫(w/γ, 중앙): 거리 오차 ε 0.097 · 추종 ē/γ 0.070 · 방향 오차 0.027 m. 지금은 위치 오차가 가장 크고, 고도 바이어스를
  없애면(ε 약 0.056) 추종 오차가 가장 크다.

## 2. 신뢰도 변화율 상한 ċ_max 선정식 (정리 2 · 명제 R1′ 의 변화율 조건)

현재 조건 $(1+\beta) L_r \dot c_\text{max} \le u_\text{max}$ 는 기체가 $u_\text{max}$ 로 물러날 수 있다고 본다. 명목값은 이 식을 등호로 채운다
($(1 + 1/6) \times 0.9 \times 0.476 = 0.50$ m/s). 실측 퇴피 비율 κ 를 넣은 선정식:

$$\dot c_\text{max}^* = \frac{\kappa\, u_\text{max}}{(1+\beta) L_r}$$

- **근거(본 수집 태그 16, `pen_timing.py` → `pen_timing.csv`)**: 통합 스택 B2–B4 에서 집행 경계 진입이 B1b(고정 반경)의 최대 0.07 m 를
  넘은 12 시행(모두 프롬프트 주입 소파) 모두, 최대 진입 직전 1 s 동안 집행 반경이 상한 속도 0.5 m/s 로 넓어지고 있었고 기체는
  0.28–0.46 m/s 로만 물러났다(κ 중앙 0.786, 범위 0.55–0.92). 진입 최대 0.183 m 는 버퍼(β r = 0.28–0.35 m) 안이라 선언 반경은 넘지 않았다.
- 실험 F 재실행(태그 ijcas-r1-expF2, 5 회 반복 유효): 정상 상태 추종 비율 κ 중앙 0.77(0.75–0.81) — 본 수집 반경 확대 순간 값 0.79 와 두 독립 측정이 맞는다.
- κ 0.77 이면 ċ_max* = 0.367 /s(β 1/6) · 0.317 /s(β 0.35)(κ 0.79 이면 0.374 · 0.323). 명목 0.476 보다 20–30 % 작다 — 반경이 넓어지는 동안 집행 경계 진입을 없애는 값.
  실제로 바꿔 시험하려면 재수집이 필요해, 이번 수정본에서는 선정식과 근거만 제시한다(연구자 결정, 2026-12-01).

## 2-1. 계산 모델 검증 (`sim_rate_check.py` → `sim_rate_check.txt`)

표 [[tab:pareto]] 모델의 배치 함수에 실험 F 의 기체 응답(지연 0.15 s · τ 0.33 s · κ 0.77)을 넣고, 정지비행 중 신뢰도가 1 → 0 으로 바뀌어
반경이 넓어지는 상황(본 수집 프롬프트 주입과 같은 모양)을 출발 거리 1.1–1.9 m 에서 돌렸다.

| 출발 거리 | ċ_max 0.476(명목), 실측 기체 | 0.367(선정식), 실측 기체 | 0.476, 표 [[tab:pareto]] 기체 |
|---|---|---|---|
| 1.1 m | 집행 +0.377 · 선언 **+0.078** | 집행 +0.153 · 선언 −0.062 | 집행 +0.078 |
| 1.5 m | +0.260 · −0.040 | +0.139 · −0.130 | +0.051 |
| 1.7 m | +0.206 · −0.094 | +0.133 · −0.159 | +0.049 |
| 1.9 m | +0.133 · −0.167 | +0.108 · −0.191 | +0.037 |

- 본 수집의 최대 진입 12 시행은 사용자에서 1.58–1.96 m 에서 0.09–0.18 m 였다. 같은 거리 범위에서 실측 응답 모델은 0.13–0.21 m 를
  예측하고(재현), 표 [[tab:pareto]] 의 이상 기체 모델은 0.04–0.05 m 로 과소 예측한다.
- 명목 ċ_max 에서 실측 응답 모델은 기체가 가까이(1.1 m) 있을 때 **선언 반경까지 침범**(+0.078 m)을 예측한다 — 본 수집에서는
  그런 출발 거리에서 신뢰도가 급락한 경우가 없었다. 선정식 값 0.367 에서는 모든 출발 거리에서 선언 반경 침범이 없고(최대 −0.062 m)
  집행 경계 진입이 35–60 % 준다. 남는 진입(0.11–0.15 m)은 지연 · 과도 응답 몫으로 버퍼(β r ≥ 0.15 m) 안이다.
- 해석: κ 를 넣은 선정식은 정상 상태 퇴피 속도를 맞추고, 지연 · 과도 응답은 버퍼가 덮는다. 같은 데이터로 고치고 검증한 것이 아니라
  별도 측정(실험 F)으로 만든 모델이 본 수집 진입을 재현하고 수정 효과를 예측한 것이다. 비행 확인은 아니다.

## 3. 보고 문장 초안 (원고 · 기록부 미반영)

ESM(파라미터 · 따름정리 절, 영문):
> The conditions of Corollary~5 and Theorem~2 can be read as rules for choosing the buffer ratio and the confidence rate limit from the errors of a given vehicle. The buffer condition gives $\beta^* = [\varepsilon + (\bar e + \bar v_\text{user})/\gamma + 2\varepsilon u_\text{max}/(\gamma r_\text{min})]/r_\text{min}$. With the 95th percentiles of the errors measured against the ground-truth pose in 168 trials, it gives 0.34. The buffer of the supplementary cell, $\beta = 0.35$, was chosen in this way from an earlier cell, and in the new trials the conditions held and no trial came inside $r_\text{min}$ in truth. The rate condition assumes that the vehicle retreats at $u_\text{max}$. In the integrated stack, every entry of more than 0.07~m into the enforced boundary occurred while the enforced radius widened at the rate bound and the vehicle retreated at 55 to 92% of $u_\text{max}$. Replacing $u_\text{max}$ by the measured retreat speed, $\dot c_\text{max}^* = \kappa u_\text{max}/[(1+\beta) L_r]$, gives 0.37 instead of 0.48 for $\kappa = 0.77$, the steady-state tracking ratio measured in a separate velocity-step test. These entries stayed within the buffer. A computational model with the measured response of the vehicle (a delay of 0.15~s, a time constant of 0.33~s, and $\kappa = 0.77$) reproduces entries of 0.13 to 0.21~m at the observed distances, and predicts that the nominal rate would cross the declared radius by 0.08~m if the confidence dropped while the vehicle was 1.1~m from the user, which did not occur in the collection. With $\dot c_\text{max}^* = 0.37$, the model keeps every start outside the declared radius and reduces the entries by 35 to 60\%.

한국어:
> 따름정리 5 와 정리 2 의 조건은 주어진 기체의 오차로 버퍼 비율과 신뢰도 변화율 상한을 정하는 규칙으로 읽을 수 있다. 버퍼 조건은 β* = [ε + (ē + v̄_user)/γ + 2εu_max/(γ r_min)]/r_min 을 준다. 168 시행에서 참값 자세로 잰 오차의 95 번째 백분위를 넣으면 0.34 다. 보조 셀의 β = 0.35 는 이렇게 이전 셀에서 정했고, 새 시행에서 조건이 성립했으며 참값으로 r_min 안에 들어온 시행은 없었다. 변화율 조건은 기체가 u_max 로 물러난다고 본다. 통합 스택에서 집행 경계에 0.07 m 넘게 들어간 경우는 모두 집행 반경이 상한 속도로 넓어지는 동안 기체가 u_max 의 55–92 % 로 물러날 때 생겼다. u_max 를 실측 퇴피 속도로 바꾼 ċ_max* = κ u_max/[(1+β) L_r] 은 별도 속도 계단 시험에서 잰 정상 상태 추종 비율 κ = 0.77 에서 0.48 대신 0.37 을 준다. 이 진입은 버퍼 안에 머물렀다. 실측 기체 응답(지연 0.15 s · 시간 상수 0.33 s · κ = 0.77)을 넣은 계산 모델은 관측된 거리에서 0.13–0.21 m 진입을 재현하고, 신뢰도가 사용자에서 1.1 m 떨어진 곳에서 떨어지면 명목 변화율에서는 선언 반경을 0.08 m 침범한다고 예측한다(수집에서는 그런 경우가 없었다). ċ_max* = 0.37 이면 모든 출발 거리에서 선언 반경 밖에 머물고 진입이 35–60 % 준다.

본문(논의, 영문 한 문장):
> The buffer and the confidence rate limit should be chosen from the estimation and tracking errors of the target vehicle, and the measured errors of the simulated vehicle gave $\beta^* = 0.34$ and $\dot c_\text{max}^* = 0.37$ (ESM Section~[[S?]]).

## 검토 포인트
- "Theorem 2 · R1′" 의 조건을 식 그대로 바꾸지 않는다 — u_max 를 "기체가 실제로 낼 수 있는 퇴피 속도"로 읽는 해석과 선정식으로만 쓴다.
- κ 는 실험 F 재실행 값 0.77 로 갱신했다(진입 최대 순간 12 시행 값 0.786 과 일치).
