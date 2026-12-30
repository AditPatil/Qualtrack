import { memo, useState } from "react";
import { categoryLabel, Chart, fyLabel, monthLabel } from "./EscalationCharts.jsx";
import InsightDisclosure, { InsightCard, InsightGallery } from "./InsightDisclosure.jsx";

const number = new Intl.NumberFormat();
const UNKNOWN = "Unknown / not recorded";
const asdLabels = { assembly: "Assembly", supplier: "Supplier", design: "Design", "a/s": "A/S", "a/d": "A/D", "s/d": "S/D", "a/s/d": "A/S/D", unknown: UNKNOWN };
const raybg = [
  ["r", "R · Root cause analysis", "#ff0000"],
  ["a", "A · Action identified", "#ffc000"],
  ["y", "Y · ICA implemented", "#ffff00"],
  ["b", "B · PCA implemented", "#0070c0"],
  ["g", "G · Action effective", "#00b050"],
  ["unknown", UNKNOWN, "#a3aebc"],
];
const statusLabel = Object.fromEntries(raybg.map(([code, label]) => [code, label]));

function selection(metric, bucket, period, label) {
  return { label, filter: { p2_metric: metric, p2_bucket: bucket, p2_period: period } };
}

function trendSeries(metric, rows, key, name, color, type = "bar", stack) {
  return { name, type, data: rows.map((row) => row[key]), stack, barMaxWidth: 40, symbolSize: 7,
    itemStyle: { color },
    drilldown: (index) => rows[index][key] == null ? null : selection(metric, key, rows[index].month, `${name} · ${monthLabel(rows[index].month)}`),
  };
}

