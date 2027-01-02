import { useState, type FormEvent } from "react";
import toast from "react-hot-toast";
import ModalPortal from "../../../components/modals/ModalPortal";
import { useGuardedClose } from "../../../components/modals/useGuardedClose";
import { reopenCaseRecord } from "../../../services/recordService";
import type { CriminalCaseRecord } from "../../../types";

export function ReopenCaseModal({
  record,
  onClose,
  onReopened,
}: {
  record: CriminalCaseRecord;
  onClose: () => void;
  onReopened: (record: CriminalCaseRecord) => void;
}) {
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const close = useGuardedClose(reason, onClose);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!reason.trim()) {
      toast.error("Enter the reason for reopening this case");
      return;
    }
    setSaving(true);
    try {
      const reopened = await reopenCaseRecord(record.case_id, reason);
      toast.success("Case reopened");
      onReopened(reopened);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to reopen case");
      setSaving(false);
    }
  };

  return (
    <ModalPortal onEscape={() => void close()}>
      <div
        className="jurisguard-modal-overlay bg-black/75 backdrop-blur-sm"
        role="dialog"
        aria-modal="true"
        aria-label="Reopen Case"
      >
        <form
          onSubmit={(event) => void submit(event)}
          className="jurisguard-modal-surface w-full max-w-lg overflow-hidden rounded-2xl border border-[#CBD5E1] bg-white shadow-xl"
        >
          <div className="border-b border-[#E5E7EB] bg-[#F8FAFC] px-5 py-4">
            <h3 className="text-base font-bold text-[#2B3642]">Reopen Case</h3>
          </div>
          <div className="space-y-4 p-5">
            <p className="break-words text-sm text-[#374151]">
              <strong>{record.cases.title_of_case}</strong> will become Pending again. The closing
              details move to the case history.
            </p>
            <label className="block">
              <span className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                Reason for reopening
              </span>
              <textarea
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                rows={3}
                maxLength={1000}
                className="mt-1 w-full rounded-md border border-[#D1D5DB] bg-white px-3 py-2 text-sm text-[#2B3642] outline-none transition focus:border-[#704389] focus:ring-2 focus:ring-[#704389]/20"
              />
            </label>
          </div>
          <div className="flex justify-end gap-2 border-t border-[#E5E7EB] bg-[#F8FAFC] px-5 py-4">
            <button
              type="button"
              onClick={() => void close()}
              className="rounded-md border border-[#E5E7EB] bg-white px-4 py-2 text-sm font-medium text-[#4B5563] hover:bg-[#F8FAFC]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-md bg-[#704389] px-4 py-2 text-sm font-semibold text-white hover:bg-[#5F3675] disabled:opacity-60"
            >
              {saving ? "Reopening..." : "Reopen case"}
            </button>
          </div>
        </form>
      </div>
    </ModalPortal>
  );
}
