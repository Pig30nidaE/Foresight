const terms = {
  id: "service",
  title: "이용약관",
  body: `서비스 이용 시 다음 사항을 준수해 주세요.
• 계정은 본인만 사용합니다.
• 타인을 비방·협박·차별하는 행위, 불법 콘텐츠 게시, 시스템 부정 이용을 금지합니다.
• 운영 정책 및 관련 법령을 위반할 경우 이용이 제한될 수 있습니다.`,
};

const privacy = {
  id: "processing",
  title: "개인정보 처리",
  body: `로그인에 사용된 이메일·프로필 정보는 계정 식별, 서비스 제공, 보안·부정 이용 방지 목적으로 처리됩니다.
필요한 범위에서 제3자(OAuth 제공자, 호스팅·이메일 발송 등)에게 위탁·연동될 수 있습니다.`,
};

const collection = {
  id: "collection",
  title: "체스 계정 등록과 컬렉션 공개",
  body: `Chess.com·Lichess 사용자 이름을 등록하면 해당 계정의 대국을 구분해 개인 분석 리포트와 What Foresight! 카드 컬렉션을 만듭니다.
등록한 사용자 이름과 개인 분석 리포트는 공개 프로필에 표시되지 않습니다. 카드와 수집 개수는 기본적으로 비공개이며, 프로필과 컬렉션을 모두 공개로 설정한 경우에만 다른 사람이 볼 수 있습니다.`,
};

const community = {
  id: "community",
  title: "커뮤니티 규칙",
  body: `포럼·게시판에서는 예의를 지키고, 주제에 맞는 글을 올려 주세요.
스팸, 광고 목적의 반복 게시, 저작권을 침해하는 내용은 삭제될 수 있습니다.`,
};

export const SIGNUP_TERMS_SECTIONS = [terms, privacy, collection, community];
export const TERMS_SECTIONS = [{ ...terms, title: "서비스 이용" }, community];

export const SITE_USAGE_PARAGRAPHS = [
  "문서 열람과 대국 관전에는 계정이 필요하지 않습니다. 사이트는 Vercel Web Analytics로 방문 통계를 집계하며 언어·테마 같은 환경 설정은 브라우저에 저장합니다. 문서 검색어는 문서 제목과 섹션을 찾는 데 브라우저 안에서 사용됩니다.",
  "Chess는 Google·Discord·Lichess에서 받은 계정 식별자와 제공된 이메일·프로필 정보를 로그인과 계정 관리에 사용합니다. 로그인 상태는 세션 쿠키로 유지합니다.",
  "포럼 글과 댓글, 첨부한 기보는 다른 사람에게 공개됩니다. 내 계정에 연결된 글과 댓글, 저장한 분석은 탈퇴 시 계정과 함께 삭제됩니다. 탈퇴 사유와 선택 의견은 별도 설문으로 저장됩니다.",
];

export const PRIVACY_SECTIONS = [
  privacy,
  { id: "site-usage", title: "방문과 계정", body: SITE_USAGE_PARAGRAPHS.join("\n") },
  collection,
];
