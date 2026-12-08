import { FlaskConical } from "lucide-react";

export default function TopBar({ title, subtitle }) {
  return (
    <header className="topbar">
      <div>
        <h2 className="topbar-title">{title}</h2>
        {subtitle && <p className="topbar-subtitle">{subtitle}</p>}
      </div>
      <div className="simulation-pill" title="All data and predictions are simulated">
        <FlaskConical size={14} />
        <span>SIMULATED DATA — NOT FOR CLINICAL USE</span>
      </div>
    </header>
  );
}
