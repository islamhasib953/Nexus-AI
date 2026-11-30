import { useState } from "react";

import { Account } from "../api/client";
import CustomerDesk, { CompareTool } from "./CustomerDesk";
import { FKey, useFt } from "./i18n";
import { Finance, Quotes, Shipments, Tickets } from "./StaffDesk";
import "./features.css";

const TABS: Record<string, string[]> = {
  customer: ["orders", "addresses", "prefs", "compare"],
  external_customer: ["orders", "addresses", "prefs", "compare"],
  sales: ["quotes", "compare"],
  support: ["tickets", "compare"],
  logistics: ["shipments", "compare"],
  finance: ["finance", "compare"],
  admin: ["quotes", "tickets", "shipments", "finance", "compare"],
};

// One page per role: customers get orders, addresses, preferences; staff get their department queue.
export default function Desk({ account }: { account: Account }) {
  const { ft } = useFt();
  const tabs = TABS[account.role] ?? ["compare"];
  const [tab, setTab] = useState(tabs[0]);
  const staff = account.workspace === "internal";
  return (
    <section className="admin desk">
      <header className="chat__head"><div><h2>{ft(staff ? "d.titleStaff" : "d.title")}</h2></div></header>
      <div className="tabs tabs--page" role="tablist">
        {tabs.map((k) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "tab tab--on" : "tab"} onClick={() => setTab(k)}>{ft(`d.tab.${k}` as FKey)}</button>)}
      </div>
      <div className="panel" role="tabpanel">
        {tab === "quotes" ? <Quotes /> : tab === "tickets" ? <Tickets /> : tab === "shipments" ? <Shipments /> : tab === "finance" ? <Finance /> : tab === "compare" ? <CompareTool /> : <CustomerDesk tab={tab} />}
      </div>
    </section>
  );
}
