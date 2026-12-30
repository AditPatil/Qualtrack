import { formatDate, formatDateTime } from "../dates.js";
import { useEffect, useState } from "react";
import IssueCard, { IssueList } from "../components/QualtrackIssueCard.jsx";
import VehicleHistory from "../components/VehicleHistory.jsx";
import ShopWork from "../components/ShopWork.jsx";
import QualtrackFilters from "../components/QualtrackFilters.jsx";
import { onePagerPath } from "../navigation.js";

import { qualtrackRequest } from "../api.js";
import IssueVehiclePosition from "../components/IssueVehiclePosition.jsx";

export { qualtrackRequest };

function Options({ values }) {
  return Object.entries(values).map(([value, label]) => <option key={value} value={value}>{label}</option>);
}

function TaskCard({ task, config, editable, onSaved, assignedOnly }) {
  const onePagerHref = task.complaint_id ? onePagerPath(task.complaint_id, assignedOnly ? task.shop : null) : null;
  return (
    <IssueCard
      title={task.model || task.part}
      vin={task.vin}
      issueId={task.complaint_id || task.id}
      referenceType={task.complaint_id ? "Complaint" : "Task"}
      shop={editable ? null : (config.shop_labels || config.shops)[task.shop]}
      priority={task.priority}
      priorityLabel={config.priorities[task.priority]}
      administrativeReason={task.administrative_reason}
      status={config.statuses[task.status] || task.status}
      text={task.defect}
      vehicleHistory={<VehicleHistory compact complaintId={task.complaint_id} vin={task.vin} summary={task.vehicle_history} config={config} />}
    >
      <TaskDetails task={task} config={config} editable={editable} onSaved={onSaved} onePagerHref={onePagerHref} />
    </IssueCard>
  );
}

function TaskDetails({ task, config, editable, onSaved, onePagerHref }) {
  const [status, setStatus] = useState(task.status);
  const [history, setHistory] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await qualtrackRequest("/tasks/" + task.id, {
        method: "PATCH",
        body: { status, version: task.version },
      });
      onSaved(task.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function toggleHistory() {
    if (history) {
      setHistory(null);
      return;
    }
    setError("");
    try {
      setHistory(await qualtrackRequest("/tasks/" + task.id + "/history"));
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <article className="qualtrack-issue-detail">
      <div className={"qualtrack-issue-overview" + (!task.complaint_id ? " is-single" : "")}>
        <section className="qualtrack-complaint-overview" aria-label="Issue overview">
          <h3>{task.complaint_id ? "Complaint" : "Defect"}</h3>
          <p className="qualtrack-complaint-text">{task.defect}</p>
          <dl className="qualtrack-issue-facts">
            {task.escalation_date && <div><dt>Escalation date</dt><dd>{formatDate(task.escalation_date)}</dd></div>}
            {task.complaint_id || task.model ? <div><dt>{task.complaint_id ? "Aggregate" : "Part"}</dt><dd>{task.part}</dd></div> : null}
            <div><dt>Assigned shop</dt><dd>{(config.shop_labels || config.shops)[task.shop]}</dd></div>
            <div><dt>Task number</dt><dd>#{task.id}</dd></div>
            {task.administrative_reason && <div><dt>Administrative reason</dt><dd>{task.administrative_reason}</dd></div>}
          </dl>
        </section>
        {task.complaint_id && <IssueVehiclePosition complaintId={task.complaint_id} vehicleName={task.model} />}
      </div>
      <VehicleHistory complaintId={task.complaint_id} vin={task.vin} summary={task.vehicle_history} config={config} />
      <ShopWork task={task} config={config} editable={editable} />
      {task.notes && <details className="qualtrack-issue-disclosure"><summary>Additional task details</summary><p className="qualtrack-task-notes">{task.notes}</p></details>}
      {editable && (
        <form onSubmit={save}>
          <fieldset className="qualtrack-controls qualtrack-fields qualtrack-edit" disabled={busy}>
            <label>Status<select value={status} onChange={(e) => setStatus(e.target.value)}>
              <Options values={config.statuses} />
            </select></label>
            <button type="submit" disabled={task.status === status}>Save status</button>
          </fieldset>
        </form>
      )}
      <footer className="qualtrack-issue-footer">
        <button type="button" className="qualtrack-link" aria-expanded={!!history} onClick={toggleHistory}>
          {history ? "Hide history" : "View history"}
        </button>
        {onePagerHref && <a className="qualtrack-one-pager-link" href={onePagerHref}>Open one-pager</a>}
      </footer>
      {error && <p role="alert">{error}</p>}
      {history && <ul>{history.map((event) => (
        <li key={event.id}>
          {formatDateTime(event.created_at)} · {" "}
          {event.from_shop && event.from_shop !== event.to_shop && (config.shop_labels || config.shops)[event.from_shop] + " → "}
          {(config.shop_labels || config.shops)[event.to_shop]} · {" "}
          {event.previous_status && event.previous_status !== event.status && config.statuses[event.previous_status] + " → "}
          {config.statuses[event.status]}
        </li>
      ))}</ul>}
    </article>
  );
}

const taskViews = { label: "Task view", all: "Assigned", options: { outgoing: "Outgoing" } };

export default function ShopQueue({ shop, config, assignedOnly = false }) {
  const [filters, setFilters] = useState({});
  const view = filters.view || "assigned";

  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const [message, setMessage] = useState("");
  const query = new URLSearchParams({ ...filters, shop }).toString();
  const resultKey = query + "/" + revision;
  const current = result?.key === resultKey ? result : null;

  useEffect(() => {
    const controller = new AbortController();
    qualtrackRequest("/tasks?" + query, { signal: controller.signal })
      .then((tasks) => { if (!controller.signal.aborted) setResult({ key: resultKey, tasks }); })
      .catch((err) => { if (!controller.signal.aborted) setResult({ key: resultKey, error: err.message }); });
    return () => controller.abort();
  }, [query, resultKey]);

  function showSaved(id) {
    setMessage("Task #" + id + " status updated.");
    setRevision((value) => value + 1);
  }

  return (
    <section aria-label={(config.shop_labels || config.shops)[shop] + " task queue"}>
      <QualtrackFilters config={config} views={assignedOnly ? null : taskViews} applied={filters}
        issueCount={current?.tasks?.length}
        onApply={setFilters} onRefresh={() => setRevision((value) => value + 1)} />

      {message && <p role="status">{message}</p>}
      {!current && <p role="status">Loading tasks…</p>}
      {current?.error && <p role="alert">{current.error}</p>}
      {current?.tasks?.length === 0 && <p>No {view} tasks match these filters.</p>}
      {!!current?.tasks?.length && (
        <IssueList>
          {current.tasks.map((task) => (
            <TaskCard key={task.id + "/" + task.version} task={task} config={config}
              editable={view === "assigned"} assignedOnly={assignedOnly} onSaved={showSaved} />
          ))}
        </IssueList>
      )}
    </section>
  );
}
