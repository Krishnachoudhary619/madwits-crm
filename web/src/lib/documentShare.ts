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