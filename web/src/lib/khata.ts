export type KhataRow = {
  id: string;
  kind: "JOB" | "PAYMENT";
  date: string;
  name: string;
  description: string;
  qty: string | null;
  rate: string | null;
  udhari: string | null;
  jama: string | null;
  balance: string;
  document_id: string | null;
  document_item_id: string | null;
  receipt_id: string | null;
  number: string | null;
};

export type Khata = {
  customer: { id: string; name: string; phone: string; address: string | null; business_name: string | null };
  total_work: string;
  total_received: string;
  outstanding: string;
  opening: string;
  period_work: string;
  period_received: string;
  closing: string;
  date_from: string | null;
  date_to: string | null;
  job_names: string[];
  items: KhataRow[];
};
