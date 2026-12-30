import { formatDate } from "../dates.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { ComplaintCard } from "../intake/QualityIntake.jsx";
import { IssueList } from "../components/QualtrackIssueCard.jsx";
import useQualtrackData from "../hooks/useQualtrackData.js";
import EscalationCharts, { EscalationOverview, batchLabel, categoryLabel, countSummary, fyLabel } from "./EscalationCharts.jsx";
import AdvancedCharts from "./AdvancedCharts.jsx";
import { InsightCard, InsightGallery, InsightSections, insightAnchorId } from "./InsightDisclosure.jsx";
import "./QualtrackInsights.css";

const integer = new Intl.NumberFormat();

function reportIndex(data, report) {
  const entries = [{ id: "filters", label: "Dashboard filters", disclosure: false }];
  if (!data) return entries;
  entries.push({ id: "overview", label: "Overview", disclosure: false, children: [
    ...(report ? [{ id: "overview-monthly", label: "Monthly escalations" }] : []),
    { id: "overview-aggregates", label: "Top reported aggregates" },
    { id: "shop-workload", label: "Complaints by shop and priority" },
  ] });
  if (report) {
    entries.push(
      { id: "escalation-trends", label: "Escalation trends", children: [
        { id: "monthly-trend", label: "Monthly escalation trend" },
        { id: "model-trend", label: "Model-wise escalation trend" },
        { id: "quarter-trend", label: "Financial year and quarter comparison" },
        { id: "production-batch", label: "Production batch-wise complaints" },
      ] },
      { id: "aggregate-trends", label: "Aggregate-wise monthly trends", children: report.aggregate_trends.map(({ key }) => ({
        id: `aggregate-${key}`, label: categoryLabel(key),
      })) },
    );
    if (report.advanced) {
      entries.push(
        { id: "failure-modes", label: "Failure modes and corrective actions", children: [
          { id: "raybg", label: "RAYBG action implementation" },
          { id: "failure-mode-trend", label: "Cumulative failure mode waterfall" },
          { id: "new-known-trend", label: "New vs. known failure modes" },
          { id: "asd", label: "ASD bifurcation" },
          { id: "failure-mode-register", label: "Recorded failure modes" },
        ] },
        { id: "mce-warranty", label: "MCE and warranty analysis", children: [
          { id: "mce-trend", label: "Pre-MCE vs. MCE escalation trend" },
          { id: "warranty-trend", label: "Out-of-warranty escalation trend" },
        ] },
      );
    }
  }
  return entries;
}

function Choices({ options }) {
  return Object.entries(options).map(([value, label]) => <option key={value} value={value}>{label}</option>);
}

function MiniBars({ rows, color = "green" }) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  if (!rows.length) return <p className="insight-preview-empty">No complaints in this view</p>;
  return <div className="insight-mini-bars">
    {rows.slice(0, 4).map((row) => <div className="insight-mini-bar-row" key={row.key}>
      <span>{row.label}</span>
      <div className="insights-track">
        {row.segments ? row.segments.map(({ priority, count }) => <span key={priority} className={`insights-segment ${priority}`}
          style={{ width: `${count / max * 100}%` }} />) : <span className={`insights-fill ${color}`} style={{ width: `${row.count / max * 100}%` }} />}
      </div>
      <strong>{integer.format(row.count)}</strong>
    </div>)}
  </div>;
}

