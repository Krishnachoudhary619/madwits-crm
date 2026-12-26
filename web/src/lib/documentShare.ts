import { get, waLink } from "@/lib/erp";

function openPrintTab(url: string): void {
  const appUrl = url.startsWith("/") ? "/crm" + url : url;
  const tab = window.open(appUrl, "_blank");
  if (!tab) {
    throw new Error("Pop-up blocked. Allow pop-ups for this site, or use Print and Share on WhatsApp on that page.");
  }
  tab.opener = null;
}

export async function fetchDocumentShareText(id: string) {
  return get<{ text: string; phone: string }>(`/documents/${id}/share-text`);
}

/** Logs share intent server-side, then opens the print view (same as the Print button) for PDF + share. */
export async function shareDocumentOnWhatsApp(id: string): Promise<void> {
  const url = `/print/${id}?share=1`;
  openPrintTab(url);
  await fetchDocumentShareText(id);
}

/** Copies the same WhatsApp message body so the user can paste it in the chat. */
export async function copyDocumentShareText(id: string): Promise<void> {
  const share = await fetchDocumentShareText(id);
  await navigator.clipboard.writeText(share.text);
}

export async function fetchReceiptShareText(receiptId: string) {
  return get<{ text: string; phone: string }>(`/payments/${receiptId}/share-text`);
}

/** Opens the receipt print view first (HTML + PDF share), same flow as bills. */
export async function shareReceiptOnWhatsApp(receiptId: string): Promise<void> {
  const url = `/print/receipt/${receiptId}?share=1`;
  openPrintTab(url);
  await fetchReceiptShareText(receiptId);
}

export async function copyReceiptShareText(receiptId: string): Promise<void> {
  const share = await fetchReceiptShareText(receiptId);
  await navigator.clipboard.writeText(share.text);
}

export function khataPrintUrl(customerId: string, dateFrom: string, dateTo: string, share = false): string {
  const q = new URLSearchParams();
  if (dateFrom) q.set("from", dateFrom);
  if (dateTo) q.set("to", dateTo);
  if (share) q.set("share", "1");
  const qs = q.toString();
  return `/print/khata/${customerId}${qs ? `?${qs}` : ""}`;
}

export async function shareKhataOnWhatsApp(customerId: string, dateFrom: string, dateTo: string): Promise<void> {
  openPrintTab(khataPrintUrl(customerId, dateFrom, dateTo, true));
  await get<{ text: string; phone: string }>(`/khata/parties/${customerId}/share-text`, {
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
  });
}

/** html2pdf from a print-page root — same path as bill and receipt share. */
export async function sharePrintRoot(opts: {
  rootId: string;
  filename: string;
  title: string;
  text: string;
  phone: string;
}): Promise<void> {
  const root = document.getElementById(opts.rootId);
  if (!root) throw new Error("Print preview is not ready yet.");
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
  const file = new File([blob], opts.filename, { type: "application/pdf" });
  if (navigator.canShare?.({ files: [file] })) {
    await navigator.share({ title: opts.title, text: opts.text, files: [file] });
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = file.name;
  a.click();
  URL.revokeObjectURL(url);
  window.open(waLink(opts.phone, opts.text), "_blank", "noopener,noreferrer");
}