"use client";

import { useState } from "react";
import { Field, Msg } from "@/components/erp/kit";
import { errorMessage, post } from "@/lib/erp";

export default function ChangePassword() {
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [msg, setMsg] = useState({ error: "", ok: "" });
  async function save() {
    if (f.new_password !== f.confirm) return setMsg({ error: "New passwords do not match.", ok: "" });
    try {
      await post("/me/change-password", { current_password: f.current_password, new_password: f.new_password });
      window.location.href = "/crm/login";
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <section style={{ maxWidth: 480 }}>
      <h2>Change Password</h2>
      <Field label="Current password"><input type="password" value={f.current_password} onChange={set("current_password")} /></Field>
      <Field label="New password (min 8 characters)"><input type="password" value={f.new_password} onChange={set("new_password")} /></Field>
      <Field label="Confirm new password"><input type="password" value={f.confirm} onChange={set("confirm")} /></Field>
      <Msg {...msg} />
      <button style={{ marginTop: 10 }} onClick={save}>Change password</button>
      <p><small>You will be signed out on all devices.</small></p>
    </section>
  );
}
