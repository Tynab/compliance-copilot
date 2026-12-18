"use client";

import { Calculator, ClipboardCheck, Scale } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, describeError } from "../../lib/api";
import { formatVnd, parseVnd } from "../../lib/format";
import { AppShell } from "../components/app-shell";
import { Notice } from "../components/notice";

type Step = { role: string; reason: string };

const CATEGORIES = [
  ["software", "Phần mềm"],
  ["marketing", "Marketing"],
  ["professional_services", "Dịch vụ chuyên môn"],
  ["office", "Văn phòng"],
  ["travel", "Công tác"],
] as const;

const STEP_LABELS: Record<string, { role: string; reason: string }> = {
  "Budget Owner": { role: "Chủ ngân sách", reason: "Xác nhận ngân sách và nhu cầu" },
  "Procurement Manager": { role: "Trưởng mua hàng", reason: "Từ 20 000 000 ₫: so sánh báo giá và đánh giá nhà cung cấp" },
  "Finance Manager": { role: "Trưởng tài chính", reason: "Từ 100 000 000 ₫: kiểm soát chi tiêu" },
  CFO: { role: "Giám đốc tài chính (CFO)", reason: "Trên 500 000 000 ₫: phê duyệt cấp điều hành" },
  Legal: { role: "Pháp chế", reason: "Hợp đồng từ 12 tháng trở lên" },
};

export default function SpendCheckPage() {
  return <AppShell><SpendCheck /></AppShell>;
}

function SpendCheck() {
  const [form, setForm] = useState({ supplier: "", category: "software", amount: "", months: "0" });
  const [steps, setSteps] = useState<Step[] | null>(null);
  const [summary, setSummary] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    const amount = parseVnd(form.amount);
    if (amount === null) return setError("Nhập số tiền hợp lệ, ví dụ 150.000.000.");
    const months = Number(form.months);
    if (!Number.isInteger(months) || months < 0 || months > 60) return setError("Thời hạn hợp đồng từ 0 đến 60 tháng.");
    setBusy(true);
    try {
      const data = await api<{ approvals: Step[] }>("/spend-check", {
        method: "POST",
        body: { supplier: form.supplier.trim(), category: form.category, amount_vnd: amount, contract_months: months },
      });
      setSteps(data.approvals);
      setSummary(`${form.supplier.trim()} · ${formatVnd(amount)}${months ? ` · ${months} tháng` : ""}`);
    } catch (caught) {
      setError(describeError(caught, "Không kiểm tra được lúc này."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section className="page-heading compact"><div><span className="enterprise-eyebrow">PROCUREMENT POLICY</span><h1>Kiểm tra phê duyệt</h1><p>Xem một khoản mua cần những ai duyệt theo ma trận phê duyệt mua sắm 2026.</p></div></section>
      <section className="upload-layout">
        <form className="enterprise-panel upload-form" onSubmit={submit}>
          <h2>Thông tin khoản mua</h2>
          <label>Nhà cung cấp<input value={form.supplier} onChange={(event) => setForm({ ...form, supplier: event.target.value })} minLength={2} maxLength={160} required /></label>
          <div className="form-columns">
            <label>Hạng mục<select value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value })}>{CATEGORIES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label>Giá trị (VND)<input inputMode="numeric" value={form.amount} onChange={(event) => setForm({ ...form, amount: event.target.value })} placeholder="150.000.000" required /></label>
          </div>
          <label>Thời hạn hợp đồng (tháng, 0 nếu mua một lần)<input type="number" min={0} max={60} value={form.months} onChange={(event) => setForm({ ...form, months: event.target.value })} required /></label>
          {error && <Notice tone="error">{error}</Notice>}
          <button className="primary-button" disabled={busy}><Calculator size={16} />{busy ? "Đang kiểm tra…" : "Kiểm tra luồng duyệt"}</button>
        </form>
        <aside className="upload-aside">
          {steps ? (
            <div className="enterprise-panel approval-result">
              <h3><ClipboardCheck size={19} />Cần {steps.length} bước duyệt</h3>
              <p className="field-hint">{summary}</p>
              <ol className="approval-steps">
                {steps.map((step) => {
                  const label = STEP_LABELS[step.role];
                  return <li key={step.role}><strong>{label?.role ?? step.role}</strong><span>{label?.reason ?? step.reason}</span></li>;
                })}
              </ol>
            </div>
          ) : (
            <div className="enterprise-panel dark-note"><Scale size={21} /><h3>Quy tắc hiện hành</h3><p>Chủ ngân sách luôn duyệt. Từ 20 triệu thêm trưởng mua hàng, từ 100 triệu thêm trưởng tài chính, trên 500 triệu thêm CFO. Hợp đồng từ 12 tháng cần pháp chế.</p></div>
          )}
        </aside>
      </section>
    </>
  );
}
