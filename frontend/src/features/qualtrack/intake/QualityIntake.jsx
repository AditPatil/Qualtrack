import { formatDate, formatDateField } from "../dates.js";
import { useEffect, useState } from "react";
import { qualtrackRequest } from "../tasks/QualtrackTasks.jsx";
import QualityImportRecords from "./QualityImportRecords.jsx";
import QualtrackFilters from "../components/QualtrackFilters.jsx";
import IssueCard, { IssueList } from "../components/QualtrackIssueCard.jsx";
import VehicleHistory from "../components/VehicleHistory.jsx";
import IssueVehiclePosition from "../components/IssueVehiclePosition.jsx";
import ManualIssueForm from "./ManualIssueForm.jsx";
import { onePagerPath } from "../navigation.js";

const complaintViews = {
  label: "Assignment",
  all: "All complaints",
  options: { assigned: "Assigned", unassigned: "No matching shop" },
};

export function ComplaintCard({ item, config, showShop = true }) {
  return (
    <IssueCard
      title={item.model || item.car_line || "Complaint"}
      vin={item.vin}
      issueId={item.id}
      referenceType="Complaint"
      shop={showShop ? (config.shop_labels || config.shops)[item.shop] : null}
      priority={item.priority}
      priorityLabel={config.priorities[item.priority]}
      administrativeReason={item.reason}
      status={item.task_id ? config.statuses[item.status] || item.status : "Unassigned"}
      text={item.complaint}
      vehicleHistory={<VehicleHistory compact complaintId={item.id} vin={item.vin} summary={item.vehicle_history} config={config} />}
    >
      <ComplaintDetails item={item} config={config} />
    </IssueCard>
  );
}

