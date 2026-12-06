"use client";

import { ReactNode, useEffect, useState } from "react";
import { get, label } from "@/lib/erp";

export function Field({ label: text, children }: { label: string; children: ReactNode }) {
  return (
    <div className="field">
      <label>{text}</label>
      {children}
    </div>
  );
}

export function Table({ head, rows, empty = "No records." }: { head: ReactNode[]; rows: ReactNode[][]; empty?: string }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>{head.map((h, i) => <th key={i}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)
          ) : (
            <tr><td colSpan={head.length} className="muted">{empty}</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export function Msg({ error, ok }: { error?: string; ok?: string }) {
  if (error) return <div className="notice">{error}</div>;
  if (ok) return <div className="ok">{ok}</div>;
  return null;
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="row">
          <h3 style={{ margin: 0 }}>{title}</h3>
          <button className="secondary small" style={{ marginLeft: "auto" }} onClick={onClose}>×</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Status({ value }: { value: string }) {
  const cls = value === "READY" || value === "DELIVERED" ? "ready" : value === "CANCELLED" ? "cancel"
    : value.startsWith("DESIGN") || value === "APPROVAL_PENDING" ? "design" : "";
  return <span className={`pill ${cls}`}>{label(value)}</span>;
}

type Option = { id: string; display_name: string };
let staffCache: Promise<Option[]> | null = null;

export function useStaff() {
  const [staff, setStaff] = useState<Option[]>([]);
  useEffect(() => {
    staffCache ??= get<Option[]>("/users/attribution-options");
    staffCache.then(setStaff).catch(() => (staffCache = null));
  }, []);
  return staff;
}

export function StaffSelect({ value, onChange, label: text = "Staff" }: { value: string; onChange: (v: string) => void; label?: string }) {
  const staff = useStaff();
  return (
    <Field label={text}>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Me</option>
        {staff.map((s) => <option key={s.id} value={s.id}>{s.display_name}</option>)}
      </select>
    </Field>
  );
}

export function Pager({ page, total, size, onPage }: { page: number; total: number; size: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="row" style={{ marginTop: 10 }}>
      <button className="secondary small" disabled={page <= 1} onClick={() => onPage(page - 1)}>Prev</button>
      <span className="muted">Page {page} of {pages} · {total} records</span>
      <button className="secondary small" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </div>
  );
}
