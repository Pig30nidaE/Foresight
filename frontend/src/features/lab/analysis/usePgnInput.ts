import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { MAX_PGN } from "./game";

export function usePgnInput(initial: string | (() => string), ko: boolean) {
  const [pgn, setPgn] = useState(initial);
  const [status, setStatus] = useState<"ready" | "reading" | "error" | "encoding">("ready");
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
      if (!(next.result instanceof ArrayBuffer)) {
        setStatus("error");
        return;
      }
      // Match FileReader's BOM handling, but never replace unreadable player
      // names or comments with U+FFFD and then save the corrupted text.
      const bytes = new Uint8Array(next.result);
      const encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le"
        : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "utf-8";
      let text: string;
      try {
        text = new TextDecoder(encoding, { fatal: true }).decode(bytes);
      } catch {
        setStatus("encoding");
        return;
      }
      if (text.length > MAX_PGN) {
        setStatus("error");
        return;
      }
      setPgn(text);
      setStatus("ready");
    };
    next.readAsArrayBuffer(file);
  }

  const fileError = status === "encoding"
    ? ko ? "문자를 읽을 수 없습니다. UTF-8로 저장한 뒤 다시 선택해 주세요." : "Unreadable text. Save the file as UTF-8 and choose it again."
    : status === "error" || pgn.length > MAX_PGN
      ? ko ? "파일을 읽을 수 없거나 20만 자를 초과합니다." : "Unreadable file or over 200,000 characters."
      : "";
  return { pgn, editPgn, chooseFile, reading: status === "reading", fileError };
}
