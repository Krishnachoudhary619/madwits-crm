"use client";

import Link from "next/link";
import { useState } from "react";
import { Field, Msg, Pager, Status, Table } from "@/components/erp/kit";
import { dmy, get, rs, useLoad, waLink, type Paged } from "@/lib/erp";
import type { Doc } from "@/lib/docs";

export default function Register() {
  const [f, setF] = useState({ q: "", date_from: "", date_to: "", status: "", doc_type: "BILL" });
  const [page, setPage] = useState(1);
  const { data, error } = useLoad(() => get<Paged<Doc>>("/documents", { ...f, page }), [JSON.stringify(f), page]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setPage(1); setF((x) => ({ ...x, [k]: e.target.value })); };

  async function share(id: string) {
    const r = await get<{ text: string; phone: string }>(`/documents/${id}/share-text`);
    window.open(waLink(r.phone, r.text), "_blank");
  }

  return (
    <section>
      <h2>Sales Register</h2>
      <div className="row">
        <Field label="Search bill, customer or mobile"><input value={f.q} onChange={set("q")} /></Field>
        <Field label="From"><input type="date" value={f.date_from} onChange={set("date_from")} /></Field>
        <Field label="To"><input type="date" value={f.date_to} onChange={set("date_to")} /></Field>
        <Field label="Type"><select value={f.doc_type} onChange={set("doc_type")}><option value="BILL">Bills</option><option value="QUOTATION">Quotations</option></select></Field>
        <Field label="Status"><select value={f.status} onChange={set("status")}><option value="">All</option><option value="ACTIVE">Active</option><option value="CANCELLED">Cancelled</option></select></Field>
      </div>
      <Msg error={error} />
      <Table
        head={["No", "Date", "Customer", "Mobile", "Total", "Received", "Balance", "Status", "Actions"]}
        rows={(data?.items ?? []).map((d) => [
          <Link key={d.id} href={`/documents/${d.id}`}><b>{d.number}</b></Link>, dmy(d.doc_date), d.customer_name, d.customer_phone,
          rs(d.total), rs(d.received), rs(d.balance), <Status key="s" value={d.status === "ACTIVE" ? (d.payment_status ?? "ACTIVE") : d.status} />,
          <div className="row" key="a">
            <Link className="btn small" href={`/documents/${d.id}`}>Open</Link>
            <Link className="btn small secondary" href={`/print/${d.id}`}>Print</Link>
            <button className="small secondary" onClick={() => share(d.id)}>WhatsApp</button>
            <Link className="btn small secondary" href={`/bills/new?from=${d.id}`}>Repeat</Link>
          </div>,
        ])}
      />
      {data && <Pager page={page} total={data.total} size={data.page_size} onPage={setPage} />}
    </section>
  );
}
