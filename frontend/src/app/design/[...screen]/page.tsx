import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ChessClub } from "@/features/foresight-ui/ChessClub";
import { screens } from "@/features/foresight-ui/content.js";
import { uiText } from "@/features/foresight-ui/language.js";
import { screenForPath } from "@/features/foresight-ui/routes.js";

type ScreenPageProps = {
  params: Promise<{ screen: string[] }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

function resolveScreen(parts: string[]) {
  const screen = screenForPath("/" + parts.join("/"));
  if (!screen) notFound();
  return screen;
}

export async function generateMetadata({ params }: ScreenPageProps): Promise<Metadata> {
  const screen = resolveScreen((await params).screen);
  const titles: Record<string, string> = {
    index: "Screen index",
    study: "The analysis desk",
    report: "Report a concern",
    records: "Player records",
    board: "Board",
    "board-post": "Board post",
  };
  const title = titles[screen] ?? screens.find((entry) => entry[2] === screen)?.[1];
  return { title: title && uiText(title, "ko"), robots: { index: false, follow: false } };
}

export default async function ClubScreen({ params, searchParams }: ScreenPageProps) {
  const [path, query] = await Promise.all([params, searchParams]);
  const screen = resolveScreen(path.screen);
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    for (const entry of Array.isArray(value) ? value : [value]) {
      if (entry !== undefined) search.append(key, entry);
    }
  }

  return <ChessClub screen={screen} search={search.toString()} />;
}
