"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Field, Msg, StaffSelect } from "@/components/erp/kit";
import { customerIdentityError, errorMessage, get, MODES, modeLabel, post, rs, todayISO, type Paged } from "@/lib/erp";

export type Line = {
  id?: string;
  description: string;
  size_text: string;
  width: string;
  height: string;
  unit: string;
  rate_type: string;
  quantity: string;
  rate: string;
  discount: string;
  design_charge: string;
  material: string;
  finish: string;
  needs_design: boolean;
  target_department_id: string;
};
type Dept = { id: string; name: string; kind: string; is_active: boolean };
type Product = { id: string; name: string; default_rate: string; default_rate_type: string };
type Customer = { id: string; name: string; phone: string; address: string | null };
type Match = { exact: boolean; number: string; doc_date: string; customer_name: string; size_text: string | null; quantity: string; rate: string; rate_type: string };

const RATE_TYPES: [string, string][] = [["PIECE", "Piece"], ["SQ_FT", "Sq.ft"], ["SQ_IN", "Sq.in"], ["JOB", "Job"]];
const F: Record<string, number> = { mm: 1 / 25.4, cm: 1 / 2.54, inch: 1, ft: 12 };
const FLEX = /flex|vinyl|banner|standee/i;

export const blankLine = (): Line => ({
  description: "", size_text: "", width: "", height: "", unit: "inch", rate_type: "PIECE", quantity: "1",
  rate: "0", discount: "0", design_charge: "0", material: "", finish: "", needs_design: true, target_department_id: "",
});

export function amount(l: Line): number {
  const n = (v: string) => Number(v) || 0;
  let area = 1;
  if (l.rate_type === "SQ_FT" || l.rate_type === "SQ_IN") {
    area = (n(l.width) * n(l.height) * F[l.unit] ** 2) / (l.rate_type === "SQ_FT" ? 144 : 1);
  }
  return Math.max(0, Math.round((n(l.quantity) * n(l.rate) * area - n(l.discount)) * 100) / 100);
}

function toPayload(l: Line) {
  const num = (v: string) => (v === "" ? null : v);
  return {
    ...(l.id ? { id: l.id } : {}), description: l.description.trim(), size_text: l.size_text || null,
    width: num(l.width), height: num(l.height), unit: l.unit, rate_type: l.rate_type, quantity: l.quantity || "1",
    rate: l.rate || "0", discount: l.discount || "0", design_charge: l.design_charge || "0",
    material: l.material || null, finish: l.finish || null, needs_design: l.needs_design,
    target_department_id: l.target_department_id || null,
  };
}

type Props = {
  mode: "BILL" | "QUOTATION" | "REVISION";
  documentId?: string;
  initial?: { phone: string; customer_name: string; address: string; delivery_date: string; items: Line[] };
  onSaved?: (doc: { id: string; number: string }) => void;
};

