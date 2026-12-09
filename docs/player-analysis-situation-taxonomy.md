# 체스 상황 분류·검증 규약 v2

이 문서는 [종단 실험 계획](player-analysis-model-experiment-plan.md)의 상황 사전이다. **검출기 구현·정확도 검증 완료 목록이 아니다.** 기존 합성 challenge 8개는 회귀 사례 8개이지 전술 8종이나 실전 coverage의 근거가 아니다.

## 1. 출처와 적용 범위

| ID | 확인한 자료 | 사용 목적과 한계 |
|---|---|---|
| T1 | [Lichess 원본 theme 정의](https://raw.githubusercontent.com/lichess-org/lila/master/translation/source/puzzleTheme.xml), [themes](https://lichess.org/training/themes) | 전술·메이트·국면·목표의 원본 명칭과 정의. 서로 다른 축이 섞여 있으므로 그대로 단일 분류기로 만들지 않는다. |
| T2 | [Lichess Practice](https://lichess.org/practice) | 기초/고급 전술, 기물 메이트, opposition·key squares·Lucena·Philidor 등 엔드게임 교육 범위. 교육 사례가 실전 발생 빈도의 표본은 아니다. |
| T3 | [ChessTempo tagging guidelines](https://chesstempo.com/tagging-guidelines), [tactical motifs](https://chesstempo.com/tactical-motifs), [positional motifs](https://chesstempo.com/positional-motifs) | 계층·다중 태그·기물/체크/prophylaxis modifier, 실제 실행되지 않은 중요 위협, 관련된 포지션 특징의 태깅 원칙. 동적 motif 목록 전체는 텍스트로 확인하지 못했으며, 아래 목록을 ChessTempo 공식 전체 목록이라고 부르지 않는다. |
| T4 | [Chess.com pawn structure](https://www.chess.com/terms/pawn-structure), [outpost](https://www.chess.com/terms/outpost-chess), [opposition](https://www.chess.com/terms/opposition-chess), [zugzwang](https://www.chess.com/terms/zugzwang-chess) | 폰 구조·전진 거점·왕 관계의 교육적 정의. 구조의 존재, 구조의 가치, 해당 수와의 관련성은 서로 다르다. |
| T5 | [Lichess 공개 데이터](https://database.lichess.org/), [puzzle tagger](https://github.com/ornicar/lichess-puzzler/tree/master/tagger) | CC0 퍼즐·실전 export, 자동 태깅과 사용자 투표의 생성 과정. 선택된 퍼즐 태그는 독립 전문가 정답도 일반 실전 빈도도 아니다. |
| T6 | [python-chess Syzygy](https://python-chess.readthedocs.io/en/latest/syzygy.html) | 지원 물질 구성에서 WDL/DTZ와 50수 규칙을 고려한 결과 검증. 모든 엔드게임 또는 교육 모티프 이름을 자동 판정하는 도구가 아니다. |

원본 명칭·출처 버전/commit·내부 ID·매핑 관계(`exact/narrower/broader/related/unmapped`)를 보존한다. 예를 들어 Lichess의 deflection 설명은 overloading을 유사어로 언급하지만, 내부에서는 **수비 임무 이탈**과 **복수 수비 임무의 충돌**을 구별한다. 이름이 같아도 출처별 정의가 같다고 가정하지 않는다.

## 2. 다축·다중라벨 계약

한 결정에 다음 축을 각각 기록한다. 축별 항목 수를 더해 “지원 전술 수”라고 발표하지 않는다.

| 축 | 기록할 내용 |
|---|---|
| Mechanism | fork, pin, deflection 등 전술 작동 원리 |
| Action / response | 희생·수락·거절·역공·방어·후속 실행 |
| Objective / consequence | 메이트·물질 획득·무승부 유지·우세 유지/전환 |
| Pattern / geometry | 특정 메이트 배치, 기물·칸·라인의 관계 |
| Position / phase | 폰 구조·기물 활동·왕 안전·오프닝/중반/종반 |
| Context | 시간제한·증분·결정 전 시계·색·물질 불균형·실력 관측치 |
| Role / stage | actor/opponent/defender; opportunity/played/reply/followup |
| Evidence status | 실제 진행/강제 대안/실행되지 않은 중요 위협; true/false/unknown/unsupported |

`observed_position`과 `relevant_to_decision`도 분리한다. 고립폰이 있는 모든 수를 고립폰 실수로 세지 않는다. 형상 후보는 후보일 뿐이며, 유리한 기회인지·정확한 대응인지에는 별도 증거가 필요하다.

## 3. 분류 가족과 검증할 개념

다음은 여러 자료를 조합한 **내부 연구 분류안**이다. 개별 명칭의 사전이 유한하다는 것과 체스의 모든 전술 조합을 포괄한다는 것은 다르다. 기물·색·체크·핵심 칸·수순 길이는 modifier로 표현하여 불필요한 태그 증식을 피한다.

| 가족 | 검증할 개념 | 구분해야 할 사례 | 출처 |
|---|---|---|---|
| F01 다중 위협·발견 공격 | fork, double attack, discovered attack, discovered check, double check | 기하상 동시 공격 / 실제 이득이 있는 기회 / 포크를 예방하는 방어 | T1–T3 |
| F02 선형 구속 | absolute/relative pin, skewer, x-ray | pinned 기물이 합법적으로 움직일 수 있는지와 움직임의 손해를 분리 | T1–T3 |
| F03 수비망 교란 | capture/remove defender, deflection, attraction, overload, interference | 수비 임무 이탈·나쁜 칸 유인·복수 임무 충돌·라인 절단의 차이 | T1–T3 |
| F04 공간·템포 | clearance, escape-square blocking, zwischenzug, quiet move, zugzwang | 도주 칸 차단과 interference, 조용한 준비 수와 무의미한 비강제 수 구별 | T1–T3 |
| F05 물질 취약성 | hanging/insufficiently defended piece, trapped piece, desperado | 처음부터 잡을 수 있는 기물과 전술 후 무방비가 된 기물을 구별 | T1–T3 |
| F06 방어·반격 자원 | defensive move, counterattack, counter-check, prophylaxis, only-saving-move | 공격 성공뿐 아니라 공격 예방·손실 최소화·여러 동등한 응수 | T1–T3; only-saving-move는 운영상 확장 |
| F07 희생·보상 | piece/pawn/exchange sacrifice, Greek gift, sound/unsound offer, delayed compensation | 제안·실행·수락·거절·반박·후속; 희생 여부와 건전성은 다른 라벨 | T1–T3; 세부 보상 분류는 운영상 확장 |
| F08 특수 수와 승격 | promotion, underpromotion, en passant, castling | 규칙상 가능 / 전술상 필요; 승격 기물에 따른 메이트·스테일메이트 차이 | T1–T2 |
| F09 메이트 패턴 | back-rank, smothered, Arabian, Anastasia, Boden, double-bishop, dovetail, epaulette, hook, corner, opera, Pillsbury, Morphy, Vuković, triangle, swallow-tail, kill-box, Balestra, blind-swine | 실제 메이트·메이트 위협·메이트를 피하는 수를 분리. mate-in-N은 길이 속성 | T1–T2 |
| F10 목표·우세 처리 | material gain, mate, draw preservation, advantage preservation, conversion, simplification | 좋은 수가 여러 개일 때 특정 수 미선택을 실수로 간주하지 않음 | T1–T3; 우세 유지/전환 기준은 운영상 확장 |
| F11 폰 구조 | isolated pawn/IQP, doubled/backward pawn, pawn islands, passed/advanced pawn, open/closed center | 내/상대 구조, 구조 생성/해소, 구조의 존재와 실제 의사결정 관련성 | T1·T4 |
| F12 기물 활동·왕 안전 | outpost, open-file use, rook on seventh, rook lift, pawn storm, exposed king, kingside/queenside attack | 위치상 장단점과 구체 전술의 성공·실패를 별도 기록 | T1·T3·T4; open-file use는 운영상 확장 |
| F13 엔드게임 구성·기법 | pawn/rook/minor-piece/queen endings, opposition, key squares, Lucena, Philidor, basic piece mates | 물질 구성 / 교육 기법 / tablebase 결과를 서로 다른 필드로 보존 | T1–T2·T4·T6 |
| F14 실전 무승부 자원 | stalemate resource, repetition/perpetual-check resource, fortress candidate | 무승부 규칙·반복 이력 확인; fortress는 짧은 PV나 평가 정체만으로 확정 금지 | T6·체스 규칙을 이용한 운영상 확장; fortress는 전문가 검토 필요 |
| F15 시간 사용 | time pressure, increment dependence, critical-position time allocation, impulsive/long-think candidate | 관측된 소비 시간과 판단 오류의 연관만 기술; 당황·집중력·성격을 단정하지 않음 | 본 계획의 행동 측정 축; 전술 모티프로 세지 않음 |
| F16 오프닝·레퍼토리 | opening family, variation diversity, repertoire switch, transposition | 전체 게임으로 나중에 정해진 ECO를 이전 수의 입력으로 쓰지 않음; 빈도 변화와 품질 변화 구분 | T5의 opening 자료 및 종단 연구 계획 |

F14/F15 등의 운영상 확장은 기존 출처가 정확한 자동 검출 정의를 제공했다는 뜻이 아니다. 실전 예시·유사 음성·놓친 기회·전문가 rubric을 먼저 확정한 뒤 검증 대상에 넣는다. 검증 전에는 `unsupported` 또는 `candidate`다.

## 4. 관측기회와 증거 단위

`opportunity`는 상대가 실제로 실수했거나 사용자가 전술을 실행했을 때만 생기는 것이 아니다. 다음을 별도로 수집한다.

1. 현재 위치에서 가능한 건전한 공격/방어 기회.
2. 사용자가 실행한 수와 실제 경기의 대응.
3. 실행하지 않은 유효 대안 및 상대의 강한 반박.
4. 상대가 강제 위협을 피했기 때문에 실제로 펼쳐지지 않은 전술.
5. 불완전 수순·예산 부족·전문가 이견으로 확정할 수 없는 경우.

하나의 연속 조합을 매 ply마다 독립 기회로 부풀리지 않는다. `opportunity_episode_id`, 시작 결정, 관련 ply, 재진입 규칙, 관점·역할을 기록한다. 기회 수준 비율과 결정 수준 위험을 별도로 평가한다. 검출하지 못한 위치도 확률 표집하여 recall의 분모를 추정한다.

각 태그에는 `definition_version`, 원본/내부 태그, 출처, actor/side, 핵심 기물·칸, 기준 FEN과 전체 반복 이력 참조, 실제 수, 증거 수순과 반례, 평가기 정책, 탐색 horizon, 판정 상태·이유를 보존한다. 한 PV만으로 모든 방어를 검증했다고 주장하지 않는다.

## 5. 검출·판정 파이프라인

1. **형상 스캔:** 전체 적격 수순을 저비용으로 순회한다. 공격 지도·합법 수·핀·폰 구조·특수 수·종국 등으로 후보를 생성한다. 형상 분모와 결측을 보존한다.
2. **전술 후보:** 실제 수뿐 아니라 유력한 대안·방어 수를 탐색한다. 좋은 수가 여러 개인 경우 acceptable-move set을 남긴다. 조용한 수·수비 자원·장기 희생의 누락은 비후보 감사로 측정한다.
3. **반사실 비교:** 후보 실행/미실행, 수락/거절, 강한 반박을 같은 actor POV 정책으로 비교한다. 엔진 변동이나 경계 사례는 상위 예산으로 재평가하고 불안정하면 unknown으로 남긴다.
4. **엔드게임 기준:** 보유하고 검증한 Syzygy 구성 안에서만 WDL/DTZ를 사용한다. 캐슬링 권리·50수 카운터·cursed win/blessed loss·반복/claim 가능성을 다룬다. DTZ를 mate 거리나 인간의 난이도로 바꾸지 않는다.
5. **독립 검토:** 전문가가 detector·후보 모델·사용자의 이후 rating을 보지 않고 먼저 판정한다. 이후 엔진 근거 검토와 이견 조정을 별도 단계로 남긴다.

기존 3-ply 보상 horizon은 광범위 희생 판정의 충분조건이 아니다. 탐색 horizon별 누락률·안정성·비용을 실제 challenge와 실전 감사에서 비교하고 선택한다.

## 6. 검증 corpus는 세 가지로 분리

| Corpus | 구성 | 허용되는 해석 |
|---|---|---|
| 자연 실전 확률표본 | 사용자×월×시간제어에서 뽑은 결정·episode, 검출 양성과 무작위 비검출 모두 포함 | 표집 설계 안에서의 빈도·기회·오류·coverage 추정 |
| 외부 tagged challenge | Lichess 퍼즐/교육 예시, 가족별·깊이별·색별·방어별 강화 표집 | 태그 조건부 스트레스 테스트. Chess.com 모집단 빈도나 독립 전문가 성능으로 대체 불가 |
| 의미적 회귀 fixture | 작은 합성·변형 위치, 특수 수·방향·역할·종료·잘못된 형상 | 코드의 의미적 불변량 검증. taxonomy coverage 또는 일반화 근거가 아님 |

Lichess 퍼즐의 FEN은 상대 첫 수 **이전**이며 `Moves`의 첫 수를 적용한 다음 둘째 수부터 풀이가 시작된다. 풀이 수순을 원 경기에서 실제 둔 수로 변환하지 않는다. 원본 game ID·위치·색 반전·transposition을 이용한 중복 감사를 시행한다. `Themes`에 없는 태그는 자동 음성이 아니다.

## 7. 전문가 표집과 공개 support 범위

개발 예산 목표는 실전 **6,000개 결정/episode**다: 검출 양성 2,000, 무작위 비검출 2,000, 경계·희귀 2,000. 중복 episode는 한 번만 세고, 가족별 실제 양성·음성 수는 별도로 센다. 모든 핵심 검증 항목을 두 명이 독립 주석하고 이견은 제3자 또는 기록된 합의로 조정한다. 이 목표는 달성한 수치나 precision 보장이 아니다.

- 첫 구현 순서는 F01~F06·F08의 일반 메커니즘, F09의 흔한 패턴, F11의 구조와 F15의 시계 계측이다. 이후 F07·F10·F12~F14의 반사실·장기 판단을 확장한다. F16 레퍼토리는 별도 행동 궤적으로 평가한다.
- **구현 편의만으로 support 범위를 결정하지 않는다.** 무작위 감사에서 누락되는 가족의 기회 질량을 측정하고, 미지원 가족·미관측 기회·층 공백을 coverage 분모에 포함한다.
- 가족·역할·단계별 precision/recall과 구간, 무작위 비검출 감사, rare-tag macro 성능을 보고한다. 모든 태그를 합친 정확도 하나로 긴 꼬리 실패를 숨기지 않는다.
- leaf별 표본 부족이면 상위 가족 수준만 보고하거나 보류한다. 상위 가족 통과를 모든 leaf 통과로 펼치지 않는다.
- 공개 support 승격은 정의 고정 → 실제 구현 → 독립 실전 검증 → 미래 구간 재확인 순이다. 다음 상태를 구별한다: `specified`, `implemented_unvalidated`, `validated_for_declared_scope`, `unsupported`.
- 버전 변경으로 검출 빈도가 변하면 그것을 사용자 습관 변화로 해석하지 않는다. 동일 detector 버전으로 과거·현재를 재처리하거나 버전별 계열을 분리한다.

최종 coverage와 precision/recall의 수치 기준, 필요한 사용자·기회 수는 전체 계획의 표본 설계와 연동한다. 필요한 표본을 확보하지 못한 가족은 “모든 전술 지원”이라는 문구 뒤로 숨기지 않는다.
