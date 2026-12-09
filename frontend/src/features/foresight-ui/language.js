import korean from "./korean.json" with { type: "json" };

const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const decode = value => value.replace(/&(?:amp|lt|gt|quot|#39|#x27|nbsp);/g, entity =>
  ({"&amp;":"&","&lt;":"<","&gt;":">","&quot;":'"',"&#39;":"'","&#x27;":"'","&nbsp;":" "})[entity]);
const escape = value => value.replace(/[&<>"']/g, char => entities[char]);

export function uiText(value, locale) {
  if (locale !== "ko") return value;
  const text = decode(value).trim().replace(/\s+/g, " ");
  if (Object.hasOwn(korean, text)) return korean[text];
  const translate = word => uiText(word, locale);
  const nav = text.match(/^(.+) links$/);
  if (nav) return translate(nav[1]) + " 하위 메뉴";
  const topic = text.match(/^(Open discussion|Read): (.+)$/);
  if (topic) return (topic[1] === "Read" ? "읽기" : "토론 열기") + ": " + translate(topic[2]);
  const current = text.match(/^Position after (.+)$/);
  if (current) return current[1] + " 이후";
  const move = text.match(/^Move (\d+), (White|Black), (.+)$/);
  if (move) return move[1] + "수, " + translate(move[2]) + ", " + move[3];
  const percent = text.match(/^(\d+(?:\.\d+)?%) score$/);
  if (percent) return "승점 " + percent[1];
  const results = text.match(/^(\d+) (?:wins|W)[, ·]+(\d+) (?:draws|D)[, ·]+(?:and )?(\d+) (?:losses|L)$/);
  if (results) return results[1] + "승 · " + results[2] + "무 · " + results[3] + "패";
  const count = text.match(/^(\d+) of (\d+)$/);
  if (count) return count[2] + "개 중 " + count[1] + "개";
  const board = text.match(/^Chess position, (.*?)\. (.+)$/);
  if (board) {
    const position = board[1].startsWith("after ") ? board[1].slice(6) + " 이후" : translate(board[1]);
    const pieces = board[2].replace(/\b(white|black) (king|queen|bishop|knight|rook|pawn)\b/g,
      (_, side, piece) => (side === "white" ? "백" : "흑") + " " + translate(piece));
    return "체스 국면, " + position + ". " + pieces;
  }
  return value;
}

// Translate the text and accessible names in the app's authored HTML templates.
// IDs, form values, and dataset keys remain language-independent.
export function uiMarkup(markup, locale) {
  if (locale !== "ko") return markup;
  return markup.replace(/<!--[^]*?-->|<(?:[^"'<>]+|"[^"]*"|'[^']*')*>|[^<]+/g, token => {
    if (token.startsWith("<!--")) return token;
    if (token.startsWith("<")) {
      return token.replace(/\b(aria-label|placeholder|title|alt)="([^"]*)"/g, (attribute, key, value) => {
        const translated = uiText(value, locale);
        return translated === value ? attribute : `${key}="${escape(translated)}"`;
      });
    }
    const translated = uiText(token, locale);
    return translated === token ? token : token.replace(/\S(?:[^]*?\S)?(?=\s*$)/, () => escape(translated));
  });
}
