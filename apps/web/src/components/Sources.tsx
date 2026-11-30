import type { Citation } from "../api/client";
import { useI18n } from "../lib/i18n";

export default function Sources({ citations, openIndex, onToggle }: { citations: Citation[]; openIndex: number; onToggle: (index: number) => void }) {
  const { t } = useI18n();
  if (!citations.length) return null;
  return (
    <div className="sources" aria-label={t("chat.sources")}>
      <span className="sources__label">{t("chat.sources")}</span>
      <ul>
        {citations.map((c, i) => (
          <li key={`${c.document_id ?? c.title}-${c.chunk_index ?? i}`}>
            <button type="button" className={openIndex === i + 1 ? "src src--open" : "src"} aria-expanded={openIndex === i + 1} onClick={() => onToggle(i + 1)}>
              <b>{i + 1}</b><span dir="auto">{c.title}</span>
            </button>
          </li>
        ))}
      </ul>
      {openIndex > 0 && citations[openIndex - 1]?.excerpt && <blockquote className="src__excerpt" dir="auto">{citations[openIndex - 1].excerpt}</blockquote>}
    </div>
  );
}

const SOURCE_LINE = /^(?:Source|Sources|المصدر|المصادر):\s*(.+)$/im;
export function citationsFromText(content: string): Citation[] {
  const m = content.match(SOURCE_LINE);
  return m ? m[1].split(/\s*;\s*/).map((title) => ({ title: title.trim() })).filter((c) => c.title) : [];
}
