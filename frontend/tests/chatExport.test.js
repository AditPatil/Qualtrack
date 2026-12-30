import assert from "node:assert/strict";
import { test } from "node:test";
import * as XLSX from "xlsx";
import { buildChatComplaintWorkbook, buildChatWorkbook, chatComplaintColumns, chatComplaintRows } from "../src/features/qualtrack/chat/chatExport.js";

function readWorkbook(workbook) {
  return XLSX.read(XLSX.write(workbook, { bookType: "xlsx", type: "buffer" }), { type: "buffer" });
}

test("complaint download uses the required six columns and matching records", async () => {
  const result = {
    complaints: [
      {
        fields: { Plant: "PLANT A", Model: "NEXON", VIN: "000123456789ABCDE", "Prod Batch": "000725", KMS: "1,250" },
        plant: "Plant A", model: "Nexon", vin: null, mileage_km: 1250,
      },
      {
        fields: { " PLANT ": "Plant B", "Prod. Batch": "01/2026", KMS: "0" },
        model: "Punch", vin: "EXAMPLEVIN1234567", mileage_km: 0,
      },
      { fields: { "Plant Action": "Replaced part", KMS: "Not recorded" }, model: "Nexon", vin: null, mileage_km: null },
      { fields: {}, model: "Nexon", vin: null, mileage_km: null },
    ],
    comparison_complaints: [{ model: "Previous period" }],
  };

  const workbook = readWorkbook(await buildChatComplaintWorkbook(result));
  assert.deepEqual(workbook.SheetNames, ["Complaints"]);
  const sheet = workbook.Sheets.Complaints;
  assert.deepEqual(XLSX.utils.sheet_to_json(sheet, { header: 1, defval: "" }), [
    ["Sr.no", "Plant", "Model", "Vin", "Prod. Batch", "KMs"],
    [1, "Plant A", "Nexon", "000123456789ABCDE", "000725", 1250],
    [2, "Plant B", "Punch", "EXAMPLEVIN1234567", "01/2026", 0],
    [3, "", "Nexon", "", "", "Not recorded"],
    [4, "", "Nexon", "", "", ""],
  ]);
  assert.equal(sheet.D2.t, "s");
  assert.equal(sheet.E2.t, "s");
  assert.equal(sheet.F2.t, "n");
  assert.deepEqual(XLSX.utils.sheet_to_json(sheet, { header: 1, defval: "" }), [chatComplaintColumns, ...chatComplaintRows(result.complaints)]);
});

test("detailed analysis still includes the original complaint and analysis sheets", async () => {
  const result = {
    answer: "One complaint.", total: 1, filters: {}, groups: [],
    analysis: {
      metrics: { repeat_flagged: 0, under_1000_km: 0, open_safety: 0, unclassified: 0 },
      issues: [], models: [], aggregates: [], months: [], issues_by_model: [], issues_by_month: [],
    },
    complaints: [{ id: 1, model: "Nexon", voc: "Oil leak", actions: {}, fields: { "Prod Batch": "000725" } }],
  };
  const workbook = readWorkbook(await buildChatWorkbook("Nexon issues", result));
  assert.deepEqual(workbook.SheetNames, ["Summary", "Issue Analysis", "Breakdowns", "Issue Trends", "Complaints"]);
  const [complaint] = XLSX.utils.sheet_to_json(workbook.Sheets.Complaints);
  assert.equal(complaint.VOC, "Oil leak");
  assert.equal(complaint["Tracker - Prod Batch"], "000725");
});
