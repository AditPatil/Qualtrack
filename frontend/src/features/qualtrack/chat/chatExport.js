// Export the same snapshot that the chatbot used for its calculations.
export const chatComplaintColumns = ["Sr.no", "Plant", "Model", "Vin", "Prod. Batch", "KMs"];

export function chatComplaintRows(complaints) {
  return complaints.map((complaint, index) => {
    const fields = Object.fromEntries(Object.entries(complaint.fields || {}).map(([header, value]) => [
      header.toLowerCase().replace(/\u200b/g, "").replace(/[^a-z0-9]+/g, " ").trim(), value,
    ]));
    return [
      index + 1,
      complaint.plant ?? fields.plant ?? "",
      complaint.model || fields.model || "",
      String(fields.vin || complaint.vin || ""),
      String(fields["prod batch"] ?? ""),
      complaint.mileage_km ?? fields.kms ?? "",
    ];
  });
}

export async function buildChatComplaintWorkbook(result) {
  const XLSX = await import("xlsx");
  const rows = chatComplaintRows(result.complaints);
  const sheet = XLSX.utils.aoa_to_sheet([
    chatComplaintColumns,
    ...rows,
  ]);
  sheet["!cols"] = [10, 22, 18, 24, 22, 14].map((wch) => ({ wch }));
  if (rows.length) sheet["!autofilter"] = { ref: sheet["!ref"] };
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, sheet, "Complaints");
  return workbook;
}

export async function exportChatComplaints(result) {
  const XLSX = await import("xlsx");
  const workbook = await buildChatComplaintWorkbook(result);
  XLSX.writeFile(workbook, `qualtrack-complaints-${new Date().toISOString().slice(0, 10)}.xlsx`);
}

export async function buildChatWorkbook(question, result) {
  const XLSX = await import("xlsx");
  const workbook = XLSX.utils.book_new();
  const analysis = result.analysis;
  const addSheet = (name, rows, widths) => {
    const sheet = XLSX.utils.aoa_to_sheet(rows);
    sheet["!cols"] = widths.map((wch) => ({ wch }));
    if (rows.length > 1 && name !== "Summary") {
      sheet["!autofilter"] = { ref: sheet["!ref"] };
    }
    XLSX.utils.book_append_sheet(workbook, sheet, name);
  };

  addSheet("Summary", [
    ["Question", question],
    ["Answer", result.tracker_answer || result.answer],
    ["Matching complaints", result.total],
    ...Object.entries(result.filters).map(([key, value]) => [key, Array.isArray(value) ? value.join(", ") : value]),
    ["Repeat complaint flagged", analysis.metrics.repeat_flagged],
    ["Below 1,000 km", analysis.metrics.under_1000_km],
    ["Open / in progress safety issues", analysis.metrics.open_safety],
    ["Unclassified symptoms", analysis.metrics.unclassified],
    ...(analysis.comparison_period ? [["Current comparison period", `${analysis.comparison_period.current_from} to ${analysis.comparison_period.current_to}`],
      ["Previous period", `${analysis.comparison_period.from} to ${analysis.comparison_period.to}`], ["Previous total", analysis.previous_total]] : []),
    ...(result.observations || []).map((value) => ["Observation", value]),
    ...(result.actions || []).map((value) => ["Recorded action example", value]),
    ...(result.warning ? [["Coverage / limitations", result.warning]] : []),
  ], [32, 100]);

  const comparison = Boolean(analysis.comparison_period);
  addSheet("Issue Analysis", [
    ["Reported symptom category", "Complaints", ...(comparison ? ["Previous period", "Change (%)"] : [])],
    ...analysis.issues.map((item) => [item.label, item.count, ...(comparison ? [item.previous_count, item.change_percent ?? ""] : [])]),
  ], [48, 16, 18, 18]);

  addSheet("Breakdowns", [
    ["Dimension", "Category", "Complaints"],
    ...[["Model", analysis.models], ["Aggregate", analysis.aggregates], ["Month", analysis.months], ["Requested grouping", result.groups]]
      .flatMap(([dimension, items]) => items.map((item) => [dimension, item.label, item.count])),
  ], [24, 40, 16]);

  addSheet("Issue Trends", [
    ["Dimension", "Period or model", "Reported symptom category", "Complaints"],
    ...[["Model", analysis.issues_by_model], ["Month", analysis.issues_by_month]]
      .flatMap(([dimension, items]) => items.map((item) => [dimension, item.dimension, item.label, item.count])),
  ], [20, 24, 48, 16]);

  const allRows = [...result.complaints, ...(result.comparison_complaints || [])];
  const rawHeaders = [...new Set(allRows.flatMap((row) => Object.keys(row.fields || {})))];
  const headers = ["QualTrack Complaint ID", "External Complaint ID", "Model", "Car line", "Escalation date", "VIN", "Mileage (km)",
    "Vehicle age (days)", "Aggregate", "Issue category", "VOC", "Priority", "Reason", "Shop", "Status", "Recorded notes",
    "Source file", "Source sheet", "Source row"];
  const addComplaints = (name, complaints) => addSheet(name, [
    [...headers, ...rawHeaders.map((header) => `Tracker - ${header}`)],
    ...complaints.map((row) => [row.id, row.external_id, row.model, row.car_line, row.date, row.vin, row.mileage_km,
      row.vehicle_age_days, row.aggregate, row.issue_category, row.voc, row.priority, row.reason, row.shop, row.status,
      Object.entries(row.actions).map(([key, value]) => `${key}: ${value}`).join("\n"), row.source_file, row.source_sheet,
      row.source_row, ...rawHeaders.map((header) => row.fields?.[header] ?? "")]),
  ], [22, 22, 18, 20, 18, 22, 16, 18, 20, 36, 65, 24, 28, 24, 20, 65, 38, 24, 16, ...rawHeaders.map(() => 25)]);
  addComplaints("Complaints", result.complaints);
  if (analysis.comparison_period) addComplaints("Previous Period", result.comparison_complaints || []);
  return workbook;
}

export async function exportChatAnswer(question, result) {
  const XLSX = await import("xlsx");
  const workbook = await buildChatWorkbook(question, result);
  XLSX.writeFile(workbook, `qualtrack-chat-${new Date().toISOString().slice(0, 10)}.xlsx`);
}
