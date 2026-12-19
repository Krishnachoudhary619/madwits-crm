"use client";

import { ReactNode, useState } from "react";
import { Field, Msg, Pager, Table } from "@/components/erp/kit";
import { customerIdentityError, errorMessage, get, post, useLoad, type Paged } from "@/lib/erp";

export type Col = { key: string; label: string; type?: string; options?: { value: string; label: string }[]; required?: boolean };

/** Simple "form above, list below" screen used by expenses, purchases, rates and trader work. */
export function Ledger<T extends Record<string, unknown>>({ title, path, fields, columns, render, filters = {}, onSaved }: {
  title: string;
  path: string;
  fields: Col[];
  columns: string[];
  render: (row: T) => ReactNode[];
  filters?: Record<string, string>;
  onSaved?: () => void;
}) {
  const [form, setForm] = useState<Record<string, string>>({});
  const [page, setPage] = useState(1);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const { data, reload } = useLoad(async () => {
    const r = await get<Paged<T> | T[]>(path, { ...filters, page });
    return Array.isArray(r) ? { items: r, total: r.length, page: 1, page_size: r.length || 1 } : r;
  }, [path, JSON.stringify(filters), page]);

  async function save() {
    setMsg({ error: "", ok: "" });
    try {
      if (fields.some((f) => f.key === "customer_name") && fields.some((f) => f.key === "phone")) {
        const invalid = customerIdentityError(form.customer_name ?? "", form.phone ?? "");
        if (invalid) throw new Error(invalid);
      }
      const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v !== ""));
      await post(path, body);
      setForm({});
      setMsg({ error: "", ok: "Saved." });
      await reload();
      onSaved?.();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  return (
    <>
      <section>
        <h2>{title}</h2>
        <div className="row">
          {fields.map((f) => (
            <Field key={f.key} label={f.label}>
              {f.options ? (
                <select value={form[f.key] ?? ""} onChange={(e) => setForm((x) => ({ ...x, [f.key]: e.target.value }))}>
                  <option value="">Select</option>
                  {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              ) : (
                <input
                  type={f.key === "phone" ? "tel" : f.type ?? "text"}
                  inputMode={f.key === "phone" ? "numeric" : undefined}
                  required={f.key === "customer_name" || f.key === "phone" || f.required}
                  maxLength={f.key === "phone" ? 15 : undefined}
                  value={form[f.key] ?? ""}
                  onChange={(e) => setForm((x) => ({ ...x, [f.key]: e.target.value }))}
                />
              )}
            </Field>
          ))}
        </div>
        <Msg {...msg} />
        <button style={{ marginTop: 10 }} onClick={save}>Save</button>
      </section>
      {columns.length > 0 && <section>
        {"sum" in (data ?? {}) && <h3>Total ₹{String((data as unknown as { sum: string }).sum)}</h3>}
        <Table head={columns} rows={(data?.items ?? []).map(render)} />
        {data && data.total > data.page_size && <Pager page={page} total={data.total} size={data.page_size} onPage={setPage} />}
      </section>}
    </>
  );
}
