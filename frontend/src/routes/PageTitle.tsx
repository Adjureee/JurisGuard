import { useEffect } from "react";
import { useLocation } from "react-router-dom";

// Same names as the menu. Never put record details here: tab names stay in browser history.
const PAGE_TITLES: Array<[path: string, title: string]> = [
  ["/login", "Sign in"],
  ["/register", "Create account"],
  ["/change-password", "Choose a new password"],
  ["/dashboard", "Dashboard"],
  ["/analytics", "Analytics"],
  ["/staff/analytics", "Analytics & Reports"],
  ["/criminal-cases/form-view", "Criminal Case Form"],
  ["/civil-cases/form-view", "Civil Case Form"],
  ["/clients", "Clients"],
  ["/cases", "Criminal Cases"],
  ["/criminal-cases", "Criminal Cases"],
  ["/civil-cases", "Civil Cases"],
  ["/terminated-cases", "Terminated Cases"],
  ["/case-submissions", "Case Submissions"],
  ["/case-review-center", "Case Review Center"],
  ["/case-transfers", "Case Transfer"],
  ["/admin/verification", "Verification"],
  ["/admin/users", "Applicant Details"],
  ["/profile", "Profile"],
  ["/settings", "Settings"],
  ["/audit-logs", "Audit Logs"],
];

export default function PageTitle() {
  const { pathname } = useLocation();
  useEffect(() => {
    const title = PAGE_TITLES.find(([path]) => pathname === path || pathname.startsWith(`${path}/`))?.[1];
    document.title = title ? `${title} · JurisGuard` : "JurisGuard";
  }, [pathname]);
  return null;
}
