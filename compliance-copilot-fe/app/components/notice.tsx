import { CheckCircle2, TriangleAlert } from "lucide-react";

export function Notice({ tone, children }: { tone: "error" | "success" | "info"; children: React.ReactNode }) {
  return (
    <div className={`notice ${tone}`} role={tone === "error" ? "alert" : "status"}>
      {tone === "error" ? <TriangleAlert size={16} /> : <CheckCircle2 size={16} />}
      <span>{children}</span>
    </div>
  );
}

const STATUS_TONE: Record<string, string> = { ready: "positive", failed: "negative", processing: "pending", uploaded: "pending" };

export function StatusBadge({ status, label }: { status: string; label: string }) {
  return <span className={`badge ${STATUS_TONE[status] ?? "neutral"}`}>{label}</span>;
}
