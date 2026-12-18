"use client";

import { ArrowRight, Bot, CheckCircle2, FileText, Loader2, Plus, ShieldCheck, TriangleAlert, UploadCloud } from "lucide-react";
import Link from "next/link";
import { CLASSIFICATION_LABELS, documentStats, formatDate, STATUS_LABELS } from "../../lib/format";
import { isAdmin } from "../../lib/session";
import { AppShell, useSessionUser } from "../components/app-shell";
import { Notice, StatusBadge } from "../components/notice";
import { useDocuments } from "../hooks";

export default function DashboardPage() {
  return <AppShell><Dashboard /></AppShell>;
}

function Dashboard() {
  const user = useSessionUser();
  const admin = isAdmin(user);
  const { documents, loading, error } = useDocuments();
  const stats = documentStats(documents);
  const metrics = [
    { label: "Tài liệu bạn được xem", value: stats.total, note: "Trong phạm vi quyền của bạn", icon: FileText, tone: "green" },
    { label: "Sẵn sàng để hỏi", value: stats.ready, note: "Đã lập chỉ mục", icon: CheckCircle2, tone: "blue" },
    { label: "Đang xử lý", value: stats.pending, note: "Tự cập nhật khi xong", icon: Loader2, tone: "orange" },
    { label: "Lỗi lập chỉ mục", value: stats.failed, note: admin ? "Mở kho tài liệu để xử lý lại" : "Báo quản trị viên nếu cần", icon: TriangleAlert, tone: "purple" },
  ];
  const recent = documents.slice(0, 5);

  return (
    <>
      <section className="page-heading">
        <div><span className="enterprise-eyebrow">✦ KNOWLEDGE WORKSPACE</span><h1>Chào {user.name}.</h1><p>Khai thác tài liệu nội bộ trong phạm vi quyền được cấp.</p></div>
        <div className="heading-actions">
          <Link className="ghost-button" href="/assistant"><Bot size={18} />Hỏi trợ lý</Link>
          {admin && <Link className="primary-button" href="/upload"><Plus size={18} />Tải tài liệu</Link>}
        </div>
      </section>
      {error && <Notice tone="error">{error}</Notice>}
      <section className="metric-grid">
        {metrics.map(({ label, value, note, icon: Icon, tone }) => (
          <article className="metric-card" key={label}><div className={`metric-icon ${tone}`}><Icon size={20} /></div><span>{label}</span><strong>{loading ? "…" : value}</strong><small>{note}</small></article>
        ))}
      </section>
      <section className="dashboard-columns">
        <article className="enterprise-panel policy-overview">
          <div className="panel-heading"><div><span>SECURITY CONTROLS</span><h2>Không gian được bảo vệ</h2></div><ShieldCheck size={23} /></div>
          <div className="control-row"><span>1</span><div><strong>Tách theo tổ chức</strong><p>Tri thức được lọc theo organization trước khi truy xuất.</p></div></div>
          <div className="control-row"><span>2</span><div><strong>ACL trên từng đoạn</strong><p>Phòng ban và vai trò được kiểm tra trước khi xếp hạng vector.</p></div></div>
          <div className="control-row"><span>3</span><div><strong>Trích dẫn có kiểm soát</strong><p>Chỉ nguồn bạn được phép xem mới xuất hiện trong câu trả lời.</p></div></div>
        </article>
        <Link href="/assistant" className="assistant-callout">
          <div className="assistant-orbit"><Bot size={29} /></div>
          <span className="enterprise-eyebrow light">TRỢ LÝ TRI THỨC</span>
          <h2>Đừng tìm từng file.<br />Hãy đặt câu hỏi.</h2>
          <p>Trợ lý chỉ dùng những đoạn tài liệu đã qua bộ lọc quyền truy cập.</p>
          <span>Bắt đầu hỏi <ArrowRight size={16} /></span>
        </Link>
      </section>
      <section className="enterprise-panel recent-panel">
        <div className="panel-heading"><div><span>KHO TRI THỨC</span><h2>Tài liệu gần đây</h2></div><Link className="text-link" href="/documents">Mở kho tài liệu <ArrowRight size={15} /></Link></div>
        {recent.length ? (
          <ul className="recent-list">
            {recent.map((item) => (
              <li key={item.id}>
                <FileText size={18} />
                <div><strong>{item.title}</strong><span>{CLASSIFICATION_LABELS[item.classification] ?? item.classification} · {formatDate(item.created_at)}</span></div>
                <StatusBadge status={item.status} label={STATUS_LABELS[item.status] ?? item.status} />
              </li>
            ))}
          </ul>
        ) : (
          <div className="empty-documents">
            <FileText size={28} />
            <div><strong>{loading ? "Đang tải…" : "Chưa có tài liệu trong phạm vi của bạn"}</strong><p>{admin ? "Tải PDF, DOCX hoặc TXT để bắt đầu." : "Tài liệu sẽ hiện ở đây khi quản trị viên chia sẻ cho phòng ban hoặc vai trò của bạn."}</p></div>
            {admin && <Link className="ghost-button" href="/upload"><UploadCloud size={16} />Tải tài liệu</Link>}
          </div>
        )}
      </section>
    </>
  );
}
