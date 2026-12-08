import { FlaskConical } from "lucide-react";

export default function TopBar({ title, subtitle }) {
  return (
    <header className="topbar">
      <div>
        <h1 className="topbar-title">{title}</h1>
        {subtitle && <p className="topbar-subtitle">{subtitle}</p>}
      </div>
      <div className="simulation-pill" title="All data and predictions are simulated">
        <FlaskConical size={14} aria-hidden="true" />
        <span>SIMULATED DATA — NOT FOR CLINICAL USE</span>
      </div>
    </header>
  );
}
