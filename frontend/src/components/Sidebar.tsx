import {
  Archive,
  ArrowRightLeft,
  ChartColumn,
  ClipboardCheck,
  Gavel,
  History,
  LayoutDashboard,
  Scale,
  ShieldCheck,
  Users,
} from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";
import jurisguardLogo from "../logo/jurisguard-logo.svg";

const iconClass = "h-4 w-4";

const navigation = [
  { label: "Dashboard", path: "/dashboard", icon: <LayoutDashboard aria-hidden="true" className={iconClass} /> },
  { label: "Criminal Cases", path: "/cases", icon: <Gavel aria-hidden="true" className={iconClass} /> },
  { label: "Civil Cases", path: "/civil-cases", icon: <Scale aria-hidden="true" className={iconClass} /> },
  { label: "Terminated Cases", path: "/terminated-cases", icon: <Archive aria-hidden="true" className={iconClass} /> },
  { label: "Audit Logs", path: "/audit-logs", icon: <History aria-hidden="true" className={iconClass} /> },
];

interface SidebarProps {
  isOpen?: boolean;
  onClose?: () => void;
}

export default function Sidebar({ isOpen = false, onClose }: SidebarProps) {
  const location = useLocation();
  const { user } = useAuth();

  const primaryNavigation = user?.role === "admin"
    ? [
        navigation[0],
        { label: "Analytics", path: "/analytics", icon: <ChartColumn aria-hidden="true" className={iconClass} /> },
      ]
    : [
        navigation[0],
        { label: "Analytics & Reports", path: "/staff/analytics", icon: <ChartColumn aria-hidden="true" className={iconClass} /> },
      ];
  const manageNavigation = [
    { label: "Clients", path: "/clients", icon: <Users aria-hidden="true" className={iconClass} /> },
    navigation[1],
    navigation[2],
    navigation[3],
    { label: "Case Transfer", path: "/case-transfers", icon: <ArrowRightLeft aria-hidden="true" className={iconClass} /> },
    {
      label: user?.role === "admin" ? "Case Review Center" : "Case Submissions",
      path: user?.role === "admin" ? "/case-review-center" : "/case-submissions",
      icon: <ClipboardCheck aria-hidden="true" className={iconClass} />,
    },
    ...(user?.role === "admin" ? [
      { label: "Verification", path: "/admin/verification", icon: <ShieldCheck aria-hidden="true" className={iconClass} /> },
    ] : []),
  ];
  const recordsNavigation = [navigation[4]];
  const navigationSections = [
    { label: "Overview", items: primaryNavigation },
    { label: "Manage", items: manageNavigation },
    { label: "Records", items: recordsNavigation },
  ].filter((section) => section.items.length > 0);

  const itemClass = (path: string) =>
    location.pathname === path || (path !== "/dashboard" && location.pathname.startsWith(path))
      ? "border border-[#E7D7EE] bg-[#F7F0FA] font-semibold text-[#704389] shadow-[0_4px_20px_rgba(0,0,0,0.04)]"
      : "border border-transparent text-[#4B5563] hover:bg-[#F3F4F6] hover:text-[#111827]";

  return (
    <>
      {isOpen && (
        <button
          type="button"
          aria-label="Close sidebar"
          onClick={onClose}
          className="sidebar-backdrop fixed inset-0 z-30 bg-black/60 md:hidden"
        />
      )}
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-[#E5E7EB] bg-white px-5 py-5 text-[#111827] transition duration-200 md:visible md:translate-x-0 ${
        isOpen ? "visible translate-x-0" : "invisible -translate-x-full"
      }`}>
      <div className="mb-4 flex justify-center">
        <img
          src={jurisguardLogo}
          alt="JurisGuard logo"
          className="h-32 w-auto max-w-full shrink-0 object-contain object-center"
        />
      </div>

      <nav className="flex flex-1 flex-col gap-5 overflow-y-auto">
        {navigationSections.map((section) => (
          <div key={section.label}>
            <p className="mb-2 px-1 text-xs font-semibold uppercase tracking-[0.15em] text-[#6B7280]">
              {section.label}
            </p>
            <div className="space-y-1.5">
              {section.items.map((item) => (
                <Link
                  key={item.path}
                  to={item.path}
                  onClick={onClose}
                  className={`flex h-[40px] items-center gap-2.5 whitespace-nowrap rounded-lg px-3 text-sm font-medium transition duration-150 ${itemClass(item.path)}`}
                >
                  <span className="shrink-0">
                    {item.icon}
                  </span>
                  {item.label}
                </Link>
              ))}
            </div>
          </div>
        ))}
      </nav>
    </aside>
    </>
  );
}

