import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { listCaseHistory, type CaseHistoryEntry } from "../../../services/recordService";
import type { CriminalCaseRecord } from "../../../types";

function formatMoment(value: string | null) {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "Date not recorded";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

/** Loads only when opened, and again when the case itself changes. */
export function CaseHistorySection({ record }: { record: CriminalCaseRecord }) {
  const [open, setOpen] = useState(false);
  const [entries, setEntries] = useState<CaseHistoryEntry[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const panelId = `case-history-${record.case_id}`;

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    listCaseHistory(record.case_id)
      .then((rows) => {
        if (cancelled) return;
        setEntries(rows);
        setFailed(false);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [open, record, attempt]);

  return (
    <section className="rounded-xl border border-[#E5E7EB] bg-white">
      <h4>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((current) => !current)}
          className="flex w-full items-center justify-between gap-3 rounded-xl p-4 text-left text-base font-semibold text-[#111827] hover:bg-[#F9FAFB] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#704389]"
        >
          Case history
          <ChevronDown
            aria-hidden="true"
            className={`h-4 w-4 shrink-0 text-[#704389] transition-transform ${open ? "rotate-180" : ""}`}
          />
        </button>
      </h4>
      {open && (
        <div id={panelId} className="border-t border-[#E5E7EB] p-4">
          {failed ? (
            <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-[#B91C1C]">
              <span>The case history could not be loaded.</span>
              <button
                type="button"
                onClick={() => setAttempt((current) => current + 1)}
                className="rounded-md border border-[#704389] bg-white px-3 py-1.5 text-xs font-semibold text-[#704389] hover:bg-[#F7F0FA]"
              >
                Try again
              </button>
            </div>
          ) : entries === null ? (
            <p role="status" className="text-sm text-[#4B5563]">
              Loading case history...
            </p>
          ) : entries.length === 0 ? (
            <p className="text-sm text-[#4B5563]">No history was recorded for this case.</p>
          ) : (
            <ol className="space-y-3">
              {entries.map((entry) => (
                <li key={entry.history_id} className="border-l-2 border-[#D8C7E2] pl-3">
                  <p className="text-xs font-medium text-[#4B5563]">
                    {formatMoment(entry.created_at)} · {entry.updated_by || "User not recorded"}
                  </p>
                  <p className="mt-0.5 break-words text-sm font-semibold text-[#111827]">
                    {entry.action_taken}
                  </p>
                  {entry.previous_status && entry.previous_status !== entry.new_status && (
                    <p className="text-sm text-[#374151]">
                      Status: {entry.previous_status} to {entry.new_status}
                    </p>
                  )}
                  {entry.remarks && (
                    <p className="whitespace-pre-line break-words text-sm text-[#374151]">
                      {entry.remarks}
                    </p>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
