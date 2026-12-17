# Arena 프롬프트 (arena-situation-v20)

모델이 수를 둘 차례마다 받는 프롬프트다. 현재 상황, 규칙, 답 형식 세 부분으로 이루어진다. 모델에는 영어 원문만 보낸다.

- 만드는 곳: `backend/app/features/arena/play.py`의 `_prompt`
- 예시 국면: 1.e4 e5 2.Nc3 다음 흑 차례, 각자 30분
- 이전 프롬프트: [arena-prompt-v19.md](arena-prompt-v19.md)

## 원문

```text
[Situation]
White pieces: Ke1, Qd1, Ra1, Rh1, Bc1, Bf1, Ng1, Nc3, pawns a2 b2 c2 d2 f2 g2 h2 e4
Black pieces: Ke8, Qd8, Ra8, Rh8, Bc8, Bf8, Nb8, Ng8, pawns e5 a7 b7 c7 d7 f7 g7 h7
To move: Black
Castling rights: White O-O and O-O-O, Black O-O and O-O-O
Half-moves since the last capture or pawn move: 1
Recent moves: White e4, Black e5, White Nc3
Time left: you 1788s, opponent 1800s
Time spent on your last move: 12s

[Rules]
- Standard chess rules apply. Illegal moves cannot be played.
- Moves are written in standard algebraic notation (SAN). If two pieces of the same kind can reach the square, say which, as in Nbd2 or R1e2.
- The clock of the side to move runs while it thinks. No time is added.
- A side whose clock reaches 0 loses, even in a winning position. It is a draw if the opponent lacks mating material.
- Threefold repetition and the 50-move rule are automatic draws.
- Resignation is allowed.

[Answer]
Return only JSON:
{"move":"SAN","lines":[["SAN","SAN"]],"comment":"brief chess annotation"}
- move: the move you play.
- lines: optional. Short pairs of a legal move and a legal opponent reply, one for your choice and one alternative. Omit uncertain lines.
- comment: optional. A position comment for spectators.
To resign: {"move":"GG"}
```

## 번역

```text
[현재 상황]
백 기물: Ke1, Qd1, Ra1, Rh1, Bc1, Bf1, Ng1, Nc3, 폰 a2 b2 c2 d2 f2 g2 h2 e4
흑 기물: Ke8, Qd8, Ra8, Rh8, Bc8, Bf8, Nb8, Ng8, 폰 e5 a7 b7 c7 d7 f7 g7 h7
둘 차례: 흑
캐슬링 권리: 백 O-O와 O-O-O, 흑 O-O와 O-O-O
마지막으로 기물을 잡거나 폰을 움직인 뒤의 반수: 1
최근 수: 백 e4, 흑 e5, 백 Nc3
남은 시간: 나 1788초, 상대 1800초
내 직전 수에 쓴 시간: 12초

[규칙]
- 표준 체스 규칙을 따릅니다. 규칙에 맞지 않는 수는 둘 수 없습니다.
- 수는 표준 기보 표기(SAN)로 적습니다. 같은 종류의 기물 둘이 그 칸에 갈 수 있으면 Nbd2나 R1e2처럼 어느 것인지 밝힙니다.
- 생각하는 동안 차례인 쪽의 시간이 줄어듭니다. 추가 시간은 없습니다.
- 시간이 0이 되면 국면이 유리해도 집니다. 상대에게 체크메이트할 기물이 없으면 무승부입니다.
- 같은 국면이 세 번 나오거나 50수 규칙에 걸리면 자동으로 무승부입니다.
- 기권할 수 있습니다.

[답 형식]
다음 JSON만 반환하세요:
{"move":"SAN","lines":[["SAN","SAN"]],"comment":"짧은 체스 해설"}
- move: 두는 수.
- lines: 선택 항목. 둘 수 있는 수와 상대의 응수를 짝지은 짧은 라인. 고른 수 하나와 대안 하나. 확실하지 않은 라인은 빼세요.
- comment: 선택 항목. 관전자를 위한 국면 해설.
기권: {"move":"GG"}
```

