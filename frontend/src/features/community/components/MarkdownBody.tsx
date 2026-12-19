"use client";

import { useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeRaw from "rehype-raw";
import DOMPurify from "isomorphic-dompurify";
import styles from "./forum-paper.module.css";

const ALLOWED_TAGS = [
  "p", "br", "strong", "em", "del", "s", "u",
  "h1", "h2", "h3", "h4", "h5", "h6",
  "ul", "ol", "li",
  "blockquote", "pre", "code",
  "a", "img",
  "table", "thead", "tbody", "tr", "th", "td",
  "hr", "sup", "sub", "details", "summary",
];

const ALLOWED_ATTR = [
  "href", "src", "alt", "title", "width", "height",
];

function safeMarkdownUrl(
  raw: unknown,
  options: { allowHash?: boolean; allowMailto?: boolean } = {},
): string | null {
  const { allowHash = true, allowMailto = true } = options;
  if (typeof raw !== "string") return null;
  const value = raw.trim();
  if (!value) return null;
  if (allowHash && value.startsWith("#")) return value;
  if (value.startsWith("/")) return value;
  try {
    const url = new URL(value);
    if (
      url.protocol === "http:" ||
      url.protocol === "https:" ||
      (allowMailto && url.protocol === "mailto:")
    ) {
      return value;
    }
  } catch {
    return null;
  }
  return null;
}

const paperParagraph: Components["p"] = ({ node, children }) => {
  const image = node?.children.length === 1 ? node.children[0] : null;
  if (image?.type !== "element" || image.tagName !== "img") return <p>{children}</p>;
  const { src, title, alt } = image.properties;
  if (!safeMarkdownUrl(src, { allowHash: false, allowMailto: false })) return null;
  const caption = typeof title === "string" && title.trim() ? title : alt;
  return (
    <figure>
      {children}
      {typeof caption === "string" && caption.trim() && <figcaption aria-hidden={title !== caption || undefined}>{caption}</figcaption>}
    </figure>
  );
};

type Props = {
  children: string;
  className?: string;
  paper?: boolean;
};

export default function MarkdownBody({ children, className, paper = false }: Props) {
  const sanitized = useMemo(
    () =>
      DOMPurify.sanitize(children, {
        ALLOWED_TAGS,
        ALLOWED_ATTR,
        ALLOW_DATA_ATTR: false,
      }),
    [children],
  );

  return (
    <div className={`markdown-body ${paper ? styles.prose : ""} ${className ?? ""}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeRaw]}
        components={{
          ...(paper && { p: paperParagraph }),
          img: ({ src: rawSrc, alt, title }) => {
            const src = safeMarkdownUrl(rawSrc, { allowHash: false, allowMailto: false });
            if (!src) return null;
            return (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={src}
                referrerPolicy="no-referrer"
                loading="lazy"
                className="my-2 max-w-full rounded-lg border border-chess-border/30"
                style={{ maxHeight: "600px", objectFit: "contain" }}
                alt={typeof alt === "string" ? alt : ""}
                title={typeof title === "string" ? title : undefined}
              />
            );
          },
          a: ({ children: linkChildren, href: rawHref, id }) => {
            const href = safeMarkdownUrl(rawHref);
            if (!href) return <span>{linkChildren}</span>;
            return (
              <a
                href={href}
                id={id?.startsWith("user-content-fnref-") ? id : undefined}
                target={paper && href.startsWith("#") ? undefined : "_blank"}
                rel="noopener noreferrer"
                className="text-chess-accent underline underline-offset-2 hover:brightness-110"
              >
                {linkChildren}
              </a>
            );
          },
          pre: ({ children: preChildren }) => (
            <pre
              className="my-2 overflow-x-auto rounded-lg bg-chess-surface/60 p-3 text-sm leading-relaxed dark:bg-chess-elevated/40"
            >
              {preChildren}
            </pre>
          ),
          code: ({ className: codeClass, children: codeChildren }) => {
            const isInline = !codeClass;
            return isInline ? (
              <code
                className="rounded bg-chess-surface/60 px-1.5 py-0.5 text-[0.9em] dark:bg-chess-elevated/40"
              >
                {codeChildren}
              </code>
            ) : (
              <code className={codeClass}>
                {codeChildren}
              </code>
            );
          },
          table: ({ children: tableChildren }) => (
            <div className="my-3 overflow-x-auto">
              <table
                className="min-w-full border-collapse border border-chess-border/40 text-sm"
              >
                {tableChildren}
              </table>
            </div>
          ),
          th: ({ children: thChildren }) => (
            <th
              className="border border-chess-border/40 bg-chess-surface/40 px-3 py-1.5 text-left font-semibold dark:bg-chess-elevated/30"
            >
              {thChildren}
            </th>
          ),
          td: ({ children: tdChildren }) => (
            <td className="border border-chess-border/40 px-3 py-1.5">{tdChildren}</td>
          ),
          blockquote: ({ children: quoteChildren }) => (
            <blockquote
              className="my-2 border-l-4 border-chess-accent/50 pl-4 italic text-chess-muted"
            >
              {quoteChildren}
            </blockquote>
          ),
        }}
      >
        {sanitized}
      </ReactMarkdown>
    </div>
  );
}
