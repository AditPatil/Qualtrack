import { formatDate, formatDateTime } from "../dates.js";
import { useState } from "react";
import { IssueDialog } from "./QualtrackIssueCard.jsx";
import useQualtrackData from "../hooks/useQualtrackData.js";
import { onePagerPath } from "../navigation.js";
import ShopWorkHistory from "./ShopWorkHistory.jsx";
import "./VehicleHistory.css";

const recurrenceLabels = { first: "First recorded mode", recurring: "Recurring mode", same_day: "Same-day mode", unknown: "Mode recurrence unknown" };

function Timeline({ complaintId, config }) {
  const result = useQualtrackData(`/complaints/${complaintId}/vehicle-history`);
  if (!result) return <p role="status">Loading vehicle history…</p>;
  if (result.error) return <p role="alert">{result.error}</p>;
  const { summary, complaints, pending_review } = result.data;
  const shops = config.shop_labels || config.shops;
  return (
    <section className="vehicle-timeline">
      <dl className="vehicle-history-stats">
        <div><dt>First escalation</dt><dd>{formatDate(summary.first_date) || "Unknown"}</dd></div>
        <div><dt>Latest escalation</dt><dd>{formatDate(summary.latest_date) || "Unknown"}</dd></div>
        <div><dt>Recorded complaints</dt><dd>{summary.total}</dd></div>
        <div><dt>Open / in progress</dt><dd>{summary.open}</dd></div>
        <div><dt>Repeated recorded modes</dt><dd>{summary.repeated_modes}</dd></div>
      </dl>
      {!!pending_review.length && <details className="vehicle-history-warning vehicle-timeline-details">
        <summary>{pending_review.length} potential {pending_review.length === 1 ? "match" : "matches"} awaiting import review</summary>
        <p>These rows are excluded from recorded complaint counts. <a href="/qualtrack/quality">Open Quality to review</a></p>
        <ul>{pending_review.map((row) => <li key={row.id}><strong>{formatDate(row.date) || "Unknown date"}</strong> · {row.file} / {row.sheet}, row {row.row}<p className="vehicle-timeline-voc">{row.voc}</p></li>)}</ul>
      </details>}
      <ol className="vehicle-timeline-list">
        {complaints.map((item) => (
          <li key={item.id} className={item.id === complaintId ? "vehicle-timeline-current" : undefined}>
            <div className="vehicle-timeline-heading">
              <strong>{formatDate(item.date) || "Date unknown"}</strong>
              <span>{item.model} · Complaint #{item.id}{item.id === complaintId ? " · Current issue" : ""}</span>
              <span>{config.statuses[item.status] || "Unassigned"}</span>
            </div>
            <p className="vehicle-timeline-meta">{[item.aggregate, shops[item.shop], item.mileage_km != null ? `${item.mileage_km.toLocaleString()} km` : null].filter(Boolean).join(" · ")}</p>
            {item.possible_duplicate && <p className="vehicle-history-warning">Potential duplicate — another recorded complaint has the same VIN, date and complaint text.</p>}
            <p className="vehicle-timeline-voc">{item.voc}</p>
            <p className="vehicle-timeline-meta">{recurrenceLabels[item.recurrence]}{item.failure_mode ? ` · ${item.failure_mode}` : ""}{item.raybg ? ` · RAYBG ${item.raybg}` : ""}</p>
            {!!item.actions.length && <details className="vehicle-timeline-details"><summary>Recorded actions and dates</summary>
              <dl>{item.actions.map((action) => <div key={action.label}><dt>{action.label}{action.date ? ` · ${formatDate(action.date)}` : " · Date not recorded"}</dt><dd>{action.text || ""}</dd></div>)}</dl>
            </details>}
            {!!item.events.length && <details className="vehicle-timeline-details"><summary>QualTrack task history ({item.events.length})</summary>
              <ul>{item.events.map((event) => <li key={event.id}>{formatDateTime(event.date)} · {event.from_shop && event.from_shop !== event.to_shop ? `${shops[event.from_shop] || event.from_shop} → ` : ""}{shops[event.to_shop] || event.to_shop} · {event.previous_status && event.previous_status !== event.status ? `${config.statuses[event.previous_status]} → ` : ""}{config.statuses[event.status] || event.status}</li>)}</ul>
            </details>}
            {!!item.shop_work?.length && <details className="vehicle-timeline-details"><summary>Shop work updates ({item.shop_work.length})</summary>
              <ShopWorkHistory complaintId={item.id} records={item.shop_work} config={config} />
            </details>}
            <a className="qualtrack-one-pager-link" href={onePagerPath(item.id)}>Open one-pager</a>
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function VehicleHistory({ complaintId, vin, summary, config, compact = false }) {
  const [open, setOpen] = useState(false);
  if (!complaintId) return null;
  if (compact) return (
    <div className="vehicle-history-compact">
      {vin ? <>
        <button type="button" className="qualtrack-link" aria-label={`View vehicle timeline for ${vin}`} aria-haspopup="dialog" onClick={() => setOpen(true)}>
          {summary ? `${summary.total} ${summary.total === 1 ? "complaint" : "complaints"}` : "View timeline"}
        </button>
        {summary?.repeated_modes > 0 && <span className="qualtrack-row-repeat">{summary.repeated_modes} repeated {summary.repeated_modes === 1 ? "mode" : "modes"}</span>}
      </> : <span className="qualtrack-row-meta">—</span>}
      {open && <IssueDialog title="Vehicle history" issueId={vin} referenceType="VIN" status={summary ? `${summary.total} complaints` : "History"} onClose={() => setOpen(false)}>
        <Timeline complaintId={complaintId} config={config} />
      </IssueDialog>}
    </div>
  );
  if (!vin) return <div className="vehicle-history-card"><span>VIN not recorded</span></div>;
  return (
    <div className="vehicle-history-card">
      <div className="vehicle-history-card-heading"><strong>Vehicle history</strong><span className="vehicle-history-vin">{vin}</span></div>
      {summary && <p>{summary.total} recorded {summary.total === 1 ? "complaint" : "complaints"} · {Math.max(0, summary.total - 1)} other {summary.total === 2 ? "complaint" : "complaints"} · {summary.repeated_modes} repeated {summary.repeated_modes === 1 ? "mode" : "modes"}</p>}
      <button type="button" className="qualtrack-link" aria-haspopup="dialog" onClick={() => setOpen(true)}>View vehicle timeline</button>
      {open && <IssueDialog title="Vehicle history" issueId={vin} referenceType="VIN" status={summary ? `${summary.total} complaints` : "History"} onClose={() => setOpen(false)}>
        <Timeline complaintId={complaintId} config={config} />
      </IssueDialog>}
    </div>
  );
}