function RaybgTable({ rows, vehicle, onSelect, preview = false }) {
  const statuses = raybg.filter(([key]) => key !== "unknown");
  const bySoftware = Object.fromEntries(rows.map((row) => [row.software, row]));
  const all = Object.fromEntries(statuses.map(([key]) => [key, rows.reduce((sum, row) => sum + row[key], 0)]));
  const knownTotal = (row) => statuses.reduce((sum, [key]) => sum + (row?.[key] || 0), 0);
  const unknownSoftware = bySoftware.unknown;
  const unknownStatus = rows.reduce((sum, row) => sum + row.unknown, 0);
  const unclassifiedWithStatus = knownTotal(unknownSoftware);
  const unclassifiedSoftware = unclassifiedWithStatus + (unknownSoftware?.unknown || 0);
  const tableRows = [
    { key: "all", label: "Failure Mode", values: all },
    { key: "software", label: "Software", values: bySoftware.software },
    { key: "non-software", label: "Non-Software", values: bySoftware["non-software"] },
  ];

  function countLink(count, bucket, software, label) {
    if (!count || preview) return <span>{number.format(count || 0)}</span>;
    return <button type="button" aria-label={`${label}, ${number.format(count)} failure modes`} onClick={() => {
      const selected = selection("raybg", bucket, software, label);
      onSelect(selected.label, selected.filter);
    }}>{number.format(count)}</button>;
  }

  return (
    <div className={`raybg-summary${preview ? " raybg-summary-preview" : ""}`}>
      <div className="raybg-table-scroll">
        <table className="raybg-table" aria-label="RAYBG failure mode summary">
          <colgroup><col className="raybg-name-column" />{statuses.map(([key]) => <col key={key} className="raybg-status-column" />)}<col /></colgroup>
          <thead>
            <tr><th colSpan={7} className="raybg-table-title">RAYBG</th></tr>
            <tr>
              <th scope="col" className="raybg-table-category">{vehicle ? categoryLabel(vehicle) : "PV"}</th>
              {statuses.map(([key, label, color]) => <th scope="col" key={key} title={label}
                className={`raybg-header-${key}`} style={{ backgroundColor: color }}>{key.toUpperCase()}</th>)}
              <th scope="col" className="raybg-table-category">Total</th>
            </tr>
          </thead>
          <tbody>{tableRows.map(({ key, label, values }) => (
            <tr key={key} className={key === "all" ? "raybg-total-row" : undefined}>
              <th scope="row">{preview && key === "all" ? "All modes" : label}</th>
              {statuses.map(([status, name]) => <td key={status}>{countLink(values?.[status] || 0, status, key, `${label} · ${name}`)}</td>)}
              <td>{countLink(knownTotal(values), "total", key, `${label} · Recorded RAYBG status`)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {!preview && (unknownStatus > 0 || unclassifiedSoftware > 0) && <details className="raybg-reconciliation">
        <summary>{number.format(unknownStatus)} missing RAYBG · {number.format(unclassifiedSoftware)} unclassified software type</summary>
        <p>{number.format(knownTotal(all) + unknownStatus)} unique recorded failure modes overall. The table totals count modes with a recorded R, A, Y, B or G status.</p>
        <ul>
          <li>{countLink(unknownStatus, "unknown", "all", "Failure modes · Missing RAYBG")} modes have no recorded RAYBG status and are excluded from the table.</li>
          <li>{countLink(unclassifiedWithStatus, "total", "unknown", "Unclassified software type · Recorded RAYBG")} modes have a recorded RAYBG status with an unknown software type. They are included in the Failure Mode total.</li>
          <li>{countLink(unclassifiedSoftware, "any_status", "unknown", "Failure modes · Unclassified software type")} modes have an unknown software type in total.</li>
        </ul>
      </details>}
      {!preview && <p className="escalation-chart-note">Each unique mode uses its latest recorded classification in the selected complaints. Select a count to view its linked complaints.</p>}
    </div>
  );
}

function FailureWaterfall({ report, onSelect, preview = false }) {
  const { total, periods, undated_modes } = report;
  const labels = periods.map((period) => period.year ? fyLabel(period.year) : monthLabel(period.month).replace(" ", "-"));
  const additional = {
    name: "Additional failure modes", type: "bar", stack: "failure-modes", barMaxWidth: 22,
    itemStyle: { color: "#0070c0" }, data: periods.map((period) => period.count),
    label: { show: true, position: "top", fontSize: 10, formatter: ({ value }) => value > 0 ? String(value) : "" },
    drilldown: (index) => periods[index].count > 0 ? selection("failure_waterfall", "introduced", periods[index].key, `First recorded failure modes · ${labels[index]}`) : null,
  };
  return (
    <>
      {!preview && <p className="failure-waterfall-total">Failure Modes: <strong>{number.format(total)}</strong></p>}
      <Chart title="Cumulative failure mode waterfall" showTitle={false} wide waterfall preview={preview} categories={labels} onSelect={onSelect} zoom={periods.length > 18}
        subtitle="Earlier financial years show their additional unique modes. Monthly bars accumulate through the selected reporting end date. Each mode is counted at its first dated occurrence in the matching history, including prior financial years."
        emptyMessage="No dated failure modes recorded for this view."
        series={[
          { name: "Cumulative baseline", type: "bar", stack: "failure-modes", barMaxWidth: 22, silent: true,
            itemStyle: { color: "transparent" }, emphasis: { disabled: true }, data: periods.map((period) => period.offset) },
          additional,
        ]}
        tableSeries={[additional, { name: "Cumulative unique modes", data: periods.map((period) => period.count == null ? null : period.cumulative) }]} />
      {!preview && !!undated_modes && <p className="escalation-chart-note">{number.format(undated_modes)} modes without a dated occurrence are excluded from the cumulative count.</p>}
    </>
  );
}

function FailureModeList({ rows, onSelect, preview = false }) {
  const [page, setPage] = useState(0);
  const pageSize = 20;
  const visible = rows.slice(page * pageSize, (page + 1) * pageSize);
  if (preview) return rows.length ? <table className="insight-mini-register">
    <thead><tr><th>Failure mode</th><th>Count</th></tr></thead>
    <tbody>{rows.slice(0, 3).map((row) => <tr key={row.id}><td>{row.label}</td><td>{number.format(row.occurrences)}</td></tr>)}</tbody>
  </table> : <p className="insight-preview-empty">No recorded failure modes</p>;
  if (!rows.length) return <p className="escalation-chart-note">No recorded failure modes in this view.</p>;
  return (
    <section className="insights-panel escalation-mode-list">
      <p className="escalation-chart-note">Each mode groups matching recorded failure-mode labels for the same vehicle model and aggregate. Select its occurrence count to inspect the linked complaints.</p>
      <div className="escalation-table-scroll escalation-mode-table">
        <table>
          <thead><tr><th>Failure mode</th><th>Vehicle</th><th>Aggregate</th><th>ASD</th><th>RAYBG</th><th>Occurrences</th></tr></thead>
          <tbody>{visible.map((row) => (
            <tr key={row.id}>
              <th scope="row">{row.label}</th><td>{categoryLabel(row.vehicle)}</td><td>{categoryLabel(row.aggregate)}</td>
              <td>{asdLabels[row.asd]}</td><td>{statusLabel[row.raybg]}</td>
              <td><button type="button" onClick={() => {
                const selected = selection("mode", row.id, "", `${categoryLabel(row.vehicle)} · ${row.label}`);
                onSelect(selected.label, selected.filter);
              }}>{number.format(row.occurrences)}</button></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {rows.length > pageSize && <nav className="escalation-mode-pagination" aria-label="Failure mode pages">
        <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        <span>{page * pageSize + 1}–{page * pageSize + visible.length} of {rows.length}</span>
        <button type="button" disabled={(page + 1) * pageSize >= rows.length} onClick={() => setPage(page + 1)}>Next</button>
      </nav>}
    </section>
  );
}

export default memo(function AdvancedCharts({ report, vehicle, onSelect }) {
  const { coverage, failure_waterfall, new_known_trend, asd, raybg: raybgRows, mce, warranty, failure_modes } = report;
  const asdRows = asd.filter((row) => row.count > 0);
  const months = new_known_trend.map(({ month }) => monthLabel(month));
  const missingModes = coverage.complaints - coverage.classified_complaints;
  const hasMce = mce.some((row) => row["pre-mce"] || row.mce);
  const hasWarranty = warranty.some((row) => row.out || row.within);
  return (
    <>
      <InsightDisclosure sectionId="failure-modes" title="Failure modes and corrective actions" description="Unique modes, ASD, RAYBG and the failure mode register" defaultOpen>
        <div className="escalation-coverage">
          <div><strong>{number.format(coverage.failure_modes)}</strong><span>Unique recorded modes</span></div>
          <div><strong>{number.format(coverage.classified_complaints)} / {number.format(coverage.complaints)}</strong><span>Complaints with failure mode</span></div>
        </div>
        {!!missingModes && <p className="escalation-chart-note escalation-coverage-note">{number.format(missingModes)} complaints have no recorded failure-mode label. Import the detailed escalation trackers with the VOC/Failure Mode, ASD, RAYBG, MCE and warranty columns to extend coverage.</p>}
        <InsightGallery groupId="failure-modes">
          <InsightCard sectionId="raybg" title="RAYBG action implementation" description={`${number.format(coverage.raybg_modes)} modes with recorded status`}>
            <RaybgTable rows={raybgRows} vehicle={vehicle} onSelect={onSelect} />
          </InsightCard>
          <InsightCard sectionId="failure-mode-trend" title="New and cumulative failure modes" description={`${number.format(failure_waterfall.total)} dated unique modes`}>
            <FailureWaterfall report={failure_waterfall} onSelect={onSelect} />
          </InsightCard>
          <InsightCard sectionId="new-known-trend" title="New vs. known failure modes" description={`${months.length} reporting months`}>
            <Chart title="New vs. known failure modes" showTitle={false} wide categories={months} onSelect={onSelect} zoom={months.length > 18}
              subtitle="Each distinct failure mode is counted once per reporting month. Modes seen in earlier months are known. First observations use the earliest recorded New/Unique or Known classification; missing classifications are unclassified."
              emptyMessage="No dated failure modes recorded for this view."
              series={coverage.dated_modes ? [
                trendSeries("new_known", new_known_trend, "new", "New", "#3278b8", "bar", "modes"),
                trendSeries("new_known", new_known_trend, "known", "Known", "#d28332", "bar", "modes"),
                trendSeries("new_known", new_known_trend, "unknown", "Unclassified", "#a3aebc", "bar", "modes"),
              ] : []} />
          </InsightCard>
          <InsightCard sectionId="asd" title="ASD bifurcation" description={`${number.format(coverage.asd_modes)} classified modes`}>
            <Chart title="ASD bifurcation" showTitle={false} subtitle={`${number.format(coverage.asd_modes)} of ${number.format(coverage.failure_modes)} modes have a recorded ASD classification. Combined classifications are counted once.`}
              categories={asdRows.map(({ key }) => asdLabels[key])} pie onSelect={onSelect} tableHeading="Classification" emptyMessage="No ASD classifications recorded for failure modes in this view."
              series={coverage.asd_modes ? [{ name: "Unique failure modes", type: "pie", data: asdRows.map(({ count }) => count),
                drilldown: (index) => selection("asd", asdRows[index].key, "", `ASD · ${asdLabels[asdRows[index].key]} failure modes`),
              }] : []} />
          </InsightCard>
          <InsightCard sectionId="failure-mode-register" title="Recorded failure modes" description={`${number.format(failure_modes.length)} unique recorded modes`}>
            <FailureModeList rows={failure_modes} onSelect={onSelect} />
          </InsightCard>
        </InsightGallery>
      </InsightDisclosure>
      <InsightDisclosure sectionId="mce-warranty" title="MCE and warranty analysis" description="Platform revision and warranty status trends" defaultOpen>
        <div className="escalation-coverage">
          <div><strong>{number.format(coverage.mce_complaints)} / {number.format(coverage.complaints)}</strong><span>MCE classification</span></div>
          <div><strong>{number.format(coverage.warranty_complaints)} / {number.format(coverage.complaints)}</strong><span>Warranty status</span></div>
        </div>
        <InsightGallery groupId="mce-warranty">
          <InsightCard sectionId="mce-trend" title="Pre-MCE vs. MCE escalation trend" description={`${number.format(coverage.mce_complaints)} classified complaints`}>
            <Chart title="Pre-MCE vs. MCE escalation trend" showTitle={false} wide categories={mce.map(({ month }) => monthLabel(month))} onSelect={onSelect} zoom={mce.length > 18}
              subtitle="Complaint occurrences by recorded platform revision. Pre-MCE2 and MCE2 are included in their respective groups."
              emptyMessage="No dated complaints with a recorded MCE classification in this view."
              series={hasMce ? [
                trendSeries("mce", mce, "pre-mce", "Pre-MCE", "#3278b8", "bar", "mce"),
                trendSeries("mce", mce, "mce", "MCE", "#1a9a88", "bar", "mce"),
                trendSeries("mce", mce, "unknown", UNKNOWN, "#a3aebc", "bar", "mce"),
                trendSeries("mce", mce, "total", "Total complaints", "#475569", "line"),
              ] : []} />
          </InsightCard>
          <InsightCard sectionId="warranty-trend" title="Out-of-warranty escalation trend" description={`${number.format(coverage.warranty_complaints)} classified complaints`}>
            <Chart title="Out-of-warranty escalation trend" showTitle={false} wide categories={warranty.map(({ month }) => monthLabel(month))} onSelect={onSelect} zoom={warranty.length > 18}
              subtitle="Monthly complaints grouped by recorded warranty status. The total includes complaints whose warranty status is unknown."
              emptyMessage="No dated complaints with an explicit warranty status in this view."
              series={hasWarranty ? [
                trendSeries("warranty", warranty, "out", "Out of warranty", "#c45757", "bar", "warranty"),
                trendSeries("warranty", warranty, "within", "Within warranty", "#3278b8", "bar", "warranty"),
                trendSeries("warranty", warranty, "unknown", UNKNOWN, "#a3aebc", "bar", "warranty"),
                trendSeries("warranty", warranty, "total", "Total complaints", "#475569", "line"),
              ] : []} />
          </InsightCard>
        </InsightGallery>
      </InsightDisclosure>
    </>
  );
});
