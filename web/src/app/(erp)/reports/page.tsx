"use client";

import { useState } from "react";
import { Field, Pager, Table } from "@/components/erp/kit";
import { useMe } from "@/components/erp/Shell";
import { dmy, get, modeLabel, rs, todayISO, useLoad } from "@/lib/erp";

type Monthly = { sales: string; bills: number; cancelled_bills: number; collection_gross: string; refunds: string; collection_net: string; daily: { date: string; bills: number; sales: string }[] };
type Modes = { modes: { mode: string; count: number; amount: string }[]; gross: string; refunds: string; net: string };
type Activity = { summary: { username: string; action: string; count: number }[]; total: number; items: { at: string; username: string; action: string; reference: string | null }[] };

export default function Reports() {
  const me = useMe();
  const [range, setRange] = useState({ date_from: todayISO().slice(0, 8) + "01", date_to: todayISO() });
  const [page, setPage] = useState(1);
  const key = JSON.stringify(range);
  const monthly = useLoad(() => get<Monthly>("/reports/monthly", range), [key]);
  const modes = useLoad(() => get<Modes>("/reports/collections-by-mode", range), [key]);
  const activity = useLoad(() => (me?.is_owner ? get<Activity>("/reports/staff-activity", { ...range, page }) : Promise.resolve(null)), [key, page]);
  const set = (k: keyof typeof range) => (e: { target: { value: string } }) => setRange((r) => ({ ...r, [k]: e.target.value }));
  const m = monthly.data;
  const max = Math.max(1, ...(m?.daily ?? []).map((d) => Number(d.sales)));

  return (
    <>
      <section>
        <h2>Reports</h2>
        <div className="row">
          <Field label="From"><input type="date" value={range.date_from} onChange={set("date_from")} /></Field>
          <Field label="To"><input type="date" value={range.date_to} onChange={set("date_to")} /></Field>
        </div>
      </section>
      {m && (
        <section>
          <div className="cards">
            <div className="card"><small>Sales</small><b>{rs(m.sales)}</b></div>
            <div className="card"><small>Bills</small><b>{m.bills}</b></div>
            <div className="card"><small>Cancelled bills</small><b>{m.cancelled_bills}</b></div>
            <div className="card"><small>Collection (gross)</small><b>{rs(m.collection_gross)}</b></div>
            <div className="card"><small>Refunds</small><b>{rs(m.refunds)}</b></div>
            <div className="card"><small>Collection (net)</small><b>{rs(m.collection_net)}</b></div>
          </div>
          <h3 style={{ marginTop: 14 }}>Daily sales</h3>
          {m.daily.map((d) => (
            <div key={d.date} className="mwbar"><span>{dmy(d.date).slice(0, 5)}</span>
              <div className="mwtrack"><div className="mwfill" style={{ width: `${(100 * Number(d.sales)) / max}%` }} /></div><span>{rs(d.sales)}</span></div>
          ))}
        </section>
      )}
      {modes.data && (
        <section>
          <h3>Collections by mode</h3>
          <Table head={["Mode", "Receipts", "Amount"]} rows={[
            ...modes.data.modes.map((x) => [modeLabel(x.mode), x.count, rs(x.amount)]),
            [<b key="g">Gross</b>, "", <b key="ga">{rs(modes.data.gross)}</b>],
            ["Refunds / reversals", "", `− ${rs(modes.data.refunds)}`],
            [<b key="n">Net</b>, "", <b key="na">{rs(modes.data.net)}</b>],
          ]} />
        </section>
      )}
      {activity.data && (
        <section>
          <h3>Staff activity</h3>
          <Table head={["User", "Action", "Count"]} rows={activity.data.summary.map((s) => [s.username, s.action, s.count])} />
          <details><summary>Activity log</summary>
            <Table head={["When", "User", "Action", "Reference"]} rows={activity.data.items.map((a) => [new Date(a.at).toLocaleString("en-IN"), a.username, a.action, a.reference ?? ""])} />
            <Pager page={page} total={activity.data.total} size={50} onPage={setPage} />
          </details>
        </section>
      )}
    </>
  );
}