export function DocumentForm({ mode, documentId, initial, onSaved }: Props) {
  const router = useRouter();
  const isBill = mode === "BILL";
  const [phone, setPhone] = useState(initial?.phone ?? "");
  const [name, setName] = useState(initial?.customer_name ?? "");
  const [customerId, setCustomerId] = useState<string | null>(null);
  const [address, setAddress] = useState(initial?.address ?? "");
  const [delivery, setDelivery] = useState(initial?.delivery_date ?? todayISO());
  const [lines, setLines] = useState<Line[]>(initial?.items?.length ? initial.items : [blankLine()]);
  const [advance, setAdvance] = useState("0");
  const [payMode, setPayMode] = useState("CASH");
  const [staff, setStaff] = useState("");
  const [reason, setReason] = useState("");
  const [hint, setHint] = useState("");
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const [depts, setDepts] = useState<Dept[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [find, setFind] = useState("");
  const [found, setFound] = useState<Customer[]>([]);
  const [history, setHistory] = useState<Record<number, Match[]>>({});
  const timers = useRef<Record<number, ReturnType<typeof setTimeout>>>({});
  const linesRef = useRef(lines);
  linesRef.current = lines;

  useEffect(() => {
    get<Dept[]>("/departments", { active_only: true }).then(setDepts).catch(() => undefined);
    get<Product[]>("/products", { active_only: true }).then(setProducts).catch(() => undefined);
  }, []);

  const deptByName = useMemo(() => Object.fromEntries(depts.map((d) => [d.name, d.id])), [depts]);
  const production = depts.filter((d) => d.kind !== "DESIGN");

  useEffect(() => {
    const digits = phone.replace(/\D/g, "").slice(-10);
    if (digits.length < 10 || mode === "REVISION") return;
    get<Paged<Customer>>("/customers", { q: digits, page_size: 5 }).then(async (r) => {
      const c = r.items[0];
      if (!c) return setHint("New customer");
      setCustomerId(c.id);
      setName(c.name);
      setAddress(c.address ?? "");
      const p = await get<{ bill_count: number; lifetime_sales: string; outstanding: string }>(`/customers/${c.id}`);
      setHint(`Existing customer · ${p.bill_count} orders · ${rs(p.lifetime_sales)} · Outstanding ${rs(p.outstanding)}`);
    }).catch(() => undefined);
  }, [phone, mode]);

  useEffect(() => {
    if (find.trim().length < 2) return setFound([]);
    const t = setTimeout(() => {
      get<Paged<Customer>>("/customers", { q: find, page_size: 8 }).then((r) => setFound(r.items)).catch(() => undefined);
    }, 300);
    return () => clearTimeout(t);
  }, [find]);

  function update(i: number, patch: Partial<Line>) {
    setLines((ls) => ls.map((l, k) => {
      if (k !== i) return l;
      const next = { ...l, ...patch };
      if ("description" in patch) {
        const p = products.find((x) => x.name.toLowerCase() === (patch.description ?? "").trim().toLowerCase());
        if (p) Object.assign(next, { rate: p.default_rate, rate_type: p.default_rate_type });
        if (isBill && !l.target_department_id) {
          next.target_department_id = deptByName[FLEX.test(next.description) ? "Flex & Vinyl" : "Digital Printing"] ?? "";
        }
      }
      if (("width" in patch || "height" in patch || "unit" in patch) && Number(next.width) && Number(next.height)) {
        next.size_text = `${Number(next.width)} × ${Number(next.height)} ${next.unit}`;
      }
      return next;
    }));
    if (mode === "QUOTATION") {
      clearTimeout(timers.current[i]);
      timers.current[i] = setTimeout(() => void lookup(i), 650);
    }
  }

  async function lookup(i: number) {
    const l = linesRef.current[i];
    if (!l || l.description.trim().length < 2) return;
    try {
      const r = await post<{ matches: Match[] }>("/pricing/history", { ...toPayload(l), customer_id: customerId });
      setHistory((h) => ({ ...h, [i]: r.matches }));
    } catch {
      /* hint only */
    }
  }

  const total = lines.reduce((a, l) => a + amount(l) + (Number(l.design_charge) || 0), 0);

  function body() {
    return {
      doc_type: mode === "QUOTATION" ? "QUOTATION" : "BILL", customer_id: customerId, customer_name: name,
      phone, address, delivery_date: delivery || null, items: lines.map(toPayload),
      attributed_user_id: staff || null,
      ...(isBill ? { advance, advance_mode: payMode } : {}),
    };
  }

  async function save(print: boolean) {
    if (busy) return;
    if (mode !== "REVISION") {
      const invalid = customerIdentityError(name, phone);
      if (invalid) { setError(invalid); return; }
    }
    setBusy(true);
    setError("");
    setOk("");
    try {
      const doc = mode === "REVISION"
        ? await post<{ id: string; number: string; warnings: string[] }>(`/documents/${documentId}/revisions`, {
            reason, items: lines.map(toPayload), delivery_date: delivery || null, attributed_user_id: staff || null })
        : await post<{ id: string; number: string; warnings: string[] }>("/documents", body());
      if (doc.warnings?.length) alert(doc.warnings.join("\n"));
      if (onSaved) onSaved(doc);
      else if (print) router.push(`/print/${doc.id}`);
      else router.push(`/documents/${doc.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function requestDiscount() {
    try {
      await post("/discount-approvals", { phone, items: lines.map(toPayload) });
      setOk("Discount approval requested. Save again after the owner approves.");
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function quickProduct(l: Line) {
    try {
      await post("/products", { name: l.description.trim(), default_rate: l.rate || "0", default_rate_type: l.rate_type });
      setProducts(await get<Product[]>("/products", { active_only: true }));
      setOk(`Product "${l.description}" saved.`);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <section>
      <h2>{mode === "REVISION" ? "Revise document" : mode === "QUOTATION" ? "Independent quotation" : "New bill"}</h2>
      {mode !== "REVISION" && (
        <div style={{ position: "relative", maxWidth: 420 }}>
          <input placeholder="Find customer by name or mobile" value={find} onChange={(e) => setFind(e.target.value)} style={{ width: "100%" }} />
          {found.length > 0 && (
            <div className="card" style={{ position: "absolute", zIndex: 3, left: 0, right: 0, padding: 6 }}>
              {found.map((c) => (
                <div key={c.id} style={{ padding: 6, cursor: "pointer" }} onClick={() => {
                  setCustomerId(c.id); setPhone(c.phone); setName(c.name); setAddress(c.address ?? ""); setFind(""); setFound([]);
                }}>{c.name} · {c.phone}</div>
              ))}
            </div>
          )}
        </div>
      )}
      <div className="row">
        <Field label="Mobile number"><input type="tel" inputMode="numeric" maxLength={15} required value={phone} disabled={mode === "REVISION"} onChange={(e) => { setPhone(e.target.value); setCustomerId(null); }} /></Field>
        <Field label="Customer"><input required maxLength={200} value={name} disabled={mode === "REVISION"} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Delivery date"><input type="date" value={delivery} onChange={(e) => setDelivery(e.target.value)} /></Field>
      </div>
      {hint && <small>{hint}</small>}
      {mode !== "REVISION" && (<><label>Address (optional)</label><input style={{ width: "100%" }} value={address} onChange={(e) => setAddress(e.target.value)} /></>)}
      <datalist id="products">{products.map((p) => <option key={p.id} value={p.name} />)}</datalist>
      <h3 style={{ marginTop: 14 }}>Items</h3>
      <p><small>Enter item size, quantity, rate and optional production details. Amount calculated from quantity, rate, size and discount.</small></p>
      {lines.map((l, i) => (
        <div className="item" key={i}>
          <div className="row">
            <input style={{ flex: 2, minWidth: 180 }} list="products" placeholder="Particulars" value={l.description} onChange={(e) => update(i, { description: e.target.value })} />
            <input style={{ width: 140 }} placeholder="Size / A4 / Custom" value={l.size_text} onChange={(e) => update(i, { size_text: e.target.value })} />
            <input style={{ width: 85 }} type="number" min="0" step="any" placeholder="Width" value={l.width} onChange={(e) => update(i, { width: e.target.value })} />
            <input style={{ width: 85 }} type="number" min="0" step="any" placeholder="Height" value={l.height} onChange={(e) => update(i, { height: e.target.value })} />
            <select value={l.unit} onChange={(e) => update(i, { unit: e.target.value })}>{["mm", "cm", "inch", "ft"].map((u) => <option key={u}>{u}</option>)}</select>
            <select value={l.rate_type} onChange={(e) => update(i, { rate_type: e.target.value })}>{RATE_TYPES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
          </div>
          <div className="row" style={{ marginTop: 7 }}>
            <label>Qty <input style={{ width: 75 }} type="number" min="0.01" step="any" value={l.quantity} onChange={(e) => update(i, { quantity: e.target.value })} /></label>
            <label>Rate <input style={{ width: 100 }} type="number" min="0" step="any" value={l.rate} onChange={(e) => update(i, { rate: e.target.value })} /></label>
            <label>Discount ₹ <input style={{ width: 90 }} type="number" min="0" step="any" value={l.discount} onChange={(e) => update(i, { discount: e.target.value })} /></label>
            <label>Amount ₹ <input style={{ width: 105 }} readOnly value={amount(l).toFixed(2)} /></label>
            <button type="button" className="small" onClick={() => quickProduct(l)}>+ Save Product</button>
            <button type="button" className="small secondary" onClick={() => setLines((ls) => ls.length > 1 ? ls.filter((_, k) => k !== i) : ls)}>×</button>
          </div>
          <div className="row" style={{ marginTop: 7 }}>
            <input placeholder="Paper / GSM / material" value={l.material} onChange={(e) => update(i, { material: e.target.value })} />
            <input placeholder="Sides / lamination / finishing" value={l.finish} onChange={(e) => update(i, { finish: e.target.value })} />
          </div>
          {isBill && (
            <div className="row" style={{ marginTop: 8 }}>
              <label>Design Charge ₹ <input style={{ width: 100 }} type="number" min="0" step="0.01" value={l.design_charge} onChange={(e) => update(i, { design_charge: e.target.value })} /></label>
              <label>Printing Department
                <select value={l.target_department_id} onChange={(e) => update(i, { target_department_id: e.target.value })}>
                  <option value="">Auto</option>
                  {production.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </label>
              <label><input type="checkbox" checked={l.needs_design} onChange={(e) => update(i, { needs_design: e.target.checked })} /> Needs design</label>
            </div>
          )}
          {mode === "QUOTATION" && (
            <div style={{ marginTop: 8 }}>
              <button type="button" className="small secondary" onClick={() => lookup(i)}>Find previous prices</button>
              {history[i]?.length ? (
                <div style={{ marginTop: 6 }}>
                  <small>Previous prices (latest 50; exact matches first)</small>
                  {history[i].slice(0, 8).map((m, k) => (
                    <div key={k} className="row" style={{ fontSize: 13, margin: "4px 0" }}>
                      <span>{m.exact ? "EXACT" : "REFERENCE"} | {m.number} | {m.customer_name} | {m.size_text ?? ""} | Qty {Number(m.quantity)} | {rs(m.rate)}</span>
                      <button type="button" className="small" disabled={!m.exact} onClick={() => update(i, { rate: m.rate })}>Use exact rate</button>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          )}
        </div>
      ))}
      <button type="button" onClick={() => setLines((ls) => [...ls, blankLine()])}>+ Add item</button>
      <h2 style={{ marginTop: 14 }}>Total {rs(total)}</h2>
      {isBill && (
        <div className="row">
          <Field label="Advance"><input type="number" min="0" value={advance} onChange={(e) => setAdvance(e.target.value)} /></Field>
          <Field label="Payment mode"><select value={payMode} onChange={(e) => setPayMode(e.target.value)}>{MODES.map((m) => <option key={m} value={m}>{modeLabel(m)}</option>)}</select></Field>
          <StaffSelect value={staff} onChange={setStaff} />
        </div>
      )}
      {mode === "REVISION" && (
        <div className="row">
          <Field label="Reason for revision (required)"><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <StaffSelect value={staff} onChange={setStaff} />
        </div>
      )}
      <Msg error={error} ok={ok} />
      <div className="row" style={{ marginTop: 12 }}>
        <button disabled={busy} onClick={() => save(false)}>{busy ? "Saving…" : "Save"}</button>
        <button className="secondary" type="button" onClick={requestDiscount}>Request discount approval</button>
        {mode !== "REVISION" && <button disabled={busy} onClick={() => save(true)}>Save & Print / PDF</button>}
      </div>
    </section>
  );
}
