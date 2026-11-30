import { useCallback, useEffect, useState } from "react";

import { Account, clearAccessToken, Conversation, ConversationDetail, createConversation, deleteConversation, getAccount, getConversation, hasToken, listConversations, renameConversation } from "./api/client";
import Admin from "./components/Admin";
import AuthScreen from "./components/AuthScreen";
import Chat from "./components/Chat";
import Sidebar, { Page } from "./components/Sidebar";
import "./styles.css";

export default function App() {
  const [account, setAccount] = useState<Account | null>(null);
  const [booting, setBooting] = useState(hasToken());
  const [items, setItems] = useState<Conversation[]>([]);
  const [active, setActive] = useState<ConversationDetail | null>(null);
  const [page, setPage] = useState<Page>("chat");
  const [error, setError] = useState("");

  const refreshList = useCallback(async () => { setItems((await listConversations()).items); }, []);
  const open = useCallback(async (id: string) => { try { setActive(await getConversation(id)); setError(""); } catch { setError("That conversation is unavailable."); } }, []);

  useEffect(() => {
    if (!hasToken()) return;
    getAccount().then(setAccount).catch(() => clearAccessToken()).finally(() => setBooting(false));
  }, []);
  useEffect(() => {
    if (!account) return;
    refreshList().then(async () => { const list = (await listConversations()).items; if (list[0]) await open(list[0].id); }).catch(() => setError("Could not load conversations."));
  }, [account, refreshList, open]);

  const newChat = async () => { const c = await createConversation(); await refreshList(); await open(c.id); };
  const signOut = () => { clearAccessToken(); setAccount(null); setActive(null); setItems([]); setPage("chat"); };

  if (booting) return <main className="boot">Loading…</main>;
  if (!account) return <AuthScreen onSignedIn={setAccount} />;
  return (
    <div className="app">
      <Sidebar account={account} items={items} activeId={active?.id ?? ""} page={page} onPage={setPage} onSelect={open} onNew={newChat}
        onRename={async (id, title) => { await renameConversation(id, title); await refreshList(); if (active?.id === id) await open(id); }}
        onDelete={async (id) => { await deleteConversation(id); await refreshList(); if (active?.id === id) { const rest = (await listConversations()).items; if (rest[0]) await open(rest[0].id); else setActive(null); } }}
        onSignOut={signOut} />
      <main className="main">
        {page === "admin" && account.role === "admin" ? <Admin selfId={account.user_id} /> : active ? (
          <Chat account={account} conversation={active} onChanged={refreshList} onReload={() => open(active.id)} />
        ) : (
          <div className="empty empty--page"><h3>Welcome{account.full_name ? `, ${account.full_name.split(" ")[0]}` : ""}</h3><p>Start a new chat to ask about orders, prices or policies.</p><button className="btn btn--primary" onClick={newChat}>Start a chat</button>{error && <p className="alert">{error}</p>}</div>
        )}
      </main>
    </div>
  );
}
