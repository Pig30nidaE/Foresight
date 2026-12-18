import { useState } from "react";
import { useSettings } from "@/shared/components/settings/SettingsContext";
import { moveLabel, removeMove, updateNote, type Analysis } from "./game";
import Dialog from "./Dialog";
import Glyph from "./Glyph";
import styles from "./dialog.module.css";

export default function EditMove({ game, onChange, onClose }: {
  game: Analysis;
  onChange: (game: Analysis) => void;
  onClose: () => void;
}) {
  const ko = useSettings().language === "ko";
  const node = game.line[game.ply];
  const [comment, setComment] = useState(node.comment);
  const [deleting, setDeleting] = useState(false);
  return <Dialog kind="edit" title={node.move ? moveLabel(node.move) : (ko ? "시작 국면" : "Starting position")} onClose={onClose}>
    <label className={styles.label}>{ko ? "주석" : "Annotation"}
      <textarea value={comment} onChange={e => setComment(e.target.value)} />
    </label>
    {deleting && <p role="alert" className={styles.error}>
      {ko ? "이 수와 이후의 모든 수순을 삭제할까요?" : "Delete this move and all its continuations?"}
    </p>}
    <div className={styles.actions}>
      {node.move && <button type="button" className={styles.text} onClick={() => deleting ? onChange(removeMove(game)) : setDeleting(true)}>
        {deleting ? (ko ? "삭제 확인" : "Confirm deletion") : (ko ? "이 수부터 삭제" : "Delete from here")}
      </button>}
      <button type="button" className={styles.save} onClick={() => onChange(updateNote(game, comment))}>
        <Glyph name="check" />{ko ? "적용" : "Apply"}
      </button>
    </div>
  </Dialog>;
}
