"use client";

import { Ledger } from "@/components/erp/Ledger";
import { dmy, rs } from "@/lib/erp";

type Row = { spent_on: string; description: string; amount: string };

export default function Expenses() {
  return (
    <Ledger<Row>
      title="Expenses"
      path="/expenses"
      fields={[{ key: "spent_on", label: "Date", type: "date" }, { key: "description", label: "Description" }, { key: "amount", label: "Amount", type: "number" }]}
      columns={["Date", "Description", "Amount"]}
      render={(r) => [dmy(r.spent_on), r.description, rs(r.amount)]}
    />
  );
}