## 항목의 뜻

| 항목 | 뜻 |
|---|---|
| `White pieces`, `Black pieces` | 기물과 그 기물이 있는 칸. 킹, 퀸, 룩, 비숍, 나이트, 폰 순서 |
| `To move` | 둘 차례 |
| `Castling rights` | 남아 있는 캐슬링 권리. 지금 당장 둘 수 있다는 뜻은 아니다 |
| `Half-moves since …` | 50수 규칙을 세는 반수 |
| `Recent moves` | 최근 8반수. 누가 뒀는지 표시하고 SAN으로 적는다 |
| `Time left` | 프롬프트를 보낼 때 나와 상대의 남은 시간 |
| `Time spent on your last move` | 직전에 둔 내 수에 쓴 시간. 첫 수에는 없다 |
| `move` | 실제로 두는 수. 기물과 도착 칸을 SAN으로 쓴다. 예: `Nf6` |
| `lines` | 유저가 고른 수와 대안을 비교하는 라인. 경기에는 영향을 주지 않는다 |
| `comment` | 관전 화면에 보여 주는 짧은 해설. 경기에는 영향을 주지 않는다 |

## 경우에 따라 바뀌는 줄

**앙파상을 할 수 있을 때**: `En passant square: d6`(앙파상 칸: d6)이 `Castling rights` 다음에 들어간다.

**무한 시간 경기**: `Time left`, `Time spent on your last move`와 시간 규칙 두 줄이 빠진다.

**같은 국면이 두 번째일 때**: 최근 수만으로는 모델이 알 수 없으므로 알려 준다.

```text
This position has occurred twice.
(이 국면은 두 번 나왔습니다.)
```

**두는 즉시 무승부가 되는 수가 있을 때**: 동형 반복이나 50수 규칙에 걸리는 수를 적는다.

```text
Moves that draw immediately: Ng8
(두는 즉시 무승부가 되는 수: Ng8)
```

**잘못 답했을 때**: 같은 프롬프트 끝에 한 줄을 붙여 한 번 더 보낸다. 시간은 계속 줄어든다.

| 이유 | 붙이는 줄 | 번역 |
|---|---|---|
| 둘 수 없는 수 | `You answered f4, which is illegal in this position and was not played. Another invalid answer loses the game.` | 방금 f4라고 답했는데, 이 국면에서 둘 수 없는 수라 두지 않았습니다. 한 번 더 잘못 답하면 집니다. |
| 둘 이상이 갈 수 있음 | `You answered Nc3, which more than one of your pieces can play, so it was not played. Another invalid answer loses the game.` | 방금 Nc3이라고 답했는데, 그렇게 둘 수 있는 기물이 둘 이상이라 두지 않았습니다. 한 번 더 잘못 답하면 집니다. |
| 형식이 틀림 | `Your previous answer was not in the required format. Another invalid answer loses the game.` | 방금 답은 형식에 맞지 않습니다. 한 번 더 잘못 답하면 집니다. |
| 출력 한도 초과 | `Your previous answer was cut off before it was complete.` | 방금 답은 끝나기 전에 잘렸습니다. |

**라인과 해설을 받지 않는 설정**(`baseline`, `uci`, `mixed`): [답 형식]이 `Return only a legal move in UCI.`(둘 수 있는 수 하나만 UCI로 답하세요)와 `To resign: GG`로 바뀐다.

## 이전 프롬프트(v19)에서 바뀐 것

FEN 한 줄을 빼고 기물 목록으로 바꿨다. FEN에 들어 있던 차례, 캐슬링 권리, 앙파상, 50수 규칙용 반수는 따로 적는다. 수 번호만 빠졌다. 나머지는 v19와 같다.

- **이유:** 둘 수 없는 수가 계속 나와, FEN을 칸으로 풀어 읽는 단계를 없애 본다.
- 둘 수 있는 수 목록은 주지 않는다. 모델이 판단한다(주인 결정).
