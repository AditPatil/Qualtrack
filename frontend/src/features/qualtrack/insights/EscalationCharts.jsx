import { memo, useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import { AriaComponent, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { LabelLayout } from "echarts/features";
import { CanvasRenderer } from "echarts/renderers";
import InsightDisclosure, { InsightCard, InsightGallery } from "./InsightDisclosure.jsx";

echarts.use([BarChart, LineChart, PieChart, AriaComponent, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent, LabelLayout, CanvasRenderer]);

const palette = ["#3278b8", "#1a9a88", "#d28332", "#8460b7", "#c45757", "#507c91", "#788b37", "#a96a92", "#64748b"];
const dates = new Intl.DateTimeFormat("en", { month: "short", year: "2-digit", timeZone: "UTC" });
const names = { unknown: "Unknown", cab: "CAB / HVAC", dct: "DCT", ta: "TA", "paint & rust": "Paint & Rust" };
const counts = new Intl.NumberFormat();

export function countSummary(values, label = "complaints") {
  return `${counts.format(values.reduce((sum, value) => sum + (value ?? 0), 0))} ${label}`;
}

function barLabels(item, series, chart) {
  if (item.type !== "bar" || item.silent) return {};
  const stacked = Boolean(item.stack && !item.label);
  return {
    label: {
      show: true, position: stacked ? "inside" : "top", distance: 3,
      fontSize: 10, fontWeight: 600, color: "#25364b",
      ...(stacked ? { textBorderColor: "#fff", textBorderWidth: 2 } : {}),
      formatter: ({ value }) => value > 0 ? counts.format(value) : "",
      ...item.label,
    },
    labelLayout: stacked ? ({ rect }) => {
      // Resolve the original category even when data zoom filters earlier months.
      const dataIndex = chart.convertFromPixel({ xAxisIndex: 0 }, rect.x + rect.width / 2);
      const value = item.data[dataIndex];
      if (!(value > 0) || !rect.height) return {};
      const selected = chart.getOption().legend[0].selected || {};
      const stack = series.filter((entry) => entry.stack === item.stack && selected[entry.name] !== false && entry.data[dataIndex] > 0);
      const scale = rect.height / value;
      const preceding = stack.slice(0, stack.indexOf(item)).reduce((sum, entry) => sum + entry.data[dataIndex], 0);
      let bottom = rect.y + rect.height + preceding * scale;
      let previous = bottom + 7;
      // Keep small adjacent segment counts readable within their own category.
      for (const entry of stack) {
        const height = entry.data[dataIndex] * scale;
        const center = Math.min(bottom - height / 2, previous - 14);
        if (entry === item) return { y: center, verticalAlign: "middle", hideOverlap: rect.width < 20 };
        bottom -= height;
        previous = center;
      }
      return { hideOverlap: true };
    } : { hideOverlap: true },
  };
}

export function categoryLabel(key) {
  return names[key] || key.replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function fyLabel(year) {
  return `FY${String(year).slice(-2)}`;
}

export function monthLabel(month) {
  return dates.format(new Date(`${month}-01T00:00:00Z`));
}

export function batchLabel(batch) {
  return batch === "unknown" ? "Unknown" : batch.length === 4 ? batch : monthLabel(batch);
}

export function Chart({ title, subtitle, categories, series, onSelect, wide = false, zoom = false, pie = false,
  tableHeading = "Period", emptyMessage = "No recorded data for this view.", showTitle = true, compact = false,
  waterfall = false, tableSeries = series, preview = false }) {
  const container = useRef(null);
  const instance = useRef(null);
  const hasData = Boolean(categories.length && series.some((item) => item.data.some((value) => value != null)));
  const showLegend = !waterfall && (!compact || pie || series.length > 1);

  useEffect(() => {
    if (!hasData) return;
    const chart = echarts.init(container.current, null, { renderer: "canvas" });
    instance.current = chart;
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(container.current);
    return () => {
      observer.disconnect();
      chart.dispose();
      instance.current = null;
    };
  }, [hasData]);

  useEffect(() => {
    const chart = instance.current;
    if (!chart) return;
    if (preview) {
      const showCounts = !pie && !waterfall && categories.length <= 6 && series.filter((item) => item.type === "bar").length === 1;
      chart.setOption({
        color: palette, animation: false, tooltip: { show: false },
        ...(!pie ? {
          grid: { left: 17, right: 17, top: showCounts ? 17 : 6, bottom: 19 },
          xAxis: { type: "category", data: categories, axisTick: { show: false }, axisLine: { lineStyle: { color: "#cbd5e1" } },
            axisLabel: { interval: 0, hideOverlap: true, color: "#64748b", fontSize: 9,
              formatter: (label, index) => categories.length <= 6 || index === 0 || index === categories.length - 1 ? label : "" } },
          yAxis: { type: "value", min: 0, show: false },
        } : {}),
        series: series.map(({ drilldown, ...item }) => ({ ...item,
          silent: true, label: showCounts && item.type === "bar" ? {
            show: true, position: "top", fontSize: 9, color: "#25364b", formatter: ({ value }) => value > 0 ? counts.format(value) : "",
          } : { show: false }, symbol: categories.length === 1 ? "circle" : "none", barMaxWidth: 22,
          ...(pie ? { radius: ["43%", "83%"], center: ["50%", "50%"], labelLine: { show: false },
            data: item.data.map((value, index) => ({ name: categories[index], value })) } : {}),
        })),
      }, { notMerge: true });
      return;
    }
    chart.setOption({
      aria: { enabled: true },
      color: palette,
      animation: false,
      legend: { show: showLegend, type: "scroll", top: 0, textStyle: { fontSize: 11, color: "#475569" } },
      tooltip: { trigger: pie ? "item" : "axis", confine: true, renderMode: "richText", ...(pie ? { formatter: "{b}: {c} ({d}%)" } : {}),
        ...(waterfall ? { formatter: (params) => {
          const point = params.find((item) => item.seriesIndex === 1);
          return point?.value == null ? "" : `${point.axisValue}\nAdditional failure modes: ${point.value}`;
        } } : {}) },
      ...(!pie ? { grid: { left: waterfall ? 12 : 44, right: 20, top: showLegend ? 42 : 22, bottom: zoom ? 90 : waterfall ? 60 : compact ? 32 : 48 },
      xAxis: { type: "category", data: categories, axisLabel: { color: waterfall ? "#252525" : "#475569", rotate: waterfall ? 0 : categories.length > 10 ? 40 : 0,
        ...(waterfall ? { formatter: (label) => label.replace("-", "-\n") } : {}) },
        ...(waterfall ? { name: "Reporting Month", nameLocation: "middle", nameGap: 38, nameTextStyle: { color: "#252525" } } : {}),
        axisLine: { lineStyle: { color: waterfall ? "#252525" : "#cbd5e1" } }, axisTick: { alignWithLabel: true } },
      yAxis: { type: "value", min: 0, minInterval: 1, show: !waterfall, axisLabel: { color: "#475569" }, splitLine: { show: !waterfall, lineStyle: { color: "#e9edf2" } } },
      dataZoom: zoom ? [{ type: "slider", bottom: 8, height: 20, startValue: Math.max(0, categories.length - 18), endValue: categories.length - 1 }, { type: "inside" }] : [] } : {}),
      series: series.map((entry) => {
        const { drilldown, ...item } = entry;
        return {
          cursor: drilldown ? "pointer" : "default", emphasis: { focus: "series" }, ...item,
          ...barLabels(entry, series, chart),
          ...(pie ? { radius: ["43%", "68%"], center: ["50%", "56%"],
            data: item.data.map((value, index) => ({ name: categories[index], value })),
            label: { formatter: "{b}\n{d}%", color: "#475569" }, emphasis: { scale: true } } : {}),
        };
      }),
    }, { notMerge: true });
    const click = ({ seriesIndex, dataIndex }) => {
      const selection = series[seriesIndex]?.drilldown?.(dataIndex);
      if (selection) onSelect(selection.label, selection.filter);
    };
    chart.on("click", click);
    return () => chart.off("click", click);
  }, [categories, series, onSelect, zoom, hasData, pie, showLegend, compact, waterfall, preview]);

  if (preview) return hasData ? <div ref={container} className="insight-mini-plot" />
    : <p className="insight-preview-empty">No recorded data</p>;

  return (
    <section className={`insights-panel escalation-chart${wide ? " escalation-chart-wide" : ""}${compact ? " escalation-chart-compact" : ""}`}>
      {showTitle && <h2>{title}</h2>}
      {subtitle && <p className="escalation-chart-note">{subtitle}</p>}
      {hasData && <div ref={container} className="escalation-plot" role="img" aria-label={title} />}
      {!hasData && <p className="escalation-chart-note">{emptyMessage}</p>}
      {!!hasData && (
        <details className="escalation-chart-data">
          <summary>View chart data</summary>
          <div className="escalation-table-scroll">
            <table>
              <thead><tr><th>{tableHeading}</th>{tableSeries.map((item) => <th key={item.name}>{item.name}</th>)}</tr></thead>
              <tbody>{categories.map((category, index) => (
                <tr key={category}><th scope="row">{category}</th>{tableSeries.map((item) => {
                  const value = item.data[index];
                  const selection = value != null && item.drilldown?.(index);
                  return <td key={item.name}>{selection ? <button type="button" onClick={() => onSelect(selection.label, selection.filter)}>{value}</button> : value ?? "—"}</td>;
                })}</tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}

function averageSeries(averages, months) {
  return averages.filter(({ average }) => average !== null).map(({ year, average, months: covered }, index) => ({
    name: `${fyLabel(year)} avg (${covered} mo.)`, type: "line", data: months.map(() => average),
    symbol: months.length === 1 ? "circle" : "none", lineStyle: { type: "dashed", width: 2 }, itemStyle: { color: index ? "#d28332" : "#64748b" },
  }));
}

function monthlySeries(name, counts, months, filter = {}, type = "bar") {
  return {
    name, type, data: counts, barMaxWidth: 42, symbolSize: 7,
    drilldown: (index) => counts[index] == null ? null : ({ label: `${name} · ${monthLabel(months[index])}`, filter: { ...filter, month: months[index] } }),
  };
}

function quarterRange(year, quarter, cutoff) {
  const start = new Date(Date.UTC(year - 1, 3 + (quarter - 1) * 3, 1)).toISOString().slice(0, 10);
  const end = new Date(Date.UTC(year - 1, 3 + quarter * 3, 0)).toISOString().slice(0, 10);
  return { date_from: start, date_to: cutoff && cutoff < end ? cutoff : end };
}

export function EscalationOverview({ report, onSelect, preview }) {
  const months = report.months.slice(-6);
  return (
    <Chart title="Monthly escalations" showTitle={false} preview={preview} subtitle="Latest six months within the selected period."
      categories={months.map(monthLabel)} onSelect={onSelect}
      series={[monthlySeries("Complaints", report.monthly_counts.slice(-6), months)]} />
  );
}

export default memo(function EscalationCharts({ report, filters, onSelect }) {
  const months = report.months;
  const labels = months.map(monthLabel);
  const baselineNote = report.averages.some(({ average }) => average !== null)
    ? "Dashed lines show previous FY averages per recorded month. Partial years show the number of months available."
    : "Previous FY averages will appear when historical complaints are available.";
  const cutoff = filters.date_to || report.coverage.last;
  return (
    <>
      <InsightDisclosure sectionId="escalation-trends" title="Escalation trends" description="Monthly, model-wise and financial year comparisons" defaultOpen>
        <InsightGallery groupId="escalation-trends">
          <InsightCard sectionId="monthly-trend" title="Monthly escalation trend" description={countSummary(report.monthly_counts)}>
            <Chart title="Monthly escalation trend" showTitle={false} subtitle={baselineNote} categories={labels} onSelect={onSelect} wide zoom={months.length > 18}
              series={[monthlySeries("Complaints", report.monthly_counts, months), ...averageSeries(report.averages, months)]} />
          </InsightCard>
          <InsightCard sectionId="model-trend" title="Model-wise escalation trend" description={`${report.vehicle_trends.length} vehicle models`}>
            <Chart title="Model-wise escalation trend" showTitle={false} subtitle="Monthly escalations by vehicle model." categories={labels} onSelect={onSelect} wide zoom={months.length > 18}
              series={report.vehicle_trends.map(({ key, counts }) => monthlySeries(categoryLabel(key), counts, months, { vehicle: key }, "line"))} />
          </InsightCard>
          <InsightCard sectionId="quarter-trend" title="Financial year and quarter comparison" description={`${report.fiscal_comparison.length} financial years`}>
            <Chart title="Financial year and quarter comparison" showTitle={false} subtitle="Available historical quarters through the reporting end date. Missing quarters appear blank." categories={["Q1 · Apr–Jun", "Q2 · Jul–Sep", "Q3 · Oct–Dec", "Q4 · Jan–Mar"]} onSelect={onSelect}
              series={report.fiscal_comparison.map(({ year, quarters }) => ({ name: `${fyLabel(year)} (${quarters.reduce((sum, quarter) => sum + quarter.months, 0)} mo.)`, type: "bar", barMaxWidth: 36,
                data: quarters.map(({ count }) => count),
                drilldown: (index) => quarters[index].count === null ? null : ({ label: `${fyLabel(year)} Q${index + 1} (${quarters[index].months} recorded mo.)`, filter: quarterRange(year, index + 1, cutoff) }),
              }))} />
          </InsightCard>
          <InsightCard sectionId="production-batch" title="Production batch-wise complaints" description={`${report.production_batches.length} production batches`}>
          <Chart title="Production batch-wise complaints" showTitle={false} subtitle="Complaints in the selected reporting period, grouped by vehicle production month or known production year." categories={report.production_batches.map(({ batch }) => batchLabel(batch))} onSelect={onSelect} zoom={report.production_batches.length > 12}
            series={[{ name: "Complaints", type: "bar", barMaxWidth: 32, data: report.production_batches.map(({ count }) => count),
              drilldown: (index) => ({ label: `Production batch · ${batchLabel(report.production_batches[index].batch)}`, filter: { production_batch: report.production_batches[index].batch } }),
            }]} />
          </InsightCard>
        </InsightGallery>
      </InsightDisclosure>
      <InsightDisclosure sectionId="aggregate-trends" title="Aggregate-wise monthly trends" description={`${report.aggregate_trends.length} aggregate charts`}>
        <p className="escalation-chart-note">{baselineNote}</p>
        <InsightGallery groupId="aggregate-trends">
          {report.aggregate_trends.map(({ key, counts, averages }) => (
            <InsightCard key={key} sectionId={`aggregate-${key}`} title={categoryLabel(key)} description={countSummary(counts)}>
              <Chart title={categoryLabel(key)} showTitle={false} wide categories={labels} onSelect={onSelect} zoom={months.length > 18}
                series={[monthlySeries("Complaints", counts, months, { aggregate_group: key }), ...averageSeries(averages, months)]} />
            </InsightCard>
          ))}
        </InsightGallery>
        {!report.aggregate_trends.length && <p>No aggregate data for this view.</p>}
      </InsightDisclosure>
    </>
  );
});