function BarChart({ title, rows, onSelect, color = "green", showTitle = true, preview = false }) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  if (preview) return <MiniBars rows={rows} color={color} />;
  return (
    <section className="insights-panel">
      {showTitle && <h2>{title}</h2>}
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

function ShopChart({ rows, shops, priorities, onSelect, showTitle = true, preview = false }) {
  const groups = Object.entries(shops).map(([shop, label]) => {
    const segments = Object.entries(priorities).map(([priority, name]) => ({
      priority, name, count: rows.find((row) => row.shop === shop && row.priority === priority)?.count || 0,
    })).filter((segment) => segment.count);
    return { shop, label, segments, total: segments.reduce((sum, segment) => sum + segment.count, 0) };
  }).filter((group) => group.total);
  if (preview) return <MiniBars rows={groups.map(({ shop, label, segments, total }) => ({ key: shop, label, count: total, segments }))
    .sort((a, b) => b.count - a.count)} />;
  const max = Math.max(1, ...groups.map((group) => group.total));
  return (
    <section className="insights-panel insights-shop-panel">
      {showTitle && <h2>Complaints by shop and priority</h2>}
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
            <div className="insights-shop-bar">
              <div className="insights-stack">
                {segments.map(({ priority, name, count }) => (
                  <button type="button" className={"insights-segment " + priority} key={priority}
                    style={{ width: count / max * 100 + "%" }}
                    title={label + " · " + name + " · " + count}
                    aria-label={label + ", " + name + ", " + count + " complaints"}
                    onClick={() => onSelect(label + " · " + name, { shop, priority })}>
                    <span aria-hidden="true">{integer.format(count)}</span>
                  </button>
                ))}
              </div>
              {segments.length > 1 && <div className="insights-segment-counts">
                {segments.map(({ priority, name, count }) => (
                  <button type="button" key={priority} aria-label={label + ", " + name + ", " + count + " complaints"}
                    onClick={() => onSelect(label + " · " + name, { shop, priority })}>
                    <span className={"insights-dot " + priority} aria-hidden="true" />{integer.format(count)}
                  </button>
                ))}
              </div>}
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
        <IssueList>
          {page.items.map((item) => (
            <ComplaintCard key={item.id} item={item} config={config} showShop={!(selection.filter.shop || filters.shop)} />
          ))}
        </IssueList>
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
  const reportOptions = useQualtrackData("/insights/report");
  const filteredReport = useQualtrackData(!badDates && query ? "/insights/report?" + query : null);
  const reportResult = query ? filteredReport : reportOptions;
  const report = reportResult?.data;
  const options = reportOptions?.data;
  const selectedYear = options?.financial_years.find((year) => filters.date_from === `${year - 1}-04-01` && filters.date_to === `${year}-03-31`);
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

  const select = useCallback((label, filter) => {
    setSelection({ label, filter });
  }, []);

  function changeYear(event) {
    const year = Number(event.target.value);
    setFilters((previous) => {
      const next = { ...previous };
      delete next.date_from;
      delete next.date_to;
      if (year) {
        next.date_from = `${year - 1}-04-01`;
        next.date_to = `${year}-03-31`;
      }
      return next;
    });
    setSelection(null);
  }

  function reset() {
    setFilters({});
    setSelection(null);
  }

  return (
    <InsightSections index={reportIndex(data, report)}>
      <div id={insightAnchorId("filters")} tabIndex={-1} className="qualtrack-controls insights-panel insights-filters" aria-label="Dashboard filters">
        <label>Financial year<select value={selectedYear || (filters.date_from || filters.date_to ? "custom" : "")} onChange={changeYear}>
          <option value="">All financial years</option>
          <option value="custom" disabled>Custom dates</option>
          {options?.financial_years.map((year) => <option key={year} value={year}>{fyLabel(year)}</option>)}
        </select></label>
        <label>From<input type="date" name="date_from" value={filters.date_from || ""} onChange={change} />{filters.date_from && <small>{formatDate(filters.date_from)}</small>}</label>
        <label>To<input type="date" name="date_to" value={filters.date_to || ""} onChange={change} />{filters.date_to && <small>{formatDate(filters.date_to)}</small>}</label>
        <label>Vehicle model<select name="vehicle" value={filters.vehicle || ""} onChange={change}><option value="">All models</option>
          {options?.vehicles.map((value) => <option key={value} value={value}>{categoryLabel(value)}</option>)}
        </select></label>
        <label>Aggregate<select name="aggregate_group" value={filters.aggregate_group || ""} onChange={change}><option value="">All aggregates</option>
          {options?.aggregate_groups.map((value) => <option key={value} value={value}>{categoryLabel(value)}</option>)}
        </select></label>
        <label>Production batch<select name="production_batch" value={filters.production_batch || ""} onChange={change}><option value="">All batches</option>
          {options?.batch_options.map((value) => <option key={value} value={value}>{batchLabel(value)}</option>)}
        </select></label>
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
          <div id={insightAnchorId("overview")} tabIndex={-1} className="insights-summary" aria-label="Complaint counts">
            <button type="button" onClick={() => select("Total complaints", {})}>
              <span>Total complaints</span><strong>{integer.format(data.total)}</strong>
            </button>
            {Object.entries(statuses).map(([status, label]) => (
              <button type="button" key={status} disabled={!data.workload[status]} onClick={() => select(label, { status })}>
                <span>{label}</span><strong>{integer.format(data.workload[status] || 0)}</strong>
              </button>
            ))}
          </div>
          {!reportResult && <p role="status">Loading escalation charts…</p>}
          {reportResult?.error && <p role="alert">{reportResult.error}</p>}
          {report && <>
            {report.coverage.first && <p className="escalation-chart-note">Recorded data: {formatDate(report.coverage.first)} to {formatDate(report.coverage.last)}. Financial years run from April to March.</p>}
            {!!report.missing_dates && <button type="button" className="escalation-missing-dates" onClick={() => select("Complaints with missing escalation dates", { month: "unknown" })}>{report.missing_dates} complaints have no escalation date</button>}
          </>}
          <InsightGallery groupId="overview">
            {report && <InsightCard sectionId="overview-monthly" title="Monthly escalations" description={countSummary(report.monthly_counts.slice(-6), "complaints · latest 6 months")}>
              <EscalationOverview report={report} onSelect={select} />
            </InsightCard>}
            <InsightCard sectionId="overview-aggregates" title="Top reported aggregates" description={`${data.aggregates.length} top aggregates`}>
              <BarChart title="Top reported aggregates" showTitle={false} onSelect={select} rows={data.aggregates.map(({ aggregate, count }) => ({
                key: aggregate, count, label: aggregate || "Unknown", filter: { aggregate },
              }))} />
            </InsightCard>
            <InsightCard sectionId="shop-workload" title="Complaints by shop and priority" description={`${integer.format(data.total)} complaints`}>
              <ShopChart rows={data.shops} shops={shops} priorities={priorities} onSelect={select} showTitle={false} />
            </InsightCard>
          </InsightGallery>
          <div className="insights-report-groups">
            {report && <>
              <EscalationCharts report={report} filters={filters} onSelect={select} />
              {report.advanced && <AdvancedCharts key={query} report={report.advanced} vehicle={filters.vehicle} onSelect={select} />}
            </>}
          </div>
          {selection && <Drilldown key={JSON.stringify(selection)} config={config} filters={filters}
            selection={selection} anchor={anchor} onClose={() => setSelection(null)} />}
        </>
      )}
    </InsightSections>
  );
}
