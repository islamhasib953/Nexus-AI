import { useCallback, useEffect, useState } from "react";

import { clearMemoryItems, deleteMemoryItem, listMemoryItems, MemoryItem } from "../api/client";
import { useI18n } from "../lib/i18n";

// The user's own saved memory: list, delete one, delete all. The server only returns the signed-in user's items.
export default function MemoryPanel() {
  const { t } = useI18n();
  const [items, setItems] = useState<MemoryItem[] | null>(null);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(false);
  const load = useCallback(() => listMemoryItems().then((d) => { setItems(d.items); setError(""); }).catch(() => setError("mem.loadFailed")), []);
  useEffect(() => {
    let live = true;
    listMemoryItems().then((d) => { if (live) setItems(d.items); }).catch(() => { if (live) setError("mem.loadFailed"); });
    return () => { live = false; };
  }, []);
  const run = async (action: () => Promise<void>) => {
    try { await action(); await load(); } catch { setError("mem.deleteFailed"); }
  };
  return (
    <section className="memory" aria-label={t("mem.title")}>
      <h2>{t("mem.title")}</h2>
      <p className="muted small">{t("mem.intro")}</p>
      {error && <p className="alert" role="alert">{t(error as "mem.loadFailed")}</p>}
      {items && items.length === 0 && <p className="muted">{t("mem.empty")}</p>}
      <ul className="memory__list">
        {(items ?? []).map((m) => (
          <li key={m.id} className="card memory__item">
            <span dir="auto">{m.text}<small>{m.source_type === "file" ? t("mem.fromFile") : t("mem.fromChat")}</small></span>
            <button type="button" className="link link--danger" aria-label={t("mem.deleteLabel", { text: m.text })} onClick={() => void run(() => deleteMemoryItem(m.id))}>{t("mem.delete")}</button>
          </li>
        ))}
      </ul>
      {items && items.length > 0 && (confirm ? (
        <span className="confirm">{t("mem.clearConfirm")} <button type="button" className="link link--danger" onClick={() => { setConfirm(false); void run(clearMemoryItems); }}>{t("mem.yes")}</button><button type="button" className="link" onClick={() => setConfirm(false)}>{t("mem.no")}</button></span>
      ) : (
        <button type="button" className="btn btn--ghost" onClick={() => setConfirm(true)}>{t("mem.clear")}</button>
      ))}
    </section>
  );
}
