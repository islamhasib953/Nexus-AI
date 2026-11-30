import { ChangeEvent, useRef } from "react";

import type { KnowledgeDoc } from "../api/client";
import { useI18n } from "../lib/i18n";

export default function FilePanel({ files, uploading, onUpload, onRemove, onClose }: {
  files: KnowledgeDoc[]; uploading: boolean; onUpload: (files: File[]) => void; onRemove: (id: string) => void; onClose: () => void;
}) {
  const { t } = useI18n();
  const picker = useRef<HTMLInputElement>(null);
  const pick = (event: ChangeEvent<HTMLInputElement>) => {
    const list = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (list.length) onUpload(list);
  };
  return (
    <aside className="filepanel" aria-label={t("files.title")}>
      <header>
        <h3>{t("files.title")}</h3>
        <button type="button" className="icon" aria-label={t("chat.filesClose")} onClick={onClose}>×</button>
      </header>
      <p className="hint">{t("files.hint")}</p>
      {files.length === 0 ? <p className="filepanel__empty">{t("files.empty")}</p> : (
        <ul>
          {files.map((f) => (
            <li key={f.id}>
              <span className="filepanel__ext" aria-hidden="true">{(f.title.split(".").pop() ?? "").slice(0, 4).toUpperCase()}</span>
              <span className="filepanel__name" dir="auto" title={f.title}>{f.title}<small>{t("files.ready")} · {t("files.version", { n: f.version })}</small></span>
              <button type="button" className="icon" aria-label={t("files.remove", { name: f.title })} onClick={() => onRemove(f.id)}>×</button>
            </li>
          ))}
        </ul>
      )}
      <input ref={picker} type="file" hidden multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.tsv" onChange={pick} aria-label={t("files.drop")} />
      <button type="button" className="btn btn--block" disabled={uploading} onClick={() => picker.current?.click()}>{uploading ? t("chat.uploading") : t("files.drop")}</button>
    </aside>
  );
}
