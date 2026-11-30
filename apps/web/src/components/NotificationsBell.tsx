import { useCallback, useEffect, useState } from "react";

import { AppNotification, getNotifications, markNotificationsRead, NotificationsDoc } from "../api/client";
import { Key, useI18n } from "../lib/i18n";
import { money } from "./ApprovalCard";

const KIND: Record<AppNotification["kind"], Key> = { approval_needed: "nt.needed", approval_waiting: "nt.waiting", approval_update: "nt.update" };

// Bell with an unread badge. Polls every 30 seconds; the list is built by the server from the approvals the user can see.
export default function NotificationsBell({ onOpenApprovals, pollMs = 30000 }: { onOpenApprovals?: () => void; pollMs?: number }) {
  const { t } = useI18n();
  const [doc, setDoc] = useState<NotificationsDoc | null>(null);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => getNotifications().then((d) => { setDoc(d); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => {
    void load();
    const id = window.setInterval(() => void load(), pollMs);
    return () => window.clearInterval(id);
  }, [load, pollMs]);
  const unread = doc?.unread ?? 0;
  const read = async (body: { keys?: string[]; all?: boolean }) => { try { await markNotificationsRead(body); } catch { /* shown as unread until the next poll */ } await load(); };
  return (
    <div className="bell">
      <button type="button" className="icon bell__btn" aria-expanded={open} aria-label={unread > 0 ? t("nt.open", { n: unread }) : t("nt.openNone")} onClick={() => setOpen((v) => !v)}>
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 3a6 6 0 0 0-6 6v3.5L4.5 16h15L18 12.5V9a6 6 0 0 0-6-6zm-2 15a2 2 0 0 0 4 0" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" /></svg>
        {unread > 0 && <span className="bell__badge" data-testid="bell-badge">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div className="bell__pop" role="dialog" aria-label={t("nt.title")}>
          <div className="bell__head"><strong>{t("nt.title")}</strong>{unread > 0 && <button type="button" className="link" onClick={() => void read({ all: true })}>{t("nt.markAll")}</button>}</div>
          {failed && <p className="alert" role="alert">{t("nt.loadFailed")}</p>}
          {!failed && doc && doc.items.length === 0 && <p className="muted small">{t("nt.empty")}</p>}
          <ul className="bell__list">
            {(doc?.items ?? []).map((n) => (
              <li key={n.key} className={n.read ? "bell__item" : "bell__item bell__item--new"} data-kind={n.kind}>
                <button type="button" onClick={() => { void read({ keys: [n.key] }); if (n.kind === "approval_needed") { setOpen(false); onOpenApprovals?.(); } }}>
                  <small>{t(KIND[n.kind])}</small>
                  <span dir="auto">{n.summary}</span>
                  {money(n.amount, n.currency ?? undefined) && <small dir="ltr">{money(n.amount, n.currency ?? undefined)}</small>}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
