"use client";

import { Bot, Calculator, FileText, FolderOpen, LayoutDashboard, LogOut, Menu, Search, ShieldCheck, UploadCloud, UsersRound, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, FormEvent, useContext, useEffect, useState } from "react";
import { clearSession, getToken, getUser, isAdmin, type User } from "../../lib/session";

const navigation = [
  { href: "/dashboard", label: "Tổng quan", icon: LayoutDashboard },
  { href: "/documents", label: "Kho tài liệu", icon: FolderOpen },
  { href: "/upload", label: "Tải tài liệu", icon: UploadCloud, adminOnly: true },
  { href: "/assistant", label: "Trợ lý tri thức", icon: Bot, badge: "AI" },
  { href: "/spend-check", label: "Kiểm tra phê duyệt", icon: Calculator },
] as const;

const SessionContext = createContext<User | null>(null);

/** The signed-in user. Only valid inside <AppShell>, which renders children once a session exists. */
export function useSessionUser(): User {
  const user = useContext(SessionContext);
  if (!user) throw new Error("useSessionUser must be used inside AppShell");
  return user;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");

  useEffect(() => {
    const stored = getUser();
    if (!stored || !getToken()) {
      clearSession();
      router.replace("/login");
      return;
    }
    // Reading localStorage is only possible after mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setUser(stored);
  }, [router]);

  function logout() {
    clearSession();
    router.replace("/login");
  }

  function submitSearch(event: FormEvent) {
    event.preventDefault();
    const query = search.trim();
    router.push(query ? `/documents?q=${encodeURIComponent(query)}` : "/documents");
    setOpen(false);
  }

  if (!user) return <div className="enterprise-loader">Đang mở không gian tri thức…</div>;
  const admin = isAdmin(user);

  const link = (href: string, label: string, Icon: typeof LayoutDashboard, badge?: string) => (
    <Link href={href} onClick={() => setOpen(false)} className={pathname === href ? "enterprise-nav active" : "enterprise-nav"} aria-current={pathname === href ? "page" : undefined} key={href}>
      <Icon size={18} />
      {label}
      {badge && <em>{badge}</em>}
    </Link>
  );

  const sidebar = (
    <aside className="enterprise-sidebar">
      <div className="enterprise-brand">
        <div className="brand-glyph"><FileText size={20} /></div>
        <div><strong>KnowledgeOS</strong><span>Compliance Copilot</span></div>
        <button className="close-nav" type="button" aria-label="Đóng menu" onClick={() => setOpen(false)}><X size={19} /></button>
      </div>
      <div className="workspace-switch"><ShieldCheck size={17} /><div><span>Không gian làm việc</span><strong title={user.organization_id}>{user.organization_id}</strong></div></div>
      <nav aria-label="Điều hướng chính">
        <span className="nav-caption">WORKSPACE</span>
        {navigation.filter((item) => !("adminOnly" in item) || admin).map((item) => link(item.href, item.label, item.icon, "badge" in item ? item.badge : undefined))}
        {admin && <><span className="nav-caption admin-caption">QUẢN TRỊ</span>{link("/admin", "Nhật ký & quản trị", UsersRound)}</>}
      </nav>
      <div className="security-note"><ShieldCheck size={18} /><div><strong>Secure retrieval</strong><span>Chỉ tìm trong tri thức bạn được phép xem.</span></div></div>
      <div className="sidebar-profile">
        <div className="profile-avatar">{user.name.charAt(0).toUpperCase()}</div>
        <div><strong title={user.email}>{user.name}</strong><span>{user.department} · {admin ? "Admin" : "Thành viên"}</span></div>
        <button type="button" onClick={logout} aria-label="Đăng xuất" title="Đăng xuất"><LogOut size={17} /></button>
      </div>
    </aside>
  );

  return (
    <SessionContext.Provider value={user}>
      <div className="enterprise-frame">
        <div className="desktop-nav">{sidebar}</div>
        <div className={open ? "mobile-nav visible" : "mobile-nav"}><div className="nav-overlay" onClick={() => setOpen(false)} />{sidebar}</div>
        <main className="enterprise-main">
          <header className="enterprise-topbar">
            <button className="nav-trigger" type="button" aria-label="Mở menu" onClick={() => setOpen(true)}><Menu size={21} /></button>
            <form className="top-search" role="search" onSubmit={submitSearch}>
              <Search size={17} aria-hidden />
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Tìm tài liệu theo tên…" aria-label="Tìm tài liệu" />
            </form>
            {admin && <Link href="/upload" className="top-upload"><UploadCloud size={17} />Tải lên</Link>}
          </header>
          <div className="enterprise-content">{children}</div>
        </main>
      </div>
    </SessionContext.Provider>
  );
}
