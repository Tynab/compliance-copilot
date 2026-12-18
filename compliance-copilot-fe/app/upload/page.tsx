"use client";

import { FileText, LockKeyhole, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import { api, describeError } from "../../lib/api";
import { STATUS_LABELS, splitList, type DocumentItem } from "../../lib/format";
import { isAdmin } from "../../lib/session";
import { AppShell, useSessionUser } from "../components/app-shell";
import { Notice, StatusBadge } from "../components/notice";

const ACCEPT = ".pdf,.docx,.txt";
const EMPTY_FORM = { title: "", classification: "internal", departments: "all", roles: "requester" };

export default function UploadPage() {
  return <AppShell><Upload /></AppShell>;
}

function Upload() {
  const admin = isAdmin(useSessionUser());
  const [form, setForm] = useState(EMPTY_FORM);
  const [file, setFile] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tracked, setTracked] = useState<DocumentItem | null>(null);
  const [maxMb, setMaxMb] = useState(20);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api<{ max_upload_size_mb: number }>("/config", { auth: false })
      .then((config) => setMaxMb(config.max_upload_size_mb))
      .catch(() => undefined);
  }, []);

  // Follow the new document until indexing finishes.
  const trackedId = tracked?.id;
  const trackedDone = tracked ? tracked.status === "ready" || tracked.status === "failed" : true;
  useEffect(() => {
    if (!trackedId || trackedDone) return;
    // One request at a time; an answer that arrives after the effect ends is dropped.
    let stopped = false;
    let timer = 0;
    const tick = async () => {
      try {
        const item = await api<DocumentItem>(`/documents/${encodeURIComponent(trackedId)}`);
        if (stopped) return;
        setTracked(item);
        timer = window.setTimeout(tick, 2500);
      } catch {
        // Deleted or no longer visible: stop following it.
      }
    };
    timer = window.setTimeout(tick, 2500);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [trackedId, trackedDone]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    if (!file) return setError("Vui lòng chọn file nguồn.");
    if (file.size > maxMb * 1024 * 1024) return setError(`File vượt quá giới hạn ${maxMb} MB.`);
    const departments = splitList(form.departments);
    const roles = splitList(form.roles);
    if (!departments.length || !roles.length) return setError("Cần ít nhất một phòng ban và một vai trò được phép.");

    const body = new FormData();
    body.append("file", file);
    body.append("title", form.title.trim());
    body.append("classification", form.classification);
    body.append("allowed_departments", departments.join(","));
    body.append("allowed_roles", roles.join(","));
    setBusy(true);
    try {
      const result = await api<{ document_id: string }>("/admin/documents", { method: "POST", body, timeoutMs: 120_000 });
      setTracked(await api<DocumentItem>(`/documents/${encodeURIComponent(result.document_id)}`));
      setForm(EMPTY_FORM);
      setFile(undefined);
      if (fileInput.current) fileInput.current.value = "";
    } catch (caught) {
      setError(describeError(caught, "Tải lên thất bại."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section className="page-heading compact"><div><span className="enterprise-eyebrow">SECURE INGESTION</span><h1>Tải tài liệu</h1><p>Gắn quyền truy cập trước khi tài liệu được chia đoạn và lập chỉ mục.</p></div></section>
      {!admin ? (
        <section className="enterprise-panel permission-gate"><LockKeyhole size={28} /><h2>Bạn chưa có quyền nạp tài liệu</h2><p>Quản trị viên workspace quản lý nguồn dữ liệu và quyền truy cập của kho tri thức.</p></section>
      ) : (
        <section className="upload-layout">
          <form className="enterprise-panel upload-form" onSubmit={submit}>
            <h2>Thông tin tài liệu</h2>
            <label>Tiêu đề tài liệu<input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} minLength={3} maxLength={255} required /></label>
            <label>File nguồn (PDF, DOCX hoặc TXT, tối đa {maxMb} MB)<input ref={fileInput} type="file" accept={ACCEPT} onChange={(event) => setFile(event.target.files?.[0])} required /></label>
            {file && <div className="selected-upload"><FileText size={19} /><span>{file.name} · {(file.size / 1024 / 1024).toFixed(2)} MB</span></div>}
            <div className="form-columns">
              <label>Phân loại<select value={form.classification} onChange={(event) => setForm({ ...form, classification: event.target.value })}><option value="internal">Nội bộ</option><option value="confidential">Mật</option></select></label>
              <label>Phòng ban được phép<input value={form.departments} onChange={(event) => setForm({ ...form, departments: event.target.value })} placeholder="all, finance, procurement" required /></label>
            </div>
            <label>Vai trò được phép<input value={form.roles} onChange={(event) => setForm({ ...form, roles: event.target.value })} placeholder="requester, approver, workspace_admin" required /></label>
            <p className="field-hint">Phân tách bằng dấu phẩy. Dùng <code>all</code> để mọi phòng ban trong tổ chức đều xem được. Quản trị viên luôn xem được mọi tài liệu của tổ chức.</p>
            {error && <Notice tone="error">{error}</Notice>}
            <button className="primary-button" disabled={busy}>{busy ? "Đang tải lên…" : "Nạp vào kho tri thức"}</button>
            {tracked && (
              <div className="upload-tracker">
                <div><strong>{tracked.title}</strong><StatusBadge status={tracked.status} label={STATUS_LABELS[tracked.status] ?? tracked.status} /></div>
                <p>{tracked.status === "ready" ? "Đã sẵn sàng để hỏi đáp." : tracked.status === "failed" ? tracked.status_message || "Lập chỉ mục thất bại." : "Hệ thống đang trích xuất nội dung và lập chỉ mục…"}</p>
                <Link className="text-link" href="/documents">Xem trong kho tài liệu</Link>
              </div>
            )}
          </form>
          <aside className="upload-aside">
            <div className="enterprise-panel dark-note"><ShieldCheck size={21} /><h3>An toàn theo thiết kế</h3><p>File gốc nằm trong kho lưu trữ riêng, không công khai. Quyền theo tổ chức, phòng ban và vai trò được gắn vào từng đoạn trước khi truy xuất.</p></div>
            <div className="enterprise-panel"><h3>Luồng xử lý</h3><ol><li>Lưu file vào kho riêng (S3 hoặc ổ đĩa)</li><li>Trích xuất văn bản</li><li>Chia đoạn và tạo embedding</li><li>Lập chỉ mục theo tổ chức</li></ol></div>
          </aside>
        </section>
      )}
    </>
  );
}
