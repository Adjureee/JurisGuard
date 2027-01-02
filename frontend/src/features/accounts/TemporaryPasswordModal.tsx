import toast from "react-hot-toast";
import ModalPortal from "../../components/modals/ModalPortal";

/** Shown once. Escape does nothing here, because a closed password cannot be shown again. */
export default function TemporaryPasswordModal({
  name,
  password,
  onClose,
}: {
  name: string;
  password: string;
  onClose: () => void;
}) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(password);
      toast.success("Temporary password copied");
    } catch {
      toast.error("Could not copy. Select the password and copy it yourself.");
    }
  };

  return (
    <ModalPortal>
      <div
        className="jurisguard-modal-overlay bg-black/75 backdrop-blur-sm"
        role="dialog"
        aria-modal="true"
        aria-label="Temporary password"
      >
        <div className="jurisguard-modal-surface w-full max-w-lg overflow-hidden rounded-2xl border border-[#CBD5E1] bg-white shadow-xl">
          <div className="border-b border-[#E5E7EB] bg-[#F8FAFC] px-5 py-4">
            <h3 className="text-base font-bold text-[#2B3642]">Temporary password</h3>
          </div>
          <div className="space-y-4 p-5 text-sm text-[#374151]">
            <p className="break-words">
              Give this to <strong>{name}</strong> in person or by phone. They must choose their own password when
              they sign in.
            </p>
            <code className="block select-all rounded-md border border-[#D1D5DB] bg-[#F9FAFB] px-4 py-3 text-center text-xl font-bold tracking-wider text-[#2B3642]">
              {password}
            </code>
            <p>It is shown only once. If it gets lost, reset the password again.</p>
          </div>
          <div className="flex justify-end gap-2 border-t border-[#E5E7EB] bg-[#F8FAFC] px-5 py-4">
            <button
              type="button"
              onClick={() => void copy()}
              className="rounded-md border border-[#704389] bg-white px-4 py-2 text-sm font-semibold text-[#704389] transition hover:bg-[#704389] hover:text-white"
            >
              Copy
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-md bg-[#704389] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#5F3675]"
            >
              Done
            </button>
          </div>
        </div>
      </div>
    </ModalPortal>
  );
}
