"use client";

import { Activity, Database, FileLock2, History, RefreshCw, ShieldCheck, UsersRound } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, describeError } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { isAdmin } from "../../lib/session";
import { AppShell, useSessionUser } from "../components/app-shell";
import { Notice } from "../components/notice";

type Audit = { created_at: string; actor_email: string; action: string; resource: string; outcome: string };

const ACTION_LABELS: Record<string, string> = {
  rag_query: "Hỏi trợ lý",
  knowledge_ingest: "Nạp văn bản",
  document_upload: "Tải tài liệu",
  document_delete: "Xóa tài liệu",
  spend_check: "Kiểm tra phê duyệt",
};

const OUTCOMES: Record<string, { label: string; tone: string }> = {
  permitted_context_returned: { label: "Có nguồn phù hợp", tone: "positive" },
  no_permitted_context: { label: "Không có nguồn được phép", tone: "pending" },
  approval_path_generated: { label: "Đã tạo luồng duyệt", tone: "positive" },
  indexed: { label: "Đã lập chỉ mục", tone: "positive" },
  accepted: { label: "Đã nhận", tone: "positive" },
  deleted: { label: "Đã xóa", tone: "neutral" },
};

export default function GovernancePage() {
  return <AppShell><Governance /></AppShell>;
}

function Governance() {
  const admin = isAdmin(useSessionUser());
  const [audits, setAudits] = useState<Audit[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setAudits(await api<Audit[]>("/admin/audits"));
      setError("");
    } catch (caught) {
      setError(describeError(caught, "Không tải được nhật ký."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // Initial fetch on mount, admins only.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (admin) void load();
  }, [admin, load]);

  if (!admin) {
    return (
      <>
        <section className="page-heading compact"><div><span className="enterprise-eyebrow">SECURITY GOVERNANCE</span><h1>Quản trị tri thức</h1></div></section>
        <section className="enterprise-panel permission-gate"><ShieldCheck size={28} /><h2>Chỉ dành cho quản trị viên</h2><p>Tài khoản của bạn không có quyền xem khu vực quản trị.</p></section>
      </>
    );
  }

  return (
    <>
      <section className="page-heading compact">
        <div><span className="enterprise-eyebrow">SECURITY GOVERNANCE</span><h1>Quản trị tri thức</h1><p>Kiểm soát nguồn dữ liệu, quyền truy cập và dấu vết sử dụng.</p></div>
        <Link href="/upload" className="primary-button">Nạp tài liệu</Link>
      </section>
      <section className="metric-grid governance-metrics">
        <article className="metric-card"><div className="metric-icon purple"><UsersRound size={20} /></div><span>Danh tính & vai trò</span><strong>RBAC</strong><small>Vai trò xác định phạm vi truy cập</small></article>
        <article className="metric-card"><div className="metric-icon green"><FileLock2 size={20} /></div><span>Quyền theo tài liệu</span><strong>ABAC</strong><small>Phòng ban + phân loại tài liệu</small></article>
        <article className="metric-card"><div className="metric-icon blue"><Database size={20} /></div><span>Tách dữ liệu vector</span><strong>Namespace</strong><small>Mỗi tổ chức một namespace riêng</small></article>
        <article className="metric-card"><div className="metric-icon orange"><Activity size={20} /></div><span>Nhật ký</span><strong>{loading ? "…" : audits.length}</strong><small>Sự kiện gần nhất được hiển thị</small></article>
      </section>
      <section className="enterprise-panel audit-panel">
        <div className="panel-heading">
          <div><span>AUDIT TRAIL</span><h2>Hoạt động gần đây</h2></div>
          <button type="button" className="ghost-button" onClick={() => void load()} disabled={loading}><RefreshCw size={15} />Làm mới</button>
        </div>
        {error && <Notice tone="error">{error}</Notice>}
        {audits.length ? (
          <div className="table-scroll">
            <table className="doc-table">
              <thead><tr><th>Thời gian</th><th>Người thực hiện</th><th>Hành động</th><th>Đối tượng</th><th>Kết quả</th></tr></thead>
              <tbody>
                {audits.map((audit, index) => (
                  <tr key={`${audit.created_at}-${index}`}>
                    <td>{formatDate(audit.created_at)}</td>
                    <td>{audit.actor_email}</td>
                    <td>{ACTION_LABELS[audit.action] ?? audit.action}</td>
                    <td className="mono">{audit.resource}</td>
                    <td><span className={`badge ${OUTCOMES[audit.outcome]?.tone ?? "neutral"}`}>{OUTCOMES[audit.outcome]?.label ?? audit.outcome}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-documents"><History size={26} /><div><strong>{loading ? "Đang tải…" : "Chưa có hoạt động nào"}</strong><p>Câu hỏi, lượt tải và thay đổi tài liệu sẽ được ghi lại ở đây.</p></div></div>
        )}
      </section>
    </>
  );
}
