# Arena 질문 번역 (arena-adaptive-v15)

모델이 수를 고를 때마다 받는 질문의 원문과 한국어 번역이다. 모델에는 영어 원문만 보낸다.

- 만드는 곳: `backend/app/features/arena/play.py`의 `_prompt`
- 이번 리그가 쓴 방식: `visual`
- 예시 국면: 1.e4 e5 2.Nc3 다음 흑 차례

## 처음 묻는 질문

### 원문

```text
Play chess as black. Choose the strongest listed move. Trust the supplied position and legal moves. Use familiar patterns for routine decisions. Focus on immediate threats and tactics; calculate deeper when needed. Avoid revisiting settled lines. Once confident, play your move. Return only JSON: {"move":"UCI","lines":[["UCI","UCI"]],"comment":"brief chess annotation"}. For spectators, optionally include a position comment and legal variations in UCI: a listed move followed by a legal opponent reply. Prefer short pairs, one for your choice and one alternative. Omit uncertain lines. If you judge your winning chances negligible, you may resign even without forced mate. Play for a draw if realistic. To resign return {"move":"GG"}.
FEN: rnbqkbnr/pppp1ppp/8/4p3/4P3/2N5/PPPP1PPP/R1BQKBNR b KQkq - 1 2
Last 8 ply: e2e4 e7e5 b1c3
Occurrences: 1. Seconds (you/opp): 1800/1800
Legal: g8e7 g8h6 g8f6 f8e7 f8d6 f8c5 f8b4 f8a3 e8e7 d8e7 d8f6 d8g5 d8h4 b8c6 b8a6 h7h6 g7g6 f7f6 d7d6 c7c6 b7b6 a7a6 h7h5 g7g5 f7f5 d7d5 c7c5 b7b5 a7a5
```

### 번역

```text
흑으로 체스를 두세요. 목록에 있는 수 중 가장 강한 수를 고르세요. 제공된 국면과 둘 수 있는 수를 믿으세요. 평범한 결정에는 익숙한 패턴을 활용하세요. 당장의 위협과 전술에 집중하고, 필요할 때 더 깊이 계산하세요. 이미 결론 난 수순을 다시 검토하지 마세요. 확신이 서면 수를 두세요. 다음 JSON만 반환하세요: {"move":"UCI","lines":[["UCI","UCI"]],"comment":"짧은 체스 해설"}. 관전자를 위해 국면 해설과 UCI로 적은 둘 수 있는 수순을 선택적으로 넣어도 됩니다. 수순은 목록에 있는 수 하나와 그에 대한 상대의 둘 수 있는 응수로 이루어집니다. 고른 수와 대안 하나를 각각 짧은 쌍으로 적는 편이 좋습니다. 확실하지 않은 수순은 빼세요. 이길 가능성이 거의 없다고 판단하면 강제 체크메이트가 없어도 기권할 수 있습니다. 현실적으로 가능하면 무승부를 노리세요. 기권하려면 {"move":"GG"}를 반환하세요.
FEN: (현재 국면)
최근 8반수: e2e4 e7e5 b1c3
나온 횟수: 1. 남은 초(나/상대): 1800/1800
둘 수 있는 수: g8e7 g8h6 g8f6 …
```

`UCI`는 출발 칸과 도착 칸을 이어 쓰는 표기다. 예: `g8f6`.

### 항목의 뜻

| 원문 | 뜻 |
|---|---|
| `FEN` | 기물 배치, 차례, 캐슬링 권리 등을 담은 현재 국면 |
| `Last 8 ply` | 양쪽이 둔 최근 8반수. 누가 뒀는지는 표시하지 않는다 |
| `Occurrences` | 이 국면이 지금까지 나온 횟수. 1 또는 2 |
| `Seconds (you/opp)` | 질문을 보낼 때 나와 상대의 남은 시간(초). 시간제 경기에만 넣는다 |
| `Legal` | 지금 둘 수 있는 모든 수. 강한 순서가 아니다 |

### 무승부가 되는 수가 있을 때

`Legal` 바로 위에 한 줄이 더 붙는다.

```text
Immediate draw (repetition or 50-move rule): g8f6
```

```text
두는 즉시 무승부가 되는 수(동형 반복 또는 50수 규칙): g8f6
```

## 다시 묻는 질문

답의 형식이 틀렸거나, 둘 수 없는 수를 답했거나, 출력 한도를 넘었을 때 한 번 더 묻는다. 최근 수, 나온 횟수, 남은 시간은 빠진다.

### 원문

```text
Chess retry as black. Choose one legal move. Return only JSON: … (답 형식과 기권 안내는 처음 질문과 같음)
FEN: …
Legal: …
```

### 번역

```text
흑으로 다시 답하세요. 둘 수 있는 수 하나를 고르세요. 다음 JSON만 반환하세요: …
FEN: …
둘 수 있는 수: …
```

## 다른 방식에서 달라지는 문장

| 쓰는 때 | 원문 | 번역 |
|---|---|---|
| `baseline` 방식의 지시 | `All moves are legal. Check threats briefly.` | 모든 수는 둘 수 있는 수입니다. 위협을 짧게 확인하세요. |
| `visual`이 아닌 방식의 수순 안내 | `Prefer one short pair.` | 짧은 쌍 하나를 적는 편이 좋습니다. |
| 수만 답하는 형식 | `Reply with only the UCI move.` | UCI 수만 답하세요. |
| 수만 답하는 형식으로 다시 물을 때 | `Return only its UCI notation.` | 그 수의 UCI 표기만 반환하세요. |
| 수만 답하는 형식의 기권 | `To resign return GG.` | 기권하려면 GG를 반환하세요. |

수만 답하는 형식은 `visual`이 아니고, 두 모델 모두 제공자가 `anthropic`이나 `baze`가 아닐 때 쓴다.

## 질문에 없는 것

- 남은 시간이 0이 되면 진다는 설명
- 생각하는 동안 시간이 줄고, 추가 시간이 없다는 설명
- 최근 수를 백과 흑 중 누가 뒀는지
