import { memo, useState } from "react";
import { categoryLabel, Chart, monthLabel } from "./EscalationCharts.jsx";
import InsightDisclosure from "./InsightDisclosure.jsx";

const number = new Intl.NumberFormat();
const UNKNOWN = "Unknown / not recorded";
const asdLabels = { assembly: "Assembly", supplier: "Supplier", design: "Design", "a/s": "A/S", "a/d": "A/D", "s/d": "S/D", "a/s/d": "A/S/D", unknown: UNKNOWN };
const softwareLabels = { software: "Software", "non-software": "Non-software", unknown: "Unclassified" };
const raybg = [
  ["r", "R · Root cause analysis", "#c74646"],
  ["a", "A · Action identified", "#d88932"],
  ["y", "Y · ICA implemented", "#e6bd37"],
  ["b", "B · PCA implemented", "#3278b8"],
  ["g", "G · Action effective", "#339669"],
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

function FailureModeList({ rows, onSelect }) {
  const [page, setPage] = useState(0);
  const pageSize = 20;
  const visible = rows.slice(page * pageSize, (page + 1) * pageSize);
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

export default memo(function AdvancedCharts({ report, onSelect }) {
  const { coverage, failure_trend, asd, raybg: raybgRows, mce, warranty, failure_modes } = report;
  const asdRows = asd.filter((row) => row.count > 0);
  const softwareRows = raybgRows.filter((row) => raybg.some(([key]) => row[key] > 0));
  const months = failure_trend.map(({ month }) => monthLabel(month));
  const missingModes = coverage.complaints - coverage.classified_complaints;
  const hasMce = mce.some((row) => row["pre-mce"] || row.mce);
  const hasWarranty = warranty.some((row) => row.out || row.within);
  return (
    <>
      <InsightDisclosure sectionId="failure-modes" title="Failure modes and corrective actions" description="Unique modes, ASD, RAYBG and the failure mode register">
        <div className="escalation-coverage">
          <div><strong>{number.format(coverage.failure_modes)}</strong><span>Unique recorded modes</span></div>
          <div><strong>{number.format(coverage.classified_complaints)} / {number.format(coverage.complaints)}</strong><span>Complaints with failure mode</span></div>
        </div>
        {!!missingModes && <p className="escalation-chart-note escalation-coverage-note">{number.format(missingModes)} complaints have no recorded failure-mode label. Import the detailed escalation trackers with the VOC/Failure Mode, ASD, RAYBG, MCE and warranty columns to extend coverage.</p>}
        <InsightDisclosure sectionId="failure-mode-trend" title="New and cumulative failure modes" nested>
          <Chart title="New and cumulative failure modes" showTitle={false} wide categories={months} onSelect={onSelect} zoom={months.length > 18}
            subtitle="New modes require a recorded New/Unique flag at their first dated occurrence in the available tracker history. Other first occurrences include known or unconfirmed modes. The line counts distinct modes within the selected period. Select a bar to view its linked complaints."
            emptyMessage="No dated failure modes recorded for this view."
            series={coverage.dated_modes ? [
              trendSeries("failure_modes", failure_trend, "new", "New failure modes", "#3278b8", "bar", "modes"),
              trendSeries("failure_modes", failure_trend, "other", "Other first occurrences", "#a6c5dc", "bar", "modes"),
              trendSeries("failure_modes", failure_trend, "cumulative", "Cumulative unique modes", "#1a9a88", "line"),
            ] : []} />
        </InsightDisclosure>
        <InsightDisclosure sectionId="asd" title="ASD bifurcation" nested>
          <Chart title="ASD bifurcation" showTitle={false} subtitle={`${number.format(coverage.asd_modes)} of ${number.format(coverage.failure_modes)} modes have a recorded ASD classification. Combined classifications are counted once.`}
            categories={asdRows.map(({ key }) => asdLabels[key])} pie onSelect={onSelect} tableHeading="Classification" emptyMessage="No ASD classifications recorded for failure modes in this view."
            series={coverage.asd_modes ? [{ name: "Unique failure modes", type: "pie", data: asdRows.map(({ count }) => count),
              drilldown: (index) => selection("asd", asdRows[index].key, "", `ASD · ${asdLabels[asdRows[index].key]} failure modes`),
            }] : []} />
        </InsightDisclosure>
        <InsightDisclosure sectionId="raybg" title="RAYBG action implementation" nested>
          <Chart title="RAYBG action implementation" showTitle={false} categories={softwareRows.map(({ software }) => softwareLabels[software])} onSelect={onSelect} tableHeading="Software type"
            subtitle={`${number.format(coverage.raybg_modes)} of ${number.format(coverage.failure_modes)} modes have a recorded RAYBG status. Each mode uses its latest recorded status in the selected complaints.`}
            emptyMessage="No RAYBG statuses recorded for failure modes in this view."
            series={coverage.raybg_modes ? raybg.map(([key, name, color]) => ({ name, type: "bar", stack: "status", barMaxWidth: 72, itemStyle: { color },
              data: softwareRows.map((row) => row[key]),
              drilldown: (index) => selection("raybg", key, softwareRows[index].software, `${name} · ${softwareLabels[softwareRows[index].software]} failure modes`),
            })) : []} />
        </InsightDisclosure>
        <InsightDisclosure sectionId="failure-mode-register" title="Recorded failure modes" description={`${number.format(failure_modes.length)} unique recorded modes`} nested>
          <FailureModeList rows={failure_modes} onSelect={onSelect} />
        </InsightDisclosure>
      </InsightDisclosure>
      <InsightDisclosure sectionId="mce-warranty" title="MCE and warranty analysis" description="Platform revision and warranty status trends">
        <div className="escalation-coverage">
          <div><strong>{number.format(coverage.mce_complaints)} / {number.format(coverage.complaints)}</strong><span>MCE classification</span></div>
          <div><strong>{number.format(coverage.warranty_complaints)} / {number.format(coverage.complaints)}</strong><span>Warranty status</span></div>
        </div>
        <InsightDisclosure sectionId="mce-trend" title="Pre-MCE vs. MCE escalation trend" nested>
          <Chart title="Pre-MCE vs. MCE escalation trend" showTitle={false} wide categories={mce.map(({ month }) => monthLabel(month))} onSelect={onSelect} zoom={mce.length > 18}
            subtitle="Complaint occurrences by recorded platform revision. Pre-MCE2 and MCE2 are included in their respective groups."
            emptyMessage="No dated complaints with a recorded MCE classification in this view."
            series={hasMce ? [
              trendSeries("mce", mce, "pre-mce", "Pre-MCE", "#3278b8", "bar", "mce"),
              trendSeries("mce", mce, "mce", "MCE", "#1a9a88", "bar", "mce"),
              trendSeries("mce", mce, "unknown", UNKNOWN, "#a3aebc", "bar", "mce"),
              trendSeries("mce", mce, "total", "Total complaints", "#475569", "line"),
            ] : []} />
        </InsightDisclosure>
        <InsightDisclosure sectionId="warranty-trend" title="Out-of-warranty escalation trend" nested>
          <Chart title="Out-of-warranty escalation trend" showTitle={false} wide categories={warranty.map(({ month }) => monthLabel(month))} onSelect={onSelect} zoom={warranty.length > 18}
            subtitle="Monthly complaints grouped by recorded warranty status. The total includes complaints whose warranty status is unknown."
            emptyMessage="No dated complaints with an explicit warranty status in this view."
            series={hasWarranty ? [
              trendSeries("warranty", warranty, "out", "Out of warranty", "#c45757", "bar", "warranty"),
              trendSeries("warranty", warranty, "within", "Within warranty", "#3278b8", "bar", "warranty"),
              trendSeries("warranty", warranty, "unknown", UNKNOWN, "#a3aebc", "bar", "warranty"),
              trendSeries("warranty", warranty, "total", "Total complaints", "#475569", "line"),
            ] : []} />
        </InsightDisclosure>
      </InsightDisclosure>
    </>
  );
});
