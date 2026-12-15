/**
 * CSV field escaping for credential downloads.
 *
 * - Wraps fields containing a comma, double quote, newline or carriage return in
 *   double quotes, doubling any embedded double quotes (RFC 4180).
 * - Neutralizes leading formula prefixes (=, +, -, @) by prepending a tab so
 *   spreadsheet software does not interpret the value as a formula (CSV injection).
 */
export function csvEscape(value: string): string {
  const str = String(value ?? "");
  let sanitized = str;
  if (/^[=+\-@]/.test(sanitized)) {
    sanitized = "\t" + sanitized;
  }
  if (sanitized.includes(",") || sanitized.includes('"') || sanitized.includes("\n") || sanitized.includes("\r")) {
    return `"${sanitized.replace(/"/g, '""')}"`;
  }
  return sanitized;
}

export function buildCredentialsCsv(credentials: Array<{ employee_code: string; full_name: string; email: string; password: string; must_change_password: boolean }>): string {
  const header = ["employee_code", "full_name", "email", "password", "must_change_password"].join(",");
  const rows = credentials.map((c) =>
    [c.employee_code, c.full_name, c.email, c.password, String(c.must_change_password)].map(csvEscape).join(",")
  );
  return [header, ...rows].join("\n");
}
