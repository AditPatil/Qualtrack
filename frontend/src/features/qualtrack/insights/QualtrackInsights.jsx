import { useEffect, useRef, useState } from "react";
import { ComplaintCard } from "../intake/QualityIntake.jsx";
import useQualtrackData from "../hooks/useQualtrackData.js";
import "./QualtrackInsights.css";

const integer = new Intl.NumberFormat();
const monthFormat = new Intl.DateTimeFormat(undefined, { month: "short", year: "numeric", timeZone: "UTC" });

function Choices({ options }) {
  return Object.entries(options).map(([value, label]) => <option key={value} value={value}>{label}</option>);
}

function BarChart({ title, rows, onSelect, color = "green" }) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  return (
    <section className="insights-panel">
      <h2>{title}</h2>
      {!rows.length && <p>No complaints in this view.</p>}
      <ul className="insights-bars">
        {rows.map((row) => (
          <li key={row.key}>
            <button type="button" className="insights-bar-row" onClick={() => onSelect(row.label, row.filter)}>
              <span>{row.label}</span>
              <span className="insights-track" aria-hidden="true">
                <span className={"insights-fill " + color} style={{ width: row.count / max * 100 + "%" }} />
              </span>
              <strong>{integer.format(row.count)}</strong>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ShopChart({ rows, shops, priorities, onSelect }) {
  const groups = Object.entries(shops).map(([shop, label]) => {
    const segments = Object.entries(priorities).map(([priority, name]) => ({
      priority, name, count: rows.find((row) => row.shop === shop && row.priority === priority)?.count || 0,
    })).filter((segment) => segment.count);
    return { shop, label, segments, total: segments.reduce((sum, segment) => sum + segment.count, 0) };
  }).filter((group) => group.total);
  const max = Math.max(1, ...groups.map((group) => group.total));
  return (
    <section className="insights-panel insights-shop-panel">
      <h2>Complaints by shop and priority</h2>
      <ul className="insights-legend">
        {Object.entries(priorities).map(([priority, name]) => (
          <li key={priority}><span className={"insights-dot " + priority} aria-hidden="true" />{name}</li>
        ))}
      </ul>
      {!groups.length && <p>No complaints in this view.</p>}
      <ul className="insights-bars">
        {groups.map(({ shop, label, segments, total }) => (
          <li className="insights-bar-row" key={shop}>
            <span>{label}</span>
            <div className="insights-stack">
              {segments.map(({ priority, name, count }) => (
                <button type="button" className={"insights-segment " + priority} key={priority}
                  style={{ width: count / max * 100 + "%" }}
                  title={label + " · " + name + " · " + count}
                  aria-label={label + ", " + name + ", " + count + " complaints"}
                  onClick={() => onSelect(label + " · " + name, { shop, priority })} />
              ))}
            </div>
            <strong>{integer.format(total)}</strong>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Drilldown({ config, filters, selection, anchor, onClose }) {
  const [offset, setOffset] = useState(0);
  const query = new URLSearchParams({ ...filters, ...selection.filter, offset });
  const result = useQualtrackData("/complaints?" + query);
  const page = result?.data;
  return (
    <section className="insights-panel insights-details" ref={anchor} tabIndex={-1} aria-labelledby="insights-details-heading">
      <header>
        <h2 id="insights-details-heading">{selection.label}{page && " · " + integer.format(page.total) + " complaints"}</h2>
        <button type="button" onClick={onClose}>Close list</button>
      </header>
      {!result && <p role="status">Loading complaints…</p>}
      {result?.error && <p role="alert">{result.error}</p>}
      {page?.total === 0 && <p>No complaints match these filters.</p>}
      {!!page?.items.length && (
        <div className="qualtrack-issue-grid">
          {page.items.map((item) => (
            <ComplaintCard key={item.id} item={item} config={config} showShop={!(selection.filter.shop || filters.shop)} />
          ))}
        </div>
      )}
      {!!page?.total && (
        <nav className="qualtrack-controls qualtrack-filters" aria-label="Complaint pages">
          <button type="button" disabled={offset === 0} onClick={() => setOffset(offset - page.limit)}>Previous</button>
          <span>{offset + 1}–{offset + page.items.length} of {page.total}</span>
          <button type="button" disabled={offset + page.limit >= page.total} onClick={() => setOffset(offset + page.limit)}>Next</button>
        </nav>
      )}
    </section>
  );
}

export default function QualtrackInsights({ config, filters, setFilters }) {
  const [selection, setSelection] = useState(null);
  const anchor = useRef(null);
  const badDates = filters.date_from && filters.date_to && filters.date_from > filters.date_to;
  const query = new URLSearchParams(filters).toString();
  const result = useQualtrackData(badDates ? null : "/insights?" + query);
  const data = result?.data;
  const shops = { ...config.shops, ...config.legacy_shops, unassigned: "No matching shop" };
  const priorities = { ...config.priorities, other: "Other reasons" };
  const statuses = { ...config.statuses, unassigned: "No matching shop" };

  useEffect(() => {
    if (!selection) return;
    anchor.current?.focus();
  }, [selection]);

  function change(event) {
    const { name, value } = event.target;
    setFilters((previous) => {
      const next = { ...previous };
      if (value) next[name] = value;
      else delete next[name];
      return next;
    });
    setSelection(null);
  }

  function select(label, filter) {
    setSelection({ label, filter });
  }

  function reset() {
    setFilters({});
    setSelection(null);
  }

  return (
    <div className="qualtrack-insights">
      <div className="qualtrack-controls insights-panel insights-filters" aria-label="Dashboard filters">
        <label>From<input type="date" name="date_from" value={filters.date_from || ""} onChange={change} /></label>
        <label>To<input type="date" name="date_to" value={filters.date_to || ""} onChange={change} /></label>
        <label>Shop<select name="shop" value={filters.shop || ""} onChange={change}><option value="">All shops</option><Choices options={shops} /></select></label>
        <label>Priority<select name="priority" value={filters.priority || ""} onChange={change}><option value="">All priorities</option><Choices options={priorities} /></select></label>
        <label>Status<select name="status" value={filters.status || ""} onChange={change}><option value="">All statuses</option><Choices options={statuses} /></select></label>
        <button type="button" onClick={reset} disabled={!query}>Reset filters</button>
      </div>
      {badDates && <p role="alert">Start date must be on or before end date.</p>}
      {!badDates && !result && <p role="status">Loading insights…</p>}
      {result?.error && <p role="alert">{result.error}</p>}
      {data && (
        <>
          <div className="insights-summary" aria-label="Complaint counts">
            <button type="button" onClick={() => select("Total complaints", {})}>
              <span>Total complaints</span><strong>{integer.format(data.total)}</strong>
            </button>
            {Object.entries(statuses).map(([status, label]) => (
              <button type="button" key={status} disabled={!data.workload[status]} onClick={() => select(label, { status })}>
                <span>{label}</span><strong>{integer.format(data.workload[status] || 0)}</strong>
              </button>
            ))}
          </div>
          <div className="insights-charts">
            <BarChart title="Monthly escalations" color="blue" onSelect={select} rows={data.months.map(({ month, count }) => ({
              key: month, count, label: month === "unknown" ? "Missing date" : monthFormat.format(new Date(month + "-01T00:00:00Z")),
              filter: { month },
            }))} />
            <BarChart title="Top reported aggregates" onSelect={select} rows={data.aggregates.map(({ aggregate, count }) => ({
              key: aggregate, count, label: aggregate || "Unknown", filter: { aggregate },
            }))} />
          </div>
          <ShopChart rows={data.shops} shops={shops} priorities={priorities} onSelect={select} />
          {selection && <Drilldown key={JSON.stringify(selection)} config={config} filters={filters}
            selection={selection} anchor={anchor} onClose={() => setSelection(null)} />}
        </>
      )}
    </div>
  );
}
