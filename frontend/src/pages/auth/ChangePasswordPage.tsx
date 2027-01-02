import { useState, type FormEvent } from "react";
import toast from "react-hot-toast";
import { Navigate } from "react-router-dom";
import AuthImagePanel from "../../components/auth/AuthImagePanel";
import LoadingState from "../../components/LoadingState";
import { useAuth } from "../../contexts/AuthContext";

const inputClass =
  "mt-1.5 h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-950 outline-none transition-all duration-200 ease-in-out placeholder:text-slate-400 hover:border-slate-400 focus:border-[#704389] focus:ring-4 focus:ring-[#704389]/10";

/** The only screen a temporary password opens. */
export default function ChangePasswordPage() {
  const { token, user, isLoading, changePassword, logout } = useAuth();
  const [temporaryPassword, setTemporaryPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  if (isLoading) return <LoadingState label="Checking session…" className="min-h-screen bg-[#F9FAFB]" />;
  if (!token || !user) return <Navigate to="/login" replace />;
  if (!user.must_change_password) return <Navigate to="/dashboard" replace />;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (newPassword !== confirmPassword) {
      setError("The new passwords do not match.");
      return;
    }
    setError("");
    setIsSubmitting(true);
    try {
      await changePassword(temporaryPassword, newPassword);
      toast.success("Your new password is saved");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to change the password");
      setIsSubmitting(false);
    }
  };

  const inputType = showPassword ? "text" : "password";

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-50 via-white to-slate-100 px-4 py-5">
      <div className="grid w-full max-w-6xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_24px_80px_rgba(15,23,42,0.12)] lg:grid-cols-[0.9fr_1.25fr]">
        <AuthImagePanel
          headline="One step before you continue."
          description="An administrator reset your password. Choose your own so that only you know it."
        />
        <div className="flex min-h-[580px] items-center justify-center px-6 py-8 sm:px-10 lg:px-16">
          <div className="w-full max-w-md">
            <div className="mb-6 text-center">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#704389]">JurisGuard</p>
              <h1 className="mt-3 text-3xl font-bold tracking-tight text-slate-950">Choose a new password</h1>
              <p className="mt-3 break-words text-sm font-medium leading-6 text-slate-600">
                You signed in as {user.email} with a temporary password.
              </p>
            </div>

            <form onSubmit={(event) => void submit(event)} className="space-y-4">
              <label className="block">
                <span className="text-sm font-medium text-[#111827]">Temporary password</span>
                <input
                  type={inputType}
                  className={inputClass}
                  value={temporaryPassword}
                  onChange={(event) => setTemporaryPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                />
              </label>
              <label className="block">
                <span className="text-sm font-medium text-[#111827]">New password</span>
                <input
                  type={inputType}
                  className={inputClass}
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  autoComplete="new-password"
                  aria-describedby="new-password-help"
                  minLength={8}
                  maxLength={128}
                  required
                />
              </label>
              <p id="new-password-help" className="text-xs text-slate-600">At least 8 characters.</p>
              <label className="block">
                <span className="text-sm font-medium text-[#111827]">Confirm new password</span>
                <input
                  type={inputType}
                  className={inputClass}
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  autoComplete="new-password"
                  minLength={8}
                  maxLength={128}
                  required
                />
              </label>
              <label className="flex min-h-6 items-center gap-2 text-sm font-medium text-[#111827]">
                <input
                  type="checkbox"
                  checked={showPassword}
                  onChange={(event) => setShowPassword(event.target.checked)}
                  className="h-4 w-4 rounded border-[#D1D5DB] text-[#704389] focus:ring-[#704389]"
                />
                Show Password
              </label>

              {error && (
                <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-700">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={isSubmitting}
                className="h-11 w-full rounded-lg bg-[#704389] px-4 text-sm font-bold text-white shadow-sm transition-all duration-200 ease-in-out hover:bg-[#5F3675] disabled:cursor-not-allowed disabled:opacity-70"
              >
                {isSubmitting ? "Saving..." : "Save new password"}
              </button>
            </form>

            <p className="mt-6 text-center text-sm font-medium text-[#6B7280]">
              Not you?{" "}
              <button type="button" onClick={logout} className="min-h-6 font-semibold text-[#704389] hover:text-[#5F3675]">
                Return to sign in
              </button>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
