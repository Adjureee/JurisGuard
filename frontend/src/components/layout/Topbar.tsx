import { useConfirmation } from "../ConfirmationProvider";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import toast from "react-hot-toast";
import { useAuth } from "../../contexts/AuthContext";
import { useAuditLogStore } from "../../features/auditLogs/auditLogStore";
import ProtectedProfileImage from "../ProtectedProfileImage";
import OfficeMessagesButton from "./OfficeMessagesButton";
import {
  useNotificationStore,
  type NotificationType,
} from "../../features/notifications/notificationStore";
import { listApplicants } from "../../services/adminService";
import { listCaseSubmissions } from "../../services/caseSubmissionService";
import {
  clearReadNotifications,
  deleteReadNotification,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../../services/notificationService";

interface TopbarProps {
  onToggleSidebar: () => void;
}

function MenuIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" className="h-5 w-5">
      <path fill="currentColor" d="M3 5h14v2H3V5Zm0 4h14v2H3V9Zm0 4h14v2H3v-2Z" />
    </svg>
  );
}

function BellIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" className="h-5 w-5">
      <path fill="currentColor" d="M10 2a5 5 0 0 0-5 5v2.4L3.5 12v1h13v-1L15 9.4V7a5 5 0 0 0-5-5Zm-2 12a2 2 0 0 0 4 0H8Z" />
    </svg>
  );
}

function ChevronIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" className="h-4 w-4">
      <path fill="currentColor" d="m5.5 7.5 4.5 4.5 4.5-4.5-1.4-1.4-3.1 3.1-3.1-3.1-1.4 1.4Z" />
    </svg>
  );
}

function notificationSymbol(type: NotificationType) {
  if (type === "new_registration" || type === "rejection_notice") return "!";
  if (type === "case_created" || type === "client_created" || type === "workflow") return "i";
  return "OK";
}

