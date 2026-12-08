import {
  Activity,
  ArrowLeftRight,
  Brain,
  Clock,
  Database,
  LayoutDashboard,
  PackagePlus,
  TrendingDown,
} from "lucide-react";
import { NavLink } from "react-router-dom";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, stage: "Ready" },
  { to: "/stockout", label: "Stockout ML", icon: TrendingDown, stage: "Ready" },
  { to: "/expiry", label: "Expiry Risk", icon: Clock, stage: "Ready" },
  { to: "/redistribution", label: "Decision Center", icon: ArrowLeftRight, stage: "Ready" },
  { to: "/procurement", label: "Procurement", icon: PackagePlus, stage: "Ready" },
  { to: "/decision-ai", label: "AI Copilot", icon: Brain, stage: "Ready" },
  { to: "/inventory", label: "Simulated Data", icon: Database, stage: "Ready" },
];

export default function Sidebar() {
  return (
    <aside className="sidebar" aria-label="Sidebar">
      <div className="sidebar-brand">
        <div className="sidebar-brand-icon">
          <Activity size={20} aria-hidden="true" />
        </div>
        <div>
          <p className="sidebar-brand-title">MediStock AI</p>
          <p className="sidebar-brand-subtitle">Last-Mile Supply Intelligence</p>
        </div>
      </div>

      <nav className="sidebar-nav" aria-label="Primary Navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon, stage }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            className={({ isActive }) =>
              `nav-link ${isActive ? "active" : ""}`
            }
          >
            <span className="nav-link-left">
              <Icon size={16} aria-hidden="true" />
              <span>{label}</span>
            </span>
            <span className="nav-stage-tag">{stage}</span>
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
