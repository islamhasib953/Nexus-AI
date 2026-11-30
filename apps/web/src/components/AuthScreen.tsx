import { FormEvent, useState } from "react";

import { useI18n } from "../lib/i18n";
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
  const { t, lang, setLang } = useI18n();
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
      setError(reason instanceof Error ? reason.message : t("auth.wrong"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth">
      <button type="button" className="link auth__lang" aria-label={t("nav.languageLabel")} onClick={() => setLang(lang === "ar" ? "en" : "ar")}>{t("nav.language")}</button>
      <section className="auth__brand">
        <div className="logo" aria-hidden="true">N</div>
        <h1>{t("auth.title")}</h1>
        <p>{t("auth.pitch")}</p>
        <ul>
          <li>{t("auth.p1")}</li>
          <li>{t("auth.p2")}</li>
          <li>{t("auth.p3")}</li>
        </ul>
      </section>
      <section className="auth__card">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={mode === "login"} className={mode === "login" ? "tab tab--on" : "tab"} onClick={() => setMode("login")}>{t("auth.signin")}</button>
          <button role="tab" aria-selected={mode === "register"} className={mode === "register" ? "tab tab--on" : "tab"} onClick={() => setMode("register")}>{t("auth.create")}</button>
        </div>
        <form onSubmit={submit}>
          {mode === "register" && (
            <label>{t("auth.name")}<input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
          )}
          <label>{t("auth.email")}<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
          <label>{t("auth.password")}<input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} /></label>
          {mode === "register" && <p className="hint">{t("auth.rules")}</p>}
          {error && <p className="alert" role="alert">{error}</p>}
          <button className="btn btn--primary" disabled={busy}>{busy ? t("auth.wait") : mode === "login" ? t("auth.signin") : t("auth.create")}</button>
        </form>
        <details className="demo">
          <summary>{t("auth.demo")}</summary>
          <p className="hint">{t("auth.demoPw")} <code dir="ltr">Nexus#Demo2026</code></p>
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
