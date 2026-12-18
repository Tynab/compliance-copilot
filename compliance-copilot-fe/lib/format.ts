export type DocumentItem = {
  id: string;
  title: string;
  original_filename: string | null;
  source_type: string;
  classification: string;
  status: string;
  status_message?: string | null;
  allowed_departments?: string[] | null;
  allowed_roles?: string[] | null;
  created_at: string;
};

export const STATUS_LABELS: Record<string, string> = {
  ready: "Sẵn sàng",
  uploaded: "Chờ xử lý",
  processing: "Đang xử lý",
  failed: "Lỗi",
};

export const CLASSIFICATION_LABELS: Record<string, string> = {
  internal: "Nội bộ",
  confidential: "Mật",
};

export const SOURCE_LABELS: Record<string, string> = {
  file: "Tệp tải lên",
  text: "Văn bản",
  policy: "Chính sách",
};

export function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

const vnd = new Intl.NumberFormat("vi-VN");

export function formatVnd(value: number): string {
  return `${vnd.format(Math.round(value))} ₫`;
}

/** Accepts "150.000.000", "150 000 000" or "150000000" and returns the number, or null. */
export function parseVnd(input: string): number | null {
  const digits = input.replace(/[\s.,_₫đ]/gi, "");
  if (!/^\d+$/.test(digits)) return null;
  const value = Number(digits);
  return Number.isSafeInteger(value) && value > 0 ? value : null;
}

export function documentStats(documents: DocumentItem[]) {
  return {
    total: documents.length,
    ready: documents.filter((item) => item.status === "ready").length,
    pending: documents.filter((item) => item.status === "uploaded" || item.status === "processing").length,
    failed: documents.filter((item) => item.status === "failed").length,
  };
}

export function filterDocuments(documents: DocumentItem[], query: string, classification: string, status: string): DocumentItem[] {
  const needle = query.trim().toLocaleLowerCase("vi");
  return documents.filter((item) => {
    if (classification && item.classification !== classification) return false;
    if (status && item.status !== status) return false;
    if (!needle) return true;
    return [item.title, item.original_filename ?? "", item.source_type].some((value) => value.toLocaleLowerCase("vi").includes(needle));
  });
}

export function splitList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim().toLowerCase())
    .filter((item, index, all) => item && all.indexOf(item) === index);
}
