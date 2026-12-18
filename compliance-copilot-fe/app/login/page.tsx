"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { api, describeError } from "../../lib/api";
import { saveSession, type User } from "../../lib/session";
import { Notice } from "../components/notice";

// Opt-in: only a build that sets this to exactly "true" shows the public demo account.
const SHOW_DEMO = process.env.NEXT_PUBLIC_SHOW_DEMO_LOGIN === "true";
const DEMO_EMAIL = "lan.procurement@acme.example";
const DEMO_PASSWORD = "demo-password";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState(SHOW_DEMO ? DEMO_EMAIL : "");
  const [password, setPassword] = useState(SHOW_DEMO ? DEMO_PASSWORD : "");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const [allowRegistration, setAllowRegistration] = useState(true);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("expired")) {
      // The query string is only readable in the browser.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setInfo("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    }
    api<{ allow_registration: boolean }>("/config", { auth: false })
      .then((config) => setAllowRegistration(config.allow_registration))
      .catch(() => undefined);
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      const data = await api<{ token: string; user: User }>("/auth/login", { method: "POST", auth: false, body: { email, password } });
      saveSession(data.token, data.user);
      router.replace("/dashboard");
    } catch (caught) {
      setError(describeError(caught, "Đăng nhập thất bại."));
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <aside><b>KNOWLEDGEOS ENTERPRISE</b><h1>Tri thức đúng người, đúng quyền.</h1><p>Trợ lý tuân thủ cho tài liệu nội bộ, quy trình mua sắm và chính sách doanh nghiệp.</p></aside>
      <section>
        <div>
          <b>SECURE WORKSPACE</b>
          <h2>Đăng nhập</h2>
          <p>Truy cập không gian tri thức của công ty bạn.</p>
          <form onSubmit={submit}>
            {info && <Notice tone="info">{info}</Notice>}
            <label>Email công ty<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
            <label>Mật khẩu<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
            {error && <em role="alert">{error}</em>}
            <button disabled={busy}>{busy ? "Đang đăng nhập…" : "Đăng nhập"}</button>
          </form>
          {allowRegistration && <small>Chưa có workspace? <Link href="/register">Đăng ký tổ chức</Link></small>}
          {SHOW_DEMO && <small>Demo: {DEMO_EMAIL} / {DEMO_PASSWORD}</small>}
        </div>
      </section>
    </main>
  );
}
