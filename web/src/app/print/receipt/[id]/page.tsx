"use client";

import { routeId } from "@/lib/routeId";
import { useSearchParams } from "next/navigation";
import { Suspense, use, useMemo, useState } from "react";
import { copyReceiptShareText } from "@/lib/documentShare";
import type { DocItem } from "@/lib/docs";
import { dmy, errorMessage, get, modeLabel, rs, useLoad, waLink } from "@/lib/erp";
import type { ReceiptPrint } from "@/lib/receipts";

const CSS = `@page{size:A5 portrait;margin:0}html,body{margin:0;padding:0}body{font:8pt Arial,sans-serif;color:#202020;background:#eee}
.sheet{box-sizing:border-box;width:147.5mm;height:209mm;padding:6mm 8mm 5mm;display:flex;flex-direction:column;background:#fff;margin:8px auto;box-shadow:0 0 4px #aaa;break-after:page;page-break-after:always}
.sheet:last-child{break-after:auto;page-break-after:auto}
.logo-plate{display:inline-block;background:#111;border-radius:2mm;padding:1.5mm 2.5mm;line-height:0}
.logo{height:14mm;width:auto;object-fit:contain;object-position:left center}
.heading{display:flex;align-items:center;gap:4mm;margin:1mm -8mm 2mm;font-size:18pt;font-weight:400}
.yellow{background:#ffc400;print-color-adjust:exact;-webkit-print-color-adjust:exact}.heading i{height:5mm;flex:1}.heading i:last-child{flex:0 0 15mm}
.meta{display:grid;grid-template-columns:1fr 48mm;gap:3mm;line-height:1.2;margin-bottom:2mm;overflow-wrap:anywhere;font-size:7.5pt}.meta b{font-size:8pt}
.items{border:.3mm solid #a0a0a0;margin:2mm 0}table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:7pt}
th,td{white-space:normal;padding:1mm .8mm;text-align:left;overflow-wrap:anywhere;border:0}th{background:#343640;color:#fff;print-color-adjust:exact;-webkit-print-color-adjust:exact}
tbody tr:nth-child(even){background:#f0f0f0;print-color-adjust:exact;-webkit-print-color-adjust:exact}
td.num,th.num{text-align:right}.desc{font-size:6pt;line-height:1.15;color:#333}
.pay{border:.3mm solid #a0a0a0;padding:2mm 3mm;font-size:8pt;line-height:1.3;margin-top:auto}
.pay .row{display:flex;justify-content:space-between;gap:3mm;padding:.8mm 0;border-bottom:.15mm solid #ddd}
.pay .row:last-child{border:0;font-weight:bold}
.foot{padding-top:2mm}.contact{border-top:.6mm solid #ffc400;padding-top:1mm;font-size:6pt;line-height:1.2}
.controls{position:sticky;top:0;background:#fff;padding:10px;z-index:3;font:14px Arial}.controls button{background:#ffca00;border:0;padding:8px 14px;border-radius:6px;font-weight:bold;cursor:pointer}
@media print{body{background:#fff}.controls{display:none!important}.sheet{margin:0!important;box-shadow:none!important}}`;

type Row = { item: string; detail: string; size: string; qty: string; amount: string };
const PER_PAGE = 11;
const LAST_PAGE = 6;

function lineDetail(material: string | null, finish: string | null): string {
  return [material, finish].filter((s) => s && s.trim()).join(" · ");
}

function buildRows(items: DocItem[]): Row[] {
  const rows: Row[] = [];
  for (const i of items) {
    rows.push({
      item: i.description,
      detail: lineDetail(i.material, i.finish),
      size: i.size_text ?? "",
      qty: String(Number(i.quantity)),
      amount: rs(i.amount),
    });
    if (Number(i.design_charge) > 0) {
      rows.push({
        item: `Designing Charges – ${i.description}`,
        detail: "",
        size: "",
        qty: "1",
        amount: rs(i.design_charge),
      });
    }
  }
  return rows;
}

