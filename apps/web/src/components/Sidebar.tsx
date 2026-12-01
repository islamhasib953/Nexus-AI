import { useState } from "react";

import { Account, Conversation } from "../api/client";
import { useI18n } from "../lib/i18n";
import { roleProfile } from "../lib/roles";
import NotificationsBell from "./NotificationsBell";

export type Page = "chat" | "admin" | "approvals" | "desk" | "memory";

export default function Sidebar({ account, items, loading = false, activeId, page, onPage, onSelect, onNew, onRename, onDelete, onSignOut, onPin }: {
  account: Account; items: Conversation[]; loading?: boolean; activeId: string; page: Page; onPage: (p: Page) => void;
  onSelect: (id: string) => void | Promise<void>; onNew: () => void | Promise<void>; onRename: (id: string, title: string) => void | Promise<void>; onDelete: (id: string) => void | Promise<void>; onSignOut: () => void; onPin?: (id: string, pinned: boolean) => void | Promise<void>;
}) {
  const [editing, setEditing] = useState("");
  const [title, setTitle] = useState("");
  const [confirm, setConfirm] = useState("");
  const [search, setSearch] = useState("");
  const { t, lang, setLang } = useI18n();
  const needle = search.trim().toLowerCase();
  const shown = needle ? items.filter((c) => c.title.toLowerCase().includes(needle)) : items;
  const commit = (id: string) => { const value = title.trim(); if (value) void onRename(id, value); setEditing(""); };
  return (
    <aside className="side" id="sidebar" aria-label="Sidebar">
      <div className="side__brand"><div className="logo logo--sm">N</div><div><strong>Nexus Retail</strong><span className="role">{roleProfile(account.role).label[lang]}</span></div><NotificationsBell onOpenApprovals={account.workspace === "internal" ? () => onPage("approvals") : undefined} /></div>
      <button className="btn btn--primary btn--block" onClick={() => { onPage("chat"); void onNew(); }}>{t("nav.newChat")}</button>
      <nav className="side__nav" aria-label="Workspace">
        <button aria-current={page === "chat" ? "page" : undefined} className={page === "chat" ? "nav nav--on" : "nav"} onClick={() => onPage("chat")}>{t("nav.chat")}</button>
        <button aria-current={page === "desk" ? "page" : undefined} className={page === "desk" ? "nav nav--on" : "nav"} onClick={() => onPage("desk")}>{t(account.workspace === "internal" ? "nav.queues" : "nav.desk")}</button>
        <button aria-current={page === "memory" ? "page" : undefined} className={page === "memory" ? "nav nav--on" : "nav"} onClick={() => onPage("memory")}>{t("nav.memory")}</button>
      </nav>
      {(account.role === "admin" || account.workspace === "internal") && (
        <nav className="side__nav" aria-label="Staff sections">
          <button aria-current={page === "approvals" ? "page" : undefined} className={page === "approvals" ? "nav nav--on" : "nav"} onClick={() => onPage("approvals")}>{t("nav.approvals")}</button>
          {account.role === "admin" && <button aria-current={page === "admin" ? "page" : undefined} className={page === "admin" ? "nav nav--on" : "nav"} onClick={() => onPage("admin")}>{t("nav.admin")}</button>}
        </nav>
      )}
      <p className="side__label">{t("nav.conversations")}</p>
      {items.length > 3 && <input className="side__search" type="search" dir="auto" aria-label={t("nav.search")} placeholder={t("nav.searchPlaceholder")} value={search} onChange={(e) => setSearch(e.target.value)} />}
      <ul className="convs" aria-label={t("nav.conversations")}>
        {loading && <li className="skeleton" role="status" aria-label={t("nav.loading")}><i /><i /><i /></li>}
        {!loading && items.length === 0 && <li className="muted small">{t("nav.empty")}</li>}
        {!loading && items.length > 0 && shown.length === 0 && <li className="muted small">{t("nav.noMatches")}</li>}
        {shown.map((c) => (
          <li key={c.id} className={c.id === activeId && page === "chat" ? "conv conv--on" : "conv"}>
            {editing === c.id ? (
              <input dir="auto" autoFocus value={title} onChange={(e) => setTitle(e.target.value)} onBlur={() => commit(c.id)} onKeyDown={(e) => { if (e.key === "Enter") commit(c.id); if (e.key === "Escape") setEditing(""); }} aria-label="Conversation name" />
            ) : confirm === c.id ? (
              <span className="confirm">Delete? <button className="link link--danger" onClick={() => { setConfirm(""); void onDelete(c.id); }}>Yes</button><button className="link" onClick={() => setConfirm("")}>No</button></span>
            ) : (
              <>
                <button className="conv__title" dir="auto" onClick={() => { onPage("chat"); void onSelect(c.id); }} title={c.title} aria-current={c.id === activeId && page === "chat" ? "true" : undefined}>{c.is_pinned ? "📌 " : ""}{c.title}</button>
                <span className="conv__actions">
                  {onPin && <button className="icon" aria-label={`${c.is_pinned ? "Unpin" : "Pin"} ${c.title}`} aria-pressed={!!c.is_pinned} title={c.is_pinned ? "Unpin" : "Pin"} onClick={() => void onPin(c.id, !c.is_pinned)}>{c.is_pinned ? "📌" : "📍"}</button>}
                  <button className="icon" aria-label={`Rename ${c.title}`} title="Rename" onClick={() => { setEditing(c.id); setTitle(c.title); }}>✎</button>
                  <button className="icon" aria-label={`Delete ${c.title}`} title="Delete" onClick={() => setConfirm(c.id)}>🗑</button>
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
      <div className="side__foot">
        <span className="small">{account.full_name || account.email}</span>
        <span className="side__actions"><button className="link" aria-label={t("nav.languageLabel")} onClick={() => setLang(lang === "ar" ? "en" : "ar")}>{t("nav.language")}</button><button className="link" onClick={onSignOut}>{t("nav.signOut")}</button></span>
      </div>
    </aside>
  );
}
