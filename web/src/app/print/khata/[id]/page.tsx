"use client";

import { routeId } from "@/lib/routeId";
import { useSearchParams } from "next/navigation";
import { Suspense, use, useState } from "react";
import { sharePrintRoot } from "@/lib/documentShare";
import { dmy, errorMessage, get, rs, useLoad } from "@/lib/erp";
import type { Khata, KhataRow } from "@/lib/khata";

const CSS = `@page{size:A5 portrait;margin:0}html,body{margin:0;padding:0}body{font:8pt Arial,sans-serif;color:#202020;background:#eee}
.sheet{box-sizing:border-box;width:147.5mm;height:209mm;padding:6mm 8mm 5mm;display:flex;flex-direction:column;background:#fff;margin:8px auto;box-shadow:0 0 4px #aaa;break-after:page;page-break-after:always}
.sheet:last-child{break-after:auto;page-break-after:auto}
.logo-plate{display:inline-block;background:#111;border-radius:2mm;padding:1.5mm 2.5mm;line-height:0}
.logo{height:14mm;width:auto;object-fit:contain;object-position:left center}
.heading{display:flex;align-items:center;gap:4mm;margin:1mm -8mm 2mm;font-size:16pt;font-weight:400}
.yellow{background:#ffc400;print-color-adjust:exact;-webkit-print-color-adjust:exact}.heading i{height:5mm;flex:1}.heading i:last-child{flex:0 0 15mm}
.meta{display:grid;grid-template-columns:1fr 48mm;gap:3mm;line-height:1.2;margin-bottom:2mm;overflow-wrap:anywhere;font-size:7.5pt}.meta b{font-size:8pt}
.items{border:.3mm solid #a0a0a0;margin:2mm 0}table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:7pt}
th,td{white-space:normal;padding:1mm .6mm;text-align:left;overflow-wrap:anywhere;border:0}th{background:#343640;color:#fff;print-color-adjust:exact;-webkit-print-color-adjust:exact}
tbody tr:nth-child(even){background:#f0f0f0;print-color-adjust:exact;-webkit-print-color-adjust:exact}
td.num,th.num{text-align:right}.desc{font-size:6pt;line-height:1.15;color:#333}
.pay{border:.3mm solid #a0a0a0;padding:2mm 3mm;font-size:8pt;line-height:1.3;margin-top:auto}
.pay .row{display:flex;justify-content:space-between;gap:3mm;padding:.8mm 0;border-bottom:.15mm solid #ddd}
.pay .row:last-child{border:0;font-weight:bold}
.foot{padding-top:2mm}.contact{border-top:.6mm solid #ffc400;padding-top:1mm;font-size:6pt;line-height:1.2}
.controls{position:sticky;top:0;background:#fff;padding:10px;z-index:3;font:14px Arial}.controls button{background:#ffca00;border:0;padding:8px 14px;border-radius:6px;font-weight:bold;cursor:pointer}
@media print{body{background:#fff}.controls{display:none!important}.sheet{margin:0!important;box-shadow:none!important}}`;

const PER_PAGE = 14;
const LAST_PAGE = 8;

function chunkRows(rows: KhataRow[]) {
  const out: KhataRow[][] = [];
  let rest = rows;
  while (rest.length > LAST_PAGE) {
    out.push(rest.slice(0, PER_PAGE));
    rest = rest.slice(PER_PAGE);
  }
  out.push(rest);
  return out;
}

