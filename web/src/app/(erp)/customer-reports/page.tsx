"use client";

import { useState } from "react";
import { Field, Table } from "@/components/erp/kit";
import { dmy, get, rs, todayISO, useLoad, waLink } from "@/lib/erp";

type Top = { name: string; phone: string; bills: number; sales: string };
type Inactive = { name: string; phone: string; last_bill: string; lifetime_sales: string };
type Ageing = { buckets: Record<string, string>; total: string };

export default function CustomerReports() {
  const [from, setFrom] = useState(`${todayISO().slice(0, 4)}-01-01`);
  const [days, setDays] = useState("90");
  const top = useLoad(() => get<Top[]>("/reports/top-customers", { date_from: from, date_to: todayISO() }), [from]);
  const inactive = useLoad(() => get<Inactive[]>("/reports/inactive-customers", { days }), [days]);
  const ageing = useLoad(() => get<Ageing>("/reports/outstanding-ageing", { page_size: 1 }));
  return (
    <>
      {ageing.data && (
        <section>
          <h2>Outstanding ageing · {rs(ageing.data.total)}</h2>
          <div className="cards">{Object.entries(ageing.data.buckets).map(([k, v]) => <div key={k} className="card"><small>{k} days</small><b>{rs(v)}</b></div>)}</div>
        </section>
      )}
      <section>
        <h2>Top customers</h2>
        <Field label="Since"><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Table head={["Customer", "Mobile", "Bills", "Sales"]} rows={(top.data ?? []).map((t) => [t.name, t.phone, t.bills, rs(t.sales)])} />
      </section>
      <section>
        <h2>Inactive customers</h2>
        <Field label="No bill in last (days)"><input type="number" min="1" value={days} onChange={(e) => setDays(e.target.value)} /></Field>
        <Table head={["Customer", "Mobile", "Last bill", "Lifetime sales", ""]}
          rows={(inactive.data ?? []).map((c) => [c.name, c.phone, dmy(c.last_bill), rs(c.lifetime_sales),
            <a key={c.phone} className="btn small secondary" target="_blank" rel="noreferrer" href={waLink(c.phone, `Dear ${c.name}, greetings from MadWits! We have new offers on printing. Reply to know more.`)}>WhatsApp</a>])} />
      </section>
    </>
  );
}
