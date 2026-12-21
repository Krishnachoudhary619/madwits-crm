"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { customerEditHref } from "@/components/erp/CustomerEdit";
import { Field, Msg, Pager, Table } from "@/components/erp/kit";
import { useMe } from "@/components/erp/Shell";
import { shareReceiptOnWhatsApp } from "@/lib/documentShare";
import { dmy, errorMessage, get, MODES, modeLabel, post, rs, todayISO, useLoad, type Paged } from "@/lib/erp";

type Receipt = { id: string; number: string; document_id: string; bill_number: string; customer_id: string; customer_name: string; amount: string; mode: string; reference: string | null; paid_on: string };
type Due = { document_id: string; number: string; doc_date: string; customer_id: string; customer_name: string; customer_phone: string; balance: string; age_days: number };

export default function PaymentsPage() {
  return <Suspense><Payments /></Suspense>;
}

function Payments() {
  const me = useMe();
  const params = useSearchParams();
  const today = todayISO();
  const [f, setF] = useState({
    date_from: params.get("date_from") || `${today.slice(0, 8)}01`,
    date_to: params.get("date_to") || today,
    mode: params.get("mode") || "",
  });
  const [page, setPage] = useState(1);
  const [duePage, setDuePage] = useState(1);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const receipts = useLoad(() => get<Paged<Receipt>>("/payments", { ...f, page }), [JSON.stringify(f), page]);
  const due = useLoad(() => get<{ items: Due[]; count: number; total: string }>("/reports/outstanding-ageing", { page: duePage }), [duePage]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));

  async function whatsappReceipt(id: string) {
    setMsg({ error: "", ok: "" });
    try {
      await shareReceiptOnWhatsApp(id);
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function refund(r: Receipt) {
    const amount = prompt(`Refund amount for ${r.number} (max ${r.amount})`, r.amount);
    if (!amount) return;
    const reason = prompt("Reason for refund");
    if (!reason) return;
    try {
      await post("/payment-adjustments", { receipt_id: r.id, amount, reason });
      setMsg({ error: "", ok: "Refund recorded." });
      await receipts.reload();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  return (
    <>
      <section>
        <h2>Pending payments · {due.data ? rs(due.data.total) : "…"}</h2>
        <Table head={["Bill", "Date", "Customer", "Mobile", "Age", "Balance", ""]}
          rows={(due.data?.items ?? []).map((d) => [d.number, dmy(d.doc_date), d.customer_name, d.customer_phone, `${d.age_days} days`, rs(d.balance),
            <div className="row" key={d.document_id}>
              <Link className="btn small" href={`/documents/${d.document_id}`}>Receive</Link>
              <Link className="btn small secondary" href={customerEditHref(d.customer_id)}>Customer</Link>
            </div>])} />
        {due.data && <Pager page={duePage} total={due.data.count} size={50} onPage={setDuePage} />}
      </section>
      <section>
        <div className="row">
          <h2 style={{ margin: 0 }}>Receipts</h2>
          <div className="mwtile" style={{ background: "#39936b", minHeight: 0, padding: "10px 14px", marginLeft: "auto" }}>
            <small>Total received</small>
            <b>{receipts.data ? rs(receipts.data.amount_total) : "…"}</b>
          </div>
        </div>
        <p className="muted">This total is for the dates and mode below, across every page. Use it for the daily diary.</p>
        <div className="row">
          <Field label="From"><input type="date" value={f.date_from} onChange={set("date_from")} /></Field>
          <Field label="To"><input type="date" value={f.date_to} onChange={set("date_to")} /></Field>
          <Field label="Mode"><select value={f.mode} onChange={set("mode")}><option value="">All</option>{MODES.map((m) => <option key={m} value={m}>{modeLabel(m)}</option>)}</select></Field>
        </div>
        <Msg {...msg} />
        <Table head={["Receipt", "Date", "Bill", "Customer", "Mode", "Reference", "Amount", "Actions"]}
          rows={(receipts.data?.items ?? []).map((r) => [r.number, dmy(r.paid_on),
            <Link key={r.id} href={`/documents/${r.document_id}`}>{r.bill_number}</Link>, r.customer_name, modeLabel(r.mode), r.reference ?? "", rs(r.amount),
            <div className="row" key={`a-${r.id}`}>
              <Link className="btn small secondary" href={customerEditHref(r.customer_id)}>Customer</Link>
              <Link className="btn small secondary" href={`/print/receipt/${r.id}`}>Print</Link>
              <button className="small secondary" type="button" onClick={() => void whatsappReceipt(r.id)}>WhatsApp</button>
              {me?.is_owner && <button className="small secondary" type="button" onClick={() => refund(r)}>Refund</button>}
            </div>])} />
        {receipts.data && <Pager page={page} total={receipts.data.total} size={receipts.data.page_size} onPage={setPage} />}
      </section>
    </>
  );
}
