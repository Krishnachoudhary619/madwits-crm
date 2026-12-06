"use client";

import { useState } from "react";
import { Field, Table } from "@/components/erp/kit";
import { get, rs, todayISO, useLoad } from "@/lib/erp";

type Row = { number: string; customer_name: string; total: string; reason: string; adjustment_type: string; reversed_amount: string; by: string; at: string };

export default function Cancellations() {
  const [range, setRange] = useState({ date_from: `${todayISO().slice(0, 4)}-01-01`, date_to: todayISO() });
  const { data } = useLoad(() => get<Row[]>("/reports/cancellations", range), [JSON.stringify(range)]);
  return (
    <section>
      <h2>Cancellation Report</h2>
      <div className="row">
        <Field label="From"><input type="date" value={range.date_from} onChange={(e) => setRange((r) => ({ ...r, date_from: e.target.value }))} /></Field>
        <Field label="To"><input type="date" value={range.date_to} onChange={(e) => setRange((r) => ({ ...r, date_to: e.target.value }))} /></Field>
      </div>
      <Table head={["Bill", "Customer", "Total", "Reason", "Adjustment", "Reversed", "By", "When"]}
        rows={(data ?? []).map((c) => [c.number, c.customer_name, rs(c.total), c.reason, c.adjustment_type.replace(/_/g, " ").toLowerCase(),
          rs(c.reversed_amount), c.by, new Date(c.at).toLocaleString("en-IN")])} />
    </section>
  );
}
