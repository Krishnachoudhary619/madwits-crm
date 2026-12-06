"use client";

import Link from "next/link";
import { useState } from "react";
import { Field, Msg, Table } from "@/components/erp/kit";
import { Ledger } from "@/components/erp/Ledger";
import { can, useMe } from "@/components/erp/Shell";
import { dmy, errorMessage, get, post, rs, useLoad, waLink, type Paged } from "@/lib/erp";

const ENQ_STATUS = ["NEW_ENQUIRY", "FOLLOW_UP_PENDING", "CUSTOMER_REVISITED", "ORDER_CONFIRMED", "ORDER_LOST", "ON_HOLD", "NO_RESPONSE"];
const nice = (s: string) => s.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());

type Enquiry = { id: string; number: string; customer_name: string; phone: string; product: string; specification: string | null; quantity: string; committed_rate: string | null; status: string; follow_up_date: string | null; note: string | null; converted_document_id: string | null };

function Enquiries() {
  const [due, setDue] = useState(false);
  const { data, reload } = useLoad(() => get<Paged<Enquiry>>("/enquiries", { due }), [due]);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setMsg({ error: "", ok }); await reload(); } catch (e) { setMsg({ error: errorMessage(e), ok: "" }); }
  }
  return (
    <>
      <Ledger<Enquiry> title="New enquiry" path="/enquiries"
        fields={[{ key: "customer_name", label: "Customer" }, { key: "phone", label: "Mobile" }, { key: "product", label: "Product" },
          { key: "specification", label: "Specification" }, { key: "quantity", label: "Quantity", type: "number" },
          { key: "committed_rate", label: "Committed rate", type: "number" }, { key: "follow_up_date", label: "Follow-up date", type: "date" },
          { key: "note", label: "Note" }]}
        columns={[]} render={() => []} filters={{ page_size: "1" }} onSaved={() => void reload()} />
      <section>
        <div className="row"><h3 style={{ margin: 0 }}>Enquiries</h3>
          <label style={{ marginLeft: "auto" }}><input type="checkbox" checked={due} onChange={(e) => setDue(e.target.checked)} /> Follow-ups due</label></div>
        <Msg {...msg} />
        <Table head={["No", "Customer", "Product", "Qty", "Rate", "Follow-up", "Status", "Actions"]}
          rows={(data?.items ?? []).map((e) => [e.number, <>{e.customer_name}<br /><small>{e.phone}</small></>,
            <>{e.product}<br /><small>{e.specification}</small></>, Number(e.quantity), e.committed_rate ? rs(e.committed_rate) : "-", dmy(e.follow_up_date),
            <select key="s" value={e.status} onChange={(ev) => run(() => post(`/enquiries/${e.id}/status`, { status: ev.target.value }), "Status updated.")}>
              {ENQ_STATUS.map((s) => <option key={s} value={s}>{nice(s)}</option>)}</select>,
            <div className="row" key={e.id} style={{ gap: 4 }}>
              <a className="btn small secondary" target="_blank" rel="noreferrer" href={waLink(e.phone, `Dear ${e.customer_name}, following up on your enquiry for ${e.product} with MadWits.`)}>WhatsApp</a>
              {e.converted_document_id ? <Link className="btn small" href={`/documents/${e.converted_document_id}`}>Quotation</Link>
                : <button className="small" onClick={() => run(() => post(`/enquiries/${e.id}/convert`, {}), "Quotation created.")}>To quotation</button>}
            </div>])} />
      </section>
    </>
  );
}

type Approval = { id: string; requested_by: string; payload: { phone: string; lines: { description: string; discount: string; rate: string; quantity: string }[] }; at: string };

function Approvals() {
  const { data, reload } = useLoad(() => get<Approval[]>("/discount-approvals"));
  return (
    <section>
      <h3>Discount approvals</h3>
      <Table head={["When", "Requested by", "Customer mobile", "Lines", ""]}
        rows={(data ?? []).map((a) => [new Date(a.at).toLocaleString("en-IN"), a.requested_by, a.payload.phone,
          <small key="l">{a.payload.lines.map((l) => `${l.description}: qty ${l.quantity} × ${rs(l.rate)} − ${rs(l.discount)}`).join("; ")}</small>,
          <div className="row" key={a.id} style={{ gap: 4 }}>
            <button className="small" onClick={async () => { await post(`/discount-approvals/${a.id}/decide`, { approve: true }); await reload(); }}>Approve</button>
            <button className="small danger" onClick={async () => { await post(`/discount-approvals/${a.id}/decide`, { approve: false }); await reload(); }}>Reject</button>
          </div>])} />
    </section>
  );
}