export function ComplaintDetails({ item, config, showWorkbook = true, shopScope }) {
  const shop = (config.shop_labels || config.shops)[item.shop];
  const fields = [
    ["Escalation date", formatDate(item.escalation_date)],
    ["Vehicle line", item.car_line],
    ["Aggregate", item.aggregate],
    ["Administrative reason", item.reason],
    ["Mileage", item.mileage_km != null ? item.mileage_km.toLocaleString() + " km" : null],
    ["Vehicle age", item.vehicle_age_days != null ? item.vehicle_age_days + " days" : null],
  ];

  return (
    <article className="qualtrack-issue-detail">
      <div className="qualtrack-issue-overview">
        <section className="qualtrack-complaint-overview" aria-label="Complaint overview">
          <h3>Complaint</h3>
          <p className="qualtrack-complaint-text">{item.complaint}</p>
          <dl className="qualtrack-issue-facts">
            {fields.filter(([, value]) => value).map(([label, value]) => (
              <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
            ))}
            <div>
              <dt>Assigned shop</dt>
              <dd>{item.task_id && shop
                ? <a href={"/qualtrack/quality/" + item.shop}>{shop}</a>
                : "No matching shop"}</dd>
            </div>
            {item.task_id && <div><dt>Task number</dt><dd>#{item.task_id}</dd></div>}
          </dl>
        </section>
        <IssueVehiclePosition complaintId={item.id} vehicleName={item.model || item.car_line} />
      </div>
      <VehicleHistory complaintId={item.id} vin={item.vin} summary={item.vehicle_history} config={config} />
      <details className="qualtrack-issue-disclosure">
        <summary>Additional complaint details</summary>
        <p className="qualtrack-meta">{item.source_file}{item.source_sheet && " / " + item.source_sheet}
          {item.source_row ? " / Row " + item.source_row : ""}</p>
        {showWorkbook && item.workbook_id && <a href={"/api/qualtrack/complaints/workbooks/" + item.workbook_id}>Download original workbook</a>}
        <dl className="qualtrack-workbook-fields">
          {Object.entries(item.fields).map(([label, value]) => (
            <div key={label}><dt>{label}</dt><dd>{formatDateField(label, value)}</dd></div>
          ))}
        </dl>
      </details>
      <footer className="qualtrack-issue-footer">
        <a className="qualtrack-one-pager-link" href={onePagerPath(item.id, shopScope)}>Open one-pager</a>
      </footer>
    </article>
  );
}

export default function QualityIntake({ config, children }) {
  const [panel, setPanel] = useState(null);
  const [filters, setFilters] = useState({});
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const [file, setFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState("");
  const [createdIssue, setCreatedIssue] = useState(null);
  const [uploadError, setUploadError] = useState("");
  const query = new URLSearchParams({ ...filters, offset }).toString();
  const exportQuery = new URLSearchParams(filters).toString();
  const requestKey = query + "/" + revision;
  const current = result?.key === requestKey ? result : null;
  const visibleIssues = current?.data?.items || [];
  const issues = createdIssue
    ? [visibleIssues.find((item) => item.id === createdIssue.id) || createdIssue, ...visibleIssues.filter((item) => item.id !== createdIssue.id)]
    : visibleIssues;

  useEffect(() => {
    const controller = new AbortController();
    qualtrackRequest("/complaints?" + query, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setResult({ key: requestKey, data }); })
      .catch((err) => { if (!controller.signal.aborted) setResult({ key: requestKey, error: err.message }); });
    return () => controller.abort();
  }, [query, requestKey]);

  function togglePanel(next) {
    setPanel((currentPanel) => currentPanel === next ? null : next);
  }

  function issueCreated(issue) {
    setPanel(null);
    setCreatedIssue(issue);
    setNotice("Issue #" + issue.id + " created and assigned to " + config.shops[issue.shop] + ".");
    setOffset(0);
    setRevision((value) => value + 1);
  }

  async function upload(event) {
    event.preventDefault();
    if (!file || uploading) return;
    const form = event.currentTarget;
    setUploading(true);
    setNotice("");
    setUploadError("");
    try {
      const body = new FormData();
      body.append("file", file);
      const data = await qualtrackRequest("/complaints/import", { method: "POST", body });
      setNotice("Imported " + data.imported + " · Updated " + data.updated + " · Routed to shops " + data.assigned +
        " · No matching shop " + data.unmapped + " · Unchanged " + data.duplicates +
        " · Needs review " + data.review + " · Skipped " + data.skipped);
      setFile(null);
      form.reset();
      setOffset(0);
      setRevision((value) => value + 1);
    } catch (err) {
      setUploadError(err.message);
      setRevision((value) => value + 1);
    } finally {
      setUploading(false);
    }
  }

  return (
    <section className="qualtrack-intake" aria-label="Complaint intake">
      <header className="qualtrack-intake-header">
        <h1>Quality</h1>
        <div className="qualtrack-intake-actions">
          <button type="button" aria-expanded={panel === "manual"} aria-controls="quality-manual-issue"
            onClick={() => togglePanel("manual")}>New issue</button>
          <button type="button" aria-expanded={panel === "upload"} aria-controls="quality-excel-upload"
            onClick={() => togglePanel("upload")}>Upload Excel</button>
          <button type="button" aria-expanded={panel === "history"} aria-controls="quality-import-history"
            onClick={() => togglePanel("history")}>Import history</button>
        </div>
      </header>
      <div id="quality-manual-issue" hidden={panel !== "manual"}>
        {panel === "manual" && <ManualIssueForm config={config} onCreated={issueCreated} onCancel={() => setPanel(null)} />}
      </div>
      <div id="quality-excel-upload" className="qualtrack-task qualtrack-intake-panel" hidden={panel !== "upload"}>
        <form className="qualtrack-controls" onSubmit={upload}>
          <label>Complaint tracker (.xlsx)
            <input type="file" accept=".xlsx" required disabled={uploading}
              onChange={(event) => setFile(event.target.files[0] || null)} />
          </label>
          <button type="submit" disabled={!file || uploading}>{uploading ? "Uploading..." : "Upload"}</button>
        </form>
      </div>
      <div id="quality-import-history" className="qualtrack-task qualtrack-intake-panel" hidden={panel !== "history"}>
        <QualityImportRecords revision={revision} onResolved={(message) => {
          setNotice(message);
          setOffset(0);
          setRevision((value) => value + 1);
        }} />
      </div>
      {notice && <p role="status">{notice}</p>}
      {uploadError && <p role="alert">{uploadError}</p>}
      {children}
      <QualtrackFilters config={config} showShop views={complaintViews} applied={filters}
        issueCount={current?.data?.total}
        onApply={(next) => { setFilters(next); setOffset(0); setCreatedIssue(null); }}
        onRefresh={() => { setCreatedIssue(null); setRevision((value) => value + 1); }}
        exportHref={"/api/qualtrack/complaints/export.xlsx" + (exportQuery ? "?" + exportQuery : "")} />
      {!current && <p role="status">Loading complaints…</p>}
      {current?.error && <p role="alert">{current.error}</p>}
      {current?.data?.total === 0 && !createdIssue && <p>No complaints in this view.</p>}
      {!!issues.length && (
        <IssueList>
          {issues.map((item) => <ComplaintCard key={item.id} item={item} config={config} />)}
        </IssueList>
      )}
      {!!current?.data?.total && (
        <nav className="qualtrack-controls qualtrack-filters" aria-label="Complaint pages">
          <button type="button" disabled={!offset} onClick={() => { setCreatedIssue(null); setOffset(Math.max(0, offset - current.data.limit)); }}>
            Previous
          </button>
          <span>{offset + 1}–{offset + current.data.items.length} of {current.data.total}</span>
          <button type="button" disabled={offset + current.data.limit >= current.data.total}
            onClick={() => { setCreatedIssue(null); setOffset(offset + current.data.limit); }}>Next</button>
        </nav>
      )}
    </section>
  );
}
