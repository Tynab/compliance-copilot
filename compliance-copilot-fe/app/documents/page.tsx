"use client";

import { FileText, FolderOpen, RefreshCw, Search, ShieldCheck, Trash2, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api, describeError } from "../../lib/api";
import { CLASSIFICATION_LABELS, filterDocuments, formatDate, SOURCE_LABELS, STATUS_LABELS, type DocumentItem } from "../../lib/format";
import { isAdmin } from "../../lib/session";
import { AppShell, useSessionUser } from "../components/app-shell";
import { Notice, StatusBadge } from "../components/notice";
import { useDocuments } from "../hooks";

export default function DocumentsPage() {
  // useSearchParams needs a Suspense boundary when the page is prerendered.
  return <AppShell><Suspense fallback={null}><Documents /></Suspense></AppShell>;
}

function Documents() {
  const admin = isAdmin(useSessionUser());
  const { documents, loading, error, reload } = useDocuments();
  // The top bar search sends people here with ?q=…, also while they are already on this page.
  const urlQuery = useSearchParams().get("q") ?? "";
  const [query, setQuery] = useState(urlQuery);
  const [appliedUrlQuery, setAppliedUrlQuery] = useState(urlQuery);
  if (urlQuery !== appliedUrlQuery) {
    setAppliedUrlQuery(urlQuery);
    setQuery(urlQuery);
  }
  const [classification, setClassification] = useState("");
  const [status, setStatus] = useState("");
  const [message, setMessage] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [pending, setPending] = useState("");

  const visible = filterDocuments(documents, query, classification, status);

  async function reindex(item: DocumentItem) {
    setPending(item.id);
    setMessage(null);
    try {
      await api(`/admin/documents/${encodeURIComponent(item.id)}/reindex`, { method: "POST" });
      setMessage({ tone: "success", text: `Đang lập chỉ mục lại "${item.title}".` });
      await reload();
    } catch (caught) {
      setMessage({ tone: "error", text: describeError(caught) });
    } finally {
      setPending("");
    }
  }

  async function remove(item: DocumentItem) {
    if (!window.confirm(`Xóa vĩnh viễn "${item.title}" khỏi kho tri thức? Không thể hoàn tác.`)) return;
    setPending(item.id);
    setMessage(null);
    try {
      await api(`/admin/documents/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      setMessage({ tone: "success", text: `Đã xóa "${item.title}".` });
      await reload();
    } catch (caught) {
      setMessage({ tone: "error", text: describeError(caught) });
    } finally {
      setPending("");
    }
  }

  return (
    <>
      <section className="page-heading compact">
        <div><span className="enterprise-eyebrow">KNOWLEDGE LIBRARY</span><h1>Kho tài liệu</h1><p>Chỉ liệt kê tài liệu trong tổ chức và đúng quyền truy cập của bạn.</p></div>
        {admin && <Link className="primary-button" href="/upload"><UploadCloud size={18} />Tải tài liệu</Link>}
      </section>
      {error && <Notice tone="error">{error}</Notice>}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      <section className="enterprise-panel document-library">
        <div className="document-toolbar">
          <label className="document-search"><Search size={17} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm theo tên tài liệu hoặc tên file…" aria-label="Tìm tài liệu" /></label>
          <select value={classification} onChange={(event) => setClassification(event.target.value)} aria-label="Lọc theo phân loại">
            <option value="">Mọi phân loại</option>
            <option value="internal">Nội bộ</option>
            <option value="confidential">Mật</option>
          </select>
          <select value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Lọc theo trạng thái">
            <option value="">Mọi trạng thái</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        {visible.length ? (
          <div className="table-scroll">
            <table className="doc-table documents">
              <thead><tr><th>Tài liệu</th><th>Phân loại</th><th>Trạng thái</th><th>Ngày tạo</th>{admin && <th><span className="sr-only">Thao tác</span></th>}</tr></thead>
              <tbody>
                {visible.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <div className="doc-title"><FileText size={17} /><div><strong>{item.title}</strong><span>{item.original_filename ?? SOURCE_LABELS[item.source_type] ?? item.source_type}{admin && item.allowed_departments ? ` · ${item.allowed_departments.join(", ")} · ${item.allowed_roles?.join(", ")}` : ""}</span>{item.status === "failed" && item.status_message && <em>{item.status_message}</em>}</div></div>
                    </td>
                    <td>{CLASSIFICATION_LABELS[item.classification] ?? item.classification}</td>
                    <td><StatusBadge status={item.status} label={STATUS_LABELS[item.status] ?? item.status} /></td>
                    <td>{formatDate(item.created_at)}</td>
                    {admin && (
                      <td className="row-actions">
                        {item.source_type === "file" && item.status !== "processing" && (
                          <button type="button" onClick={() => reindex(item)} disabled={Boolean(pending)} title="Lập chỉ mục lại"><RefreshCw size={15} /><span className="sr-only">Lập chỉ mục lại {item.title}</span></button>
                        )}
                        {item.status !== "processing" && (
                          <button type="button" className="danger" onClick={() => remove(item)} disabled={Boolean(pending)} title="Xóa"><Trash2 size={15} /><span className="sr-only">Xóa {item.title}</span></button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="library-empty">
            <div><FolderOpen size={30} /></div>
            {loading ? <h2>Đang tải…</h2> : documents.length ? (
              <><h2>Không có tài liệu khớp bộ lọc</h2><p>Thử từ khóa khác hoặc bỏ bớt bộ lọc.</p></>
            ) : (
              <><h2>Chưa có tài liệu trong phạm vi của bạn</h2><p>Khi tài liệu được tải và lập chỉ mục, chúng sẽ xuất hiện ở đây nếu quyền truy cập của bạn phù hợp.</p>{admin && <Link className="ghost-button" href="/upload"><UploadCloud size={16} />Tải tài liệu đầu tiên</Link>}</>
            )}
          </div>
        )}
      </section>
      <div className="access-hint"><ShieldCheck size={17} /><span>Danh sách tài liệu và truy xuất vector áp dụng cùng một chính sách theo tổ chức, phòng ban và vai trò.</span></div>
    </>
  );
}
