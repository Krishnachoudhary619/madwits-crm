"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { CustomerEdit } from "@/components/erp/CustomerEdit";
import { Field, Modal, Msg, Table } from "@/components/erp/kit";
import { can, useMe } from "@/components/erp/Shell";
import { khataPrintUrl, shareKhataOnWhatsApp } from "@/lib/documentShare";
import { customerIdentityError, errorMessage, get, MODES, modeLabel, post, rs, todayISO, useLoad, type Paged } from "@/lib/erp";
import type { Khata, KhataRow } from "@/lib/khata";

type Customer = { id: string; name: string; phone: string; address: string | null };
type Tab = "job" | "payment";

function monthBounds(day: string) {
  const [y, m] = day.split("-");
  const last = new Date(Number(y), Number(m), 0).getDate();
  return { from: `${y}-${m}-01`, to: `${y}-${m}-${String(last).padStart(2, "0")}` };
}

export default function KhataPage() {
  const me = useMe();
  const today = todayISO();
  const month = monthBounds(today);
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [period, setPeriod] = useState<"all" | "month" | "custom">("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [tab, setTab] = useState<Tab>("job");
  const [form, setForm] = useState({ date: today, job: "", desc: "", qty: "1", rate: "", payment: "", mode: "CASH" });
  const [editId, setEditId] = useState<string | null>(null);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [newOpen, setNewOpen] = useState(false);
  const [newbie, setNewbie] = useState({ name: "", phone: "" });
  const [rateHint, setRateHint] = useState("");

  const dateFrom = period === "all" ? "" : from;
  const dateTo = period === "all" ? "" : to;
  const matches = useLoad(
    () => (q.trim().length >= 2 ? get<Paged<Customer>>("/customers", { q, page_size: 20 }) : Promise.resolve(null)),
    [q],
  );
  const khata = useLoad(
    () => (selected ? get<Khata>(`/customers/${selected}/khata`, { date_from: dateFrom, date_to: dateTo }) : Promise.resolve(null)),
    [selected, dateFrom, dateTo],
  );
  const k = khata.data;
  const outstanding = Number(k?.outstanding || 0);
  const amount = tab === "job"
    ? Math.round((Number(form.qty || 0) * Number(form.rate || 0)) * 100) / 100
    : Number(form.payment || 0);

  const jobOptions = useMemo(() => k?.job_names ?? [], [k?.job_names]);

  function setPeriodMode(mode: "all" | "month" | "custom") {
    setPeriod(mode);
    if (mode === "month") { setFrom(month.from); setTo(month.to); }
    if (mode === "all") { setFrom(""); setTo(""); }
  }

  function pick(c: Customer) {
    setSelected(c.id);
    setQ(`${c.name} · ${c.phone}`);
    setMsg({ error: "", ok: "" });
    clearForm();
  }

  function clearForm(next: Tab = "job") {
    setTab(next);
    setEditId(null);
    setRateHint("");
    setForm({ date: today, job: "", desc: "", qty: "1", rate: "", payment: next === "payment" && outstanding > 0 ? String(outstanding) : "", mode: "CASH" });
  }

  async function lookupRate(name: string) {
    if (!selected || name.trim().length < 2) { setRateHint(""); return; }
    try {
      const r = await post<{ matches: { rate: string; doc_date: string; exact: boolean }[] }>("/pricing/history", {
        description: name.trim(), customer_id: selected,
      });
      const last = r.matches[0];
      setRateHint(last ? `Last rate: ${rs(last.rate)} on ${last.doc_date.split("-").reverse().join("/")}` : "");
    } catch { setRateHint(""); }
  }

  async function saveEntry() {
    if (!k) return;
    setMsg({ error: "", ok: "" });
    try {
      if (tab === "job") {
        if (!form.job.trim() || amount <= 0) throw new Error("Enter job name, quantity and rate.");
        const line = {
          description: form.job.trim(), material: form.desc.trim() || null, quantity: form.qty || "1",
          rate: form.rate || "0", unit: "inch", rate_type: "PIECE", needs_design: true,
        };
        if (editId) {
          const doc = await get<{ id: string; items: { id: string; description: string; quantity: string; rate: string; material: string | null; finish: string | null; size_text: string | null; width: string | null; height: string | null; unit: string; rate_type: string; discount: string; design_charge: string; needs_design: boolean; target_department_id: string | null }[] }>(`/documents/${editId}`);
          const items = (doc.items ?? []).map((i) => (
            i.description === form.job.trim() || (doc.items?.length === 1)
              ? { ...i, ...line, id: i.id }
              : i
          ));
          await post(`/documents/${editId}/revisions`, { reason: "Khata correction", items });
        } else {
          await post("/documents", {
            doc_type: "BILL", customer_id: k.customer.id, customer_name: k.customer.name,
            phone: k.customer.phone, doc_date: form.date, items: [line],
          });
        }
      } else {
        if (amount <= 0) throw new Error("Enter a payment amount.");
        await post(`/customers/${k.customer.id}/khata-receipt`, {
          amount: String(amount), mode: form.mode, paid_on: form.date, notes: form.desc.trim() || null,
        });
      }
      clearForm(tab);
      setMsg({ error: "", ok: "Saved." });
      await khata.reload();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  function loadRow(row: KhataRow, mode: "edit" | "repeat") {
    if (row.kind === "JOB") {
      setTab("job");
      setEditId(mode === "edit" ? row.document_id : null);
      setForm({
        date: mode === "edit" ? row.date : today,
        job: row.name, desc: row.description.replace(/\s*·\s*[A-Z]{2,}.*$/, ""),
        qty: row.qty ?? "1", rate: row.rate ? String(Number(row.rate)) : "", payment: "", mode: "CASH",
      });
    } else {
      setTab("payment");
      setEditId(null);
      setForm({ date: today, job: "", desc: row.description, qty: "1", rate: "", payment: row.jama ? String(Number(row.jama)) : "", mode: "CASH" });
    }
  }

  async function addCustomer() {
    setMsg({ error: "", ok: "" });
    try {
      const invalid = customerIdentityError(newbie.name, newbie.phone);
      if (invalid) throw new Error(invalid);
      const c = await post<Customer>("/customers", { name: newbie.name.trim(), phone: newbie.phone.trim() });
      setNewOpen(false);
      setNewbie({ name: "", phone: "" });
      pick(c);
      setMsg({ error: "", ok: "Customer saved." });
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function share() {
    if (!selected) return;
    setMsg({ error: "", ok: "" });
    try {
      await shareKhataOnWhatsApp(selected, dateFrom, dateTo);
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  return (
    <>
      <section>
        <div className="row">
          <h2 style={{ margin: 0 }}>Vyapari Khata Book</h2>
          {can(me, "New Bill") && (
            <button className="secondary small" type="button" style={{ marginLeft: "auto" }} onClick={() => setNewOpen(true)}>+ New Customer</button>
          )}
        </div>
        <p className="muted">Search a customer, see work vs received, add a job or payment, then share the statement.</p>
        <Field label="Customer name or mobile number">
          <input value={q} onChange={(e) => { setQ(e.target.value); setSelected(null); }} placeholder="Type name or mobile" autoComplete="off" />
        </Field>
        {!selected && (
          <Table
            empty={q.trim().length < 2 ? "Type at least 2 characters." : "No match. Add a new customer if needed."}
            head={["Customer", "Mobile", ""]}
            rows={(matches.data?.items ?? []).map((c) => [c.name, c.phone,
              <button key={c.id} className="small" type="button" onClick={() => pick(c)}>Open khata</button>])}
          />
        )}
      </section>

      {k && (
        <>
          <section>
            <div className="row">
              <div>
                <h2 style={{ margin: 0 }}>{k.customer.name}</h2>
                <p className="muted">{k.customer.phone}{k.customer.address ? ` · ${k.customer.address}` : ""}</p>
              </div>
              {can(me, "Payments") && (
                <button className="small" type="button" disabled={outstanding <= 0} onClick={() => {
                  clearForm("payment");
                  setForm((f) => ({ ...f, payment: k.outstanding, desc: "Full balance settlement" }));
                }}>Receive Balance</button>
              )}
            </div>
            <div className="mwtiles" style={{ gridTemplateColumns: "repeat(3, minmax(0,1fr))" }}>
              <div className="mwtile" style={{ background: "#c84759" }}><small>Total work</small><b>{rs(k.total_work)}</b></div>
              <div className="mwtile" style={{ background: "#39936b" }}><small>Payment received</small><b>{rs(k.total_received)}</b></div>
              <div className="mwtile" style={{ background: "#202830" }}><small>{outstanding >= 0 ? "Total outstanding" : "Advance received"}</small><b>{rs(Math.abs(outstanding))}</b></div>
            </div>
          </section>

          <section>
            <h3 style={{ marginTop: 0 }}>Customer details</h3>
            <p className="muted">Update name or mobile here. Reprint the bill afterwards if the invoice name must change.</p>
            <CustomerEdit customer={k.customer} onSaved={() => void khata.reload()} />
          </section>

          <section>
            <div className="row">
              <h3 style={{ margin: 0 }}>{editId ? "Edit job" : tab === "job" ? "New job entry" : "Payment received"}</h3>
              <div className="tabs">
                <button className={tab === "job" ? "on" : ""} type="button" onClick={() => clearForm("job")}>Job / Udhari</button>
                <button className={tab === "payment" ? "on" : ""} type="button" onClick={() => clearForm("payment")}>Payment Mila</button>
              </div>
            </div>
            <div className="row">
              <Field label="Date"><input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></Field>
              {tab === "job" ? (
                <>
                  <Field label="Job name">
                    <input list="khata-jobs" value={form.job} onChange={(e) => { setForm({ ...form, job: e.target.value }); void lookupRate(e.target.value); }} placeholder="e.g. Flex Printing" />
                    <datalist id="khata-jobs">{jobOptions.map((n) => <option key={n} value={n} />)}</datalist>
                  </Field>
                  <Field label="Description (optional)"><input value={form.desc} onChange={(e) => setForm({ ...form, desc: e.target.value })} placeholder="Cutting, lamination, size…" /></Field>
                  <Field label="Qty."><input type="number" min="0.001" step="any" value={form.qty} onChange={(e) => setForm({ ...form, qty: e.target.value })} /></Field>
                  <Field label="Rate ₹"><input type="number" min="0" step="0.01" value={form.rate} onChange={(e) => setForm({ ...form, rate: e.target.value })} /></Field>
                </>
              ) : (
                <>
                  <Field label="Payment ₹"><input type="number" min="0.01" step="0.01" value={form.payment} onChange={(e) => setForm({ ...form, payment: e.target.value })} /></Field>
                  <Field label="Mode"><select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })}>{MODES.map((m) => <option key={m} value={m}>{modeLabel(m)}</option>)}</select></Field>
                  <Field label="Note (optional)"><input value={form.desc} onChange={(e) => setForm({ ...form, desc: e.target.value })} /></Field>
                </>
              )}
              <Field label="Amount"><div className="card" style={{ margin: 0, padding: "10px 12px" }}><b>{rs(amount)}</b></div></Field>
            </div>
            {rateHint && <p className="muted">{rateHint}</p>}
            <Msg error={khata.error || msg.error} ok={msg.ok} />
            <div className="row" style={{ marginTop: 8 }}>
              {editId && <button className="secondary" type="button" onClick={() => clearForm(tab)}>Cancel edit</button>}
              <button type="button" onClick={() => void saveEntry()}>{editId ? "Update entry" : "Save entry"}</button>
            </div>
          </section>

          <section>
            <div className="row">
              <h3 style={{ margin: 0 }}>Job & payment history</h3>
              <span className="muted">{k.items.length} entries</span>
            </div>
            <div className="row">
              <Field label="Period">
                <select value={period} onChange={(e) => setPeriodMode(e.target.value as "all" | "month" | "custom")}>
                  <option value="all">All history</option>
                  <option value="month">Current month</option>
                  <option value="custom">Custom dates</option>
                </select>
              </Field>
              <Field label="From"><input type="date" value={from} onChange={(e) => { setPeriod("custom"); setFrom(e.target.value); }} /></Field>
              <Field label="To"><input type="date" value={to} onChange={(e) => { setPeriod("custom"); setTo(e.target.value); }} /></Field>
              <Link className="btn secondary small" href={khataPrintUrl(k.customer.id, dateFrom, dateTo)}>Print / PDF</Link>
              <button className="small" type="button" onClick={() => void share()}>Share on WhatsApp</button>
            </div>
            <p className="muted">Opening {rs(k.opening)} · Period work {rs(k.period_work)} · Period received {rs(k.period_received)} · Closing {rs(k.closing)}</p>
            <Table
              head={["Date", "Job / Description", "Qty.", "Rate", "Udhari", "Jama", "Balance", ""]}
              rows={k.items.map((row, i) => [
                row.date.split("-").reverse().join("/"),
                <span key={`n${i}`}><b>{row.name}</b><div className="muted">{row.description}</div></span>,
                row.qty ?? "—",
                row.rate ? rs(row.rate) : "—",
                row.udhari ? rs(row.udhari) : "—",
                row.jama ? rs(row.jama) : "—",
                rs(row.balance),
                <div className="row" key={`a${i}`}>
                  {row.document_id && <Link className="btn small secondary" href={`/documents/${row.document_id}`}>Open</Link>}
                  {row.kind === "JOB" && can(me, "Edit Bill") && <button className="small secondary" type="button" onClick={() => loadRow(row, "edit")}>Edit</button>}
                  {row.kind === "JOB" && can(me, "New Bill") && <button className="small secondary" type="button" onClick={() => loadRow(row, "repeat")}>Repeat</button>}
                  {row.receipt_id && <Link className="btn small secondary" href={`/print/receipt/${row.receipt_id}`}>Receipt</Link>}
                </div>,
              ])}
            />
          </section>
        </>
      )}

      {newOpen && (
        <Modal title="New customer / vyapari" onClose={() => { setNewOpen(false); setMsg({ error: "", ok: "" }); }}>
          <form onSubmit={(e) => { e.preventDefault(); void addCustomer(); }}>
            <Field label="Name"><input required maxLength={200} value={newbie.name} onChange={(e) => setNewbie({ ...newbie, name: e.target.value })} /></Field>
            <Field label="Mobile number"><input type="tel" inputMode="numeric" required maxLength={15} value={newbie.phone} onChange={(e) => setNewbie({ ...newbie, phone: e.target.value })} /></Field>
            <Msg error={msg.error} />
            <button type="submit" style={{ marginTop: 10 }}>Save customer</button>
          </form>
        </Modal>
      )}
    </>
  );
}
