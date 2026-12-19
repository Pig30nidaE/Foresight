import { notFound } from "next/navigation";
import LessonReader from "@/features/lab/lessons/LessonReader";
import { lessons } from "@/features/lab/lessons/course";

export default async function LessonPage({ params }: { params: Promise<{ lesson: string }> }) {
  const { lesson } = await params;
  const id = Number(lesson);
  if (!lessons[id - 1] || String(id) !== lesson) notFound();
  return <LessonReader key={id} id={id} />;
}
