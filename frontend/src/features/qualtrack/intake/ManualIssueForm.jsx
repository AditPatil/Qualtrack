import { formatDate } from "../dates.js";
import { useRef, useState } from "react";
import { newRequestId, qualtrackRequest } from "../api.js";

function today() {
  const date = new Date();
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export default function ManualIssueForm({ config, onCreated, onCancel }) {
  const [date, setDate] = useState(today);
  const [shop, setShop] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestId = useRef(null);
  const submitting = useRef(false);
  const modelOptions = (config.shops[shop] || "").split(" / ").filter(Boolean);

  async function submit(event) {
    event.preventDefault();
    if (submitting.current) return;
    const form = new FormData(event.currentTarget);
    setError("");
    setBusy(true);
    submitting.current = true;
    try {
      requestId.current ||= newRequestId();
      const payload = {
        request_id: requestId.current,
        shop: form.get("shop"),
        model: form.get("model").trim(),
        complaint: form.get("complaint").trim(),
        aggregate: form.get("aggregate").trim(),
        priority: form.get("priority") || null,
        escalation_date: form.get("escalation_date"),
        mileage_km: form.get("mileage_km") === "" ? null : Number(form.get("mileage_km")),
        vehicle_age_days: form.get("vehicle_age_days") === "" ? null : Number(form.get("vehicle_age_days")),
      };
      const issue = await qualtrackRequest("/complaints", { method: "POST", body: payload });
      onCreated(issue);
    } catch (err) {
      setError(err.message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return (
    <form className="qualtrack-task qualtrack-manual-issue" aria-labelledby="manual-issue-heading" onSubmit={submit}>
      <header>
        <h2 id="manual-issue-heading">New issue</h2>
      </header>
      <fieldset className="qualtrack-manual-fields" disabled={busy}>
        <label>Assigned shop
          <select name="shop" required value={shop} onChange={(event) => setShop(event.target.value)}>
            <option value="">Select shop</option>
            {Object.entries(config.shops).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label>Vehicle model
          <input name="model" list="manual-issue-models" required placeholder="e.g. Harrier" maxLength={255} />
          <datalist id="manual-issue-models">
            {modelOptions.map((model) => <option key={model} value={model} />)}
          </datalist>
        </label>
        <label>Component / aggregate
          <input name="aggregate" placeholder="e.g. Steering" maxLength={255} />
        </label>
        <label>Issue type
          <select name="priority" defaultValue="">
            <option value="">Other / unclassified</option>
            {Object.entries(config.priorities).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label>Escalation date
          <input type="date" name="escalation_date" required value={date} onChange={(event) => setDate(event.target.value)} />
          {date && <small>{formatDate(date)}</small>}
        </label>
        <label className="qualtrack-manual-wide">Issue description
          <textarea name="complaint" required rows={3} maxLength={12000}
            placeholder="Describe the defect or customer complaint" />
        </label>
        <details className="qualtrack-manual-wide qualtrack-issue-disclosure">
          <summary>Additional vehicle details (optional)</summary>
          <div className="qualtrack-manual-fields qualtrack-manual-optional">
            <label>Mileage (km)
              <input type="number" name="mileage_km" min="0" max="1000000000000" step="any" />
            </label>
            <label>Vehicle age (days)
              <input type="number" name="vehicle_age_days" min="0" max="1000000" step="1" />
            </label>
          </div>
        </details>
      </fieldset>
      {error && <p role="alert" className="qualtrack-meta">{error}</p>}
      <div className="qualtrack-controls qualtrack-manual-actions">
        <button type="button" className="qualtrack-manual-cancel" disabled={busy} onClick={onCancel}>Cancel</button>
        <button type="submit" disabled={busy}>{busy ? "Saving..." : "Create issue"}</button>
      </div>
    </form>
  );
}
