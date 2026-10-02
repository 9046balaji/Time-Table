/**
 * Date and Time utilities for Indian Standard Time (IST) 12-Hour format.
 * Formats: "DD-MM-YYYY, hh:mm:ss AM/PM" or "DD-MM-YYYY, hh:mm AM/PM"
 */

export function formatIndian12Hour(
  input: string | Date | number | null | undefined,
  includeSeconds: boolean = true
): string {
  if (!input) return "";

  // If already formatted in Indian 12-hour format string (e.g. from backend), return it cleanly
  if (typeof input === "string" && /^\d{2}-\d{2}-\d{4},\s*\d{2}:\d{2}/.test(input)) {
    return input;
  }

  try {
    const d = typeof input === "string" || typeof input === "number" ? new Date(input) : input;
    if (isNaN(d.getTime())) return String(input);

    const parts = new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: includeSeconds ? "2-digit" : undefined,
      hour12: true,
    }).formatToParts(d);

    const get = (type: string) => parts.find((p) => p.type === type)?.value || "";
    const day = get("day");
    const month = get("month");
    const year = get("year");
    const hour = get("hour");
    const minute = get("minute");
    const second = get("second");
    const dayPeriod = (get("dayPeriod") || "").toUpperCase();

    const timePart = includeSeconds ? `${hour}:${minute}:${second} ${dayPeriod}` : `${hour}:${minute} ${dayPeriod}`;
    return `${day}-${month}-${year}, ${timePart}`.trim();
  } catch {
    return String(input);
  }
}

export function formatIndianDate(input: string | Date | number | null | undefined): string {
  if (!input) return "";
  try {
    const d = typeof input === "string" || typeof input === "number" ? new Date(input) : input;
    if (isNaN(d.getTime())) return String(input);

    const parts = new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }).formatToParts(d);

    const get = (type: string) => parts.find((p) => p.type === type)?.value || "";
    return `${get("day")}-${get("month")}-${get("year")}`;
  } catch {
    return String(input);
  }
}
