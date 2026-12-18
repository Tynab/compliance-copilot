"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import { api, describeError } from "../../lib/api";
import { saveSession, type User } from "../../lib/session";

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({ organization_name: "", name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [allowed, setAllowed] = useState<boolean | null>(null);

  useEffect(() => {
    api<{ allow_registration: boolean }>("/config", { auth: false })
      .then((config) => setAllowed(config.allow_registration))
      .catch(() => setAllowed(true));
  }, []);

  function change(field: keyof typeof form) {
    return (event: ChangeEvent<HTMLInputElement>) => setForm((current) => ({ ...current, [field]: event.target.value }));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      const data = await api<{ token: string; user: User }>("/auth/register", { method: "POST", auth: false, body: form });
      saveSession(data.token, data.user);
      router.replace("/dashboard");
    } catch (caught) {
      setError(describeError(caught, "Đăng ký thất bại."));
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <aside><b>KNOWLEDGEOS ENTERPRISE</b><h1>Tạo không gian tri thức.</h1><p>Thiết lập tổ chức và bắt đầu quản trị knowledge base theo access policy.</p></aside>
      <section>
        <div>
          <b>NEW ORGANIZATION</b>
          <h2>Đăng ký</h2>
          {allowed === false ? (
            <>
              <p>Máy chủ này đang tắt đăng ký tổ chức mới. Liên hệ quản trị viên để được cấp tài khoản.</p>
              <small><Link href="/login">Quay lại đăng nhập</Link></small>
            </>
          ) : (
            <>
              <p>Tài khoản đầu tiên sẽ là quản trị viên của workspace.</p>
              <form onSubmit={submit}>
                <label>Tên công ty<input value={form.organization_name} onChange={change("organization_name")} minLength={2} maxLength={160} required /></label>
                <label>Họ và tên<input autoComplete="name" value={form.name} onChange={change("name")} minLength={2} maxLength={160} required /></label>
                <label>Email công ty<input type="email" autoComplete="email" value={form.email} onChange={change("email")} required /></label>
                <label>Mật khẩu (ít nhất 8 ký tự)<input type="password" autoComplete="new-password" minLength={8} maxLength={128} value={form.password} onChange={change("password")} required /></label>
                {error && <em role="alert">{error}</em>}
                <button disabled={busy || allowed === null}>{busy ? "Đang tạo…" : "Tạo workspace"}</button>
              </form>
              <small>Đã có tài khoản? <Link href="/login">Đăng nhập</Link></small>
            </>
          )}
        </div>
      </section>
    </main>
  );
}
