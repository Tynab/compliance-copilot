import type { Metadata, Viewport } from "next";
import "./globals.css";
import "./auth.css";
import "./enterprise.css";
import "./app.css";

export const metadata: Metadata = {
  title: { default: "Compliance Copilot", template: "%s · Compliance Copilot" },
  description: "Trợ lý tuân thủ nội bộ: hỏi đáp tài liệu theo quyền truy cập và kiểm tra luồng phê duyệt mua sắm.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#123a34" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi">
      <body>{children}</body>
    </html>
  );
}
