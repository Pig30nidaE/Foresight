import type { Move } from "chess.js";
import { notation, readLine, text, trap, type Copy } from "../practice";

export type Step = { name: Copy; note: Copy; goal: Copy; line: Move[]; last?: Move };
export type Lesson = { title: Copy; minutes: number; steps: Step[] };

function step(position: string | Move, solution: string, name: Copy, note: Copy, goal: Copy): Step {
  const last = typeof position === "string" ? undefined : position;
  const line = readLine(typeof position === "string" ? position : position.after, solution);
  if (!line) throw new Error(`Invalid exercise: ${name.en}`);
  return { name, note, goal, line, last };
}

const knights = "3r2k1/pppr2pp/8/2N5/8/5N2/PPP2PPP/6K1 w - - 0 1";
const defender = "2r5/5pkp/4b3/6N1/8/8/5PPP/2R3K1 w - - 0 1";
const remove = readLine(defender, "g5e6 f7e6")!;
const backRank = "4r1k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 1";
const escape = readLine(backRank, "h2h3 e8e1")!;
const overload = "4r1k1/5ppp/8/8/4q3/8/5PPP/R3R1K1 w - - 0 1";
const decoy = readLine(overload, "e1e4 e8e4")!;

export const lessons: Lesson[] = [
  {
    title: text("체크에 대응하는 세 가지 방법", "Three ways out of check"), minutes: 3,
    steps: [
      step("6k1/p5pp/8/8/8/8/P3rPPP/4K3 w - - 0 1", "e1e2",
        text("공격한 기물 잡기", "Take the attacker"),
        text("흑 룩이 바로 앞에서 체크를 걸었습니다. e2를 지키는 흑 기물이 없으니 킹이 룩을 잡아도 안전합니다.", "A rook is checking from one square away. No black piece guards e2, so your king can take it safely."),
        text("킹으로 체크를 건 룩을 잡아 보세요.", "Capture the checking rook with your king.")),
      step("4r1k1/p5pp/8/8/8/8/P4PPP/R3KB2 w - - 0 1", "f1e2",
        text("체크 가로막기", "Block the line"),
        text("룩과 킹 사이에 빈칸이 있습니다. 킹을 움직이지 않고 다른 기물을 사이에 놓아도 체크가 풀립니다.", "The rook checks from a distance. Putting a piece between the rook and the king also stops a check."),
        text("f1 비숍으로 e파일을 막아 보세요.", "Use the bishop on f1 to block the e-file.")),
      step("6k1/p5pp/8/8/8/5n2/P2P2PP/R1B1K3 w - - 0 1", "e1d1",
        text("안전한 칸으로 피하기", "Find a safe square"),
        text("나이트는 기물을 뛰어넘으므로 체크를 막을 수 없습니다. 나이트를 잡지 못한다면 킹이 피해야 합니다.", "A knight jumps over other pieces, so you can’t block its check. If you can’t capture it, move the king."),
        text("킹을 같은 랭크에서 퀸이 있던 칸으로 옮기세요.", "Move along the first rank to the queen’s starting square.")),
    ],
  },
  {
    title: text("기물을 두 번 공격하기", "Attack a target twice"), minutes: 4,
    steps: [
      step(notation("1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6").at(-1)!, "f3g5",
        text("약한 f7 찾기", "Find the weak point"),
        text("c4 비숍이 이미 f7을 겨눕니다. 흑 킹만 지키는 이 칸에 한 번 더 압력을 가할 수 있습니다.", "The bishop on c4 eyes f7. Only the king defends it, so bring a second attacker."),
        text("f3 나이트로 f7을 위협하세요.", "Bring the f3 knight closer to attack f7.")),
      step(notation("1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5").at(-1)!, "d2d4",
        text("폰으로 힘 보태기", "Add a pawn attack"),
        text("나이트가 노리는 e5 폰은 한 번 보호받고 있습니다. 중앙 폰 하나를 전진시켜 공격 횟수를 늘려 보세요.", "The e5 pawn is defended once and attacked once. A central pawn can join the attack."),
        text("e5 폰과 c5 비숍을 동시에 공격하세요.", "Attack the e5 pawn and c5 bishop in one move.")),
      step(knights, "f3e5",
        text("나이트 두 개 연결하기", "Coordinate the knights"),
        text("c5 나이트가 d7 룩을 노립니다. 바로 잡으면 d8 룩이 되잡으므로 먼저 공격을 한 번 더 준비하세요.", "The c5 knight attacks d7, but the rook on d8 can recapture. Arrange a second attack first."),
        text("f3 나이트를 중앙에 놓아 d7을 노리세요.", "Centralize the f3 knight to attack d7.")),
      step(readLine(knights, "f3e5 h7h6")![1], "c5d7 d8d7 e5d7",
        text("공격과 수비 세기", "Count the exchanges"),
        text("흑이 h폰을 움직였습니다. d7을 두 번 공격하고 한 번만 수비하므로 두 룩을 모두 잡을 수 있습니다.", "Black has pushed the h-pawn. With two attackers and just one defender, you can take both rooks."),
        text("먼저 c5 나이트로 룩을 잡으세요.", "Capture with the c5 knight first.")),
    ],
  },
  {
    title: text("기물의 가치와 체크", "Material and check"), minutes: 3,
    steps: [
      step(trap[7], "f3e5", text("상대 핀 읽기", "Read a relative pin"),
        text("f3 나이트 뒤에 놓인 기물은 킹이 아니라 퀸입니다. 나이트가 움직여도 반칙이 아닙니다.", "The piece behind the f3 knight is the queen, not the king. Moving the knight is legal."),
        text("나이트를 옮기면 어떤 체크가 생길까요?", "What check can the knight unlock by taking on e5?")),
      step(trap[8], "g4d1", text("퀸을 내주는 이유", "Why offer the queen?"),
        text("f3 나이트가 e5로 뛰면서 c4 비숍과 함께 f7을 노립니다. 흑이 퀸을 잡으면 백에게 강제 수가 생깁니다.", "The knight on e5 and bishop on c4 both target f7. Taking the queen gives White a forcing line."),
        text("5...dxe5로 나이트를 먼저 잡으면 메이트가 없습니다. 퀸을 잡으면 어떻게 될까요?", "5...dxe5 avoids mate. Try taking the queen instead.")),
      step(trap[9], "c4f7 e8e7 c3d5", text("강제 수 찾기", "Find a forcing move"),
        text("퀸이 사라졌습니다. 이제 킹을 e7로 끌어낸 뒤 두 번째 나이트를 불러올 차례입니다.", "The queen is gone. Draw the king out to e7, then bring the other knight into play."),
        text("기물을 되잡기 전에 체크부터 계산하세요.", "Calculate checks before recapturing.")),
    ],
  },
  {
    title: text("백랭크를 지키는 폰", "Pawns and the back rank"), minutes: 5,
    steps: [
      step(backRank, "h2h3", text("숨통 틔우기", "Make room"),
        text("세 폰이 킹을 지키지만 퇴로도 막고 있습니다. 흑 룩이 첫 랭크에 들어오기 전에 탈출구를 준비하세요.", "The three pawns shield your king but also trap it. Make an escape square before the rook enters the first rank."),
        text("h폰을 한 칸 움직이세요.", "Push the h-pawn one square.")),
      step(escape[1], "g1h2", text("탈출구 사용하기", "Use the escape square"),
        text("흑 룩이 첫 랭크를 장악했지만 조금 전 비워 둔 칸은 공격하지 못합니다.", "The rook covers the first rank, but not the square you just cleared."),
        text("체크를 피해 두 번째 랭크로 가세요.", "Escape the check on the second rank.")),
      step("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "a1a8", text("상대의 퇴로 확인하기", "Check the exits"),
        text("이번에는 흑 킹의 퇴로가 모두 막혔습니다. 흑이 폰을 전진시키기 전에 끝내세요.", "Now the black king has no escape. Finish before a pawn move creates one."),
        text("룩으로 한 수 만에 체크메이트하세요.", "Deliver mate in one with the rook.")),
      step("4r1k1/5ppp/8/8/8/8/R4PPP/R5K1 w - - 0 1", "a2a8 e8a8 a1a8", text("룩 두 개 쌓기", "Double the rooks"),
        text("흑 룩이 마지막 랭크를 방어합니다. 같은 파일에 있는 두 룩으로 연속해서 체크할 수 있습니다.", "A black rook guards the last rank. With two rooks on the same file, you can give two checks in a row."),
        text("앞의 룩부터 움직여 두 수 안에 메이트하세요.", "Lead with the front rook and mate in two.")),
    ],
  },
  {
    title: text("비숍의 대각선을 여는 법", "Open a bishop’s diagonal"), minutes: 4,
    steps: [
      step("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", "d2d4", text("가로막은 폰 찾기", "Locate the blocker"),
        text("기본 배치에서 c1 비숍은 폰 두 개에 막혀 있습니다. 중앙을 차지하며 비숍도 꺼낼 수 있습니다.", "Two pawns block the bishop on c1. One move can prepare its development and take space in the center."),
        text("d폰을 두 칸 전진시키세요.", "Advance the d-pawn two squares.")),
      step(notation("1. d4 d5")[1], "c1f4", text("열린 길로 전개하기", "Develop the bishop"),
        text("d2가 비면서 c1에서 h6으로 향하는 길이 열렸습니다. e폰을 움직이기 전에 이 길을 사용하세요.", "The d2 square is clear. Use the c1–h6 diagonal before your e-pawn blocks it again."),
        text("비숍을 f4로 옮겨 c7을 겨누세요.", "Develop to f4, aiming at c7.")),
      step("7k/pp3p1p/8/8/3P4/8/1B3PPP/6K1 w - - 0 1", "d4d5", text("발견 체크 만들기", "Uncover a check"),
        text("비숍과 흑 킹 사이에는 백 폰 하나뿐입니다. 비숍을 움직이지 않고도 체크할 수 있습니다.", "Only a white pawn stands between the bishop and the black king. You can give check without moving the bishop."),
        text("대각선을 비우는 폰을 찾으세요.", "Find the pawn move that opens the diagonal.")),
    ],
  },
  {
    title: text("수비수가 하나뿐일 때", "When there’s one defender"), minutes: 6,
    steps: [
      step(defender, "g5e6", text("유일한 수비수 찾기", "Find the lone defender"),
        text("c8 룩을 백 룩이 공격하고 흑 비숍만 지킵니다. 나이트로 비숍을 잡으면 동시에 체크가 됩니다.", "Your rook attacks c8. A single bishop guards it. The knight can remove that bishop with check."),
        text("나이트로 수비수를 제거하세요.", "Eliminate the defender with your knight.")),
      step(remove[0], "f7e6", text("강제 수에 대응하기", "Answer the check"),
        text("체크를 받은 흑은 룩을 먼저 움직일 수 없습니다. 나이트를 잡아도 비숍의 수비를 대신할 수는 없습니다.", "Black is in check and cannot move the rook first. Capturing the knight won’t restore the bishop’s protection."),
        text("흑의 f폰으로 나이트를 잡아 보세요.", "Recapture the knight with Black’s f-pawn.")),
      step(remove[1], "c1c8", text("남겨진 기물 잡기", "Take the unprotected piece"),
        text("흑 폰은 대각선 한 칸만 공격합니다. c8까지 닿던 비숍의 힘이 사라졌습니다.", "A pawn attacks only one square diagonally. It cannot reach c8 the way the bishop did."),
        text("c파일을 따라가 룩을 잡으세요.", "Capture the rook along the c-file.")),
      step(overload, "e1e4 e8e4", text("수비 과부하", "Overload the rook"),
        text("e8 룩이 퀸과 킹을 모두 지킵니다. 퀸을 잡아 룩을 마지막 랭크에서 유인해 보세요.", "The e8 rook protects both queen and king. Taking the queen can draw the rook off the back rank."),
        text("e파일의 룩으로 퀸을 잡으세요.", "Take the queen with the e-rook.")),
      step(decoy[1], "a1a8", text("떠난 자리를 이용하기", "Use the vacant square"),
        text("흑 룩은 이제 e4에 있습니다. 흑 킹 앞의 폰이 움직이기 전에 빈 백랭크를 이용하세요.", "Black’s rook has moved to e4. Use the vacant back rank before Black’s king gets an escape square."),
        text("백의 마지막 룩으로 메이트하세요.", "Checkmate with White’s remaining rook.")),
    ],
  },
];
