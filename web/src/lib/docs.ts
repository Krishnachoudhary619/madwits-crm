import type { Line } from "@/components/erp/DocumentForm";

export type DocItem = {
  id: string; position: number; description: string; size_text: string | null; width: string | null; height: string | null;
  unit: string; rate_type: string; quantity: string; rate: string; discount: string; design_charge: string;
  material: string | null; finish: string | null; needs_design: boolean; target_department_id: string | null; amount: string;
};
export type Doc = {
  id: string; number: string; doc_type: string; status: string; customer_id: string; customer_name: string;
  customer_phone: string; customer_address: string | null; doc_date: string; delivery_date: string | null;
  total: string; received: string; balance: string; payment_status: string | null; items?: DocItem[];
  receipts?: { id: string; number: string; amount: string; mode: string; paid_on: string; reference: string | null }[];
  revisions?: { reason: string; old_total: string; new_total: string; at: string }[];
  jobs?: { id: string; job_number: string; status: string; document_item_id: string }[];
  share_text?: string;
};

export function toLines(items: DocItem[], keepIds: boolean): Line[] {
  return items.map((i) => ({
    ...(keepIds ? { id: i.id } : {}),
    description: i.description, size_text: i.size_text ?? "", width: i.width ?? "", height: i.height ?? "",
    unit: i.unit, rate_type: i.rate_type, quantity: String(Number(i.quantity)), rate: String(Number(i.rate)),
    discount: String(Number(i.discount)), design_charge: String(Number(i.design_charge)),
    material: i.material ?? "", finish: i.finish ?? "", needs_design: i.needs_design,
    target_department_id: i.target_department_id ?? "",
  }));
}
