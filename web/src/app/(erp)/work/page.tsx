"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Field, Modal, Msg, Pager, StaffSelect, Status, Table, useStaff } from "@/components/erp/kit";
import { can, useMe } from "@/components/erp/Shell";
import { dmy, errorMessage, get, label, post, rs, useLoad, waLink, type Paged } from "@/lib/erp";

type Job = {
  id: string; job_number: string; status: string; bill_number: string; document_id: string; customer_name: string;
  customer_phone: string; description: string; size_text: string | null; quantity: string; material: string | null;
  finish: string | null; department_id: string; department: string; department_kind: string; target_department_id: string | null;
  assigned_user_id: string | null; assigned_name: string | null; vendor_id: string | null; vendor_due_date: string | null;
  vendor_cost: string | null; file_location: string | null; artwork_version: number; design_charge: string;
  customer_informed_at: string | null; due_date: string | null; notes: string | null; allowed_next: string[];
};
type Dept = { id: string; name: string; kind: string };
type Vendor = { id: string; name: string };
type Event = { event: string; from_status: string | null; to_status: string | null; operator: string; attributed: string; notes: string | null; at: string };

const TABS: [string, string, Record<string, string | boolean>][] = [
  ["production", "Production", {}], ["ready", "Ready Jobs", { status: "READY" }],
  ["call", "Call Pending", { call_pending: true }], ["delivered", "Delivered", { status: "DELIVERED" }],
  ["search", "Search", { include_closed: true }],
];

