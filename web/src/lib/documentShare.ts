import { get } from "@/lib/erp";

export async function fetchDocumentShareText(id: string) {
  return get<{ text: string; phone: string }>(`/documents/${id}/share-text`);
}

/** Logs share intent server-side, then opens the print view (same as the Print button) for PDF + share. */
export async function shareDocumentOnWhatsApp(id: string): Promise<void> {
  await fetchDocumentShareText(id);
  window.open(`/print/${id}?share=1`, "_blank", "noopener,noreferrer");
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
  await fetchReceiptShareText(receiptId);
  window.open(`/print/receipt/${receiptId}?share=1`, "_blank", "noopener,noreferrer");
}

export async function copyReceiptShareText(receiptId: string): Promise<void> {
  const share = await fetchReceiptShareText(receiptId);
  await navigator.clipboard.writeText(share.text);
}