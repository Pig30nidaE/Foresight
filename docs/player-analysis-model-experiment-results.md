# 개인별 체스 분석 모델 후속 실험 결과

> **v2 설계 감사에 따른 해석 제한:** 공식 PubAPI 문서는 archive JSON rating을 경기 종료 후 값으로 정의한다. v1은 이를 결정 전 특징으로 사용했고 글로벌 학습의 공통 calendar cutoff도 없었다. 따라서 아래 모델 점수·순위는 작동 확인 기록으로만 보존하며, 유효한 미래 예측 성능이나 모델 우열의 근거로 사용하지 않는다. [개정 계획](player-analysis-model-experiment-plan.md)의 rating 시점·rolling-origin 수정 후 재평가해야 한다. 확대 수집·학습은 [Chess.com 이용약관 §4.D](https://www.chess.com/legal/user-agreement)의 용도별 서면 사용 범위 확인이 선행한다.

## 판정

**서비스에 채택할 모델은 없다.** P2~P4의 개발·feasibility 실험과 연구 artifact export는 실행했지만, 계획 전체의 완료 조건은 충족하지 못했다. 독립 전문가 평가·필수 전술 coverage·확정된 최종 기준이 없어 **P5 최종 test는 열지 않았다.** 실험 코드와 서비스 코드는 분리되어 있다.

- B0~B4: seed `20261204`, `20261205`, `20261206`으로 비교했다.
- B5/B6: 사전 설정한 B4 대 B1 개발 Brier 개선 조건을 충족해 첫 seed로 feasibility 학습을 실행했다. 개선 후보로 인정하거나 충분히 수렴한 최종 모델로 취급하지 않는다.
- 가장 단순한 B0의 개발 Brier가 평균적으로 가장 낮았다. 복잡한 모델·개인화의 진단상 이득은 입증되지 않았다.
- E2/E3: 검증된 reference·전술 품질 없이 속도만으로 근사 evaluator를 선택할 수 없어 보류했다. 성능을 측정해 탈락시킨 것이 아니다.
- 모든 최종 후보 실행은 오류 없이 결과를 냈지만 B2/B3의 개인화 prior 추정은 100회 제한에서 `prior_not_converged`였다. 해당 개인화 결과는 잠정값이다.

## 데이터와 분할

설정: `experiments/player_analysis/configs/development.json`.

KR/US/IN의 공개 API 반환 명단에서 국가당 8명을 게임 조회 전에 고정했다. KR/IN은 각각 10,000명 반환 명단을 사용했고 US는 HTTP 404로 실패했다. 실패 국가나 게임 없는 사용자를 성과가 좋은 다른 사용자로 교체하지 않았다. 이 명단은 편의 표본이며 Chess.com 전체 사용자 대표 표본이 아니다.

- 실제 고정된 사용자는 16명: train 8, calibration 2, development 2, test 4.
- test 4명의 archive는 수집하지 않았다. `any_hogs`도 전역 학습·튜닝에서 제외했다.
- 나머지 12명의 2026/10·2026/11 archive를 수집했다. 개별 archive 수집 실패는 없고 적격 의사결정이 없는 사용자는 2명이다.
- 정규화 1,843경기 중 7경기는 지원하지 않는 시간 제어로 제외했다. 1,600 이상 rating band가 비어 있다.
- support는 2026-11-01 이전 종료 경기, query는 그 이후 시작 경기다. 사용자·경기·시간 경계와 양쪽 참가자 역할을 감사했다.
- 사용자·partition당 최대 12개 의사결정을 균등 표집했다. 표집 확률을 보존하고 모델 학습에는 역확률 가중치를 사용했다. 아래 support 크기는 **경기 수가 아니라 표집된 의사결정 수**다.

| 엔진 유효 partition | 사용자 | 경기 | 의사결정 | 실수 라벨 |
|---|---:|---:|---:|---:|
| train | 7 | 69 | 76 | 12 |
| calibration support | 1 | 11 | 12 | 4 |
| calibration query | 1 | 10 | 11 | 4 |
| development support | 1 | 6 | 11 | 1 |
| development query | 2 | 6 | 24 | 4 |

구조적 누수 감사는 통과했다. train/development에 초기 배치 FEN 하나가 공통으로 존재하여 별도 strict unseen-position 지표도 저장했다. 이 감사는 pretrained 학습 데이터와의 중복 부재나 모집단 일반화를 보증하지 않는다.

개발 사용자 중 한 명에게는 support가 없다. 이 사용자에게는 population risk만 출력하고 개인 패턴을 주장하지 않았다. 라벨이 유효한 표집 위치만으로 계산한 위험 지표를 전체 기회에 대한 진단 성능으로 해석해서는 안 된다.

## E0/E1 평가

Stockfish reference E0는 20,000 nodes, E1은 2,000 nodes다. 별도 8개 표본에는 80,000-node 안정성 비교를 수행했다.

| 항목 | 관측값 |
|---|---:|
| 평가 요청 | 138 |
| E0 유효 / 불안정 | 134 / 4 |
| E1 유효 / 불안정 | 126 / 12 |
| E0 유효 라벨 coverage | 97.10% |
| 양쪽 유효 비교쌍 | 123 |
| 기대점수 손실 MAE | 0.01878 |
| 실수 판정 불일치율 | 4.88% |
| E0 평가 단계 | 10.137초 |
| E1 평가 단계 | 3.154초 |

강제 실제 수 탐색이 최선 수 탐색보다 높게 평가된 경우를 0 손실로 덮지 않고 `unstable`로 제외했다. 80,000-node 비교는 8개 중 유효 7쌍에서 MAE 0.01721, 실수 판정 불일치 0건이었다. 너무 작은 안정성 표본이고 reference 자체도 완전한 정답이 아니다. 위 수치는 **엔진 간 일치도**이며 전문가 정확도가 아니다. E1은 더 빨랐지만 유효 coverage가 낮아 채택하지 않았다.

## B0~B6 결과

개발 query 2명·24결정에 대한 사용자 macro Brier다. 낮을수록 좋다. B0~B4는 3개 seed 평균이며, 결정론적인 B0/B1/B2의 같은 결과를 독립 표본 3개로 세지 않는다. 개인화 표는 최대 12개 support 조건이다. B5/B6는 첫 seed의 제한된 업데이트 결과다.

| 모델 | 보정 전 Brier | 별도 calibration 후 Brier | 해석 |
|---|---:|---:|---|
| B0 단순 상황 기준 | 0.14108 | 0.17140 | 개발 평균 최저; 채택 근거는 아님 |
| B1 logistic | 0.15122 | 0.20698 | 조건부 위험 baseline |
| B2 population | 0.15122 | 0.20698 | 개인화 전 B1과 동일 |
| B2 개인화 | 0.15129 | 0.19723 | prior 미수렴; 개선 입증 안 됨 |
| B3 CatBoost | 0.14466 | 0.20385 | B1보다 낮으나 표본 부족 |
| B3 개인화 | 0.14460 | 0.19259 | prior 미수렴; 미미한 차이 |
| B4 frozen Maia2 + head | 0.14401 | 0.21338 | B0보다 평균적으로 나쁨 |
| B5 enriched representation | 0.15164 | 0.24474 | 단일 seed feasibility |
| B5 개인 embedding 적응 | 0.15161 | 0.24235 | imitation 개선이 진단 개선은 아님 |
| B6 rank-8 adapter | 0.16863 | 0.19922 | 12회 업데이트 feasibility |

calibration은 별도 사용자 query 11개로 intercept만 학습했다. 개발 결과를 보고 보정 여부를 골라 채택하지 않았다. 모든 후보에서 보정 후 개발 Brier가 나빠졌으며, 이 calibration 표본으로 보정 안정성을 입증하지 못했다.

B4의 seed별 Brier는 0.14101~0.14830이다. B1 대비 평균 개선 0.00721이 사전 feasibility 기준 0.005를 넘어 B5/B6를 실행했다. 이는 진단 품질 gate가 아니다. B3 첫 seed의 B1 대비 paired Brier 차이는 -0.00455, 사용자→경기 계층 bootstrap 95% 구간은 [-0.04362, 0.02399]로 0을 포함한다. 사용자 2명에서의 구간을 정밀한 효과 추정으로 쓰지 않는다.

B2/B3는 support 4·8·12개 조건을 각각 실행했다. B5는 실제 support-only gradient update 8회로 128차원 개인 embedding을 학습했다. 개발 support 사용자의 imitation loss는 2.2070에서 2.0983으로 감소했지만 위험 Brier 변화는 작았다. B6는 backbone을 고정하고 adapter/head의 17,427개 parameter를 12회 업데이트했다. B4~B6의 backbone trainable parameter는 0이다. B5/B6가 최적화된 최종 성능이라고 주장하지 않으며, 이번 결과만으로 더 긴 학습의 효과를 배제하지 않는다.

support에서만 선택한 IQP 후보 패턴은 query에서 관측 기회가 0개였다. 미래 재현성은 `unknown`이다. 전문가 precision도 `null`이며 개인 약점 주장으로 승격하지 않는다.

## 전술 검증 범위

그릭 기프트의 백/흑, 수락/거절, 즉시 mate, 형상 유사 수, 놓친 후보, 앙파상 교환, 지연 물질 변화의 합성 challenge 8개를 실제 엔진으로 실행했다. 경기·수순 합법성, mate 종료, 역할과 단계 분리, 불확실 판정의 경계 사례를 테스트했다.

실행 오류는 0건이지만 독립적으로 정답을 붙인 정확도 평가는 아니다. 일부 후보는 `unknown`이고 형상 유사 사례도 engine 기준 기회로 판정됐다. 제한된 PV 밖의 지연 보상·희생 검출 recall·실제 기회의 누락률은 입증하지 못했다. 따라서 합성 challenge 성공을 필수 전술 coverage 통과로 간주하지 않는다.

## 시간과 비용의 의미

최초 선언 범위 전체 실행은 외부 프로세스 기준 64.83초였다. 수집 37.927초, 라벨 15.940초가 큰 비중을 차지했다. 모델 수정 후 최종 단계 실행은 통계 모델 2.817초, neural 8.568초였다. 서로 다른 실행의 시간을 합쳐 하나의 latency로 보고하지 않는다.

이 시간에는 개발 코호트 수집·offline 학습·평가가 포함된다. pretrained 다운로드는 미리 완료되어 포함되지 않는다. 이후 seed의 frozen representation cache hit도 존재한다. **한 사용자의 전체 이력 분석 시간, production p50/p95/p99 또는 10~30초 목표를 검증한 결과가 아니다.** P5가 차단되어 해당 목표는 미측정이다.

## 미충족 조건과 artifact

| 단계 | 상태 |
|---|---|
| P0 계약 | 설정·분할·artifact 계약 기록 |
| P1 품질 gate | 표본 부족, 전문가·전술 coverage 미충족 |
| P2 | B0/B1/B2, E0/E1 개발 실험 실행 |
| P3 | B3/B4, 전술 challenge 실행; 진단 검증 미완료 |
| P4 | B5/B6 feasibility 실행; E2/E3 보류 |
| P5 | 최종 test 봉인, production 지연시간 판정 차단 |
| P6 | 연구 artifact export 완료; 채택 모델 없음 |

독립 전문가 주석, 최소 효과·coverage·subgroup 허용 기준, 최종 후보와 기준의 사전 등록이 없다. 이를 모델이나 엔진으로 대신 만들어 gate를 통과시키지 않았다. 따라서 **계획의 끝까지 성공했다고 보고할 수 없다.**

Artifact root: `.artifacts/player_analysis/development-v1/`.

- `config.json`, `cohort/cohort.json`, 원본 archive와 split, `learning_rows.jsonl`
- E0/E1/stability 라벨, 제외 라벨과 사유, `label_summary.json`
- `model_results.json`, `neural_results.json`, global/개인 모델 checkpoint
- `tactical_results.json`, `dataset_audit.json`, `expert_audit.json`, `gates.json`
- `research_report.json`, `provenance.json`, timing 파일, `checksums.json`

초기 solver 실패 결과는 `model_results-initial-solver.json`에 별도로 보존했다. 현재 결과 파일은 최종 실행 결과다. checksum은 원본·결과·모델·완료된 timing 파일을 포함하고 `.identity_salt`와 재생성 가능한 engine cache는 제외한다. 별도 neural asset manifest가 upstream commit과 checkpoint hash를 기록한다.

원본·사용자 목록·증거·모델은 Git 제외 비공개 경로에 있다. pseudonym은 익명화를 보장하지 않는다. 공개 API 접근을 무제한 학습·재배포 허가로 간주하지 않는다. [Maia4All](https://github.com/CSSLab/maia4all)의 코드와 [공식 checkpoint](https://huggingface.co/datasets/lilvjosephtang/maia4all)의 GPL-3.0 표기를 별도로 기록했으며, pretrained 사용자/위치 중복 부재와 배포 권리는 이번 실험으로 확정하지 않는다. [공식 data card](https://github.com/CSSLab/maia4all/blob/main/DATA_CARD.md)는 별도 Lichess 데이터와 재식별 위험을 설명한다.

## 재현과 검증

```bash
uv sync --project experiments/player_analysis --extra neural

OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
STOCKFISH="$(command -v stockfish)" \
uv run --project experiments/player_analysis --extra neural --frozen \
  pytest experiments/player_analysis/tests -q

OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
uv run --project experiments/player_analysis --extra neural --frozen \
  python -m experiments.player_analysis.study all \
  --stockfish "$(command -v stockfish)"
```

같은 root의 고정 manifest와 salt를 보존해야 같은 사용자를 유지한다. 원본·캐시를 보존한 재실행과 새 root에서의 재수집은 같지 않으며, latency도 캐시 상태에 따라 달라진다. 단계별 실행은 `all` 대신 `models`, `neural`, `report` 등을 사용한다. 모델 단계를 재실행했다면 마지막에 `report`로 보고서·provenance·checksum을 갱신한다.

검증 범위는 격리된 실험 패키지의 테스트, 실제 Stockfish/공식 neural weight 실행, 모델 저장·복원 예측 일치, artifact checksum이다. 기존 서비스의 전체 test suite나 production latency 검증을 실행한 것으로 표기하지 않는다.

최종 검증 결과: 실험 패키지 테스트 **111개 통과(6.71초)**, 차단 종료 기록을 포함한 artifact **169개 checksum 일치**, 저장된 global/개인 모델 **36개 예측 복원 확인**. 통계 모델 예측 차이는 0이었고 neural 최대 절대 차이는 `5.22e-7`이었다. neural 복원은 FP32 배치 연산의 반올림 차이를 고려해 절대 `1e-6`, 상대 `1e-5` 허용오차로 검증했다.
