import { createPortal } from "react-dom";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, Check, X } from "lucide-react";

export interface FilterMultiDropdownProps {
  label: string;
  items: { id: string; label: string }[];
  selectedIds: Set<string>;
  onChange: (next: Set<string>) => void;
  style?: React.CSSProperties;
}

export function FilterMultiDropdown({
  label,
  items,
  selectedIds,
  onChange,
  style,
}: FilterMultiDropdownProps) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  const toggle = useCallback(() => setOpen((o) => !o), []);

  useEffect(() => {
    if (!open) return;
    function handleClickOutside(e: MouseEvent) {
      if (
        anchorRef.current &&
        !anchorRef.current.contains(e.target as Node) &&
        popoverRef.current &&
        !popoverRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  const toggleItem = (id: string) => {
    const next = new Set(selectedIds);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    onChange(next);
  };

  const handleSelectAll = () => {
    if (items.length > 0 && items.every((i) => selectedIds.has(i.id))) {
      onChange(new Set());
    } else {
      onChange(new Set(items.map((i) => i.id)));
    }
  };

  const handleClear = () => onChange(new Set());

  const allSelected =
    items.length > 0 && items.every((i) => selectedIds.has(i.id));
  const buttonLabel =
    selectedIds.size === 0 ? `All (${items.length})` : `${selectedIds.size} selected`;

  return (
    <div className="field" style={style}>
      <label className="field-label">{label}</label>
      <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem" }}>
        <button
          ref={anchorRef}
          type="button"
          onClick={toggle}
          className={`btn btn-sm ${selectedIds.size > 0 ? "btn-primary" : "btn-secondary"}`}
          style={{
            width: "100%",
            justifyContent: "space-between",
            padding: "0.5rem 0.75rem",
            fontSize: "0.875rem",
            gap: "0.5rem",
            borderColor:
              selectedIds.size > 0 ? "var(--color-primary-border)" : undefined,
          }}
        >
          <span>{buttonLabel}</span>
          <ChevronDown size={14} />
        </button>
        {open &&
          createPortal(
            <div
              ref={popoverRef}
              style={{
                position: "fixed",
                top: anchorRef.current
                  ? anchorRef.current.getBoundingClientRect().bottom + 6
                  : 0,
                left: anchorRef.current
                  ? anchorRef.current.getBoundingClientRect().left
                  : 0,
                minWidth: Math.max(220, anchorRef.current
                  ? anchorRef.current.getBoundingClientRect().width
                  : 220),
                maxHeight: "340px",
                overflowY: "auto",
                border: "1px solid var(--border-default)",
                borderRadius: "0.5rem",
                background: "var(--bg-surface)",
                boxShadow: "0 10px 25px -5px rgba(0, 0, 0, 0.1)",
                padding: "0.5rem",
                display: "flex",
                flexDirection: "column",
                gap: "0.5rem",
                zIndex: 9999,
              }}
            >
              <div
                style={{
                  display: "flex",
                  gap: "0.4rem",
                  fontSize: "0.8rem",
                  paddingBottom: "0.25rem",
                  borderBottom: "1px solid var(--border-default)",
                  marginBottom: "0.25rem",
                }}
              >
                <button
                  type="button"
                  onClick={handleSelectAll}
                  className="btn btn-ghost btn-sm"
                  disabled={items.length === 0 || allSelected}
                >
                  {allSelected ? "Clear All" : "Select All"}
                </button>
                <button
                  type="button"
                  onClick={handleClear}
                  className="btn btn-ghost btn-sm"
                  disabled={selectedIds.size === 0}
                >
                  <X size={14} style={{ marginRight: "0.3rem" }} /> Clear
                </button>
              </div>
              <div
                style={{
                  display: "grid",
                  gap: "0.2rem",
                  maxHeight: "240px",
                  overflowY: "auto",
                }}
              >
                {items.length === 0 ? (
                  <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                    No items available.
                  </div>
                ) : (
                  items.map((item) => {
                    const checked = selectedIds.has(item.id);
                    return (
                      <label
                        key={item.id}
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: "0.5rem",
                          padding: "0.35rem 0.5rem",
                          borderRadius: "0.4rem",
                          cursor: "pointer",
                          background: checked ? "var(--bg-active)" : "transparent",
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleItem(item.id)}
                          style={{ width: "16px", height: "16px", flexShrink: 0 }}
                        />
                        <span style={{ flex: 1, fontSize: "0.875rem" }}>
                          {item.label}
                        </span>
                        {checked ? (
                          <Check size={14} style={{ color: "var(--color-primary)" }} />
                        ) : null}
                      </label>
                    );
                  })
                )}
              </div>
            </div>,
            document.body,
          )}
      </div>
    </div>
  );
}
