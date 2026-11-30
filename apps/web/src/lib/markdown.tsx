import { Fragment, ReactNode } from "react";

// Small, safe Markdown renderer. It builds React elements only (no HTML strings), and links
// are limited to http(s)/mailto, so model output can never inject markup.

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(__[^_\n]+__)|(\*[^*\s][^*\n]*\*)|(\[[^\]\n]+\]\([^)\s]+\))|(\[\d{1,2}\])/g;

export function safeHref(url: string): string | null {
  return /^(https?:\/\/|mailto:)/i.test(url) ? url : null;
}

export function renderInline(text: string, onCite?: (n: number) => void): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(INLINE)) {
    const start = m.index ?? 0;
    if (start > last) out.push(text.slice(last, start));
    const token = m[0];
    if (m[1]) out.push(<code key={key++}>{token.slice(1, -1)}</code>);
    else if (m[2] || m[3]) out.push(<strong key={key++}>{renderInline(token.slice(2, -2), onCite)}</strong>);
    else if (m[4]) out.push(<em key={key++}>{renderInline(token.slice(1, -1), onCite)}</em>);
    else if (m[5]) {
      const close = token.indexOf("](");
      const label = token.slice(1, close);
      const href = safeHref(token.slice(close + 2, -1));
      out.push(href ? <a key={key++} href={href} target="_blank" rel="noopener noreferrer">{label}</a> : label);
    } else {
      const n = Number(token.slice(1, -1));
      out.push(onCite ? <sup key={key++}><button type="button" className="cite" aria-label={`Source ${n}`} onClick={() => onCite(n)}>{n}</button></sup> : token);
    }
    last = start + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const isTableSep = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line) && line.includes("-");
const cells = (line: string) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let key = 0;
  const inline = (s: string) => renderInline(s, onCite);
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = line.match(/^```(\w*)\s*$/);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !/^```\s*$/.test(lines[i])) body.push(lines[i++]);
      i++;
      blocks.push(<pre key={key++} dir="ltr"><code>{body.join("\n")}</code></pre>);
      continue;
    }
    const heading = line.length <= 90 ? line.match(/^(#{1,4})\s+(.+)$/) : null;
    if (heading) {
      const level = Math.min(heading[1].length + 2, 6);
      const Tag = `h${level}` as "h3" | "h4" | "h5" | "h6";
      blocks.push(<Tag key={key++} dir="auto">{inline(heading[2])}</Tag>);
      i++;
      continue;
    }
    if (/^\s*([-*_])\1\1+\s*$/.test(line)) { blocks.push(<hr key={key++} />); i++; continue; }
    if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const head = cells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
      blocks.push(
        <div className="md-table" key={key++}><table><thead><tr>{head.map((h, c) => <th key={c} dir="auto">{inline(h)}</th>)}</tr></thead>
          <tbody>{rows.map((r, ri) => <tr key={ri}>{head.map((_, c) => <td key={c} dir="auto">{inline(r[c] ?? "")}</td>)}</tr>)}</tbody></table></div>,
      );
      continue;
    }
    if (/^\s*>\s?/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
      blocks.push(<blockquote key={key++} dir="auto">{inline(quote.join(" "))}</blockquote>);
      continue;
    }
    const bullet = /^\s*[-*•]\s+/;
    const numbered = /^\s*\d+[.)]\s+/;
    if (bullet.test(line) || numbered.test(line)) {
      const ordered = numbered.test(line);
      const rx = ordered ? numbered : bullet;
      const items: string[] = [];
      while (i < lines.length && rx.test(lines[i])) items.push(lines[i++].replace(rx, ""));
      const children = items.map((item, n) => <li key={n} dir="auto">{inline(item)}</li>);
      blocks.push(ordered ? <ol key={key++}>{children}</ol> : <ul key={key++}>{children}</ul>);
      continue;
    }
    const para: string[] = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !/^(```|#{1,4}\s|\s*[-*•]\s|\s*\d+[.)]\s|\s*>)/.test(lines[i]) && !(lines[i].includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1]))) para.push(lines[i++]);
    blocks.push(
      <p key={key++} dir="auto">
        {para.map((p, n) => <Fragment key={n}>{n > 0 && <br />}{inline(p)}</Fragment>)}
      </p>,
    );
  }
  return <div className="md">{blocks}</div>;
}
