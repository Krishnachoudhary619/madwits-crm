"use client";

import { useEffect, useState } from "react";
import { Field, Msg, Table } from "@/components/erp/kit";
import { errorMessage, get, post, rs, useLoad } from "@/lib/erp";

const KEYS: [string, string][] = [
  ["Company", "Company name"], ["Tagline", "Tagline"], ["Address", "Address"], ["Mobile", "Mobile"], ["WhatsApp", "WhatsApp"],
  ["Email", "Email"], ["Website", "Website"], ["BillTerms", "Bill terms (one per line)"], ["QuoteTerms", "Quotation terms (one per line)"],
  ["QuoteValidity", "Quotation validity (days)"], ["DiscountApprovalPercent", "Discount % needing owner approval (0 = off)"],
  ["CreditLimitMode", "Credit limit mode (WARN or BLOCK)"],
];

type Master = { id: string; name: string; is_active: boolean; [k: string]: unknown };
const MASTERS: { path: string; title: string; extra: [string, string, string?][] }[] = [
  { path: "departments", title: "Departments", extra: [["kind", "Kind", "DESIGN|IN_HOUSE|OUTSOURCE|DIRECT_DELIVERY"], ["sequence", "Order"]] },
  { path: "products", title: "Products", extra: [["default_rate", "Default rate"], ["default_rate_type", "Rate type", "PIECE|SQ_FT|SQ_IN|JOB"]] },
  { path: "vendors", title: "Suppliers / outsource vendors", extra: [["phone", "Phone"]] },
  { path: "traders", title: "Traders", extra: [["phone", "Phone"]] },
];

function MasterTable({ path, title, extra }: (typeof MASTERS)[number]) {
  const { data, reload } = useLoad(() => get<Master[]>(`/${path}`), [path]);
  const [form, setForm] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState({ error: "", ok: "" });
  async function run(fn: () => Promise<unknown>) {
    setMsg({ error: "", ok: "" });
    try { await fn(); setForm({}); await reload(); } catch (e) { setMsg({ error: errorMessage(e), ok: "" }); }
  }
  return (
    <section>
      <h3>{title}</h3>
      <div className="row">
        <Field label="Name"><input value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        {extra.map(([k, l, opts]) => (
          <Field key={k} label={l}>
            {opts ? <select value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })}><option value="">Select</option>{opts.split("|").map((o) => <option key={o}>{o}</option>)}</select>
              : <input value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />}
          </Field>
        ))}
        <button style={{ alignSelf: "flex-end" }} onClick={() => run(() => post(`/${path}`, Object.fromEntries(Object.entries(form).filter(([, v]) => v !== ""))))}>Add</button>
      </div>
      <Msg {...msg} />
      <Table head={["Name", ...extra.map((e) => e[1]), "Active", ""]}
        rows={(data ?? []).map((m) => [m.name, ...extra.map(([k]) => (k === "default_rate" ? rs(String(m[k])) : String(m[k] ?? ""))), m.is_active ? "Yes" : "No",
          <div className="row" key={m.id} style={{ gap: 4 }}>
            {extra.filter(([, , o]) => !o).map(([k, l]) => (
              <button key={k} className="small secondary" onClick={() => { const v = prompt(`${l} for ${m.name}`, String(m[k] ?? "")); if (v !== null) void run(() => post(`/${path}/${m.id}`, { [k]: v }, "PATCH")); }}>Edit {l.toLowerCase()}</button>
            ))}
            <button className="small secondary" onClick={() => run(() => post(`/${path}/${m.id}`, { is_active: !m.is_active }, "PATCH"))}>{m.is_active ? "Deactivate" : "Activate"}</button>
          </div>])} />
    </section>
  );
}

export default function Settings() {
  const [values, setValues] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState({ error: "", ok: "" });
  useEffect(() => { get<Record<string, string>>("/settings").then(setValues).catch(() => undefined); }, []);
  async function save() {
    try {
      setValues(await post<Record<string, string>>("/settings", values, "PUT"));
      setMsg({ error: "", ok: "Settings saved." });
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }
  return (
    <>
      <section>
        <h2>Settings</h2>
        {KEYS.map(([k, l]) => (
          <Field key={k} label={l}>
            {k.endsWith("Terms") ? <textarea rows={4} value={values[k] ?? ""} onChange={(e) => setValues({ ...values, [k]: e.target.value })} />
              : <input value={values[k] ?? ""} onChange={(e) => setValues({ ...values, [k]: e.target.value })} />}
          </Field>
        ))}
        <Msg {...msg} />
        <button style={{ marginTop: 10 }} onClick={save}>Save settings</button>
      </section>
      {MASTERS.map((m) => <MasterTable key={m.path} {...m} />)}
    </>
  );
}
