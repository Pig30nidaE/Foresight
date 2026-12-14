import type { ReactNode } from "react";
import { Link2 } from "lucide-react";
import { DocsLink } from "./DocsShell";
import { docs, type DocPage, type DocSection } from "./navigation";
import styles from "./docs.module.css";

export default function Document({ page, title = docs[page].title, description = docs[page].description, sections = docs[page].sections, actions, children }: {
  page: DocPage;
  title?: string;
  description?: string;
  sections?: readonly DocSection[];
  actions?: ReactNode;
  children: ReactNode;
}) {
  return <article className={styles.document} aria-labelledby="docs-title">
    <header className={page === "/" ? `${styles.pageHeader} ${styles.intro}` : styles.pageHeader}>
      {page === "/" ? <p className={styles.eyebrow}>Foresight Wiki</p> : <nav className={styles.breadcrumb} aria-label="현재 문서 위치">
        <DocsLink page="/">문서 홈</DocsLink><span aria-hidden="true">/</span><span aria-current="page">{docs[page].title}</span>
      </nav>}
      <h1 id="docs-title">{title}</h1>
      {description && <p className={styles.description}>{description}</p>}
      {actions && <div className={styles.actions}>{actions}</div>}
    </header>
    {sections.length > 0 && <nav className={styles.toc} aria-label="이 페이지의 목차">
      <p>이 페이지에서</p>
      <ul>{sections.map(({ id, title }) => <li key={id}><a href={`#${id}`}>{title}</a></li>)}</ul>
    </nav>}
    <div className={styles.articleBody}>{children}</div>
  </article>;
}

export function Section({ section, children }: { section: DocSection; children: ReactNode }) {
  return <section className={styles.section} aria-labelledby={section.id}>
    <h2 id={section.id} tabIndex={-1}>
      {section.title}<a className={styles.permalink} href={`#${section.id}`} aria-label={`${section.title} 섹션 링크`}><Link2 size={16} aria-hidden="true" /></a>
    </h2>
    {children}
  </section>;
}
