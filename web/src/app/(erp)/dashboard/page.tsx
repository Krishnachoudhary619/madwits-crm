"use client";

import Link from "next/link";
import { can, useMe } from "@/components/erp/Shell";
import { Msg, Table } from "@/components/erp/kit";
import { dmy, get, label, rs, todayISO, useLoad } from "@/lib/erp";

type Brief = { id: string; bill_number: string; customer_name: string; description: string; department: string; due_date: string | null; status: string };
type Summary = {
  tiles: Record<string, string | number> | null;
  departments: { department: string; count: number }[];
  ready: number;
  week: { date: string; sales: string }[];
  months: { month: string; sales: string }[];
  call_pending: Brief[];
  in_progress: Brief[];
};

const TILES: [string, string, string][] = [
  ["today_sales", "Today Sales", "#0796b6"], ["today_collection", "Today Collection", "#39936b"],
  ["monthly_sales", "Monthly Sales", "#3589c8"], ["outstanding", "Outstanding", "#c84759"],
  ["total_customers", "Total Customers", "#7559a8"], ["today_bills", "Today Bills", "#168b81"],
];
const DONUT: Record<string, string> = {
  Designing: "#e5b329", "Digital Printing": "#3589c8", "Flex & Vinyl": "#916cc9", Outsource: "#e39452",
};
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export default function Dashboard() {
  const me = useMe();
  const { data, error } = useLoad(() => get<Summary>("/dashboard/summary"), [], 15000);
  const today = todayISO();
  if (!data) return <Msg error={error} />;

  const groups: [string, string, number][] = [];
  let other = 0;
  for (const d of data.departments) {
    if (DONUT[d.department]) groups.push([d.department === "Outsource" ? "Outside Printing" : d.department, DONUT[d.department], d.count]);
    else other += d.count;
  }
  groups.push(["Ready", "#39936b", data.ready], ["Other", "#77808d", other]);
  const total = groups.reduce((a, g) => a + g[2], 0);
  let acc = 0;
  const parts = groups.filter((g) => g[2]).map((g) => {
    const s = (acc / total) * 100;
    acc += g[2];
    return `${g[1]} ${s}% ${(acc / total) * 100}%`;
  });
  const weekMax = Math.max(1, ...data.week.map((w) => Number(w.sales)));
  const monthMax = Math.max(1, ...data.months.map((m) => Number(m.sales)));

  return (
    <>
      <div className="row">
        <h2 style={{ margin: 0 }}>Business Dashboard</h2>
        <span style={{ marginLeft: "auto" }} className="mwsub">{dmy(today)} · Production refreshed {new Date().toLocaleTimeString("en-IN")}</span>
      </div>
      {data.tiles && (
        <div className="mwtiles">
          {TILES.map(([k, n, c]) => {
            const body = (
              <>
                <small>{n}</small>
                <b>{k.startsWith("total") || k === "today_bills" ? data.tiles![k] : rs(data.tiles![k])}</b>
              </>
            );
            if (k === "today_collection" && can(me, "Payments")) {
              return (
                <Link key={k} href={`/payments?date_from=${today}&date_to=${today}`} className="mwtile" style={{ background: c, textDecoration: "none", display: "block" }}>
                  {body}
                </Link>
              );
            }
            return <div key={k} className="mwtile" style={{ background: c }}>{body}</div>;
          })}
        </div>
      )}
      <div className="row" style={{ margin: "12px 0" }}>
        {can(me, "New Bill") && <Link className="btn" href="/bills/new">New Bill</Link>}
        {can(me, "Quotation") && <Link className="btn" href="/quotations">Quotation</Link>}
        {can(me, "Customer Search") && <Link className="btn" href="/customers">Customer Search</Link>}
        {can(me, "Payments") && <Link className="btn" href="/payments">Payments</Link>}
        <Link className="btn secondary" href="/work?tab=production">Production</Link>
        <Link className="btn secondary" href="/work?tab=ready">Ready Jobs</Link>
        <Link className="btn secondary" href="/work?tab=call">Call Pending</Link>
      </div>
      <div className="mwgraphs">
        <section>
          <h3>Live Jobs by Status</h3>
          <div className="mwjobgrid">
            <div className="mwdonut" style={{ background: parts.length ? `conic-gradient(${parts.join(",")})` : "#e5e7eb" }}>
              <div><b>{total}</b><small>Visible jobs</small></div>
            </div>
            <div>
              {groups.map(([n, c, v]) => (
                <div key={n} className="mwlegend"><span><i style={{ background: c }} />{n}</span><b>{v}</b></div>
              ))}
            </div>
          </div>
        </section>
        {data.week.length > 0 && (
          <section>
            <h3>Sales · Last 7 Days</h3>
            {data.week.map((w) => (
              <div key={w.date} className="mwbar">
                <span>{dmy(w.date).slice(0, 5)}</span>
                <div className="mwtrack"><div className="mwfill" style={{ width: `${(100 * Number(w.sales)) / weekMax}%` }} /></div>
                <span>{rs(w.sales)}</span>
              </div>
            ))}
            <hr />
            <div className="row"><b>Total Sales</b><b style={{ marginLeft: "auto" }}>{rs(data.week.reduce((a, w) => a + Number(w.sales), 0))}</b></div>
          </section>
        )}
      </div>
      {data.months.length > 0 && (
        <section>
          <div className="row"><h3>Monthly Sales · {today.slice(0, 4)}</h3><span className="mwsub" style={{ marginLeft: "auto" }}>Month-wise billed sales</span></div>
          <div className="mwmonthscroll">
            <div className="mwmonthplot">
              {data.months.map((m, i) => {
                const pct = ((100 * Number(m.sales)) / monthMax) * 0.83;
                return (
                  <div key={m.month} className="mwmonthcol">
                    <div className="mwmonthwell" style={{ ["--pct" as string]: pct }}>
                      <div className={`mwmonthbar ${m.month === today.slice(0, 7) ? "current" : ""}`} style={{ height: `${pct}%` }} />
                      <span className="mwmonthval">{rs(m.sales)}</span>
                    </div>
                    <div className="mwmonthname">{MONTHS[i]}</div>
                  </div>
                );
              })}
            </div>
          </div>
          <hr />
          <div className="row"><b>Total Sales · {today.slice(0, 4)}</b><b style={{ marginLeft: "auto" }}>{rs(data.months.reduce((a, m) => a + Number(m.sales), 0))}</b></div>
        </section>
      )}
      <section>
        <h3>Pending Jobs & Customer Calls</h3>
        <div className="row" style={{ marginBottom: 10 }}>
          <Link className="btn" href="/work?tab=call">Call Pending ({data.call_pending.length})</Link>
          <Link className="btn secondary" href="/work?tab=ready">Ready Jobs ({data.ready})</Link>
        </div>
        <Table
          head={["Bill", "Customer", "Product", "Department", "Due", "Status"]}
          rows={[...data.call_pending, ...data.in_progress].slice(0, 20).map((j) => [
            j.bill_number, j.customer_name, j.description, j.department, dmy(j.due_date),
            j.status === "READY" ? "Call Pending" : label(j.status),
          ])}
        />
      </section>
    </>
  );
}
