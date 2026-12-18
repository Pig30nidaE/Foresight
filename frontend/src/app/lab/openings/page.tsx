import Openings from "@/features/lab/openings/Openings";

export const metadata = { title: "Lab · Openings" };

export default async function OpeningsPage({ searchParams }: {
  searchParams: Promise<{ q?: string | string[]; eco?: string | string[] }>;
}) {
  const { q, eco } = await searchParams;
  const initial = (typeof q === "string" ? q : typeof eco === "string" ? eco : "").slice(0, 200);
  return <Openings key={initial} initial={initial} />;
}
