import Image from "next/image";
import styles from "./analysis.module.css";

type Name = "import" | "share" | "folder" | "bookmark" | "insert" | "first" | "previous" | "next" | "last"
  | "file" | "close" | "copy" | "search" | "cancel" | "analyse" | "question" | "pen" | "check";

export default function Glyph({ name }: { name: Name }) {
  const white = name === "analyse" || name === "question" || name === "check";
  const size = name === "pen" || name === "check" ? 15.5 : white ? 22 : 20;
  return <Image src={`/chess/lab/analysis/${name}.svg`} className={white ? undefined : styles.glyph} alt=""
    width={Math.round(size)} height={Math.round(size)} style={{ width: size, height: size }} unoptimized />;
}
