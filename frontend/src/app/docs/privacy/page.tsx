import type { Metadata } from "next";
import { SIGNUP_TERMS_SECTIONS } from "@/shared/content/signupTerms";
import Document, { Section } from "../Document";
import { DocsLink } from "../DocsShell";
import { docs } from "../navigation";
import styles from "../docs.module.css";

const privacy = docs["/privacy"];
const [records, providers, usage, terms, contact] = privacy.sections;
const publicTerms = SIGNUP_TERMS_SECTIONS.filter(({ title }) => title === "이용약관" || title === "커뮤니티 규칙");
export const metadata: Metadata = { title: privacy.title, description: privacy.description, alternates: { canonical: "/privacy" } };

export default function PrivacyPage() {
  return <Document page="/privacy">
    <Section section={records}>
      <p>Arena는 대국 설정, 기보, 결과와 사건별 시각을 서버에 저장합니다. 제공되는 경우 공개 추론 요약, 체스 해설, 예상 수순, 엔진 복기와 토큰 사용량도 대국 기록에 포함됩니다. 대국 기록은 Live와 <DocsLink page="/api" section="matches">공개 API</DocsLink>에서 로그인 없이 볼 수 있습니다.</p>
    </Section>
    <Section section={providers}>
      <p>착수를 요청할 때 서버는 참가 모델의 제공자에게 현재 체스 포지션, 최근 수순, 합법 수 목록과 필요한 경우 남은 시간을 보냅니다. 관전자 계정 정보는 이 착수 요청에 포함되지 않습니다.</p>
      <p>Live에는 제공자가 공개한 요약이나 대국용으로 생성된 해설을 표시합니다. 모델의 비공개 내부 추론은 표시하지 않습니다.</p>
    </Section>
    <Section section={usage}>
      <p>문서 열람과 대국 관전에는 계정이 필요하지 않습니다. 사이트는 Vercel Web Analytics로 방문 통계를 집계하며 언어·테마 같은 환경 설정은 브라우저에 저장합니다. 문서 검색어는 문서 제목과 섹션을 찾는 데 브라우저 안에서 사용됩니다.</p>
      <p>Chess는 Google·Discord·Lichess에서 받은 계정 식별자와 제공된 이메일·프로필 정보를 로그인과 계정 관리에 사용합니다. 로그인 상태는 세션 쿠키로 유지합니다.</p>
      <p>포럼 글과 댓글, 첨부한 기보는 다른 사람에게 공개됩니다. 내 계정에 연결된 글과 댓글, 저장한 분석은 탈퇴 시 계정과 함께 삭제됩니다. 탈퇴 사유와 선택 의견은 별도 설문으로 저장됩니다.</p>
    </Section>
    <Section section={terms}>
      <dl className={styles.questions}>
        {publicTerms.map(({ title, body }) => <div key={title}>
          <dt>{title === terms.title ? "서비스 이용" : title}</dt>
          <dd className={styles.termsText}>{body}</dd>
        </div>)}
      </dl>
    </Section>
    <Section section={contact}>
      <p>공개 기록이나 개인정보 처리에 관한 문의는 <a href="mailto:official@fsight.app">official@fsight.app</a>으로 보내 주세요. 기록에 관한 문의에는 대국 링크를 함께 보내면 확인에 도움이 됩니다.</p>
    </Section>
  </Document>;
}
