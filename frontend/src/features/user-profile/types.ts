import type { GameResult, Platform } from "@/shared/types";

export type ProfileCustomization = {
  title: "tactician" | "navigator" | "strategist" | "collector";
  background: "forest" | "orbit" | "maple";
  frame: "brass" | "moonlight" | "ruby";
  quill: "swan" | "lapis" | "phoenix";
  badges: ("knight" | "crown" | "rook" | "quill")[];
};

type ProfileItem = ProfileCustomization["badges"][number]
  | ProfileCustomization[Exclude<keyof ProfileCustomization, "badges">];

export const PROFILE_UNLOCKS = {
  tactician: 0, navigator: 1, strategist: 3, collector: 4,
  forest: 0, orbit: 1, maple: 3,
  brass: 0, moonlight: 1, ruby: 3,
  swan: 0, lapis: 1, phoenix: 3,
  knight: 0, crown: 1, rook: 3, quill: 4,
} as const satisfies Record<ProfileItem, number>;

export type BrilliantCard = {
  id: string;
  ply: number;
  move_number: number;
  color: "white" | "black";
  san: string;
  uci: string;
  fen_before: string;
  fen_after: string;
  opening: string | null;
  collected_at: string;
};

export type ReportDrill = {
  saved_game_id: string;
  game_id: string;
  played_at: string;
  opponent: string;
  color: "white" | "black";
  ply: number;
  move_number: number;
  san: string;
  tier: "mistake" | "miss" | "blunder";
  fen: string;
  solution: string[];
  missed_check: boolean;
};

export type AnalysisReport = {
  platform: Platform | null;
  days: number;
  time_control: string | null;
  rating: number | null;
  rating_change: number | null;
  games: number;
  wins: number;
  draws: number;
  losses: number;
  clock_buckets: { bucket: "30+" | "10-29" | "<10"; mistakes: number; moves: number }[];
  openings: { name: string; games: number; wins: number }[];
  mistakes: number;
  missed_checks: number;
  drills: ReportDrill[];
};

export type MeProfile = {
  id: string;
  public_id: string;
  role: string;
  email: string | null;
  display_name: string;
  signup_completed: boolean;
  profile_public: boolean;
  country_code: string | null;
  chesscom_username: string | null;
  lichess_username: string | null;
  collection_public: boolean;
  collection_count: number;
  customization: ProfileCustomization;
  avatar_url?: string | null;
  display_name_changed_at?: string | null;
  display_name_change_available_at?: string | null;
};

export type ProfilePostItem = {
  id: string;
  public_id: string;
  title: string;
  body_preview?: string;
  created_at: string;
  updated_at: string;
  thumbnail_image_url: string | null;
  thumbnail_fen: string | null;
  paper: { opening: string; ply: number | null } | null;
  fen_initial: string | null;
  pgn_text: string | null;
  board_category?: string | null;
};

export type ProfileCommentItem = {
  id: string;
  body: string;
  created_at: string;
  post_id: string;
  post_public_id: string;
  post_title: string;
  post_board_category?: string | null;
};

export type SavedAnalyzedGameItem = {
  id: string;
  game_id: string;
  label: string;
  depth: number;
  dashboard_href?: string | null;
  analyzed_at: string;
  platform: Platform | null;
  played_at: string | null;
  opponent: string | null;
  color: "white" | "black" | null;
  opening: string | null;
  time_control: string | null;
  result: GameResult | null;
  accuracy: number | null;
  has_pgn: boolean;
};

export type SavedAnalyzedGameDetail = SavedAnalyzedGameItem & {
  pgn: string | null;
  review_proof: string | null;
  opponent_accuracy: number | null;
  highlight_ply: number | null;
};

export type UserPublicProfile = {
  id: string;
  public_id: string;
  display_name: string;
  avatar_url: string | null;
  profile_public: boolean;
  activity_visible: boolean;
  customization: ProfileCustomization;
  collection_count: number | null;
  collection_public: boolean;
  posts: ProfilePostItem[];
  comments: ProfileCommentItem[];
  posts_total: number;
  comments_total: number;
};
