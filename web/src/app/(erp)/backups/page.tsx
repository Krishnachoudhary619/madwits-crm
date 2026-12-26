"use client";

import { useState } from "react";
import { Modal, Msg, Pager, Table } from "@/components/erp/kit";
import { errorMessage, get, useLoad, type Paged } from "@/lib/erp";

type BackupRow = {
  id: string;
  filename: string;
  timestamp: string | null;
  size_bytes: number | null;
  status: string;
  duration_seconds: number | null;
  error?: string | null;
  upload_status?: string | null;
};

type Dashboard = Paged<BackupRow> & {
  configured: boolean;
  system_status: string;
  last_successful_at: string | null;
  last_successful_filename: string | null;
  last_status: string | null;
  next_scheduled_at: string;
  schedule: string;
  timezone: string;
  retention_days: number;
  successful_count: number;
  failed_count: number;
  total_count: number;
  latest_size_bytes: number | null;
};

const TILES: [string, string, (d: Dashboard) => string, string][] = [
  ["last", "Last successful backup", (d) => fmtTime(d.last_successful_at), "#0796b6"],
  ["next", "Next scheduled backup", (d) => fmtTime(d.next_scheduled_at), "#3589c8"],
  ["ok", "Successful backups", (d) => String(d.successful_count), "#39936b"],
  ["fail", "Failed backups", (d) => String(d.failed_count), "#c84759"],
  ["size", "Latest backup size", (d) => fmtSize(d.latest_size_bytes), "#7559a8"],
  ["sys", "Backup system status", (d) => d.system_status, "#168b81"],
];

function fmtTime(v: string | null | undefined) {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return v;
  return d.toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
}

function fmtSize(bytes: number | null | undefined) {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function BackupsPage() {
  const [page, setPage] = useState(1);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [detail, setDetail] = useState<BackupRow | null>(null);
  const [creating, setCreating] = useState(false);
  const dash = useLoad(() => get<Dashboard>("/backups", { page, page_size: 20 }), [page]);

  async function createBackup() {
    setCreating(true);
    setMsg({ error: "", ok: "" });
    try {
      const response = await fetch("/crm/api/v2/backups/local", {
        method: "POST",
        cache: "no-store",
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.error?.message ?? "Backup failed. Please try again.");
      }
      const filename = response.headers.get("content-disposition")
        ?.match(/filename="(crm_backup_[\d_-]+\.dump)"/)?.[1];
      const file = await response.blob();
      const size = response.headers.get("content-length");
      if (!filename || (size && file.size !== Number(size)) || await file.slice(0, 5).text() !== "PGDMP") {
        throw new Error("The backup was incomplete. Please try again.");
      }
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      setMsg({ error: "", ok: `Download started for ${filename} (${fmtSize(file.size)}). Check your Downloads folder.` });
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    } finally {
      setCreating(false);
    }
  }

  async function refresh() {
    setMsg({ error: "", ok: "" });
    try {
      await dash.reload();
      setMsg({ error: "", ok: "Status refreshed." });
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function download(id: string) {
    setMsg({ error: "", ok: "" });
    try {
      const out = await get<{ url: string; filename: string }>(`/backups/${id}/download`);
      window.location.assign(out.url);
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  async function viewError(id: string) {
    setMsg({ error: "", ok: "" });
    try {
      setDetail(await get<BackupRow>(`/backups/${id}`));
    } catch (e) {
      setMsg({ error: errorMessage(e), ok: "" });
    }
  }

  if (!dash.data) return <Msg error={dash.error} />;
  const d = dash.data;

  return (
    <>
      <section>
        <div className="row">
          <h2 style={{ margin: 0 }}>Backup Management</h2>
          <button type="button" disabled={creating} onClick={() => void createBackup()} style={{ marginLeft: "auto" }}>
            {creating ? "Preparing backup…" : "Create and download backup"}
          </button>
          <button className="secondary small" type="button" onClick={() => void refresh()}>
            Refresh status
          </button>
        </div>
        <p className="muted">
          Save a fresh copy of the entire database to this device. Keep the file private.
        </p>
        <p className="muted">
          Daily custom-format dumps to private S3. Schedule {d.schedule} {d.timezone}. Retention {d.retention_days} days.
          {!d.configured ? " Backup storage is not configured on this host." : ""}
        </p>
        <Msg error={dash.error || msg.error} ok={msg.ok} />
        <div className="mwtiles">
          {TILES.map(([k, label, value, color]) => (
            <div key={k} className="mwtile" style={{ background: color }}>
              <small>{label}</small>
              <b>{value(d)}</b>
            </div>
          ))}
        </div>
      </section>
      <section>
        <h3>Backup history</h3>
        <Table
          head={["Date and time", "Filename", "Size", "Status", "Actions"]}
          rows={(d.items ?? []).map((row) => [
            fmtTime(row.timestamp),
            row.filename,
            fmtSize(row.size_bytes),
            row.status,
            <div className="row" key={row.id}>
              {row.status === "SUCCESS" && (
                <button className="small secondary" type="button" onClick={() => void download(row.id)}>Download</button>
              )}
              <button className="small secondary" type="button" onClick={() => void viewError(row.id)}>
                {row.status === "FAILED" ? "View error" : "Details"}
              </button>
            </div>,
          ])}
        />
        <Pager page={page} total={d.total} size={d.page_size} onPage={setPage} />
      </section>
      {detail && (
        <Modal title={detail.filename} onClose={() => setDetail(null)}>
          <p><b>Status:</b> {detail.status}</p>
          <p><b>Time:</b> {fmtTime(detail.timestamp)}</p>
          <p><b>Size:</b> {fmtSize(detail.size_bytes)}</p>
          <p><b>Upload:</b> {detail.upload_status ?? "—"}</p>
          {detail.error ? <p className="notice">{detail.error}</p> : <p className="muted">No error recorded.</p>}
        </Modal>
      )}
    </>
  );
}