type Followup = { id: string; document_id: string; number: string; customer_name: string; phone: string; total: string; next_date: string | null; notes: string | null; status: string };

function QuoteFollowups() {
  const { data, reload } = useLoad(() => get<Followup[]>("/quote-followups"));
  const quotes = useLoad(() => get<Paged<{ id: string; number: string; customer_name: string }>>("/documents", { doc_type: "QUOTATION", status: "ACTIVE", page_size: 200 }));
  const [f, setF] = useState({ document_id: "", next_date: "", notes: "" });
  return (
    <section>
      <h3>Quotation follow-ups</h3>
      <div className="row">
        <Field label="Quotation"><select value={f.document_id} onChange={(e) => setF({ ...f, document_id: e.target.value })}><option value="">Select</option>
          {(quotes.data?.items ?? []).map((q) => <option key={q.id} value={q.id}>{q.number} · {q.customer_name}</option>)}</select></Field>
        <Field label="Next follow-up"><input type="date" value={f.next_date} onChange={(e) => setF({ ...f, next_date: e.target.value })} /></Field>
        <Field label="Notes"><input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        <button style={{ alignSelf: "flex-end" }} disabled={!f.document_id} onClick={async () => { await post("/quote-followups", { ...f, next_date: f.next_date || null }); setF({ document_id: "", next_date: "", notes: "" }); await reload(); }}>Add</button>
      </div>
      <Table head={["Quotation", "Customer", "Total", "Next", "Notes", ""]}
        rows={(data ?? []).map((x) => [<Link key={x.id} href={`/documents/${x.document_id}`}>{x.number}</Link>, x.customer_name, rs(x.total), dmy(x.next_date), x.notes ?? "",
          <a key="w" className="btn small secondary" target="_blank" rel="noreferrer" href={waLink(x.phone, `Dear ${x.customer_name}, following up on MadWits quotation ${x.number}.`)}>WhatsApp</a>])} />
    </section>
  );
}

function Traders() {
  const { data: traders } = useLoad(() => get<{ id: string; name: string }[]>("/traders", { active_only: true }));
  const { data: depts } = useLoad(() => get<{ id: string; name: string }[]>("/departments", { active_only: true }));
  const options = (traders ?? []).map((t) => ({ value: t.id, label: t.name }));
  const me = useMe();
  return (
    <>
      {me?.is_owner && (
        <Ledger<{ product: string; rate: string; trader_id: string }> title="Trader special rates" path="/trader-rates"
          fields={[{ key: "trader_id", label: "Trader", options }, { key: "product", label: "Product exact name" }, { key: "rate", label: "Rate per unit", type: "number" }]}
          columns={["Trader", "Product", "Rate"]}
          render={(r) => [traders?.find((t) => t.id === r.trader_id)?.name ?? "", r.product, rs(r.rate)]} />
      )}
      <Ledger<{ number: string; work_date: string; trader: string; product: string; quantity: string; rate: string | null; amount: string | null; status: string }>
        title="Trader work ledger" path="/trader-work"
        fields={[{ key: "work_date", label: "Date", type: "date" }, { key: "trader_id", label: "Trader", options }, { key: "product", label: "Product" },
          { key: "quantity", label: "Quantity", type: "number" }, { key: "department_id", label: "Department", options: (depts ?? []).map((d) => ({ value: d.id, label: d.name })) }]}
        columns={["No", "Date", "Trader", "Product", "Qty", "Rate", "Amount", "Status"]}
        render={(w) => [w.number, dmy(w.work_date), w.trader, w.product, Number(w.quantity), w.rate ? rs(w.rate) : "-", w.amount ? rs(w.amount) : "-", nice(w.status)]} />
    </>
  );
}

export default function Advanced() {
  const me = useMe();
  const tabs = [
    ["enquiries", "Enquiries", can(me, "Quotation") || can(me, "New Bill")],
    ["followups", "Quote follow-ups", can(me, "Quotation")],
    ["approvals", "Discount approvals", !!me?.is_owner],
    ["traders", "Traders", can(me, "Purchases")],
  ].filter((t) => t[2]) as [string, string, boolean][];
  const [tab, setTab] = useState(tabs[0]?.[0] ?? "");
  return (
    <>
      <div className="tabs">{tabs.map(([k, n]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{n}</button>)}</div>
      {tab === "enquiries" && <Enquiries />}
      {tab === "followups" && <QuoteFollowups />}
      {tab === "approvals" && <Approvals />}
      {tab === "traders" && <Traders />}
    </>
  );
}
