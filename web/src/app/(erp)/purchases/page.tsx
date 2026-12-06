"use client";

import { useState } from "react";
import { Ledger } from "@/components/erp/Ledger";
import { dmy, get, rs, useLoad } from "@/lib/erp";

type Row = { purchased_on: string; vendor: string; description: string; amount: string };
type Rate = { vendor: string; material: string; unit: string; quantity: string; unit_rate: string; rated_on: string };

export default function Purchases() {
  const { data: vendors } = useLoad(() => get<{ id: string; name: string }[]>("/vendors", { active_only: true }));
  const options = (vendors ?? []).map((v) => ({ value: v.id, label: v.name }));
  const [tab, setTab] = useState("purchases");
  return (
    <>
      <div className="tabs">
        <button className={tab === "purchases" ? "on" : ""} onClick={() => setTab("purchases")}>Purchases</button>
        <button className={tab === "rates" ? "on" : ""} onClick={() => setTab("rates")}>Supplier purchase rates</button>
      </div>
      {tab === "purchases" ? (
        <Ledger<Row>
          title="Purchases"
          path="/purchases"
          fields={[{ key: "purchased_on", label: "Date", type: "date" }, { key: "vendor_id", label: "Supplier", options },
            { key: "description", label: "Description" }, { key: "amount", label: "Amount", type: "number" }]}
          columns={["Date", "Supplier", "Description", "Amount"]}
          render={(r) => [dmy(r.purchased_on), r.vendor, r.description, rs(r.amount)]}
        />
      ) : (
        <Ledger<Rate>
          title="Supplier purchase rates"
          path="/purchase-rates"
          fields={[{ key: "vendor_id", label: "Supplier", options }, { key: "material", label: "Material" },
            { key: "unit", label: "Unit" }, { key: "quantity", label: "Quantity", type: "number" },
            { key: "unit_rate", label: "Unit rate", type: "number" }, { key: "rated_on", label: "Date", type: "date" }]}
          columns={["Material", "Supplier", "Unit", "Qty", "Unit rate", "Date"]}
          render={(r) => [r.material, r.vendor, r.unit, Number(r.quantity), rs(r.unit_rate), dmy(r.rated_on)]}
        />
      )}
    </>
  );
}
