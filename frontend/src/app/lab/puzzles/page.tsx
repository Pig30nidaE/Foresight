import { Suspense } from "react";
import Puzzles from "@/features/lab/puzzles/Puzzles";

export const metadata = { title: "Puzzles · Lab" };

export default function PuzzlePage() {
  return <Suspense><Puzzles /></Suspense>;
}
