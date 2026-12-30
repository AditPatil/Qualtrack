import { formatDate, formatDateField } from "../dates.js";
import { useEffect, useState } from "react";
import { qualtrackRequest } from "../tasks/QualtrackTasks.jsx";

const workbookUrl = "/api/qualtrack/complaints/workbooks/";

function Fields({ fields }) {
  return <dl className="qualtrack-workbook-fields">{Object.entries(fields).map(([key, value]) => (
    <div key={key}><dt>{key}</dt><dd>{formatDateField(key, value)}</dd></div>
  ))}</dl>;
}

function ReviewItem({ item, onResolved }) {
  const [choice, setChoice] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const candidate = item.candidates.find((entry) => String(entry.id) === choice);

  async function submit(event) {
    event.preventDefault();
    if (busy || !choice) return;
    setBusy(true);
    setError("");
    try {
      const result = await qualtrackRequest("/complaints/review/" + item.id, {
        method: "POST",
        body: candidate
          ? { action: "update", complaint_id: candidate.id, expected_fingerprint: candidate.fingerprint }
          : { action: "keep_separate" },
      });
      onResolved("Review saved for complaint #" + result.complaint_id + ".");
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <article className="qualtrack-task">
      <h3>{item.filename} · {item.sheet}, row {item.row_number}</h3>
      <p>{item.reason}</p>
      <details><summary>Incoming Excel values</summary><Fields fields={item.fields} /></details>
      <form className="qualtrack-controls qualtrack-edit" onSubmit={submit}>
        <label>Review decision
          <select value={choice} required disabled={busy} onChange={(event) => setChoice(event.target.value)}>
            <option value="">Choose a decision</option>
            {item.candidates.map((entry) => (
              <option key={entry.id} value={entry.id}>Update complaint #{entry.id} · {entry.car_line} · {formatDate(entry.escalation_date)}</option>
            ))}
            <option value="new">Keep as a separate complaint</option>
          </select>
        </label>
        <button type="submit" disabled={!choice || busy}>Save decision</button>
      </form>
      {candidate && <details><summary>Current values for complaint #{candidate.id}</summary><Fields fields={candidate.fields} /></details>}
      {error && <p role="alert">{error}</p>}
    </article>
  );
}

export default function QualityImportRecords({ revision, onResolved }) {
  const [offset, setOffset] = useState(0);
  const [records, setRecords] = useState(null);
  const key = revision + "/" + offset;
  const current = records?.key === key ? records : null;

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.all([
      qualtrackRequest("/complaints/imports", options),
      qualtrackRequest("/complaints/review?offset=" + offset, options),
    ]).then(([runs, review]) => {
      if (!controller.signal.aborted) setRecords({ key, runs, review });
    }).catch((error) => {
      if (!controller.signal.aborted) setRecords({ key, error: error.message });
    });
    return () => controller.abort();
  }, [key, offset]);

  function resolved(message) {
    if (offset && current?.review.items.length === 1) setOffset(0);
    onResolved(message);
  }

  return (
    <>
      <h2>Import history and review{current?.review?.total ? " (" + current.review.total + " pending)" : ""}</h2>
      {!current && <p role="status">Loading import records…</p>}
      {current?.error && <p role="alert">{current.error}</p>}
      {current?.runs?.length ? (
        <ul>{current.runs.map((run) => (
          <li key={run.id}>
            <a href={workbookUrl + run.workbook_id}>{run.filename}</a>{" · " + run.status}
            {run.error && " · " + run.error}
            {run.counts && (" · " + run.counts.imported + " new · " + run.counts.updated + " updated · " +
              run.counts.duplicates + " unchanged · " + run.counts.review + " sent to review")}
          </li>
        ))}</ul>
      ) : current?.runs && <p>No saved uploads yet.</p>}
      {current?.review?.items.map((item) => <ReviewItem key={item.id} item={item} onResolved={resolved} />)}
      {current?.review && (offset > 0 || offset + current.review.limit < current.review.total) && (
        <nav className="qualtrack-controls qualtrack-filters" aria-label="Import review pages">
          <button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - current.review.limit))}>
            Previous
          </button>
          <button type="button" disabled={offset + current.review.limit >= current.review.total}
            onClick={() => setOffset(offset + current.review.limit)}>Next</button>
        </nav>
      )}
    </>
  );
}
