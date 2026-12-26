"use client";

import { FormEvent, useEffect, useState } from "react";

type PublicStatus = {
  last_backup_at: string | null;
  last_backup_status: string | null;
  last_successful_at: string | null;
  next_scheduled_at: string;
  total_count: number;
  failed_count: number;
  system_status: string;
  timezone: string;
  recent_failures: { timestamp: string | null; status: string; filename: string | null }[];
};

function fmt(v: string | null | undefined) {
  if (!v) return "—";
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? v : d.toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
}

export default function BackupStatusPage() {
  const [token, setToken] = useState("");
  const [stored, setStored] = useState("");
  const [data, setData] = useState<PublicStatus | null>(null);
  const [error, setError] = useState("");

  async function load(value: string) {
    setError("");
    const res = await fetch("/crm/api/v2/backup-status/public", {
      headers: { "x-backup-status-token": value },
      cache: "no-store",
    });
    if (!res.ok) {
      setData(null);
      setError(res.status === 429 ? "Too many attempts. Try later." : "Invalid token or page unavailable.");
      return;
    }
    setData(await res.json());
    sessionStorage.setItem("backup-status-token", value);
    setStored(value);
  }

  useEffect(() => {
    const existing = sessionStorage.getItem("backup-status-token") || "";
    if (existing) void load(existing);
  }, []);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void load(token);
  }

  return (
    <main style={{ maxWidth: 640, margin: "0 auto", padding: 20 }}>
      <h1 style={{ fontSize: "1.3rem" }}>CRM backup status</h1>
      {!data && (
        <form onSubmit={onSubmit} className="card">
          <label htmlFor="token">Backup status token</label>
          <input id="token" type="password" value={token} onChange={(e) => setToken(e.target.value)} required />
          <button type="submit" style={{ marginTop: 12 }}>View status</button>
        </form>
      )}
      {error && <p className="notice">{error}</p>}
      {data && (
        <>
          <section>
            <div className="row"><span>System</span><b>{data.system_status}</b></div>
            <div className="row"><span>Last backup</span><span>{fmt(data.last_backup_at)}</span></div>
            <div className="row"><span>Last status</span><span>{data.last_backup_status || "—"}</span></div>
            <div className="row"><span>Last success</span><span>{fmt(data.last_successful_at)}</span></div>
            <div className="row"><span>Next scheduled</span><span>{fmt(data.next_scheduled_at)}</span></div>
            <div className="row"><span>Total backups</span><span>{data.total_count}</span></div>
            <div className="row"><span>Failures</span><span>{data.failed_count}</span></div>
          </section>
          <section>
            <h2>Recent failures</h2>
            {data.recent_failures.length === 0 && <p className="muted">No recent failures.</p>}
            {data.recent_failures.map((item, i) => (
              <p key={i}>{fmt(item.timestamp)} · {item.filename}</p>
            ))}
            <button className="secondary small" type="button" onClick={() => void load(stored)}>Refresh</button>
          </section>
        </>
      )}
    </main>
  );
}
