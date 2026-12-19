"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { CustomerEdit } from "@/components/erp/CustomerEdit";
import { Field, Msg, Status, Table } from "@/components/erp/kit";
import { useMe } from "@/components/erp/Shell";
import { dmy, errorMessage, get, post, rs, useLoad, type Paged } from "@/lib/erp";
import type { Doc } from "@/lib/docs";

type Customer = { id: string; name: string; phone: string; address: string | null; business_name?: string | null };
type Profile = Customer & {
  lifetime_sales: string; received: string; outstanding: string; bill_count: number; credit_limit: string | null;
  special_rates: { id: string; description: string; rate: string }[]; documents: Doc[];
};

export default function Customers() {
  const me = useMe();
  const params = useSearchParams();
  const fromUrl = params.get("id");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(fromUrl);
  const [limit, setLimit] = useState("");
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const list = useLoad(() => (q.trim().length >= 2 ? get<Paged<Customer>>("/customers", { q }) : Promise.resolve(null)), [q]);
  const profile = useLoad(() => (selected ? get<Profile>(`/customers/${selected}`) : Promise.resolve(null)), [selected]);
  const p = profile.data;

  useEffect(() => {
    if (fromUrl) setSelected(fromUrl);
  }, [fromUrl]);

  async function saveLimit() {
    try {
      await post(`/customers/${selected}/credit-limit`, { limit_amount: limit === "" ? null : limit }, "PUT");
      setMsg({ error: "", ok: "Credit limit saved." });
      await profile.reload();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  return (
    <>
      <section>
        <h2>Customer Search</h2>
        <Field label="Mobile number or name"><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} /></Field>
        <Table head={["Customer", "Mobile", "Address", ""]} empty="Type at least 2 characters."
          rows={(list.data?.items ?? []).map((c) => [c.name, c.phone, c.address ?? "",
            <button key={c.id} className="small" onClick={() => setSelected(c.id)}>Open</button>])} />
      </section>
      {p && (
        <section>
          <h2>{p.name} · {p.phone}</h2>
          <p className="muted">{p.address}</p>
          <h3>Customer details</h3>
          <p className="muted">Save here, then reprint the invoice if the name on the bill needs to change.</p>
          <CustomerEdit customer={p} onSaved={() => void profile.reload()} />
          <div className="cards">
            <div className="card"><small>Bills</small><b>{p.bill_count}</b></div>
            <div className="card"><small>Lifetime sales</small><b>{rs(p.lifetime_sales)}</b></div>
            <div className="card"><small>Received</small><b>{rs(p.received)}</b></div>
            <div className="card"><small>Outstanding</small><b>{rs(p.outstanding)}</b></div>
            <div className="card"><small>Credit limit</small><b>{p.credit_limit ? rs(p.credit_limit) : "None"}</b></div>
          </div>
          {me?.is_owner && (
            <div className="row" style={{ margin: "10px 0" }}>
              <Field label="Set credit limit (blank = none)"><input type="number" min="0" value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
              <button onClick={saveLimit} style={{ alignSelf: "flex-end" }}>Save limit</button>
            </div>
          )}
          <Msg {...msg} />
          {p.special_rates.length > 0 && (
            <><h3>Special rates</h3><Table head={["Item", "Rate"]} rows={p.special_rates.map((s) => [s.description, rs(s.rate)])} /></>
          )}
          <h3 style={{ marginTop: 12 }}>Order history</h3>
          <Table head={["No", "Type", "Date", "Total", "Received", "Balance", "Status"]}
            rows={p.documents.map((d) => [<Link key={d.id} href={`/documents/${d.id}`}>{d.number}</Link>, d.doc_type,
              dmy(d.doc_date), rs(d.total), rs(d.received), rs(d.balance), <Status key="s" value={d.status} />])} />
        </section>
      )}
    </>
  );
}
