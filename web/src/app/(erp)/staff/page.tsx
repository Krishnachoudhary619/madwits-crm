"use client";

import { useState } from "react";
import { Field, Modal, Msg, Table } from "@/components/erp/kit";
import { errorMessage, get, post, useLoad, v2 } from "@/lib/erp";

type User = { id: string; display_name: string; username: string; role: string; permissions: string[]; custom_permissions: string[]; department_id: string | null; is_active: boolean; last_login_at: string | null };
type Data = { items: User[]; permissions: string[]; role_defaults: Record<string, string[]> };
const ROLES = ["OWNER", "ACCOUNTANT", "DESIGNER", "PRODUCTION", "OFFICE"];

export default function Staff() {
  const { data, reload } = useLoad(() => get<Data>("/users"));
  const { data: depts } = useLoad(() => get<{ id: string; name: string }[]>("/departments", { active_only: true }));
  const [edit, setEdit] = useState<Partial<User> & { password?: string } | null>(null);
  const [msg, setMsg] = useState({ error: "", ok: "" });

  async function run(fn: () => Promise<unknown>, ok: string) {
    setMsg({ error: "", ok: "" });
    try {
      await fn();
      setMsg({ error: "", ok });
      setEdit(null);
      await reload();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  function save() {
    if (!edit) return;
    const body = { display_name: edit.display_name, username: edit.username, role: edit.role, permissions: edit.custom_permissions,
      department_id: edit.department_id || null, ...(edit.id ? { is_active: edit.is_active } : { password: edit.password }) };
    return run(() => (edit.id ? post(`/users/${edit.id}`, body, "PATCH") : post("/users", body)), "Saved.");
  }

  function setRole(role: string) {
    setEdit((e) => ({ ...e, role, custom_permissions: data?.role_defaults[role] ?? [] }));
  }

  return (
    <section>
      <div className="row"><h2 style={{ margin: 0 }}>Staff Login</h2>
        <button style={{ marginLeft: "auto" }} onClick={() => setEdit({ role: "OFFICE", custom_permissions: data?.role_defaults.OFFICE ?? [], is_active: true })}>+ New staff</button></div>
      <Msg {...msg} />
      <Table head={["Name", "Username", "Role", "Permissions", "Active", "Last login", "Actions"]}
        rows={(data?.items ?? []).map((u) => [u.display_name, u.username, u.role, <small key="p">{u.permissions.join(", ")}</small>,
          u.is_active ? "Yes" : "No", u.last_login_at ? new Date(u.last_login_at).toLocaleString("en-IN") : "-",
          <div className="row" key={u.id} style={{ gap: 4 }}>
            <button className="small" onClick={() => setEdit({ ...u })}>Edit</button>
            <button className="small secondary" onClick={() => { const p = prompt(`New password for ${u.username} (min 8)`); if (p) void run(() => post(`/users/${u.id}/reset-password`, { password: p }), "Password reset."); }}>Reset password</button>
            <button className="small secondary" onClick={() => run(() => post(`/users/${u.id}/force-logout`, {}), "Signed out.")}>Force logout</button>
            <button className="small danger" onClick={() => { if (confirm(`Delete ${u.username}? Their assigned jobs become unassigned.`)) void run(() => v2(`/users/${u.id}`, { method: "DELETE" }), "Deleted."); }}>Delete</button>
          </div>])} />
      {edit && (
        <Modal title={edit.id ? `Edit ${edit.username}` : "New staff"} onClose={() => setEdit(null)}>
          <Field label="Name"><input value={edit.display_name ?? ""} onChange={(e) => setEdit({ ...edit, display_name: e.target.value })} /></Field>
          <Field label="Username"><input value={edit.username ?? ""} onChange={(e) => setEdit({ ...edit, username: e.target.value })} /></Field>
          {!edit.id && <Field label="Password (min 8)"><input type="password" value={edit.password ?? ""} onChange={(e) => setEdit({ ...edit, password: e.target.value })} /></Field>}
          <Field label="Role"><select value={edit.role} onChange={(e) => setRole(e.target.value)}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></Field>
          {edit.role === "PRODUCTION" && (
            <Field label="Department"><select value={edit.department_id ?? ""} onChange={(e) => setEdit({ ...edit, department_id: e.target.value })}><option value="">Select</option>{(depts ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          )}
          {edit.role !== "OWNER" && (
            <><label>Permissions</label>
              <div className="row">{(data?.permissions ?? []).map((p) => (
                <label key={p} style={{ fontWeight: "normal", margin: 0 }}>
                  <input type="checkbox" checked={edit.custom_permissions?.includes(p) ?? false} onChange={(e) => setEdit({ ...edit,
                    custom_permissions: e.target.checked ? [...(edit.custom_permissions ?? []), p] : (edit.custom_permissions ?? []).filter((x) => x !== p) })} /> {p}
                </label>))}
              </div></>
          )}
          {edit.id && <label><input type="checkbox" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} /> Active</label>}
          <Msg error={msg.error} />
          <button style={{ marginTop: 10 }} onClick={save}>Save</button>
        </Modal>
      )}
    </section>
  );
}
