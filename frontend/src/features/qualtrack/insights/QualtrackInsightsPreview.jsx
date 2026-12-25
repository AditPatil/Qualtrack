import useQualtrackData from "../hooks/useQualtrackData.js";

const shortMonth = new Intl.DateTimeFormat(undefined, { month: "short", timeZone: "UTC" });
const longMonth = new Intl.DateTimeFormat(undefined, { month: "long", timeZone: "UTC" });
const monthAndYear = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric", timeZone: "UTC" });
const countLabel = new Intl.NumberFormat();

function recentMonths(rows, today) {
  const dated = rows.filter(({ month }) => month !== "unknown");
  if (!dated.length) return [];

  const counts = new Map(dated.map(({ month, count }) => [month, count]));
  const firstRecordedMonth = dated[0].month;
  const months = [];
  for (let monthsAgo = 6; monthsAgo >= 1; monthsAgo--) {
    const date = new Date(Date.UTC(today.getFullYear(), today.getMonth() - monthsAgo, 1));
    const key = date.toISOString().slice(0, 7);
    if (key >= firstRecordedMonth) months.push({ key, date, count: counts.get(key) ?? 0 });
  }
  return months;
}

function monthComparison(latest, previous) {
  const change = latest.count - previous.count;
  const month = longMonth.format(previous.date);
  if (change === 0) return "Same as " + month;
  return countLabel.format(Math.abs(change)) + (change > 0 ? " more than " : " fewer than ") + month;
}

export default function QualtrackInsightsPreview({ enabled }) {
  const result = useQualtrackData(enabled ? "/insights" : null);
  const months = result?.data ? recentMonths(result.data.months, new Date()) : [];
  const latest = months.at(-1);
  const previous = months.at(-2);
  const max = Math.max(1, ...months.map(({ count }) => count));

  return (
    <a className="service-card qualtrack-insights-preview" href="/qualtrack/insights">
      <h2>Business Insights</h2>
      {latest && (
        <>
          <div className="qualtrack-preview-summary">
            <p>
              <strong>{countLabel.format(latest.count)}</strong>{" "}
              {latest.count === 1 ? "complaint" : "complaints"} in {longMonth.format(latest.date)}
            </p>
            {previous && <p className="qualtrack-preview-comparison">{monthComparison(latest, previous)}</p>}
          </div>
          <ul className="qualtrack-preview-chart" aria-label="Monthly complaint escalation counts for completed months">
            {months.map(({ key, date, count }) => (
              <li key={key} className={key === latest.key ? "qualtrack-preview-latest" : undefined}>
                <span className="qualtrack-preview-column" aria-hidden="true">
                  <strong>{countLabel.format(count)}</strong>
                  <span className="qualtrack-preview-bar" style={{ height: count / max * 64 + "px" }} />
                </span>
                <span className="qualtrack-preview-month" aria-hidden="true">{shortMonth.format(date)}</span>
                <span className="qualtrack-preview-count">
                  {monthAndYear.format(date)}: {countLabel.format(count)} {count === 1 ? "complaint" : "complaints"}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      {enabled && !result && <p>Loading monthly counts…</p>}
      {result?.error && <p>Monthly counts are unavailable.</p>}
      {result?.data && !latest && <p>No complaints recorded in completed months yet.</p>}
      <span className="service-card-action">View insights <span aria-hidden="true">→</span></span>
    </a>
  );
}
