"use client";

import { routeId } from "@/lib/routeId";
import Link from "next/link";
import { use, useState } from "react";
import { customerEditHref } from "@/components/erp/CustomerEdit";
import { DocumentForm } from "@/components/erp/DocumentForm";
import { Field, Modal, Msg, Status, Table } from "@/components/erp/kit";
import { can, useMe } from "@/components/erp/Shell";
import { dmy, errorMessage, get, MODES, modeLabel, post, rs, todayISO, useLoad } from "@/lib/erp";
import { copyDocumentShareText, shareDocumentOnWhatsApp } from "@/lib/documentShare";
import { toLines, type Doc } from "@/lib/docs";

const CANCEL_TYPES: [string, string][] = [
  ["UNPAID_CANCELLATION", "Unpaid cancellation"], ["REFUND_COMPLETED", "Refund completed"],
  ["DUPLICATE_PAYMENT_ENTRY", "Duplicate payment entry"],
];

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const id = routeId(use(params).id);
  const me = useMe();
  const { data: doc, error, reload } = useLoad(() => get<Doc>(`/documents/${id}`), [id]);
  const [modal, setModal] = useState<"" | "pay" | "cancel" | "convert" | "revise">("");
  const [form, setForm] = useState<Record<string, string>>({ mode: "CASH", adjustment_type: "UNPAID_CANCELLATION" });
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const set = (k: string) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  if (!doc) return <Msg error={error} />;
  const bill = doc.doc_type === "BILL";
  const active = doc.status === "ACTIVE";

  async function act(fn: () => Promise<unknown>, ok: string) {
    setMsg({ error: "", ok: "" });
    try {
      await fn();
      setModal("");
      setMsg({ error: "", ok });
      await reload();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function share() {
    setMsg({ error: "", ok: "" });
    try {
      await shareDocumentOnWhatsApp(id);
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function copyShare() {
    setMsg({ error: "", ok: "" });
    try {
      await copyDocumentShareText(id);
      setMsg({ error: "", ok: "Message copied — paste it in WhatsApp." });
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  return (
    <>
      <section>
        <div className="row">
          <h2 style={{ margin: 0 }}>{bill ? "Bill" : "Quotation"} {doc.number}</h2>
          <Status value={doc.status} />
          {doc.payment_status && <span className="pill">{doc.payment_status.replace("_", " ")}</span>}
        </div>
        <p>
          <b>{doc.customer_name}</b> · {doc.customer_phone}{doc.customer_address ? ` · ${doc.customer_address}` : ""}<br />
          Date {dmy(doc.doc_date)} · Delivery {dmy(doc.delivery_date)}
        </p>
        <div className="cards">
          <div className="card"><small>Total</small><b>{rs(doc.total)}</b></div>
          {bill && <div className="card"><small>Received</small><b>{rs(doc.received)}</b></div>}
          {bill && <div className="card"><small>Balance</small><b>{rs(doc.balance)}</b></div>}
        </div>
        <div className="row noprint" style={{ marginTop: 12 }}>
          <Link className="btn" href={`/print/${id}`}>Print colour</Link>
          <Link className="btn secondary" href={`/print/${id}?letterhead=1`}>Print on letterhead</Link>
          <button className="secondary" onClick={share}>WhatsApp</button>
          <button className="secondary" onClick={copyShare}>Copy message</button>
          {bill && active && can(me, "Payments") && Number(doc.balance) > 0 && <button onClick={() => setModal("pay")}>Receive payment</button>}
          {active && can(me, bill ? "Edit Bill" : "Quotation") && <button className="secondary" onClick={() => setModal("revise")}>Revise</button>}
          {!bill && active && can(me, "New Bill") && <button onClick={() => setModal("convert")}>Convert to bill</button>}
          <Link className="btn secondary" href={customerEditHref(doc.customer_id)}>Edit customer</Link>
          {can(me, "New Bill") && <Link className="btn secondary" href={`/bills/new?from=${id}`}>Repeat</Link>}
          {active && me?.is_owner && <button className="danger" onClick={() => setModal("cancel")}>Cancel</button>}
        </div>
        <Msg {...msg} />
      </section>
      <section>
        <h3>Items</h3>
        <Table
          head={["Sr.", "Item", "Size", "Qty", "Rate", "Discount", "Design", "Amount", "Job"]}
          rows={(doc.items ?? []).map((i, k) => {
            const job = doc.jobs?.find((j) => j.document_item_id === i.id);
            return [k + 1, <>{i.description}<br /><small>{[i.material, i.finish].filter(Boolean).join(" · ")}</small></>,
              i.size_text ?? "", Number(i.quantity), rs(i.rate), rs(i.discount), rs(i.design_charge), rs(i.amount),
              job ? <><small>{job.job_number}</small><br /><Status value={job.status} /></> : "-"];
          })}
        />
      </section>
      {bill && (
        <section>
          <h3>Receipts</h3>
          <Table head={["Receipt", "Date", "Mode", "Reference", "Amount"]}
            rows={(doc.receipts ?? []).map((r) => [r.number, dmy(r.paid_on), modeLabel(r.mode), r.reference ?? "", rs(r.amount)])} />
        </section>
      )}
      {!!doc.revisions?.length && (
        <section>
          <h3>Revision history</h3>
          <Table head={["When", "Reason", "Old total", "New total"]}
            rows={doc.revisions.map((r) => [new Date(r.at).toLocaleString("en-IN"), r.reason, rs(r.old_total), rs(r.new_total)])} />
        </section>
      )}

      {modal === "revise" && (
        <Modal title={`Revise ${doc.number}`} onClose={() => setModal("")}>
          <DocumentForm mode="REVISION" documentId={id} onSaved={() => { setModal(""); void reload(); }} initial={{
            phone: doc.customer_phone, customer_name: doc.customer_name, address: doc.customer_address ?? "",
            delivery_date: doc.delivery_date ?? "", items: toLines(doc.items ?? [], true) }} />
        </Modal>
      )}
      {modal === "pay" && (
        <Modal title={`Receive payment · balance ${rs(doc.balance)}`} onClose={() => setModal("")}>
          <div className="row">
            <Field label="Amount"><input type="number" min="0" value={form.amount ?? doc.balance} onChange={set("amount")} /></Field>
            <Field label="Mode"><select value={form.mode} onChange={set("mode")}>{MODES.map((m) => <option key={m} value={m}>{modeLabel(m)}</option>)}</select></Field>
          </div>
          <div className="row">
            <Field label="Date"><input type="date" value={form.paid_on ?? todayISO()} onChange={set("paid_on")} /></Field>
            <Field label="Reference"><input value={form.reference ?? ""} onChange={set("reference")} /></Field>
          </div>
          <Msg error={msg.error} />
          <button style={{ marginTop: 10 }} onClick={() => act(() => post("/payments", {
            document_id: id, amount: form.amount ?? doc.balance, mode: form.mode,
            paid_on: form.paid_on ?? todayISO(), reference: form.reference || null }), "Payment saved.")}>Save payment</button>
        </Modal>
      )}
      {modal === "cancel" && (
        <Modal title={`Cancel ${doc.number}`} onClose={() => setModal("")}>
          <p className="warn">Cancelling reverses ₹{doc.received} received and cancels open jobs. This cannot be undone.</p>
          <Field label="Reason"><input value={form.reason ?? ""} onChange={set("reason")} /></Field>
          <Field label="Payment adjustment">
            <select value={form.adjustment_type} onChange={set("adjustment_type")}>{CANCEL_TYPES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
          </Field>
          <Msg error={msg.error} />
          <button className="danger" style={{ marginTop: 10 }} onClick={() => act(() => post(`/documents/${id}/cancel`, {
            reason: form.reason ?? "", adjustment_type: form.adjustment_type }), "Cancelled.")}>Confirm cancellation</button>
        </Modal>
      )}
      {modal === "convert" && (
        <Modal title={`Convert ${doc.number} to bill`} onClose={() => setModal("")}>
          <div className="row">
            <Field label="Delivery date"><input type="date" value={form.delivery_date ?? todayISO()} onChange={set("delivery_date")} /></Field>
            <Field label="Advance"><input type="number" min="0" value={form.advance ?? "0"} onChange={set("advance")} /></Field>
            <Field label="Mode"><select value={form.mode} onChange={set("mode")}>{MODES.map((m) => <option key={m} value={m}>{modeLabel(m)}</option>)}</select></Field>
          </div>
          <Msg error={msg.error} />
          <button style={{ marginTop: 10 }} onClick={async () => {
            try {
              const b = await post<{ id: string }>(`/documents/${id}/convert`, {
                delivery_date: form.delivery_date ?? todayISO(), advance: form.advance ?? "0", advance_mode: form.mode });
              window.location.href = "/crm/documents/" + b.id;
            } catch (e) { setMsg({ error: errorMessage(e), ok: "" }); }
          }}>Create bill</button>
        </Modal>
      )}
    </>
  );
}
