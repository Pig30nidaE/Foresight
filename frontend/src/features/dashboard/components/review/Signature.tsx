import { useId } from "react";
import { useQuill } from "@/features/user-profile/useQuill";
import { usePrefersReducedMotion } from "@/shared/hooks/usePrefersReducedMotion";
import { useTranslation } from "@/shared/lib/i18n";
import { Icon } from "./ReviewElements";
import { penTrack, quillTilt } from "./signatureMotion";
import styles from "./signature.module.css";

const timing = {
  lift: { times: "0;0.5;1", progress: "0;0.57;1" },
  mark: { times: "0;1", progress: "0;1" },
  write: { times: "0;0.18;0.51;0.85;1", progress: "0;0.138;0.53;0.89;1" },
  finish: {
    times: "0;0.098;0.196;0.255;0.343;0.451;0.569;0.706;0.843;0.941;1",
    progress: "0;0.03;0.06;0.08;0.135;0.239;0.405;0.637;0.853;0.952;1",
  },
};

function InkMask({ id, finish = false }: { id: string; finish?: boolean }) {
  return (
    <mask id={id} maskUnits="userSpaceOnUse" x="0" y="0" width="456" height="148">
      {penTrack.map(({ start, duration, action, path }) => {
        if (action === "lift" || (action === "finish") !== finish) return null;
        const { times, progress } = timing[action];
        const values = progress.split(";").map((p) => `${p} 1`).join(";");
        return (
          <path key={start} d={path} pathLength="1" fill="none" stroke="white" strokeWidth={finish ? 11 : 15}
            strokeLinecap="round" strokeLinejoin="round" strokeDasharray="0 1" visibility="hidden">
            <set attributeName="visibility" to="visible" begin={`${start}ms`} fill="freeze" />
            <animate attributeName="stroke-dasharray" values={values} keyTimes={times} begin={`${start}ms`} dur={`${duration}ms`} fill="freeze" />
          </path>
        );
      })}
    </mask>
  );
}

function Ink() {
  const quill = useQuill();
  const reduced = usePrefersReducedMotion();
  const id = useId();
  return (
    <svg className={styles.ink} viewBox="0 0 456 148" role="img" aria-label="What Foresight!">
      <defs>
        <mask id={`${id}-lettering`} style={{ maskType: "alpha" }}>
          <image x="33.5" y="13.5" width="381.53" height="101" href="/chess/review/letter-mask.svg" />
        </mask>
        <mask id={`${id}-pressure`} style={{ maskType: "alpha" }}>
          <image x="46.549" y="72.888" width="374.433" height="54.511" href="/chess/review/flourish-mask.svg" />
        </mask>
        {!reduced && <><InkMask id={`${id}-write`} /><InkMask finish id={`${id}-finish`} /></>}
      </defs>
      <g mask={reduced ? undefined : `url(#${id}-write)`}>
        <text x="40.36" y="84" fontSize="60" fontWeight="700" textLength="367" lengthAdjust="spacingAndGlyphs"
          mask={`url(#${id}-lettering)`} fill="#060606">What Foresight<tspan dx="6">!</tspan></text>
      </g>
      <g mask={reduced ? undefined : `url(#${id}-finish)`}>
        <image href="/chess/review/flourish.svg" x="49.4" y="75.3" width="369.449" height="49.249" mask={`url(#${id}-pressure)`} />
      </g>
      {!reduced && (
        <g className={styles.pen}>
          {penTrack.map(({ start, duration, action, path }) => (
            <animateMotion key={start} path={path} begin={`${start}ms`} dur={`${duration}ms`} calcMode="linear" fill="freeze"
              keyPoints={timing[action].progress} keyTimes={timing[action].times} />
          ))}
          <image href={`/chess/review/${quill}.svg`} x="-2" y="-122.5" width="93.6" height="126">
            <animateTransform attributeName="transform" type="rotate" dur="4.9s" values={quillTilt.values} keyTimes={quillTilt.times} fill="freeze" />
          </image>
        </g>
      )}
    </svg>
  );
}

export default function Signature({ onDismiss, onShare }: { onDismiss: () => void; onShare: () => void }) {
  const { language, t } = useTranslation();
  return (
    <div className={styles.signature}>
      <div className={styles.paper} aria-hidden><div /></div>
      <Ink />
      <button type="button" className={styles.dismiss} onClick={onDismiss}><Icon name="close" />{t("ga.close")}</button>
      <button type="button" className={styles.share} onClick={onShare}><Icon name="share-light" />{language === "en" ? "Share" : "공유"}</button>
    </div>
  );
}
