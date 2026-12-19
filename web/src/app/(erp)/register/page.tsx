"use client";

import Link from "next/link";
import { useState } from "react";
import { customerEditHref } from "@/components/erp/CustomerEdit";
import { DocumentForm } from "@/components/erp/DocumentForm";
import { can, useMe } from "@/components/erp/Shell";
import { Field, Modal, Msg, Pager, Status, Table } from "@/components/erp/kit";
import { shareDocumentOnWhatsApp } from "@/lib/documentShare";
import { toLines, type Doc } from "@/lib/docs";
import { dmy, errorMessage, get, post, rs, useLoad, type Paged } from "@/lib/erp";

const CANCEL_TYPES: [string, string][] = [
  ["UNPAID_CANCELLATION", "Unpaid cancellation"], ["REFUND_COMPLETED", "Refund completed"],
  ["DUPLICATE_PAYMENT_ENTRY", "Duplicate payment entry"],
];

export default function Register() {
  const me = useMe();
  const [f, setF] = useState({ q: "", date_from: "", date_to: "", status: "", doc_type: "BILL" });
  const [page, setPage] = useState(1);
  const [actionErr, setActionErr] = useState("");
  const [actionOk, setActionOk] = useState("");
  const [modal, setModal] = useState<"" | "revise" | "cancel">("");
  const [activeDoc, setActiveDoc] = useState<Doc | null>(null);
  const [form, setForm] = useState<Record<string, string>>({ adjustment_type: "UNPAID_CANCELLATION", reason: "" });
  const { data, error, reload } = useLoad(() => get<Paged<Doc>>("/documents", { ...f, page }), [JSON.stringify(f), page]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setPage(1); setF((x) => ({ ...x, [k]: e.target.value })); };
  const setFormField = (k: string) => (e: { target: { value: string } }) => setForm((x) => ({ ...x, [k]: e.target.value }));

  async function share(id: string) {
    setActionErr("");
    setActionOk("");
    try {
      await shareDocumentOnWhatsApp(id);
    } catch (e) {
      setActionErr(errorMessage(e));
    }
  }

  async function openDocModal(id: string, kind: "revise" | "cancel") {
    setActionErr("");
    setActionOk("");
    try {
      const doc = await get<Doc>(`/documents/${id}`);
      setActiveDoc(doc);
      setForm({ adjustment_type: "UNPAID_CANCELLATION", reason: "" });
      setModal(kind);
    } catch (e) {
      setActionErr(errorMessage(e));
    }
  }

  function closeModal() {
    setModal("");
    setActiveDoc(null);
  }

  async function confirmCancel() {
    if (!activeDoc) return;
    setActionErr("");
    setActionOk("");
    try {
      await post(`/documents/${activeDoc.id}/cancel`, {
        reason: form.reason ?? "",
        adjustment_type: form.adjustment_type,
      });
      closeModal();
      setActionOk("Cancelled.");
      await reload();
    } catch (e) {
      setActionErr(errorMessage(e));
    }
  }

  return (
    <>
      <section>
        <h2>Sales Register</h2>
        <div className="row">
          <Field label="Search bill, customer or mobile"><input value={f.q} onChange={set("q")} /></Field>
          <Field label="From"><input type="date" value={f.date_from} onChange={set("date_from")} /></Field>
          <Field label="To"><input type="date" value={f.date_to} onChange={set("date_to")} /></Field>
          <Field label="Type"><select value={f.doc_type} onChange={set("doc_type")}><option value="BILL">Bills</option><option value="QUOTATION">Quotations</option></select></Field>
          <Field label="Status"><select value={f.status} onChange={set("status")}><option value="">All</option><option value="ACTIVE">Active</option><option value="CANCELLED">Cancelled</option></select></Field>
        </div>
        <Msg error={error || actionErr} ok={actionOk} />
        <Table
          head={["No", "Date", "Customer", "Mobile", "Total", "Received", "Balance", "Status", "Actions"]}
          rows={(data?.items ?? []).map((d) => {
            const bill = d.doc_type === "BILL";
            const active = d.status === "ACTIVE";
            return [
              <Link key={d.id} href={`/documents/${d.id}`}><b>{d.number}</b></Link>, dmy(d.doc_date), d.customer_name, d.customer_phone,
              rs(d.total), rs(d.received), rs(d.balance), <Status key="s" value={d.status === "ACTIVE" ? (d.payment_status ?? "ACTIVE") : d.status} />,
              <div className="row" key="a">
                <Link className="btn small" href={`/documents/${d.id}`}>Open</Link>
                <Link className="btn small secondary" href={customerEditHref(d.customer_id)}>Customer</Link>
                <Link className="btn small secondary" href={`/print/${d.id}`}>Print</Link>
                <button className="small secondary" type="button" onClick={() => void share(d.id)}>WhatsApp</button>
                {active && can(me, bill ? "Edit Bill" : "Quotation") && (
                  <button className="small secondary" type="button" onClick={() => void openDocModal(d.id, "revise")}>Edit</button>
                )}
                {active && me?.is_owner && (
                  <button className="small danger" type="button" onClick={() => void openDocModal(d.id, "cancel")}>Cancel</button>
                )}
                <Link className="btn small secondary" href={`/bills/new?from=${d.id}`}>Repeat</Link>
              </div>,
            ];
          })}
        />
        {data && <Pager page={page} total={data.total} size={data.page_size} onPage={setPage} />}
      </section>

      {modal === "revise" && activeDoc && (
        <Modal title={`Revise ${activeDoc.number}`} onClose={closeModal}>
          <DocumentForm
            mode="REVISION"
            documentId={activeDoc.id}
            onSaved={() => {
              closeModal();
              void reload();
              setActionOk("Revision saved.");
            }}
            initial={{
              phone: activeDoc.customer_phone,
              customer_name: activeDoc.customer_name,
              address: activeDoc.customer_address ?? "",
              delivery_date: activeDoc.delivery_date ?? "",
              items: toLines(activeDoc.items ?? [], true),
            }}
          />
        </Modal>
      )}
      {modal === "cancel" && activeDoc && (
        <Modal title={`Cancel ${activeDoc.number}`} onClose={closeModal}>
          <p className="warn">Cancelling reverses ₹{activeDoc.received} received and cancels open jobs. This cannot be undone.</p>
          <Field label="Reason"><input value={form.reason ?? ""} onChange={setFormField("reason")} /></Field>
          <Field label="Payment adjustment">
            <select value={form.adjustment_type} onChange={setFormField("adjustment_type")}>
              {CANCEL_TYPES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
            </select>
          </Field>
          <button className="danger" style={{ marginTop: 10 }} type="button" onClick={() => void confirmCancel()}>Confirm cancellation</button>
        </Modal>
      )}
    </>
  );
}