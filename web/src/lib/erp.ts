"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, qs, type QueryValue } from "@/lib/api/client";
import { errorMessage } from "@/lib/errors";

export const v2 = <T,>(path: string, init?: RequestInit) => api<T>(`/api/v2${path}`, init);
export const post = <T,>(path: string, body: unknown, method = "POST") =>
  v2<T>(path, { method, body: JSON.stringify(body ?? {}) });
export const get = <T,>(path: string, params: Record<string, QueryValue> = {}) => v2<T>(path + qs(params));
export { errorMessage };

export type Paged<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  amount_total?: string;
  outstanding_total?: string;
  received_total?: string;
};

export type Me = {
  id: string;
  display_name: string;
  username: string;
  role: string;
  permissions: string[];
  department_id: string | null;
  is_owner: boolean;
};

const inr = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const rs = (v: string | number | null | undefined) => `₹${inr.format(Number(v || 0))}`;

export function dmy(v: string | null | undefined): string {
  if (!v) return "-";
  const [y, m, d] = v.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

export const todayISO = () => {
  const now = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
};

export const STATUS_LABEL: Record<string, string> = {
  DESIGN_PENDING: "Design Pending", DESIGNING: "Designing", APPROVAL_PENDING: "Approval Pending",
  APPROVED: "Approved", QUEUED: "Queued", PRINTING: "Printing", FINISHING: "Finishing",
  FILE_SENT: "File Sent", IN_PRODUCTION: "In Production", DISPATCHED: "Dispatched",
  RECEIVED: "Received", READY: "Ready", DELIVERED: "Delivered", CANCELLED: "Cancelled",
};
export const label = (s: string | null | undefined) => (s ? STATUS_LABEL[s] ?? s.replace(/_/g, " ") : "-");

export const MODES = ["CASH", "UPI", "CARD", "BANK", "CREDIT", "OTHER"];
export const modeLabel = (m: string) => m.charAt(0) + m.slice(1).toLowerCase();

export function mobileDigits(phone: string): string {
  let digits = phone.replace(/\D/g, "");
  if (digits.length === 12 && digits.startsWith("91")) digits = digits.slice(2);
  if (digits.length === 11 && digits.startsWith("0")) digits = digits.slice(1);
  return digits;
}

export function customerIdentityError(name: string, phone: string): string | null {
  if (!name.trim()) return "Customer name is required.";
  const digits = mobileDigits(phone);
  if (digits.length !== 10 || !/^[6-9]/.test(digits)) return "Enter a valid 10-digit mobile number.";
  return null;
}

export function waLink(phone: string, text: string): string {
  let digits = mobileDigits(phone);
  if (digits.length === 10) digits = `91${digits}`;
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}

export function useLoad<T>(loader: () => Promise<T>, deps: unknown[] = [], pollMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const ref = useRef(loader);
  ref.current = loader;
  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setData(await ref.current());
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void reload();
    if (!pollMs) return;
    const t = setInterval(() => {
      if (!document.hidden) void reload();
    }, pollMs);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading, reload, setData };
}
