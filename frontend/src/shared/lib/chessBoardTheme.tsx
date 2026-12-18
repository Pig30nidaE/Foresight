import type { ChessboardOptions, PieceRenderObject } from "react-chessboard";

const pieces: PieceRenderObject = {};
for (const side of ["w", "b"]) {
  for (const type of "KQRBNP") {
    const id = side + type;
    const background = `center / contain no-repeat url(/chess/pieces/${id}.svg)`;
    pieces[id] = function ChessPiece({ svgStyle } = {}) {
      // The draggable wrapper has auto height, so the piece must size itself from its width.
      return <span aria-hidden="true" style={{ display: "block", width: "100%", aspectRatio: "1", background, ...svgStyle }} />;
    };
  }
}

export const chessBoardTheme = {
  pieces,
  lightSquareStyle: { backgroundColor: "var(--color-chess-light)" },
  darkSquareStyle: { backgroundColor: "var(--color-chess-dark)" },
  lightSquareNotationStyle: { color: "#7a582f", fontFamily: "var(--font-display)" },
  darkSquareNotationStyle: { color: "#1c1c17", fontFamily: "var(--font-display)" },
} satisfies ChessboardOptions;
