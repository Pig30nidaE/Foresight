import type { AnalysisSSEEvent, AnalyzedMove, BothPlayersAnalysis, ReviewPhase } from "@/shared/types";
import type { QueueItem } from "./AnalysisQueueContext";

type Metadata = Extract<AnalysisSSEEvent, { type: "init" }>;

/** A fresh review has two passes. A server cache hit sends only the final pass. */
export class ReviewProgress {
  private init?: Metadata;
  private phase: ReviewPhase | null = null;
  private previewDone = false;
  private white: AnalyzedMove[] = [];
  private black: AnalyzedMove[] = [];

  accept(event: AnalysisSSEEvent, request: Pick<QueueItem, "gameId" | "depth">): Partial<QueueItem> | undefined {
    const init = this.init;
    switch (event?.type) {
      case "error":
        throw new Error(typeof event.message === "string" ? event.message : "Invalid review response");
      case "queued":
        if (init) throw new Error("Unexpected review queue event");
        return;
      case "init":
        if (init || event.depth !== request.depth || !Number.isInteger(event.total_moves) ||
            event.total_moves < 1 || event.total_moves > 600 || !Number.isInteger(event.preview_depth) ||
            event.preview_depth < 1 || typeof event.white_player !== "string" || typeof event.black_player !== "string") {
          throw new Error("Invalid review metadata");
        }
        this.init = event;
        return { totalMoves: event.total_moves };
      case "phase":
        if (!init || this.phase || !(event.phase === "preview" && !this.previewDone && event.depth === init.preview_depth ||
            event.phase === "refining" && event.depth === init.depth)) throw new Error("Invalid review phase");
        this.phase = event.phase;
        return { phase: event.phase, status: "analyzing", progress: 0 };
      case "move": {
        // The engine publishes in ply order even when workers finish out of order.
        const ply = this.white.length + this.black.length;
        const move = event.data;
        if (!init || !this.phase || ply >= init.total_moves || move?.halfmove !== ply ||
            (move.color !== "white" && move.color !== "black")) throw new Error("Invalid review move");
        this[move.color].push(move);
        return { progress: ply + 1 };
      }
      case "preview_complete":
      case "complete": {
        const final = event.type === "complete";
        if (!init || !this.phase || event.game_id !== request.gameId || this.phase !== (final ? "refining" : "preview") ||
            event.depth !== (final ? init.depth : init.preview_depth)) throw new Error("Invalid review phase");
        if (this.white.length + this.black.length !== init.total_moves || event.white?.total_moves !== this.white.length ||
            event.black?.total_moves !== this.black.length || event.white.username !== init.white_player ||
            event.black.username !== init.black_player) throw new Error("Incomplete game review");
        const result: BothPlayersAnalysis = {
          game_id: event.game_id, depth: event.depth, phase: this.phase, engine: event.engine,
          wdl_model: event.wdl_model, policy_version: event.policy_version, nodes_budget: event.nodes_budget,
          white_player: init.white_player, black_player: init.black_player,
          white_analysis: { ...event.white, analyzed_moves: this.white },
          black_analysis: { ...event.black, analyzed_moves: this.black }, opening: event.opening,
        };
        if (final) return { result, phase: this.phase, status: "complete", progress: init.total_moves, totalMoves: init.total_moves };
        // Keep the published preview immutable while the final pass arrives.
        this.white = [];
        this.black = [];
        this.phase = null;
        this.previewDone = true;
        return { result };
      }
      default:
        throw new Error("Invalid review event");
    }
  }
}