function Work() {
  const me = useMe();
  const router = useRouter();
  const tab = useSearchParams().get("tab") ?? "production";
  const [q, setQ] = useState("");
  const [dept, setDept] = useState("");
  const [mine, setMine] = useState(false);
  const [page, setPage] = useState(1);
  const [depts, setDepts] = useState<Dept[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [modal, setModal] = useState<{ kind: string; job: Job } | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [staff, setStaff] = useState("");
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [events, setEvents] = useState<Event[]>([]);
  const users = useStaff();
  const params = TABS.find((t) => t[0] === tab)?.[2] ?? {};
  const { data, reload } = useLoad(
    () => get<Paged<Job>>("/jobs", { ...params, q, department_id: dept, mine, page }),
    [tab, q, dept, mine, page], 15000,
  );

  useEffect(() => {
    get<Dept[]>("/departments", { active_only: true }).then(setDepts).catch(() => undefined);
    get<Vendor[]>("/vendors", { active_only: true }).then(setVendors).catch(() => undefined);
  }, []);

  const jobs = (data?.items ?? []).filter((j) => tab !== "production" || j.status !== "READY");
  const set = (k: string) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function act(job: Job, path: string, body: Record<string, unknown>, ok: string) {
    setMsg({ error: "", ok: "" });
    try {
      await post(`/jobs/${job.id}/${path}`, { expected_status: job.status, attributed_user_id: staff || null, ...body });
      setModal(null);
      setForm({});
      setMsg({ error: "", ok: `${job.job_number}: ${ok}` });
      await reload();
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function openHistory(job: Job) {
    setEvents(await get<Event[]>(`/jobs/${job.id}/history`));
    setModal({ kind: "history", job });
  }

  function readyText(j: Job) {
    return `Dear ${j.customer_name}, your order ${j.bill_number} (${j.description}) is ready for pickup. - MadWits`;
  }

  return (
    <>
      <section>
        <div className="row"><h2 style={{ margin: 0 }}>Pending Work</h2></div>
        <div className="tabs" style={{ marginTop: 10 }}>
          {TABS.map(([k, n]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setPage(1); router.replace(`/work?tab=${k}`); }}>{n}</button>)}
        </div>
        <div className="row">
          <Field label="Search bill, job, customer or mobile"><input value={q} onChange={(e) => { setPage(1); setQ(e.target.value); }} /></Field>
          <Field label="Department"><select value={dept} onChange={(e) => setDept(e.target.value)}><option value="">All</option>{depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          <StaffSelect value={staff} onChange={setStaff} label="Updated by (attribution)" />
          <label style={{ alignSelf: "flex-end" }}><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Assigned to me</label>
        </div>
        <Msg {...msg} />
      </section>
      <section>
        <Table
          head={["Job", "Customer", "Product", "Department", "Due", "Status", "Assigned", "Actions"]}
          rows={jobs.map((j) => [
            <><b>{j.job_number}</b><br /><small>{j.bill_number}</small></>,
            <>{j.customer_name}<br /><small>{j.customer_phone}</small></>,
            <>{j.description}<br /><small>{[j.size_text, `Qty ${Number(j.quantity)}`, j.material, j.finish].filter(Boolean).join(" · ")}</small>
              {j.file_location && <><br /><small>File: {j.file_location}</small></>}</>,
            j.department, dmy(j.due_date),
            <><Status value={j.status} />{j.status === "READY" && !j.customer_informed_at && <><br /><small>Call pending</small></>}</>,
            j.assigned_name ?? "-",
            <div className="row" key={j.id} style={{ gap: 4 }}>
              {j.allowed_next.filter((s) => !(j.status === "APPROVED" && s === "QUEUED")).map((s) => (
                <button key={s} className="small" onClick={() => act(j, "status", { to_status: s }, label(s))}>{label(s)}</button>
              ))}
              {j.department_kind === "DESIGN" && <button className="small" onClick={() => { setForm({ department_id: j.target_department_id ?? "", final_design_charge: j.design_charge }); setModal({ kind: "design", job: j }); }}>Design Ready</button>}
              {!["READY", "DELIVERED", "CANCELLED"].includes(j.status) && <button className="small secondary" onClick={() => setModal({ kind: "direct", job: j })}>Direct Ready</button>}
              {can(me, "Assign Jobs") && <button className="small secondary" onClick={() => { setForm({ user_id: j.assigned_user_id ?? "" }); setModal({ kind: "assign", job: j }); }}>Assign</button>}
              {can(me, "Assign Jobs") && ["QUEUED", "APPROVED", "DESIGN_PENDING"].includes(j.status) && <button className="small secondary" onClick={() => { setForm({ department_id: "" }); setModal({ kind: "route", job: j }); }}>Route</button>}
              {j.department_kind === "OUTSOURCE" && <button className="small secondary" onClick={() => { setForm({ vendor_id: j.vendor_id ?? "", vendor_due_date: j.vendor_due_date ?? "", vendor_cost: j.vendor_cost ?? "" }); setModal({ kind: "vendor", job: j }); }}>Vendor</button>}
              {j.status === "READY" && !j.customer_informed_at && <>
                <a className="btn small secondary" href={waLink(j.customer_phone, readyText(j))} target="_blank" rel="noreferrer">WhatsApp</a>
                <button className="small" onClick={() => act(j, "informed", {}, "Customer informed")}>Informed</button>
              </>}
              <button className="small secondary" onClick={() => openHistory(j)}>History</button>
            </div>,
          ])}
        />
        {data && <Pager page={page} total={data.total} size={data.page_size} onPage={setPage} />}
      </section>

      {modal?.kind === "design" && (
        <Modal title={`Design Ready · ${modal.job.job_number}`} onClose={() => setModal(null)}>
          <Field label="Final design charge ₹"><input type="number" min="0" value={form.final_design_charge ?? ""} onChange={set("final_design_charge")} /></Field>
          <Field label="File location"><input value={form.file_location ?? modal.job.file_location ?? ""} onChange={set("file_location")} /></Field>
          <Field label="Send to department"><select value={form.department_id} onChange={set("department_id")}>{depts.filter((d) => d.kind !== "DESIGN").map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          <Msg error={msg.error} />
          <button style={{ marginTop: 10 }} onClick={() => act(modal.job, "design-ready", {
            final_design_charge: form.final_design_charge || null, file_location: form.file_location ?? modal.job.file_location,
            department_id: form.department_id || null }, "Design ready")}>Confirm</button>
        </Modal>
      )}
      {modal?.kind === "direct" && (
        <Modal title={`Direct Ready · ${modal.job.job_number}`} onClose={() => setModal(null)}>
          <p className="warn">Skip remaining steps and mark this job Ready?</p>
          <button onClick={() => act(modal.job, "direct-ready", { confirm: true }, "Ready")}>Yes, mark ready</button>
        </Modal>
      )}
      {modal?.kind === "assign" && (
        <Modal title={`Assign · ${modal.job.job_number}`} onClose={() => setModal(null)}>
          <Field label="Assign to"><select value={form.user_id} onChange={set("user_id")}><option value="">Unassigned</option>{users.map((u) => <option key={u.id} value={u.id}>{u.display_name}</option>)}</select></Field>
          <button style={{ marginTop: 10 }} onClick={() => act(modal.job, "assign", { user_id: form.user_id || null }, "Assigned")}>Save</button>
        </Modal>
      )}
      {modal?.kind === "route" && (
        <Modal title={`Route · ${modal.job.job_number}`} onClose={() => setModal(null)}>
          <Field label="Department"><select value={form.department_id} onChange={set("department_id")}><option value="">Select</option>{depts.filter((d) => d.kind !== "DESIGN").map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          <Msg error={msg.error} />
          <button style={{ marginTop: 10 }} onClick={() => act(modal.job, "route", { department_id: form.department_id || null }, "Routed")}>Route</button>
        </Modal>
      )}
      {modal?.kind === "vendor" && (
        <Modal title={`Outsource vendor · ${modal.job.job_number}`} onClose={() => setModal(null)}>
          <Field label="Vendor"><select value={form.vendor_id} onChange={set("vendor_id")}><option value="">Select</option>{vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></Field>
          <Field label="Vendor due date"><input type="date" value={form.vendor_due_date} onChange={set("vendor_due_date")} /></Field>
          <Field label="Vendor cost ₹"><input type="number" min="0" value={form.vendor_cost} onChange={set("vendor_cost")} /></Field>
          <Msg error={msg.error} />
          <button style={{ marginTop: 10 }} onClick={() => act(modal.job, "details", { vendor_id: form.vendor_id || null,
            vendor_due_date: form.vendor_due_date || null, vendor_cost: form.vendor_cost || null }, "Vendor saved")}>Save</button>
        </Modal>
      )}
      {modal?.kind === "history" && (
        <Modal title={`History · ${modal.job.job_number}`} onClose={() => setModal(null)}>
          <Table head={["When", "Event", "Status", "Done by", "Attributed to"]}
            rows={events.map((e) => [new Date(e.at).toLocaleString("en-IN"), e.event,
              e.to_status ? `${label(e.from_status)} → ${label(e.to_status)}` : "-", e.operator, e.attributed])} />
          <p className="muted">Design charge on bill: {rs(modal.job.design_charge)} · Artwork v{modal.job.artwork_version}</p>
        </Modal>
      )}
    </>
  );
}

export default function Page() {
  return <Suspense><Work /></Suspense>;
}
