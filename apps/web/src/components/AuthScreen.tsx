import { FormEvent, useState } from "react";

import { login, register, setAccessToken, Account } from "../api/client";

const DEMO = [
  ["Customer", "ana.customer@example.test"],
  ["Sales", "sales@nexusretail.test"],
  ["Finance", "finance@nexusretail.test"],
  ["Support", "support@nexusretail.test"],
  ["Logistics", "logistics@nexusretail.test"],
  ["Admin", "admin@nexusretail.test"],
];

export default function AuthScreen({ onSignedIn }: { onSignedIn: (account: Account) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const session = mode === "login" ? await login(email, password) : await register(email, password, name);
      setAccessToken(session.access_token);
      onSignedIn(session.user);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth">
      <section className="auth__brand">
        <div className="logo">N</div>
        <h1>Nexus Retail</h1>
        <p>One assistant for orders, prices, policies and daily work. It adapts to who you are: customer or team member.</p>
        <ul>
          <li>Track orders and report problems</li>
          <li>Ask about returns, shipping and warranty</li>
          <li>Attach your own files, kept private to you</li>
        </ul>
      </section>
      <section className="auth__card">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={mode === "login"} className={mode === "login" ? "tab tab--on" : "tab"} onClick={() => setMode("login")}>Sign in</button>
          <button role="tab" aria-selected={mode === "register"} className={mode === "register" ? "tab tab--on" : "tab"} onClick={() => setMode("register")}>Create account</button>
        </div>
        <form onSubmit={submit}>
          {mode === "register" && (
            <label>Full name<input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
          )}
          <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
          <label>Password<input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} /></label>
          {mode === "register" && <p className="hint">At least 8 characters with upper and lower case letters and a digit. New accounts start as customers.</p>}
          {error && <p className="alert" role="alert">{error}</p>}
          <button className="btn btn--primary" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
        </form>
        <details className="demo">
          <summary>Demo accounts</summary>
          <p className="hint">Password for all demo accounts: <code>Nexus#Demo2026</code></p>
          <div className="demo__grid">
            {DEMO.map(([label, address]) => (
              <button key={address} type="button" className="chip" onClick={() => { setMode("login"); setEmail(address); setPassword("Nexus#Demo2026"); }}>{label}</button>
            ))}
          </div>
        </details>
      </section>
    </main>
  );
}
