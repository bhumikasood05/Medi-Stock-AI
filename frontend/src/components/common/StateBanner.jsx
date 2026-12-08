import { AlertTriangle, Info, XCircle } from "lucide-react";

const VARIANT_CONFIG = {
  warning: { className: "banner banner--warning", Icon: AlertTriangle },
  danger: { className: "banner banner--danger", Icon: XCircle },
  info: { className: "banner banner--info", Icon: Info },
};

export default function StateBanner({ variant = "info", title, message }) {
  const { className, Icon } = VARIANT_CONFIG[variant] || VARIANT_CONFIG.info;
  return (
    <div className={className} role={variant === "danger" ? "alert" : "status"}>
      <Icon size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: "2px" }} />
      <div>
        {title && <strong>{title}: </strong>}
        <span>{message}</span>
      </div>
    </div>
  );
}
