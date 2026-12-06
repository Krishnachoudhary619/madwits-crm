"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, use } from "react";
import { dmy, get, rs, useLoad } from "@/lib/erp";
import type { Doc } from "@/lib/docs";

const CSS = `@page{size:A5 portrait;margin:0}html,body{margin:0;padding:0}body{font:8pt Arial,sans-serif;color:#202020;background:#eee}
.sheet{box-sizing:border-box;width:147.5mm;height:209mm;padding:6mm 8mm 5mm;display:flex;flex-direction:column;background:#fff;margin:8px auto;box-shadow:0 0 4px #aaa;break-after:page;page-break-after:always}
.sheet:last-child{break-after:auto;page-break-after:auto}
.logo-plate{display:inline-block;background:#111;border-radius:2mm;padding:1.5mm 2.5mm;line-height:0}
.logo{height:16mm;width:auto;object-fit:contain;object-position:left center}
.heading{display:flex;align-items:center;gap:4mm;margin:1mm -8mm 3mm;font-size:20pt;font-weight:400}
.yellow{background:#ffc400;print-color-adjust:exact;-webkit-print-color-adjust:exact}.heading i{height:5mm;flex:1}.heading i:last-child{flex:0 0 15mm}
.meta{display:grid;grid-template-columns:1fr 48mm;gap:3mm;line-height:1.25;margin-bottom:3mm;overflow-wrap:anywhere}.meta b{font-size:9pt}
.items{border:.3mm solid #a0a0a0}table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:7.5pt}
th,td{white-space:normal;padding:1.25mm 1mm;text-align:left;overflow-wrap:anywhere;border:0}th{background:#343640;color:#fff;print-color-adjust:exact;-webkit-print-color-adjust:exact}
tbody tr:nth-child(even){background:#f0f0f0;print-color-adjust:exact;-webkit-print-color-adjust:exact}td:last-child,th:last-child{text-align:right}
.lower{display:grid;grid-template-columns:1fr 46mm;gap:3mm;margin-top:2mm}.terms{font-size:6pt;line-height:1.18;margin:1mm 0}
.totals div{display:flex;justify-content:space-between;padding:1mm 1.5mm}.total{font-size:9pt}
.foot{margin-top:auto;padding-top:2mm}.sign{text-align:right;margin-bottom:1mm}.contact{border-top:.6mm solid #ffc400;padding-top:1mm;font-size:6.5pt;line-height:1.25}
.pagecount{text-align:right;font-size:6pt;margin-top:1mm}
.letter{padding:35mm 8mm 40mm;color:#000}.letter .logo-plate,.letter .contact{display:none}.letter .heading{margin:0 0 2mm;font-size:17pt}
.letter .heading i{height:0;border-top:.25mm solid #000;background:none}.letter th{background:#fff;color:#000;border-bottom:.3mm solid #000}
.letter tbody tr:nth-child(even){background:#fff}.letter td{border-bottom:.15mm solid #aaa}.letter .yellow.total{background:#fff;border:.3mm solid #000}
.controls{position:sticky;top:0;background:#fff;padding:10px;z-index:3;font:14px Arial}.controls button{background:#ffca00;border:0;padding:8px 14px;border-radius:6px;font-weight:bold;cursor:pointer}
@media print{body{background:#fff}.controls{display:none!important}.sheet{margin:0!important;box-shadow:none!important}}`;

type Row = { desc: string; size: string; qty: string; rate: string; amount: string };
const PER_PAGE = 14;
const LAST_PAGE = 9;

