"use client";

import { FormEvent, useMemo, useState } from "react";
import { Field, Msg, Table } from "@/components/erp/kit";
import { dmy, errorMessage, get, post, rs, todayISO, useLoad } from "@/lib/erp";
import { rateMatches, type RateBook as Book, type RateRow } from "@/lib/rateBook";

const empty = { product: "", description: "", supplier: "", quantity: "", purchase_rate: "", selling_rate: "", rate_date: "" };

export function RateBook({ book, title }: { book: Book; title: string }) {
  const today = todayISO();
  const { data, reload } = useLoad(() => get<{ items: RateRow[] }>("/rate-book", { book }), [book]);
  const rows = data?.items ?? [];
  const [form, setForm] = useState({ ...empty, rate_date: today });
  const [editing, setEditing] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({ error: "", ok: "" });

  const products = useMemo(() => [...new Set(rows.map((r) => r.product).filter(Boolean))].sort(), [rows]);
  const suppliers = useMemo(() => [...new Set(rows.map((r) => r.supplier).filter(Boolean))].sort(), [rows]);
  const visible = useMemo(
    () => [...rows].filter((r) => rateMatches(r, search)).sort((a, b) => String(b.rate_date).localeCompare(String(a.rate_date)) || String(b.created_at || "").localeCompare(String(a.created_at || ""))),
    [rows, search],
  );

  function set(key: string, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function reset() {
    setEditing(null);
    setForm({ ...empty, rate_date: today });
  }

  function fill(row: RateRow, edit: boolean) {
    setEditing(edit ? row.id : null);
    setForm({
      product: row.product,
      description: row.description,
      supplier: row.supplier,
      quantity: row.quantity,
      purchase_rate: row.purchase_rate,
      selling_rate: row.selling_rate,
      rate_date: edit ? row.rate_date : today,
    });
    setMsg({ error: "", ok: edit ? "Editing selected record." : "Original record will remain unchanged." });
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setMsg({ error: "", ok: "" });
    try {
      const wasEdit = editing !== null;
      const body = { book, ...form };
      if (wasEdit) await post(`/rate-book/${editing}`, body, "PATCH");
      else await post("/rate-book", body);
      reset();
      setSearch("");
      await reload();
      setMsg({ error: "", ok: wasEdit ? "Rate updated." : "Rate saved." });
    } catch (err) {
      setMsg({ error: errorMessage(err), ok: "" });
    } finally {
      setBusy(false);
    }
  }

  async function remove(row: RateRow) {
    if (busy || !window.confirm("Delete this Rate Book entry?")) return;
    setBusy(true);
    try {
      await post(`/rate-book/${row.id}`, {}, "DELETE");
      if (editing === row.id) reset();
      await reload();
      setMsg({ error: "", ok: "Rate deleted." });
    } catch (err) {
      setMsg({ error: errorMessage(err), ok: "" });
    } finally {
      setBusy(false);
    }
  }

  const listId = `rb-${book.toLowerCase()}`;
  return (
    <>
      <section>
        <h2>{editing ? "Edit Rate" : title}</h2>
        <form onSubmit={save}>
          <div className="rb-grid">
            <Field label="Product Name">
              <input name="product" required maxLength={150} placeholder="Pamphlet" list={`${listId}-products`} value={form.product} onChange={(e) => set("product", e.target.value)} />
            </Field>
            <div className="rb-desc">
              <Field label="Description">
                <textarea name="description" required maxLength={2000} placeholder="A4, 100 GSM, Both Side, GST Included" value={form.description} onChange={(e) => set("description", e.target.value)} />
              </Field>
            </div>
            <Field label="Supplier">
              <input name="supplier" required maxLength={150} placeholder={book === "INHOUSE" ? "In-house" : "Gogari"} list={`${listId}-suppliers`} value={form.supplier} onChange={(e) => set("supplier", e.target.value)} />
            </Field>
            <Field label="Quantity">
              <input name="quantity" required type="number" min=".001" step=".001" placeholder="1000" value={form.quantity} onChange={(e) => set("quantity", e.target.value)} />
            </Field>
            <Field label="Purchase Rate (₹)">
              <input name="purchase_rate" required type="number" min="0" step=".01" placeholder="2800" value={form.purchase_rate} onChange={(e) => set("purchase_rate", e.target.value)} />
            </Field>
            <Field label="Selling Rate (₹)">
              <input name="selling_rate" required type="number" min="0" step=".01" placeholder="5500" value={form.selling_rate} onChange={(e) => set("selling_rate", e.target.value)} />
            </Field>
            <Field label="Date">
              <input name="rate_date" required type="date" value={form.rate_date} onChange={(e) => set("rate_date", e.target.value)} />
            </Field>
          </div>
          <datalist id={`${listId}-products`}>{products.map((name) => <option key={name} value={name} />)}</datalist>
          <datalist id={`${listId}-suppliers`}>{suppliers.map((name) => <option key={name} value={name} />)}</datalist>
          <div className="row" style={{ marginTop: 12 }}>
            <button type="submit" disabled={busy}>{editing ? "Update" : "Save"}</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => { reset(); setMsg({ error: "", ok: "" }); }}>Clear</button>
            <Msg {...msg} />
          </div>
        </form>
      </section>
      <section>
        <div className="rb-list-head">
          <h3>Saved Rates</h3>
          <div className="rb-search">
            <input aria-label="Search rates" placeholder="Search product, description, supplier, quantity..." value={search} onChange={(e) => setSearch(e.target.value)} />
            <button type="button" className="secondary" onClick={() => setSearch("")}>Clear</button>
          </div>
          <span className="rb-count">{visible.length} / {rows.length} rates</span>
        </div>
        <Table
          head={["Product Name", "Description", "Supplier", "Qty", "Purchase Rate", "Selling Rate", "Date", "Actions"]}
          empty="No matching rates."
          rows={visible.map((row) => [
            <b key="p">{row.product}</b>,
            row.description,
            row.supplier,
            row.quantity,
            <span key="buy" className="rb-price">{rs(row.purchase_rate)}</span>,
            <span key="sell" className="rb-price rb-selling">{rs(row.selling_rate)}</span>,
            dmy(row.rate_date),
            <div key="a" className="row" style={{ gap: 5, flexWrap: "nowrap" }}>
              <button type="button" className="secondary small" disabled={busy} onClick={() => fill(row, true)}>Edit</button>
              <button type="button" className="secondary small" disabled={busy} onClick={() => fill(row, false)}>Duplicate</button>
              <button type="button" className="danger small" disabled={busy} onClick={() => void remove(row)}>Delete</button>
            </div>,
          ])}
        />
        <p className="rb-help">Purchase and selling amounts are totals for the listed quantity.</p>
      </section>
    </>
  );
}
