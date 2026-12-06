"use client";

import { useState } from "react";
import { Field } from "@/components/erp/kit";
import { rs } from "@/lib/erp";

function Num({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return <Field label={label}><input type="number" min="0" step="any" value={value} onChange={(e) => onChange(e.target.value)} /></Field>;
}

export default function Costing() {
  const [c, setC] = useState({ paper: "0", print: "0", finish: "0", other: "0", qty: "1000", markup: "30" });
  const [s, setS] = useState({ sw: "320", sh: "450", pw: "92", ph: "54", pc: "1000" });
  const n = (v: string) => Number(v) || 0;
  const cost = n(c.paper) + n(c.print) + n(c.finish) + n(c.other);
  const sell = cost * (1 + n(c.markup) / 100);
  const a = Math.floor(n(s.sw) / n(s.pw)) * Math.floor(n(s.sh) / n(s.ph)) || 0;
  const b = Math.floor(n(s.sw) / n(s.ph)) * Math.floor(n(s.sh) / n(s.pw)) || 0;
  const per = Math.max(a, b);
  const sc = (k: keyof typeof c) => (v: string) => setC((x) => ({ ...x, [k]: v }));
  const ss = (k: keyof typeof s) => (v: string) => setS((x) => ({ ...x, [k]: v }));
  return (
    <>
      <section>
        <h2>Costing calculator</h2>
        <p>Manual cost inputs — no automatic supplier rate master.</p>
        <div className="row">
          <Num label="Paper / material cost" value={c.paper} onChange={sc("paper")} />
          <Num label="Printing / machine cost" value={c.print} onChange={sc("print")} />
          <Num label="Finishing" value={c.finish} onChange={sc("finish")} />
          <Num label="Design / labour / other" value={c.other} onChange={sc("other")} />
          <Num label="Quantity" value={c.qty} onChange={sc("qty")} />
          <Num label="Markup % on cost" value={c.markup} onChange={sc("markup")} />
        </div>
        <div className="cards" style={{ marginTop: 12 }}>
          <div className="card"><small>Cost</small><b>{rs(cost)}</b></div>
          <div className="card"><small>Selling price</small><b>{rs(sell)}</b></div>
          <div className="card"><small>Estimated markup</small><b>{rs(sell - cost)}</b></div>
          <div className="card"><small>Per piece</small><b>{n(c.qty) > 0 ? rs(sell / n(c.qty)) : "-"}</b></div>
        </div>
      </section>
      <section>
        <h2>Paper cutting estimate</h2>
        <p>All dimensions in mm. Enter usable sheet area after gripper/margins and finished piece size including bleed. Simple uniform grid; mixed orientations and guillotine constraints are not optimized.</p>
        <div className="row">
          <Num label="Usable sheet width" value={s.sw} onChange={ss("sw")} />
          <Num label="Usable sheet height" value={s.sh} onChange={ss("sh")} />
          <Num label="Piece width" value={s.pw} onChange={ss("pw")} />
          <Num label="Piece height" value={s.ph} onChange={ss("ph")} />
          <Num label="Required pieces" value={s.pc} onChange={ss("pc")} />
        </div>
        <div className="cards" style={{ marginTop: 12 }}>
          <div className="card"><small>Pieces per sheet</small><b>{per}</b></div>
          <div className="card"><small>Orientation</small><b>{a >= b ? "Normal" : "Rotated 90°"}</b></div>
          <div className="card"><small>Sheets needed</small><b>{per ? Math.ceil(n(s.pc) / per) : "Not possible"}</b></div>
        </div>
      </section>
    </>
  );
}
