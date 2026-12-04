import type { ReactNode } from "react";

export function InterpolatedText({
  text,
  values,
}: {
  text: string;
  values: Record<string, ReactNode>;
}) {
  const pattern = /\{([A-Za-z0-9_]+)\}/g;
  const out: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    out.push(values[match[1]] ?? match[0]);
    last = match.index + match[0].length;
  }
  if (last < text.length) out.push(text.slice(last));

  return <>{out.map((part, index) => <span key={index}>{part}</span>)}</>;
}

export function TextWithLineBreaks({ text }: { text: string }) {
  const normalized = text.replaceAll("<br></br>", "\n").replaceAll("<br/>", "\n");
  const lines = normalized.split("\n");
  return (
    <>
      {lines.map((line, index) => (
        <span key={index}>
          {index > 0 && <br />}
          {line}
        </span>
      ))}
    </>
  );
}