function initials(name?: string, email?: string) {
  const source = (name || email || "User").trim();
  return source
    .split(/[ @.]+/)
    .filter(Boolean)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

function relativeTime(value: string) {
  const diff = Date.now() - new Date(value).getTime();
  const minutes = Math.max(0, Math.floor(diff / 60000));
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min${minutes === 1 ? "" : "s"} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hr${hours === 1 ? "" : "s"} ago`;
  const days = Math.floor(hours / 24);
  return `${days} day${days === 1 ? "" : "s"} ago`;
}

export default function Topbar({ onToggleSidebar }: TopbarProps) {
  const confirm = useConfirmation();
  const navigate = useNavigate();
  const { user, signOut } = useAuth();
  const addLog = useAuditLogStore((state) => state.addLog);
  const notifications = useNotificationStore((state) => state.notifications);
  const setNotificationUserScope = useNotificationStore((state) => state.setUserScope);
  const addNotification = useNotificationStore((state) => state.addNotification);
  const markRead = useNotificationStore((state) => state.markRead);
  const markAllRead = useNotificationStore((state) => state.markAllRead);
  const removeNotification = useNotificationStore((state) => state.removeNotification);
  const clearNotifications = useNotificationStore((state) => state.clearNotifications);
  const replaceServerNotifications = useNotificationStore((state) => state.replaceServerNotifications);
  const [profileOpen, setProfileOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [showAllNotifications, setShowAllNotifications] = useState(false);
  const profileRef = useRef<HTMLDivElement>(null);
  const notificationRef = useRef<HTMLDivElement>(null);
  const closeTopbarPopovers = useCallback(() => {
    setProfileOpen(false);
    setNotificationsOpen(false);
  }, []);

  useEffect(() => {
    setNotificationUserScope(user ? `${user.user_id}:${user.created_at}` : null);
  }, [setNotificationUserScope, user]);

  const visibleNotifications = useMemo(() => {
    if (!user) return [];
    if (user.role === "admin") {
      return notifications.filter(
        (notification) =>
          notification.target_role === "admin" ||
          notification.user_id === user.user_id ||
          (!notification.target_role && notification.user_id === null)
      );
    }
    return notifications.filter((notification) => notification.user_id === user.user_id);
  }, [notifications, user]);
  const unreadCount = visibleNotifications.filter((notification) => !notification.isRead).length;
  const recentNotifications = showAllNotifications ? visibleNotifications : visibleNotifications.slice(0, 6);
  const visibleNotificationIds = visibleNotifications.map((notification) => notification.id);

  useEffect(() => {
    function handleClick(event: MouseEvent) {
      const target = event.target as Node;
      if (profileRef.current && !profileRef.current.contains(target)) {
        setProfileOpen(false);
      }
      if (notificationRef.current && !notificationRef.current.contains(target)) {
        setNotificationsOpen(false);
      }
    }

    function handleEscape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      // Return focus to the button that opened the panel being closed.
      for (const panel of [profileRef.current, notificationRef.current]) {
        if (panel?.contains(document.activeElement)) panel.querySelector("button")?.focus();
      }
      setProfileOpen(false);
      setNotificationsOpen(false);
    }

    document.addEventListener("mousedown", handleClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  useEffect(() => {
    if (user?.role !== "admin") return;
    let cancelled = false;

    async function syncPendingRegistrations() {
      try {
        const pendingUsers = await listApplicants("pending");
        if (cancelled) return;
        pendingUsers.forEach((pendingUser) => {
          addNotification({
            type: "new_registration",
            targetRole: "admin",
            title: "New Registration",
            message: `New registration pending approval: ${pendingUser.full_name || pendingUser.email}`,
            redirectTo: "/admin/verification",
            entityType: "user_registration",
            entityId: String(pendingUser.user_id),
          });
        });
      } catch {
        // Registration notifications are opportunistic; page rendering should not depend on them.
      }
    }

    void syncPendingRegistrations();
    const interval = window.setInterval(syncPendingRegistrations, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [addNotification, user]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    const currentUser = user;

    async function syncSubmissionNotifications() {
      try {
        const submissions = await listCaseSubmissions();
        if (cancelled) return;
        submissions.forEach((submission) => {
          if (currentUser.role === "admin" && (submission.status === "Submitted" || submission.status === "Resubmitted")) {
            addNotification({
              type: "workflow",
              targetRole: "admin",
              title: submission.version > 1 ? "Submission Resubmitted" : "New Submission Received",
              message: `${submission.staff_name} submitted ${submission.title}`,
              redirectTo: "/case-review-center",
              entityType: "case_submission",
              entityId: `${submission.submission_id}-${submission.status}-v${submission.version}`,
            });
          }
          if (currentUser.role === "staff" && submission.status === "Correction Required") {
            addNotification({
              type: "workflow",
              userId: currentUser.user_id,
              title: "Submission Requires Correction",
              message: `${submission.title} needs correction.`,
              redirectTo: "/case-submissions",
              entityType: "case_submission",
              entityId: `${submission.submission_id}-${submission.status}`,
            });
          }
          if (currentUser.role === "staff" && submission.status === "Approved") {
            addNotification({
              type: "workflow",
              userId: currentUser.user_id,
              title: "Submission Approved",
              message: `${submission.title} has been approved.`,
              redirectTo: "/case-submissions",
              entityType: "case_submission",
              entityId: `${submission.submission_id}-${submission.status}`,
            });
          }
        });
      } catch {
        // Workflow notifications should not block the shell.
      }
    }

    void syncSubmissionNotifications();
    const interval = window.setInterval(syncSubmissionNotifications, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [addNotification, user]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;

    async function syncNotifications() {
      try {
        const rows = await listNotifications();
        if (!cancelled) replaceServerNotifications(rows);
      } catch {
        // Persisted notifications are opportunistic; shell rendering remains available offline.
      }
    }

    void syncNotifications();
    const interval = window.setInterval(syncNotifications, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [replaceServerNotifications, user]);

  const handleLogout = async () => {
    if (!await confirm({ title: "Sign out?", message: "You will need to sign in again to access JurisGuard. Save any unfinished work before continuing.", confirmLabel: "Sign out" })) return;
    addLog({
      userId: user?.user_id,
      user: user?.full_name || user?.email,
      action: "Logout",
      module: "Authentication",
      description: `${user?.full_name || user?.email || "User"} signed out`,
      entityType: "user",
      entityId: user ? String(user.user_id) : undefined,
    });
    try {
      await signOut();
      navigate("/login", { replace: true });
    } catch {
      // Do not claim logout succeeded while the server still accepts this token.
      toast.error("Sign out failed. Check the connection and retry.");
    }
  };

  const handleNotificationClick = (id: string, redirectTo: string) => {
    if (id.startsWith("server-")) {
      const notificationId = Number(id.slice("server-".length));
      void markNotificationRead(notificationId)
        .then(() => markRead(id))
        .catch(() => toast.error("Unable to mark notification as read."));
    } else {
      markRead(id);
    }
    setNotificationsOpen(false);
    navigate(redirectTo);
  };

  const handleMarkRead = (id: string) => {
    if (id.startsWith("server-")) {
      const notificationId = Number(id.slice("server-".length));
      void markNotificationRead(notificationId)
        .then(() => markRead(id))
        .catch(() => toast.error("Unable to mark notification as read."));
      return;
    }
    markRead(id);
  };

  const handleMarkAllRead = () => {
    const serverIds = visibleNotifications
      .filter((notification) => notification.isServerPersisted)
      .map((notification) => notification.id);
    if (!serverIds.length) {
      markAllRead(visibleNotificationIds);
      return;
    }
    void markAllNotificationsRead()
      .then(() => markAllRead(visibleNotificationIds))
      .catch(() => toast.error("Unable to mark notifications as read."));
  };

  const handleClearNotifications = () => {
    const serverIds = visibleNotifications
      .filter((notification) => notification.isServerPersisted && notification.isRead)
      .map((notification) => notification.id);
    if (!serverIds.length) {
      clearNotifications(visibleNotificationIds);
      return;
    }
    void clearReadNotifications()
      .then(() => clearNotifications(visibleNotificationIds))
      .catch(() => toast.error("Unable to clear notifications."));
  };

  const handleRemoveNotification = (id: string) => {
    if (id.startsWith("server-")) {
      const notificationId = Number(id.slice("server-".length));
      void deleteReadNotification(notificationId)
        .then(() => removeNotification(id))
        .catch(() => toast.error("Unable to remove notification."));
      return;
    }
    removeNotification(id);
  };

  return (
    <header className="sticky top-0 z-50 shrink-0 overflow-visible border-b border-[#E5E7EB] bg-white/95 px-4 py-3 backdrop-blur sm:px-6 lg:px-[30px]">
      <div className="flex items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onToggleSidebar}
            className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-[#E5E7EB] bg-white text-[#2B3642] transition duration-200 hover:-translate-y-px hover:bg-[#F8FAFC] md:hidden"
            aria-label="Toggle sidebar"
          >
            <MenuIcon />
          </button>
          <div className="min-w-0">
            <p className="truncate text-lg font-bold text-[#2B3642]">JurisGuard</p>
            <p className="truncate text-xs font-semibold uppercase tracking-[0.15em] text-[#704389]">
              PAO Panabo
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div ref={notificationRef} className="relative">
            <button
              type="button"
              onClick={() => {
                setNotificationsOpen((current) => !current);
                setProfileOpen(false);
              }}
              className={`relative inline-flex h-10 w-10 items-center justify-center rounded-md border transition duration-200 hover:-translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#704389] focus-visible:ring-offset-2 active:bg-[#704389] active:text-white ${
                notificationsOpen
                  ? "border-[#704389] bg-[#704389] text-white hover:bg-[#604477]"
                  : "border-[#E5E7EB] bg-white text-[#2B3642] hover:bg-[#F8FAFC]"
              }`}
              aria-label="Open notifications"
              aria-expanded={notificationsOpen}
            >
              <BellIcon />
              {unreadCount > 0 && (
                <span className="absolute -right-1 -top-1 min-w-5 rounded-full bg-[#DC2626] px-1.5 py-0.5 text-[10px] font-bold text-white">
                  {unreadCount}
                </span>
              )}
            </button>

            {notificationsOpen && (
              <div className="topbar-popover absolute right-0 z-[9999] mt-2 w-80 rounded-xl border border-[#E5E7EB] bg-white shadow-xl">
                <div className="border-b border-[#E5E7EB] bg-white px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-bold text-[#2B3642]">Notifications</p>
                    {visibleNotifications.length > 0 && (
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={handleMarkAllRead}
                          className="text-xs font-semibold text-[#704389] hover:text-[#704389]"
                        >
                          Mark all read
                        </button>
                        <button
                          type="button"
                          onClick={handleClearNotifications}
                          className="text-xs font-semibold text-[#DC2626] hover:text-[#B91C1C]"
                        >
                          Clear all
                        </button>
                      </div>
                    )}
                  </div>
                </div>
                <div className="max-h-80 divide-y divide-[#E5E7EB] overflow-y-auto">
                  {recentNotifications.length === 0 ? (
                    <div className="px-4 py-6 text-sm text-[#4B5563]">No notifications yet.</div>
                  ) : (
                    recentNotifications.map((notification) => (
                      <div
                        key={notification.id}
                        className={`flex gap-3 px-4 py-3 transition ${
                          notification.isRead ? "bg-white text-[#4B5563]" : "bg-[#F7F0FA] text-[#2B3642]"
                        }`}
                      >
                        <span
                          className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                            notification.isRead
                              ? "bg-[#F8FAFC] text-[#6B7280]"
                              : "bg-[#704389]/10 text-[#704389]"
                          }`}
                        >
                          {notificationSymbol(notification.type)}
                        </span>
                        <div className="min-w-0 flex-1">
                          <button
                            type="button"
                            onClick={() => handleNotificationClick(notification.id, notification.redirectTo)}
                            className="block w-full text-left"
                          >
                            <span className="flex items-start gap-2">
                              {!notification.isRead && (
                                <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-[#704389]" />
                              )}
                              <span className="min-w-0">
                                <span
                                  className={`block text-sm ${
                                    notification.isRead
                                      ? "font-medium text-[#4B5563]"
                                      : "font-bold text-[#2B3642]"
                                  }`}
                                >
                                  {notification.title}
                                </span>
                                <span className="mt-1 block text-sm text-[#4B5563]">
                                  {notification.message}
                                </span>
                              </span>
                            </span>
                          </button>
                          <p className="mt-1 text-xs text-[#6B7280]">
                            {relativeTime(notification.createdAt)}
                          </p>
                          <div className="mt-2 flex flex-wrap gap-2">
                            {!notification.isRead && (
                              <button
                                type="button"
                                onClick={() => handleMarkRead(notification.id)}
                                className="text-xs font-semibold text-[#704389] hover:text-[#704389]"
                              >
                                Mark as Read
                              </button>
                            )}
                            {notification.isRead && (
                              <button
                                type="button"
                                onClick={async () => {
                                  if (await confirm({ title: "Remove notification?", message: "This notification will be removed from your list.", confirmLabel: "Remove" })) handleRemoveNotification(notification.id);
                                }}
                                className="text-xs font-semibold text-[#DC2626] hover:text-[#B91C1C]"
                              >
                                Remove
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
                {visibleNotifications.length > 6 && <button
                  type="button"
                  onClick={() => setShowAllNotifications((current) => !current)}
                  aria-expanded={showAllNotifications}
                  className="w-full border-t border-[#E5E7EB] bg-white px-4 py-3 text-center text-sm font-semibold text-[#704389] transition duration-200 hover:bg-[#F8FAFC]"
                >
                  {showAllNotifications ? "Show recent only" : `View all notifications (${visibleNotifications.length})`}
                </button>}
              </div>
            )}
          </div>

          <OfficeMessagesButton onLaunch={closeTopbarPopovers} />

          <div ref={profileRef} className="relative">
            <button
              type="button"
              onClick={() => {
                setProfileOpen((current) => !current);
                setNotificationsOpen(false);
              }}
              aria-expanded={profileOpen}
              className="inline-flex h-10 items-center gap-2 rounded-md border border-[#E5E7EB] bg-white px-2 text-[#2B3642] transition duration-200 hover:-translate-y-px hover:bg-[#F8FAFC] sm:px-3"
            >
              <span className="flex h-8 w-8 items-center justify-center overflow-hidden rounded-full bg-[#704389] text-xs font-semibold text-white">
                <ProtectedProfileImage path={user?.profile_image_path} className="h-full w-full object-cover" fallback={initials(user?.full_name, user?.email)} />
              </span>
              <span className="hidden max-w-40 truncate text-sm font-semibold sm:inline">
                {user?.full_name || user?.email || "User"}
              </span>
              <ChevronIcon />
            </button>

            {profileOpen && (
              <div className="topbar-popover absolute right-0 z-[9999] mt-2 w-56 overflow-hidden rounded-xl border border-[#E5E7EB] bg-white py-2 shadow-xl">
                <Link
                  to="/profile"
                  onClick={() => setProfileOpen(false)}
                  className="block px-4 py-2.5 text-sm font-medium text-[#2B3642] transition duration-200 hover:bg-[#F8FAFC] hover:text-[#2B3642]"
                >
                  Profile
                </Link>
                <Link
                  to="/settings"
                  onClick={() => setProfileOpen(false)}
                  className="block px-4 py-2.5 text-sm font-medium text-[#2B3642] transition duration-200 hover:bg-[#F8FAFC] hover:text-[#2B3642]"
                >
                  Settings
                </Link>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="mt-2 block w-full border-t border-[#E5E7EB] px-4 py-2.5 text-left text-sm font-semibold text-rose-700 transition duration-200 hover:bg-rose-50"
                >
                  Logout
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}