function Sheet({ khata, settings, rows, last }: {
  khata: Khata; settings: Record<string, string>; rows: KhataRow[]; last: boolean;
}) {
  const period = `${khata.date_from ? dmy(khata.date_from) : "Beginning"} to ${khata.date_to ? dmy(khata.date_to) : "Latest"}`;
  return (
    <article className="sheet">
      <div className="logo-plate"><img className="logo" src="/crm/new-madwits-logo.png" alt="" /></div>
      <div className="heading"><i className="yellow" />ACCOUNT STATEMENT<i className="yellow" /></div>
      <div className="meta">
        <div>
          <b>Account of:</b><br />{khata.customer.name}<br />
          {khata.customer.address}<br />{khata.customer.phone}
        </div>
        <div>
          Period: {period}<br />
          Opening: {rs(khata.opening)}
        </div>
      </div>
      <div className="items">
        <table>
          <colgroup>
            <col style={{ width: "14%" }} /><col style={{ width: "28%" }} /><col style={{ width: "8%" }} />
            <col style={{ width: "12%" }} /><col style={{ width: "13%" }} /><col style={{ width: "13%" }} /><col style={{ width: "12%" }} />
          </colgroup>
          <thead>
            <tr>
              <th>Date</th><th>Job / Description</th><th>Qty.</th>
              <th className="num">Rate</th><th className="num">Udhari</th><th className="num">Jama</th><th className="num">Balance</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td>{dmy(r.date)}</td>
                <td>{r.name}<div className="desc">{r.description}</div></td>
                <td>{r.qty ?? "—"}</td>
                <td className="num">{r.rate ? rs(r.rate) : "—"}</td>
                <td className="num">{r.udhari ? rs(r.udhari) : "—"}</td>
                <td className="num">{r.jama ? rs(r.jama) : "—"}</td>
                <td className="num">{rs(r.balance)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {last && (
        <>
          <div className="pay">
            <div className="row"><span>Period work</span><span>{rs(khata.period_work)}</span></div>
            <div className="row"><span>Period received</span><span>{rs(khata.period_received)}</span></div>
            <div className="row"><span>Closing balance</span><span>{rs(khata.closing)}</span></div>
          </div>
          <p style={{ fontSize: "7pt", margin: "2mm 0 0" }}>This is an account statement, not a tax invoice.</p>
          <div className="foot">
            <div className="contact">
              {settings.Mobile} | {settings.Website}<br />
              {settings.Address} | {settings.Email}
            </div>
          </div>
        </>
      )}
    </article>
  );
}

function PrintKhata({ id }: { id: string }) {
  const params = useSearchParams();
  const dateFrom = params.get("from") || "";
  const dateTo = params.get("to") || "";
  const shareMode = params.get("share") === "1";
  const { data, error } = useLoad(() => Promise.all([
    get<Khata>(`/khata/parties/${id}`, { date_from: dateFrom, date_to: dateTo }),
    get<Record<string, string>>("/settings"),
  ]), [id, dateFrom, dateTo]);
  const [shareErr, setShareErr] = useState("");
  const khata = data?.[0];
  const settings = data?.[1];
  const chunks = khata ? chunkRows(khata.items) : [];

  async function whatsappShare() {
    if (!khata) return;
    setShareErr("");
    try {
      const share = await get<{ text: string; phone: string }>(`/khata/parties/${id}/share-text`, {
        date_from: dateFrom, date_to: dateTo,
      });
      await sharePrintRoot({
        rootId: "khata-sheets",
        filename: `${khata.customer.name.replace(/[^\w]+/g, "_")}_statement.pdf`,
        title: "Account statement",
        text: share.text,
        phone: share.phone,
      });
    } catch (e) {
      setShareErr(errorMessage(e));
    }
  }

  if (!data || !khata || !settings) return <div className="controls">{error || "Loading…"}</div>;

  return (
    <>
      <style>{CSS}</style>
      <div className="controls">
        <button type="button" onClick={() => print()}>Print / Save PDF</button>{" "}
        <button type="button" onClick={() => void whatsappShare()}>Share on WhatsApp</button>
        {shareErr && <span style={{ color: "#c84759", marginLeft: 8 }}>{shareErr}</span>}
        <br />
        Account statement · {chunks.length} page(s).
        {shareMode ? " · Tap Share on WhatsApp to send the PDF with the message." : ""}
      </div>
      <div id="khata-sheets">
        {chunks.map((rows, i) => (
          <Sheet key={i} khata={khata} settings={settings} rows={rows} last={i === chunks.length - 1} />
        ))}
      </div>
    </>
  );
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const id = routeId(use(params).id);
  return <Suspense><PrintKhata id={id} /></Suspense>;
}
