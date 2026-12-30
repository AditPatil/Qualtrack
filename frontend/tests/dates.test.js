import assert from "node:assert/strict";
import { test } from "node:test";
import { formatDate, formatDateField, formatDateTime } from "../src/features/qualtrack/dates.js";

test("tracker dates use day-first labels and preserve invalid values", () => {
  for (const [input, expected] of [
    ["2024-02-29", "29-FEB-2024"], ["2026-12-01T00:00:00Z", "01-DEC-2026"],
    ["4/7/26", "04-JUL-2026"], ["01-Jan-69", "01-JAN-1969"],
    ["2025-02-29", "2025-02-29"], ["31/04/2026", "31/04/2026"], ["Unknown", "Unknown"],
    [null, null], ["", ""],
  ]) assert.equal(formatDate(input), expected);
});

test("only date fields are formatted and malformed timestamps are preserved", () => {
  assert.equal(formatDateField("Escalation date", "2026-04-01"), "01-APR-2026");
  assert.equal(formatDateField("DOS", "01/04/26"), "01-APR-2026");
  assert.equal(formatDateField("VIN", "2026-04-01"), "2026-04-01");
  assert.equal(formatDateTime("invalid"), "invalid");
});
