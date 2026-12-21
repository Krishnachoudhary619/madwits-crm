"use client";

import { useEffect, useState } from "react";
import { Field, Msg } from "@/components/erp/kit";
import { customerIdentityError, errorMessage, post } from "@/lib/erp";

export type CustomerDetails = {
  id: string;
  name: string;
  phone: string;
  address: string | null;
  business_name?: string | null;
};

export function customerEditHref(id: string) {
  return `/customers?id=${id}`;
}

export function CustomerEdit({
  customer,
  onSaved,
  path,
  okMessage = "Customer saved. Reprint the invoice to use the updated name.",
  saveLabel = "Save customer",
}: {
  customer: CustomerDetails;
  onSaved?: (next: CustomerDetails) => void;
  path?: string;
  okMessage?: string;
  saveLabel?: string;
}) {
  const [form, setForm] = useState({
    name: customer.name,
    phone: customer.phone,
    business_name: customer.business_name ?? "",
    address: customer.address ?? "",
  });
  const [msg, setMsg] = useState({ error: "", ok: "" });

  useEffect(() => {
    setForm({
      name: customer.name,
      phone: customer.phone,
      business_name: customer.business_name ?? "",
      address: customer.address ?? "",
    });
    setMsg({ error: "", ok: "" });
  }, [customer.id, customer.name, customer.phone, customer.address, customer.business_name]);

  async function save() {
    setMsg({ error: "", ok: "" });
    try {
      const invalid = customerIdentityError(form.name, form.phone);
      if (invalid) throw new Error(invalid);
      const saved = await post<CustomerDetails>(path ?? `/customers/${customer.id}`, {
        name: form.name.trim(),
        phone: form.phone.trim(),
        business_name: form.business_name.trim() || null,
        address: form.address.trim() || null,
      }, "PATCH");
      setMsg({ error: "", ok: okMessage });
      onSaved?.(saved);
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  return (
    <>
      <div className="row">
        <Field label="Customer name"><input value={form.name} required maxLength={200} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Mobile"><input type="tel" inputMode="numeric" value={form.phone} required maxLength={15} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
        <Field label="Business name (optional)"><input value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} /></Field>
      </div>
      <Field label="Address (optional)"><input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} /></Field>
      <Msg {...msg} />
      <button type="button" style={{ marginTop: 8 }} onClick={() => void save()}>{saveLabel}</button>
    </>
  );
}
