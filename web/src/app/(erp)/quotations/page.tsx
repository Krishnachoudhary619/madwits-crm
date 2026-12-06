"use client";

import Link from "next/link";
import { useState } from "react";
import { DocumentForm } from "@/components/erp/DocumentForm";
import { Pager, Table } from "@/components/erp/kit";
import { dmy, get, rs, todayISO, useLoad, type Paged } from "@/lib/erp";
import { toLines, type Doc } from "@/lib/docs";

export default function Quotations() {
  const [page, setPage] = useState(1);
  const [reuse, setReuse] = useState<Doc | null>(null);
  const { data } = useLoad(() => get<Paged<Doc>>("/documents", { doc_type: "QUOTATION", page }), [page]);

  async function reuseItems(id: string) {
    setReuse(await get<Doc>(`/documents/${id}`));
    window.scrollTo(0, 0);
  }

  return (
    <>
      <DocumentForm key={reuse?.id ?? "new"} mode="QUOTATION" initial={reuse ? {
        phone: reuse.customer_phone, customer_name: reuse.customer_name, address: reuse.customer_address ?? "",
        delivery_date: todayISO(), items: toLines(reuse.items ?? [], false),
      } : undefined} />
      <section>
        <h3>Saved quotations</h3>
        <Table
          head={["No", "Date", "Customer", "Total", "Status", "Actions"]}
          rows={(data?.items ?? []).map((q) => [
            q.number, dmy(q.doc_date), q.customer_name, rs(q.total), q.status,
            <div className="row" key={q.id}>
              <Link className="btn small" href={`/print/${q.id}`}>Print</Link>
              <Link className="btn small secondary" href={`/documents/${q.id}`}>Open</Link>
              <button className="small secondary" onClick={() => reuseItems(q.id)}>Reuse items</button>
            </div>,
          ])}
        />
        {data && <Pager page={page} total={data.total} size={data.page_size} onPage={setPage} />}
      </section>
    </>
  );
}