function ItemsTable({ rows, start }: { rows: Row[]; start: number }) {
  return (
    <div className="items">
      <table>
        <colgroup>
          <col style={{ width: "5%" }} /><col style={{ width: "22%" }} /><col style={{ width: "22%" }} />
          <col style={{ width: "14%" }} /><col style={{ width: "8%" }} /><col style={{ width: "14%" }} />
        </colgroup>
        <thead>
          <tr>
            <th>Sr.</th><th>Item</th><th>Description</th><th>Size</th><th>Qty.</th><th className="num">Amount</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, k) => (
            <tr key={k}>
              <td>{start + k + 1}</td>
              <td>{r.item}</td>
              <td className="desc">{r.detail}</td>
              <td>{r.size}</td>
              <td>{r.qty}</td>
              <td className="num">{r.amount}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReceiptSheet({ receipt, settings, rows, start, last }: {
  receipt: ReceiptPrint; settings: Record<string, string>; rows: Row[]; start: number; last: boolean;
}) {
  return (
    <article className="sheet">
      <div className="logo-plate"><img className="logo" src="/crm/new-madwits-logo.png" alt="" /></div>
      <div className="heading"><i className="yellow" />PAYMENT RECEIPT<i className="yellow" /></div>
      <div className="meta">
        <div>
          <b>Received from:</b><br />{receipt.customer_name}<br />
          {receipt.customer_address}<br />{receipt.customer_phone}
        </div>
        <div>
          <b>Receipt #</b> {receipt.number}<br />
          Date: {dmy(receipt.paid_on)}<br />
          <b>Bill #</b> {receipt.bill_number}
        </div>
      </div>
      <ItemsTable rows={rows} start={start} />
      {last && (
        <>
          <div className="pay">
            <div className="row"><span>Bill total</span><span>{rs(receipt.bill_total)}</span></div>
            <div className="row"><span>Amount received ({modeLabel(receipt.mode)})</span><span>{rs(receipt.amount)}</span></div>
            {receipt.reference && <div className="row"><span>Reference</span><span>{receipt.reference}</span></div>}
            <div className="row"><span>Balance on bill</span><span>{rs(receipt.balance)}</span></div>
          </div>
          {receipt.notes && <p style={{ fontSize: "7pt", margin: "1.5mm 0 0" }}><b>Note:</b> {receipt.notes}</p>}
          <p style={{ fontSize: "8pt", margin: "2mm 0 0" }}><b>Thank you for your payment.</b></p>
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

function PrintReceipt({ id }: { id: string }) {
  const shareMode = useSearchParams().get("share") === "1";
  const { data, error } = useLoad(() => Promise.all([
    get<ReceiptPrint>(`/payments/${id}`),
    get<Record<string, string>>("/settings"),
  ]), [id]);
  const [shareErr, setShareErr] = useState("");
  const [copyOk, setCopyOk] = useState("");
  const receipt = data?.[0];
  const settings = data?.[1];

  const chunks = useMemo(() => {
    if (!receipt) return [] as Row[][];
    const all = buildRows(receipt.items ?? []);
    const out: Row[][] = [];
    let rest = all;
    while (rest.length > LAST_PAGE) {
      out.push(rest.slice(0, PER_PAGE));
      rest = rest.slice(PER_PAGE);
    }
    out.push(rest);
    return out;
  }, [receipt?.items]);

  async function copyShareMsg() {
    setShareErr("");
    setCopyOk("");
    try {
      await copyReceiptShareText(id);
      setCopyOk("Message copied — paste it in WhatsApp.");
    } catch (e) {
      setShareErr(errorMessage(e));
    }
  }

  async function whatsappShare() {
    if (!receipt) return;
    setShareErr("");
    setCopyOk("");
    try {
      const share = await get<{ text: string; phone: string }>(`/payments/${id}/share-text`);
      const root = document.getElementById("receipt-sheets");
      if (!root) throw new Error("Receipt preview is not ready yet.");
      const html2pdf = (await import("html2pdf.js")).default;
      const blob = await html2pdf()
        .set({
          margin: 0,
          html2canvas: { scale: 2, useCORS: true, logging: false },
          jsPDF: { unit: "mm", format: "a5", orientation: "portrait" },
          pagebreak: { mode: ["css", "legacy"] },
        })
        .from(root)
        .outputPdf("blob");
      const file = new File([blob], `${receipt.number}.pdf`, { type: "application/pdf" });
      if (navigator.canShare?.({ files: [file] })) {
        await navigator.share({ title: receipt.number, text: share.text, files: [file] });
        return;
      }
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = file.name;
      a.click();
      URL.revokeObjectURL(url);
      window.open(waLink(share.phone, share.text), "_blank", "noopener,noreferrer");
    } catch (e) {
      setShareErr(errorMessage(e));
    }
  }

  if (!data || !receipt || !settings) return <div className="controls">{error || "Loading…"}</div>;

  let start = 0;
  return (
    <>
      <style>{CSS}</style>
      <div className="controls">
        <button type="button" onClick={() => print()}>Print / Save PDF</button>{" "}
        <button type="button" onClick={() => void whatsappShare()}>Share on WhatsApp</button>{" "}
        <button type="button" onClick={() => void copyShareMsg()}>Copy message</button>{" "}
        {shareErr && <span style={{ color: "#c84759", marginLeft: 8 }}>{shareErr}</span>}
        {copyOk && <span style={{ color: "#39936b", marginLeft: 8 }}>{copyOk}</span>}
        <br />
        A5 receipt with bill items · {chunks.length} page(s).
        {shareMode ? " · Tap Share on WhatsApp to send the receipt PDF with the message." : ""}
      </div>
      <div id="receipt-sheets">
        {chunks.map((c, i) => {
          const s = start;
          start += c.length;
          return (
            <ReceiptSheet
              key={i}
              receipt={receipt}
              settings={settings}
              rows={c}
              start={s}
              last={i === chunks.length - 1}
            />
          );
        })}
      </div>
    </>
  );
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const id = routeId(use(params).id);
  return <Suspense><PrintReceipt id={id} /></Suspense>;
}
