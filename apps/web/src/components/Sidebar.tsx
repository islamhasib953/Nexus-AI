import { useState } from "react";

import { Account, Conversation } from "../api/client";

export type Page = "chat" | "admin";

export default function Sidebar({ account, items, loading = false, activeId, page, onPage, onSelect, onNew, onRename, onDelete, onSignOut }: {
  account: Account; items: Conversation[]; loading?: boolean; activeId: string; page: Page; onPage: (p: Page) => void;
  onSelect: (id: string) => void | Promise<void>; onNew: () => void | Promise<void>; onRename: (id: string, title: string) => void | Promise<void>; onDelete: (id: string) => void | Promise<void>; onSignOut: () => void;
}) {
  const [editing, setEditing] = useState("");
  const [title, setTitle] = useState("");
  const [confirm, setConfirm] = useState("");
  const commit = (id: string) => { const value = title.trim(); if (value) void onRename(id, value); setEditing(""); };
  return (
    <aside className="side" id="sidebar" aria-label="Sidebar">
      <div className="side__brand"><div className="logo logo--sm">N</div><div><strong>Nexus Retail</strong><span className="role">{account.role}</span></div></div>
      <button className="btn btn--primary btn--block" onClick={() => { onPage("chat"); void onNew(); }}>+ New chat</button>
      {account.role === "admin" && (
        <nav className="side__nav" aria-label="Sections">
          <button aria-current={page === "chat" ? "page" : undefined} className={page === "chat" ? "nav nav--on" : "nav"} onClick={() => onPage("chat")}>Chat</button>
          <button aria-current={page === "admin" ? "page" : undefined} className={page === "admin" ? "nav nav--on" : "nav"} onClick={() => onPage("admin")}>Admin</button>
        </nav>
      )}
      <p className="side__label">Conversations</p>
      <ul className="convs" aria-label="Conversations">
        {loading && <li className="muted small" role="status">Loading conversations…</li>}
        {!loading && items.length === 0 && <li className="muted small">No conversations yet.</li>}
        {items.map((c) => (
          <li key={c.id} className={c.id === activeId && page === "chat" ? "conv conv--on" : "conv"}>
            {editing === c.id ? (
              <input dir="auto" autoFocus value={title} onChange={(e) => setTitle(e.target.value)} onBlur={() => commit(c.id)} onKeyDown={(e) => { if (e.key === "Enter") commit(c.id); if (e.key === "Escape") setEditing(""); }} aria-label="Conversation name" />
            ) : confirm === c.id ? (
              <span className="confirm">Delete? <button className="link link--danger" onClick={() => { setConfirm(""); void onDelete(c.id); }}>Yes</button><button className="link" onClick={() => setConfirm("")}>No</button></span>
            ) : (
              <>
                <button className="conv__title" dir="auto" onClick={() => { onPage("chat"); void onSelect(c.id); }} title={c.title} aria-current={c.id === activeId && page === "chat" ? "true" : undefined}>{c.title}</button>
                <span className="conv__actions">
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
        <button className="link" onClick={onSignOut}>Sign out</button>
      </div>
    </aside>
  );
}
