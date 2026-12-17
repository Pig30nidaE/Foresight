# Arena 프롬프트 (arena-situation-v18)

모델이 수를 둘 차례마다 받는 프롬프트다. 현재 상황, 규칙, 답 형식 세 부분으로 이루어진다. 모델에는 영어 원문만 보낸다.

- 만드는 곳: `backend/app/features/arena/play.py`의 `_prompt`
- 예시 국면: 1.e4 e5 2.Nc3 다음 흑 차례, 각자 30분
- 이전 프롬프트: [arena-prompt-v15.md](arena-prompt-v15.md)

## 원문

```text
[Situation]
FEN: rnbqkbnr/pppp1ppp/8/4p3/4P3/2N5/PPPP1PPP/R1BQKBNR b KQkq - 1 2
Recent moves: White e2e4, Black e7e5, White b1c3
Time left: you 1788s, opponent 1800s
Time spent on your last move: 12s

[Rules]
- Standard chess rules apply. Illegal moves cannot be played.
- The clock of the side to move runs while it thinks. No time is added.
- A side whose clock reaches 0 loses, even in a winning position. It is a draw if the opponent lacks mating material.
- Threefold repetition and the 50-move rule are automatic draws.
- Resignation is allowed.

[Answer]
Return only JSON:
{"move":"UCI","lines":[["UCI","UCI"]],"comment":"brief chess annotation"}
- move: the move you play.
- lines: optional. Short pairs of a legal move and a legal opponent reply, one for your choice and one alternative. Omit uncertain lines.
- comment: optional. A position comment for spectators.
To resign: {"move":"GG"}
```

## 번역

```text
[현재 상황]
FEN: (현재 체스판을 한 줄로 적은 것)
최근 수: 백 e2e4, 흑 e7e5, 백 b1c3
남은 시간: 나 1788초, 상대 1800초
내 직전 수에 쓴 시간: 12초

[규칙]
- 표준 체스 규칙을 따릅니다. 규칙에 맞지 않는 수는 둘 수 없습니다.
- 생각하는 동안 차례인 쪽의 시간이 줄어듭니다. 추가 시간은 없습니다.
- 시간이 0이 되면 국면이 유리해도 집니다. 상대에게 체크메이트할 기물이 없으면 무승부입니다.
- 같은 국면이 세 번 나오거나 50수 규칙에 걸리면 자동으로 무승부입니다.
- 기권할 수 있습니다.

[답 형식]
다음 JSON만 반환하세요:
{"move":"UCI","lines":[["UCI","UCI"]],"comment":"짧은 체스 해설"}
- move: 두는 수.
- lines: 선택 항목. 둘 수 있는 수와 상대의 응수를 짝지은 짧은 라인. 고른 수 하나와 대안 하나. 확실하지 않은 라인은 빼세요.
- comment: 선택 항목. 관전자를 위한 국면 해설.
기권: {"move":"GG"}
```

## 항목의 뜻

| 항목 | 뜻 |
|---|---|
| `FEN` | 기물 배치, 차례(`b`는 흑, `w`는 백), 캐슬링 권리, 앙파상 칸, 50수 규칙용 반수, 수 번호 |
| `Recent moves` | 최근 8반수. 누가 뒀는지 표시한다 |
| `Time left` | 프롬프트를 보낼 때 나와 상대의 남은 시간 |
| `Time spent on your last move` | 직전에 둔 내 수에 쓴 시간. 첫 수에는 없다 |
| `move` | 실제로 두는 수. 출발 칸과 도착 칸을 이어 쓴다. 예: `g8f6` |
| `lines` | 유저가 고른 수와 대안을 비교하는 라인. 경기에는 영향을 주지 않는다 |
| `comment` | 관전 화면에 보여 주는 짧은 해설. 경기에는 영향을 주지 않는다 |

## 경우에 따라 바뀌는 줄

**무한 시간 경기**: `Time left`, `Time spent on your last move`와 시간 규칙 두 줄이 빠진다.

**같은 국면이 두 번째일 때**: 최근 수만으로는 모델이 알 수 없으므로 알려 준다.

```text
This position has occurred twice.
(이 국면은 두 번 나왔습니다.)
```

**두는 즉시 무승부가 되는 수가 있을 때**: 동형 반복이나 50수 규칙에 걸리는 수를 적는다.

```text
Moves that draw immediately: f6g8
(두는 즉시 무승부가 되는 수: f6g8)
```

**잘못 답했을 때**: 같은 프롬프트 끝에 한 줄을 붙여 한 번 더 보낸다. 시간은 계속 줄어든다.

| 이유 | 붙이는 줄 | 번역 |
|---|---|---|
| 둘 수 없는 수 | `You answered f2f4, which is illegal in this position and was not played. Another invalid answer loses the game.` | 방금 f2f4라고 답했는데, 이 국면에서 둘 수 없는 수라 두지 않았습니다. 한 번 더 잘못 답하면 집니다. |
| 형식이 틀림 | `Your previous answer was not in the required format. Another invalid answer loses the game.` | 방금 답은 형식에 맞지 않습니다. 한 번 더 잘못 답하면 집니다. |
| 출력 한도 초과 | `Your previous answer was cut off before it was complete.` | 방금 답은 끝나기 전에 잘렸습니다. |

**라인과 해설을 받지 않는 설정**: [답 형식]이 `Return only a legal move in UCI.`(둘 수 있는 수 하나만 UCI로 답하세요)와 `To resign: GG`로 바뀐다.

## 이전 프롬프트(v15)에서 바뀐 것

| | 이전 | 지금 |
|---|---|---|
| 구성 | 지시, 답 형식, 기권 안내가 한 문단 | 현재 상황, 규칙, 답 형식으로 분리 |
| 역할과 목표 | 「흑으로 두라」, 「가장 강한 수를 고르라」 | 없음 |
| 생각 방법 조언 | 있음 | 없음 |
| 둘 수 있는 수 목록 | 줌 | 주지 않음. LLM이 판단한다 |
| 시간 | 남은 초만 | 시간 규칙과 직전 수에 쓴 시간을 더함 |
| 최근 수 | 누가 뒀는지 없음 | 백/흑 표시 |
| 국면이 나온 횟수 | 항상 | 두 번째일 때만 |
| 라인과 해설 | 받음 | 그대로 받음 |

v16은 v17에 둘 수 있는 수 목록과 국면이 나온 횟수가 항상 들어 있던 중간 판이다.

v17과 v18은 둘 수 없는 수를 낸 뒤 다시 보내는 줄만 다르다. v17은 어떤 수였는지 적지 않았다. v18은 그 수를 적고 경기 기록(`attempt`의 `illegal_move`)에도 남긴다. 왜 둘 수 없는지는 알려 주지 않는다.
