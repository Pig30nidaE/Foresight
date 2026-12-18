import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { MAX_PGN } from "./game";

export function usePgnInput(initial: string | (() => string), ko: boolean) {
  const [pgn, setPgn] = useState(initial);
  const [status, setStatus] = useState<"ready" | "reading" | "error">("ready");
  const reader = useRef<FileReader | null>(null);
  useEffect(() => () => reader.current?.abort(), []);

  function editPgn(value: string) {
    reader.current?.abort();
    reader.current = null;
    setPgn(value);
    setStatus("ready");
  }

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    input.value = ""; // Permit selecting the same file again after an error or a manual edit.
    if (!file) return;
    reader.current?.abort();
    if (file.size > MAX_PGN * 4) {
      reader.current = null;
      setStatus("error");
      return;
    }
    const next = new FileReader();
    reader.current = next;
    setStatus("reading");
    next.onerror = next.onload = () => {
      reader.current = null;
      if (typeof next.result !== "string" || next.result.length > MAX_PGN) {
        setStatus("error");
        return;
      }
      setPgn(next.result);
      setStatus("ready");
    };
    next.readAsText(file);
  }

  const fileError = status === "error" || pgn.length > MAX_PGN
    ? ko ? "파일을 읽을 수 없거나 20만 자를 초과합니다." : "Unreadable file or over 200,000 characters."
    : "";
  return { pgn, editPgn, chooseFile, reading: status === "reading", fileError };
}
