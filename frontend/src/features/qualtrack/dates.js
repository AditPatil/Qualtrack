const months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

function dateLabel(year, month, day, fallback) {
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) {
    return fallback;
  }
  return [String(day).padStart(2, "0"), months[month - 1], String(year).padStart(4, "0")].join("-");
}

export function formatDate(value) {
  if (typeof value !== "string" || !value.trim()) return value;
  const text = value.trim();
  const iso = text.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}.*)?$/);
  if (iso) return dateLabel(+iso[1], +iso[2], +iso[3], value);

  // Tracker dates are day-first, including legacy numeric and named months.
  const dmy = text.match(/^(\d{1,2})[-/.]([a-z]{3,9}|\d{1,2})[-/.](\d{4}|\d{2})$/i);
  if (!dmy) return value;
  const month = /^\d+$/.test(dmy[2]) ? +dmy[2] : months.indexOf(dmy[2].slice(0, 3).toUpperCase()) + 1;
  const year = +dmy[3] + (dmy[3].length === 2 ? (+dmy[3] <= 68 ? 2000 : 1900) : 0);
  return dateLabel(year, month, +dmy[1], value);
}

export function formatDateTime(value) {
  if (!value) return value;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return formatDate(value);
  const label = dateLabel(date.getFullYear(), date.getMonth() + 1, date.getDate(), value);
  return label + " " + date.toLocaleTimeString();
}

export function formatDateField(label, value) {
  return /\bdate\b|^dos$/i.test(label) ? formatDate(value) : value;
}
