import { useEffect, useState } from "react";
import toast from "react-hot-toast";
import { Link } from "react-router-dom";
import { useConfirmation } from "../../components/ConfirmationProvider";
import { useAuth } from "../../contexts/AuthContext";
import { getApplicant, resetUserPassword, updateApplicantApproval } from "../../services/adminService";
import type { AdminUserDetails, AdminUserListItem } from "../../types/auth";
import TemporaryPasswordModal from "./TemporaryPasswordModal";

const outlineButton =
  "inline-flex min-h-10 items-center rounded-md border border-[#704389] bg-white px-4 py-2 text-sm font-semibold text-[#704389] transition hover:bg-[#704389] hover:text-white disabled:cursor-not-allowed disabled:opacity-50";

function caseCount(count: number) {
  return `${count} open ${count === 1 ? "case" : "cases"}`;
}

export default function AccountAccess({
  account,
  onChanged,
}: {
  account: AdminUserListItem;
  onChanged: (updated: AdminUserDetails) => void;
}) {
  const { user: currentUser } = useAuth();
  const confirm = useConfirmation();
  const [openCases, setOpenCases] = useState<number | null>(null);
  const [temporaryPassword, setTemporaryPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const name = account.full_name || account.email;
  const suspended = account.approval_status === "suspended";
  const applies = suspended || account.approval_status === "approved";

  useEffect(() => {
    if (!applies) return;
    let cancelled = false;
    getApplicant(account.user_id)
      .then((details) => { if (!cancelled) setOpenCases(details.open_case_count); })
      .catch((error) => {
        if (!cancelled) toast.error(error instanceof Error ? error.message : "Unable to count the open cases");
      });
    return () => { cancelled = true; };
  }, [account.user_id, applies]);

  if (!applies) return null;

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to update this account");
    } finally {
      setBusy(false);
    }
  };

  const resetPassword = async () => {
    if (!await confirm({
      title: "Reset password?",
      message: `${name} will be signed out and the current password will stop working. Make sure the request really came from this person. You will get a temporary password to hand over.`,
      confirmLabel: "Reset password",
      tone: "primary",
    })) return;
    await run(async () => setTemporaryPassword(await resetUserPassword(account.user_id)));
  };

  const changeAccess = async (suspend: boolean) => {
    const held = openCases ? ` They hold ${caseCount(openCases)}. You can move them to another attorney next.` : "";
    if (!await confirm(suspend ? {
      title: "Suspend account?",
      message: `${name} will be signed out at once and cannot sign in until you restore the account.${held}`,
      confirmLabel: "Suspend account",
    } : {
      title: "Restore account?",
      message: `${name} will be able to sign in again with the same password.`,
      confirmLabel: "Restore account",
      tone: "primary",
    })) return;
    await run(async () => {
      const updated = await updateApplicantApproval(account.user_id, suspend ? "suspended" : "approved");
      setOpenCases(updated.open_case_count);
      onChanged(updated);
      toast.success(suspend ? "Account suspended" : "Account restored");
    });
  };

  return (
    <section className="rounded-xl border border-[#E5E7EB] p-4">
      <h3 className="text-sm font-semibold text-[#2B3642]">Account access</h3>
      {account.user_id === currentUser?.user_id ? (
        <p className="mt-2 text-sm text-[#4B5563]">
          This is your own account. Another administrator must reset its password or suspend it.
        </p>
      ) : (
        <>
          <p className="mt-2 text-sm text-[#4B5563]">
            {suspended ? "This person cannot sign in." : "This person can sign in."}
            {openCases !== null && ` Open cases: ${openCases}.`}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {suspended ? (
              <>
                {account.role !== "admin" && Boolean(openCases) && (
                  <Link
                    to={`/case-transfers?from=${account.user_id}`}
                    className="inline-flex min-h-10 items-center rounded-md bg-[#704389] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#5F3675]"
                  >
                    Move {caseCount(openCases ?? 0)}
                  </Link>
                )}
                <button type="button" disabled={busy} onClick={() => void changeAccess(false)} className={outlineButton}>
                  Restore account
                </button>
              </>
            ) : (
              <>
                <button type="button" disabled={busy} onClick={() => void resetPassword()} className={outlineButton}>
                  Reset password
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void changeAccess(true)}
                  className="inline-flex min-h-10 items-center rounded-md border border-[#DC2626] bg-white px-4 py-2 text-sm font-semibold text-[#B91C1C] transition hover:bg-[#DC2626] hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Suspend account
                </button>
              </>
            )}
          </div>
        </>
      )}
      {temporaryPassword && (
        <TemporaryPasswordModal name={name} password={temporaryPassword} onClose={() => setTemporaryPassword("")} />
      )}
    </section>
  );
}
