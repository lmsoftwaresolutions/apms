import React, { FormEvent, useEffect, useState } from "react";
import {
  api,
  EmployeeBulkUploadResult,
} from "../../api";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { Download, FileText, RefreshCw, AlertTriangle } from "lucide-react";
import { buildCredentialsCsv } from "../../lib/csv";

export interface BulkUploadEmployeesModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImported?: (result: EmployeeBulkUploadResult) => void | Promise<void>;
}

type UploadMode = "atomic" | "partial";

export function BulkUploadEmployeesModal({
  isOpen,
  onClose,
  onImported,
}: BulkUploadEmployeesModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dryRun, setDryRun] = useState(true);
  const [mode, setMode] = useState<UploadMode>("atomic");
  const [preview, setPreview] = useState<EmployeeBulkUploadResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [imported, setImported] = useState(false);
  const [credentialsCsv, setCredentialsCsv] = useState<string | null>(null);

  const errorRowsList = preview?.errors ?? [];

  useEffect(() => {
    if (!isOpen) {
      setFile(null);
      setDryRun(true);
      setMode("atomic");
      setPreview(null);
      setError("");
      setImported(false);
      setCredentialsCsv(null);
    }
  }, [isOpen]);

  function handleTemplateDownload() {
    void api.downloadEmployeeTemplate().catch((err) => {
      setError(err instanceof Error ? err.message : "Failed to download template");
    });
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const selected = e.target.files?.[0] ?? null;
    if (!selected) return;
    if (!selected.name.toLowerCase().endsWith(".csv") && !selected.name.toLowerCase().endsWith(".xlsx")) {
      setError("Please upload a .csv or .xlsx file");
      setFile(null);
      return;
    }
    setFile(selected);
    setError("");
    setPreview(null);
    setImported(false);
    setCredentialsCsv(null);
    void runPreview(selected);
  }

  async function runPreview(fileToUpload: File, modeToUse: UploadMode = mode) {
    setLoading(true);
    setError("");
    try {
      const result = await api.bulkUploadEmployees(fileToUpload, true, modeToUse);
      setPreview(result);
      if (result.error_count > 0) {
        setError(`${result.error_count} row(s) have validation errors. Fix them before importing.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to preview upload");
    } finally {
      setLoading(false);
    }
  }

  function switchMode(newMode: UploadMode) {
    setMode(newMode);
    if (file) {
      void runPreview(file, newMode);
    }
  }

  async function handleConfirmImport(e?: FormEvent) {
    if (e) e.preventDefault();
    if (!file) return;
    setError("");
    setImporting(true);
    try {
      const result = await api.bulkUploadEmployees(file, false, mode);
      setPreview(result);
      setImported(true);
      if (result.created_credentials.length > 0) {
        setCredentialsCsv(buildCredentialsCsv(result.created_credentials));
      }
      await onImported?.(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import employees");
    } finally {
      setImporting(false);
    }
  }

  function downloadCredentialsCsv() {
    if (!credentialsCsv) return;
    const blob = new Blob([credentialsCsv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "employee_credentials.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  const canPreview = Boolean(file) && !loading && !importing;
  const canImport =
    preview != null &&
    !importing &&
    !imported &&
    preview.valid_count > 0 &&
    (mode === "partial" || preview.error_count === 0);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      title="Bulk Upload Employees"
      description={
        <>
          Upload a <strong>.csv</strong> or <strong>.xlsx</strong> file to enrol multiple employees at once. Download the
          template below for the required column headers. A dry-run preview is run automatically when you select a file.
        </>
      }
      footer={
        <>
          {imported ? (
            <>
              <span style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>
                {preview?.created_count ?? 0} employee(s) imported.
              </span>
              {credentialsCsv ? (
                <Button variant="secondary" size="sm" onClick={downloadCredentialsCsv} disabled={!credentialsCsv}>
                  <Download size={14} style={{ marginRight: "0.4rem" }} />
                  Download Credentials CSV
                </Button>
              ) : null}
              <Button variant="secondary" onClick={onClose} disabled={loading || importing}>
                Close
              </Button>
            </>
          ) : (
            <>
              <span style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>
                {preview ? `${preview.total_rows} row(s) • ${preview.valid_count} valid • ${preview.error_count} errors` : ""}
              </span>
              <Button variant="secondary" onClick={onClose} disabled={loading || importing}>
                Cancel
              </Button>
              {canImport && (
                <Button
                  type="submit"
                  form="bulk-upload-form"
                  variant="primary"
                  loading={importing}
                  onClick={handleConfirmImport}
                >
                  Confirm Import
                </Button>
              )}
            </>
          )}
        </>
      }
    >
      <form id="bulk-upload-form" onSubmit={handleConfirmImport}>
        {error ? (
          <div style={{ marginBottom: "1rem", color: "var(--color-danger-fg)", fontSize: "0.875rem" }}>
            <AlertTriangle size={14} style={{ marginRight: "0.4rem" }} /> {error}
          </div>
        ) : null}

        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", marginBottom: "1rem" }}>
          <Field label="Template" required>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleTemplateDownload}
              disabled={loading}
              style={{ width: "100%", minWidth: "220px", textAlign: "left" }}
            >
              <FileText size={14} style={{ marginRight: "0.4rem" }} />
              Download employee bulk-upload template (.xlsx)
            </Button>
          </Field>

          <Field label="File upload (*.csv, *.xlsx)" required>
            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={handleFileChange}
              disabled={loading || importing}
              style={{
                width: "100%",
                minWidth: "220px",
                padding: "0.5rem",
                border: "1px solid var(--border-default)",
                borderRadius: "0.5rem",
                background: "var(--bg-surface)",
              }}
            />
            {file && (
              <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", marginTop: "0.25rem" }}>
                {file.name} ({Math.round(file.size / 1024)} KB)
              </div>
            )}
          </Field>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", marginBottom: "1rem" }}>
          <Field label="Mode">
            <div style={{ display: "flex", gap: "0.5rem", border: "1px solid var(--border-default)", borderRadius: "0.5rem", background: "var(--bg-surface)", padding: "0.25rem" }}>
              <label style={{ cursor: "pointer", display: "flex", alignItems: "center", gap: "0.3rem", padding: "0.25rem 0.75rem", borderRadius: "0.375rem", background: mode === "atomic" ? "var(--bg-active)" : "transparent" }}>
                <input type="radio" name="bulk-upload-mode" value="atomic" checked={mode === "atomic"} onChange={() => switchMode("atomic")} style={{ width: "16px", height: "16px" }} />
                Atomic (all-or-nothing)
              </label>
              <label style={{ cursor: "pointer", display: "flex", alignItems: "center", gap: "0.3rem", padding: "0.25rem 0.75rem", borderRadius: "0.375rem", background: mode === "partial" ? "var(--bg-active)" : "transparent" }}>
                <input type="radio" name="bulk-upload-mode" value="partial" checked={mode === "partial"} onChange={() => switchMode("partial")} style={{ width: "16px", height: "16px" }} />
                Partial (save valid rows)
              </label>
            </div>
          </Field>
        </div>

        {canPreview && !imported && !preview ? (
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <RefreshCw size={14} style={{ animation: "spin 1s linear infinite" }} />
            <span style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>Running dry-run preview…</span>
          </div>
        ) : null}

        {preview && !imported ? (
          <div
            style={{
              border: "1px solid var(--border-default)",
              borderRadius: "0.5rem",
              background: "var(--bg-surface)",
              marginTop: "1rem",
              display: "flex",
              flexDirection: "column",
              gap: "0.5rem",
            }}
          >
            <div style={{ padding: "0.5rem 1rem", fontWeight: 600, fontSize: "0.875rem", color: "var(--text-primary)" }}>
              Dry-run preview ({preview.mode === "atomic" ? "atomic" : "partial"} mode)
            </div>
            <div style={{ maxHeight: "340px", overflowY: "auto", borderTop: "1px solid var(--border-subtle)" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.8125rem" }}>
                <thead>
                  <tr style={{ textAlign: "left" }}>
                    <th style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)", fontWeight: 600 }}>Row</th>
                    <th style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)", fontWeight: 600 }}>Employee code</th>
                    <th style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)", fontWeight: 600 }}>Name</th>
                    <th style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)", fontWeight: 600 }}>Branch / Dept / Designation</th>
                    <th style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)", fontWeight: 600 }}>Status</th>
                    <th style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)", fontWeight: 600 }}>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.preview_rows.length > 0 ? (
                    preview.preview_rows.map((row) => (
                      <tr key={row.row}>
                        <td style={{ padding: "0.5rem 0.75rem" }}>{row.row}</td>
                        <td style={{ padding: "0.5rem 0.75rem", fontFamily: "monospace" }}>{row.employee_code}</td>
                        <td style={{ padding: "0.5rem 0.75rem" }}>{row.full_name}</td>
                        <td style={{ padding: "0.5rem 0.75rem", color: "var(--text-secondary)" }}>
                          {[row.branch_name, row.department_name, row.designation_name]
                            .filter(Boolean)
                            .join(" / ") || "—"}
                        </td>
                        <td style={{ padding: "0.5rem 0.75rem", fontWeight: 600 }}>
                          {row.status === "VALID" ? (
                            <span style={{ color: "var(--color-success-fg)" }}>Valid</span>
                          ) : (
                            <span style={{ color: "var(--color-danger-fg)" }}>Error</span>
                          )}
                        </td>
                        <td style={{ padding: "0.5rem 0.75rem", color: "var(--text-secondary)" }}>
                          {row.errors.length > 0 ? row.errors.join("; ") : "—"}
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={6} style={{ padding: "0.5rem 0.75rem", color: "var(--text-muted)" }}>
                        No rows parsed.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            {preview.error_count > 0 && (
              <div style={{ padding: "0.5rem 1rem", fontSize: "0.8125rem", color: "var(--color-warning-fg)" }}>
                Fix the rows above (or switch to Partial mode) before confirming import.
              </div>
            )}
          </div>
        ) : null}
      </form>
    </Modal>
  );
}

export default BulkUploadEmployeesModal;
