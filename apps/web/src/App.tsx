import { useCallback, useEffect, useState } from "react";

import { Account, clearAccessToken, Conversation, ConversationDetail, createConversation, deleteConversation, getAccount, getConversation, hasToken, listConversations, pinConversation, renameConversation } from "./api/client";
import Admin from "./components/Admin";
import Desk from "./features/Desk";
import ApprovalsPanel from "./components/ApprovalsPanel";
import AuthScreen from "./components/AuthScreen";
import Chat from "./components/Chat";
import MemoryPanel from "./components/MemoryPanel";
import Sidebar, { Page } from "./components/Sidebar";
import { Key, LangProvider, useI18n } from "./lib/i18n";
import { Welcome } from "./components/Chat";
import "./styles.css";

export default function App() {
  return <LangProvider><Shell /></LangProvider>;
}

function Shell() {
  const { t } = useI18n();
  const [account, setAccount] = useState<Account | null>(null);
  const [booting, setBooting] = useState(hasToken());
  const [items, setItems] = useState<Conversation[]>([]);
  const [active, setActive] = useState<ConversationDetail | null>(null);
  const [page, setPage] = useState<Page>("chat");
  const [error, setError] = useState<Key | "">("");
  const [loadingList, setLoadingList] = useState(true);
  const [navOpen, setNavOpen] = useState(false);

  const refreshList = useCallback(async () => { setItems((await listConversations()).items); }, []);
  const open = useCallback(async (id: string) => { try { setActive(await getConversation(id)); setError(""); } catch { setError("app.unavailable"); } }, []);

  useEffect(() => {
    if (!hasToken()) return;
    getAccount().then(setAccount).catch(() => clearAccessToken()).finally(() => setBooting(false));
  }, []);
  useEffect(() => {
    if (!account) return;
    let cancelled = false;
    (async () => {
      try {
        const list = (await listConversations()).items;
        if (cancelled) return;
        setItems(list);
        if (list[0]) { const detail = await getConversation(list[0].id); if (!cancelled) setActive(detail); }
      } catch { if (!cancelled) setError("app.loadFailed"); }
      finally { if (!cancelled) setLoadingList(false); }
    })();
    return () => { cancelled = true; };
  }, [account]);

  const newChat = async () => { try { const c = await createConversation(); await refreshList(); await open(c.id); } catch { setError("app.newFailed"); } };
  const signOut = () => { clearAccessToken(); setAccount(null); setActive(null); setItems([]); setPage("chat"); setNavOpen(false); setLoadingList(true); };

  if (booting) return <main className="boot" role="status">{t("app.loading")}</main>;
  if (!account) return <AuthScreen onSignedIn={setAccount} />;
  return (
    <div className={navOpen ? "app app--nav" : "app"}>
      <button className="scrim" aria-label={t("app.closeMenu")} tabIndex={-1} onClick={() => setNavOpen(false)} />
      <Sidebar account={account} items={items} loading={loadingList} activeId={active?.id ?? ""} page={page} onPage={(p) => { setPage(p); setNavOpen(false); }} onSelect={(id) => { setNavOpen(false); return open(id); }} onNew={() => { setNavOpen(false); return newChat(); }}
        onPin={async (id, pinned) => { await pinConversation(id, pinned); await refreshList(); }}
        onRename={async (id, title) => { await renameConversation(id, title); await refreshList(); if (active?.id === id) await open(id); }}
        onDelete={async (id) => { await deleteConversation(id); await refreshList(); if (active?.id === id) { const rest = (await listConversations()).items; if (rest[0]) await open(rest[0].id); else setActive(null); } }}
        onSignOut={signOut} />
      <main className="main">
        <div className="topbar">
          <button className="btn btn--ghost" aria-label={t("app.menu")} aria-expanded={navOpen} aria-controls="sidebar" onClick={() => setNavOpen((v) => !v)}>☰</button>
          <strong>Nexus Retail</strong>
        </div>
        {page === "admin" && account.role === "admin" ? <Admin selfId={account.user_id} /> : page === "desk" ? <Desk account={account} /> : page === "memory" ? <MemoryPanel /> : page === "approvals" && account.workspace === "internal" ? <ApprovalsPanel staff /> : active ? (
          <Chat account={account} conversation={active} onChanged={refreshList} onReload={() => open(active.id)} key={active.id} />
        ) : (
          <div className="empty empty--page"><Welcome account={account} /><button className="btn btn--primary" onClick={newChat}>{t("app.startChat")}</button>{error && <p className="alert" role="alert">{t(error)}</p>}</div>
        )}
      </main>
    </div>
  );
}
