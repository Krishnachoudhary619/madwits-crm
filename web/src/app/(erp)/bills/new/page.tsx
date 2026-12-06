"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { DocumentForm } from "@/components/erp/DocumentForm";
import { get, todayISO, useLoad } from "@/lib/erp";
import { toLines, type Doc } from "@/lib/docs";

function NewBill() {
  const from = useSearchParams().get("from");
  const { data, loading } = useLoad(() => (from ? get<Doc>(`/documents/${from}`) : Promise.resolve(null)), [from]);
  if (from && loading) return <section>Loading…</section>;
  const initial = data ? {
    phone: data.customer_phone, customer_name: data.customer_name, address: data.customer_address ?? "",
    delivery_date: todayISO(), items: toLines(data.items ?? [], false),
  } : undefined;
  return <DocumentForm key={from ?? "new"} mode="BILL" initial={initial} />;
}

export default function Page() {
  return <Suspense><NewBill /></Suspense>;
}
