import { formatDate } from "../dates.js";
import { useId, useState } from "react";

const textFields = [
  ["search", "Search", "Complaint, component or VIN"],
  ["vin", "VIN", "Full or partial VIN"],
  ["car_line", "Car line", "e.g. Nexon"],
  ["model", "Model", "e.g. Pure"],
  ["reason", "Administrative reason", "e.g. Repeat complaint"],
];

function FilterSelect({ name, label, all, options, draft, update }) {
  return (
    <label>{label}
      <select value={draft[name] || ""} onChange={(event) => update(name, event.target.value)}>
        <option value="">{all}</option>
        {Object.entries(options).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
      </select>
    </label>
  );
}

export default function QualtrackFilters({ config, showShop, views, applied, onApply, onRefresh, exportHref, issueCount }) {
  const [draft, setDraft] = useState({});
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const headingId = useId();
  const invalidDates = draft.date_from && draft.date_to && draft.date_from > draft.date_to;
  const count = Object.keys(applied).length;

  function update(name, value) {
    setDraft((previous) => ({ ...previous, [name]: value }));
  }

  function apply(event) {
    event.preventDefault();
    if (invalidDates) return;
    onApply(Object.fromEntries(Object.entries(draft).map(([key, value]) => [key, value.trim()])
      .filter(([, value]) => value)));
  }

  function clear() {
    setDraft({});
    onApply({});
  }

  return (
    <form className={"qualtrack-task qualtrack-filter-panel qualtrack-list-toolbar" + (open ? " is-open" : "")} aria-labelledby={headingId} onSubmit={apply}>
      <header className="qualtrack-filter-header">
        <h2 id={headingId}>Issues{issueCount != null && <span className="qualtrack-list-count"> · {issueCount.toLocaleString()} records</span>}</h2>
        <div className="qualtrack-controls qualtrack-filter-toolbar">
          <button type="button" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}>
            {open ? "Hide filters" : "Show filters"}{count > 0 && ` (${count})`}
          </button>
          <button type="button" className="qualtrack-filter-secondary" onClick={onRefresh}>Refresh</button>
          {exportHref && <a className="qualtrack-link" href={exportHref}>Export Excel</a>}
        </div>
      </header>
      <div id={panelId} hidden={!open}>
        <div className="qualtrack-controls qualtrack-filter-grid">
          {views && <FilterSelect name="view" label={views.label} all={views.all} options={views.options}
            draft={draft} update={update} />}
          {showShop && <FilterSelect name="shop" label="Shop" all="All shops"
            options={config.shop_labels || config.shops} draft={draft} update={update} />}
          <FilterSelect name="priority" label="Priority" all="All priorities"
            options={{ ...config.priorities, other: "Other reasons" }} draft={draft} update={update} />
          <FilterSelect name="status" label="Status" all="All statuses" options={config.statuses}
            draft={draft} update={update} />
          {textFields.map(([key, label, placeholder]) => (
            <label key={key}>{label}
              <input type="search" value={draft[key] || ""} placeholder={placeholder} maxLength={255}
                onChange={(event) => update(key, event.target.value)} />
            </label>
          ))}
          <label>Escalation start date
            <input type="date" value={draft.date_from || ""} onChange={(event) => update("date_from", event.target.value)} />
            {draft.date_from && <small>{formatDate(draft.date_from)}</small>}
          </label>
          <label>Escalation end date
            <input type="date" value={draft.date_to || ""} onChange={(event) => update("date_to", event.target.value)} />
            {draft.date_to && <small>{formatDate(draft.date_to)}</small>}
          </label>
        </div>
        {invalidDates && <p role="alert">Start date must be on or before end date.</p>}
        <div className="qualtrack-controls qualtrack-filter-actions">
          <button type="submit" disabled={!!invalidDates}>Apply filters</button>
          <button type="button" className="qualtrack-filter-secondary" onClick={clear}
            disabled={!count && !Object.values(draft).some(Boolean)}>Clear filters</button>
        </div>
      </div>
    </form>
  );
}