function Sheet({ doc, rows, start, settings, letter, last, page, pages }: {
  doc: Doc; rows: Row[]; start: number; settings: Record<string, string>; letter: boolean; last: boolean; page: number; pages: number;
}) {
  const q = doc.doc_type === "QUOTATION";
  const cancelled = doc.status === "CANCELLED";
  const terms = (q ? settings.QuoteTerms : settings.BillTerms || "").split(/\n|\|/).filter(Boolean);
  return (
    <article className={`sheet${letter ? " letter" : ""}`}>
      <div className="logo-plate"><img className="logo" src="/new-madwits-logo.png" alt="" /></div>
      <div className="heading"><i className="yellow" />{q ? "QUOTATION" : "INVOICE"}<i className="yellow" /></div>
      <div className="meta">
        <div><b>{q ? "Quotation to:" : "Invoice to:"}</b><br />{doc.customer_name}<br />{doc.customer_address}<br />{doc.customer_phone}</div>
        <div><b>{q ? "Quote" : "Invoice"} #</b> {doc.number}<br />Date: {dmy(doc.doc_date)}<br />Delivery: {dmy(doc.delivery_date)}<br />{cancelled ? "CANCELLED" : ""}</div>
      </div>
      <div className="items">
        <table>
          <colgroup><col style={{ width: "7%" }} /><col style={{ width: "37%" }} /><col style={{ width: "17%" }} /><col style={{ width: "9%" }} /><col style={{ width: "14%" }} /><col style={{ width: "16%" }} /></colgroup>
          <thead><tr><th>Sr.</th><th>Item Description</th><th>Size</th><th>Qty.</th><th>Rate</th><th>Total</th></tr></thead>
          <tbody>{rows.map((r, k) => <tr key={k}><td>{start + k + 1}</td><td>{r.desc}</td><td>{r.size}</td><td>{r.qty}</td><td>{r.rate}</td><td>{r.amount}</td></tr>)}</tbody>
        </table>
      </div>
      {last && (
        <div className="lower">
          <div>
            <b>Thank you for your business</b>
            <p className="terms"><b>Terms & Conditions</b><br />{terms.map((t, i) => <span key={i}>{t}<br /></span>)}{q ? `Validity: ${settings.QuoteValidity || 15} days` : ""}</p>
          </div>
          <div className="totals">
            <div>Sub Total <span>{rs(doc.total)}</span></div>
            {!q && <div>Received <span>{rs(doc.received)}</span></div>}
            <div className="yellow total"><b>{q ? "Total" : "Balance"}</b><b>{cancelled ? "—" : rs(q ? doc.total : doc.balance)}</b></div>
          </div>
        </div>
      )}
      <div className="foot">
        {last && <div className="sign">____________________<br />Authorised Sign</div>}
        <div className="contact">{settings.Mobile} | {settings.Website}<br />{settings.Address} | {settings.Email}</div>
      </div>
      <div className="pagecount">Page {page} / {pages}</div>
    </article>
  );
}

function Print({ id }: { id: string }) {
  const letter = useSearchParams().get("letterhead") === "1";
  const { data, error } = useLoad(() => Promise.all([get<Doc>(`/documents/${id}`), get<Record<string, string>>("/settings")]), [id]);
  if (!data) return <div className="controls">{error || "Loading…"}</div>;
  const [doc, settings] = data;
  const rows: Row[] = [];
  for (const i of doc.items ?? []) {
    rows.push({ desc: i.description, size: i.size_text ?? "", qty: String(Number(i.quantity)), rate: rs(i.rate), amount: rs(i.amount) });
  }
  for (const i of doc.items ?? []) {
    if (Number(i.design_charge) > 0) rows.push({ desc: `Designing Charges – ${i.description}`, size: "", qty: "1", rate: rs(i.design_charge), amount: rs(i.design_charge) });
  }
  const chunks: Row[][] = [];
  let rest = rows;
  while (rest.length > LAST_PAGE) {
    chunks.push(rest.slice(0, PER_PAGE));
    rest = rest.slice(PER_PAGE);
  }
  chunks.push(rest);
  let start = 0;
  return (
    <>
      <style>{CSS}</style>
      <div className="controls">
        <button onClick={() => print()}>Print / Save PDF</button>{" "}
        {letter ? "A5 letterhead – black ink, preprinted branding omitted." : "A5 full colour – company contact included."}{" "}
        {chunks.length} page(s) · A5 · 100% scale · browser headers/footers OFF.
      </div>
      {chunks.map((c, i) => {
        const s = start;
        start += c.length;
        return <Sheet key={i} doc={doc} rows={c} start={s} settings={settings} letter={letter} last={i === chunks.length - 1} page={i + 1} pages={chunks.length} />;
      })}
    </>
  );
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <Suspense><Print id={id} /></Suspense>;
}
