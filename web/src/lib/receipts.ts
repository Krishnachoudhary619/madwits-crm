import type { DocItem } from "@/lib/docs";

export type ReceiptPrint = {
  id: string;
  number: string;
  document_id: string;
  bill_number: string;
  amount: string;
  mode: string;
  reference: string | null;
  paid_on: string;
  notes: string | null;
  customer_name: string;
  customer_phone: string;
  customer_address: string | null;
  bill_total: string;
  balance: string;
  items: DocItem[];
};