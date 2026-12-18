import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Pencil, Trash2 } from "lucide-react";
import { deleteMyStudy, renameMyStudy, studyForumHref, type Study } from "@/features/lab/analysis/studies";
import { useTranslation } from "@/shared/lib/i18n";
import { ErrorMessage, ProfileDialog, profileToken } from "./controls";
import ui from "./profile.module.css";

export default function StudyManager({ userId, study: initial, onClose }: { userId: string; study: Study; onClose: () => void }) {
  // A background list refresh must not advance the version under an open form.
  const [study] = useState(initial);
  const router = useRouter();
  const client = useQueryClient();
  const { t, language } = useTranslation();
  const ko = language === "ko";
  const [title, setTitle] = useState(study.title);
  const [publish, setPublish] = useState(false);
  const update = useMutation({
    mutationFn: async (action: "save" | "delete") => {
      const token = await profileToken();
      if (action === "delete") {
        await deleteMyStudy(token, study);
        return null;
      }
      return title.trim() === study.title ? study : renameMyStudy(token, study, title.trim());
    },
    onSettled: () => { void client.invalidateQueries({ queryKey: ["private-studies", userId] }); },
  });
  function apply(action: "save" | "delete") {
    update.mutate(action, { onSuccess: (saved) => {
      onClose();
      if (saved && publish) router.push(studyForumHref(saved));
    } });
  }
  const edit = ko ? "원고 편집" : "Edit study";
  const remove = ko ? "연구 삭제" : "Delete study";
  const submit = publish ? (ko ? "포럼 원고 열기" : "Prepare publication") : t("mypage.save");
  return (
    <ProfileDialog title={ko ? "연구 관리" : "Manage study"} onClose={onClose}>
      <form inert={update.isPending} aria-busy={update.isPending} onSubmit={(event) => { event.preventDefault(); apply("save"); }}>
        <label className="block text-sm font-medium text-chess-muted">
          {ko ? "연구 제목" : "Title"}
          <input className={`${ui.field} mt-2`} value={title} required maxLength={200} onChange={(event) => setTitle(event.target.value)} />
        </label>
        <label className="mt-4 flex min-h-12 items-center justify-between gap-4 border-b border-chess-border font-medium">
          {ko ? "공개 범위" : "Visibility"}
          <select className="py-2" value={publish ? "publish" : "private"} onChange={(event) => setPublish(event.target.value === "publish")}>
            <option value="private">{ko ? "비공개" : "Private"}</option>
            <option value="publish">{ko ? "포럼에 발행" : "Publish in forum"}</option>
          </select>
        </label>
        {publish && <p className="mt-3 text-sm text-chess-muted">{ko ? "편집기에서 발행하면 사본이 공개됩니다. 원본은 비공개로 유지됩니다." : "Publish a copy from the editor. Your original study stays private."}</p>}
        <ErrorMessage error={update.error} fallback={update.variables === "delete"
          ? ko ? "연구 삭제 여부를 확인하지 못했습니다." : "Could not confirm study deletion."
          : ko ? "연구 제목 변경 여부를 확인하지 못했습니다." : "Could not confirm the study title change."} />
        <footer className="mt-6 flex items-center gap-2">
          <Link href={`/lab/analysis?study=${encodeURIComponent(study.id)}`} className={ui.icon} aria-label={edit} title={edit}><Pencil size={18} /></Link>
          <button type="button" className={ui.icon} title={remove} aria-label={remove} disabled={update.isPending} onClick={() => {
            if (window.confirm(ko ? "이 연구를 삭제할까요?" : "Delete this study?")) apply("delete");
          }}><Trash2 size={18} /></button>
          <button className={`${ui.action} ml-auto px-3`} type="submit" aria-label={submit} title={submit} disabled={!title.trim() || update.isPending}>
            {publish && submit}<Check size={20} />
          </button>
        </footer>
      </form>
    </ProfileDialog>
  );
}
