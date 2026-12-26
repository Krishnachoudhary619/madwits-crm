"use client";

import { FormEvent, Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { sessionApi } from "@/lib/api/endpoints";
import { errorMessage } from "@/lib/errors";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await sessionApi.login(username.trim(), password);
      router.replace(params.get("next") || "/dashboard");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header>MadWits ERP</header>
      <main>
        <section style={{ maxWidth: 420, margin: "40px auto" }}>
          <div className="logo-plate"><img src="/crm/new-madwits-logo.png" alt="MadWits" className="logo" /></div>
          <h2>Staff login</h2>
          <form onSubmit={onSubmit}>
            <label>Username</label>
            <input style={{ width: "100%" }} autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
            <label>Password</label>
            <input style={{ width: "100%" }} type={show ? "text" : "password"} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            <label style={{ fontWeight: "normal" }}><input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Show password</label>
            {error && <div className="notice">{error}</div>}
            <button type="submit" disabled={busy} style={{ marginTop: 10 }}>{busy ? "Signing in…" : "Login"}</button>
          </form>
        </section>
      </main>
    </>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}
