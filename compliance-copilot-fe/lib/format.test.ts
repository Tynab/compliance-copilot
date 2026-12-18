import { describe, expect, it } from "vitest";
import { errorMessage } from "./api";
import { documentStats, filterDocuments, parseVnd, splitList, type DocumentItem } from "./format";
import { parseUser } from "./session";

const doc = (overrides: Partial<DocumentItem>): DocumentItem => ({
  id: "d",
  title: "Travel and Expense Policy",
  original_filename: null,
  source_type: "policy",
  classification: "internal",
  status: "ready",
  created_at: "2026-12-18T10:00:00Z",
  ...overrides,
});

describe("errorMessage", () => {
  it("reads a plain detail", () => {
    expect(errorMessage({ detail: "Token không hợp lệ" }, "x")).toBe("Token không hợp lệ");
  });
  it("joins FastAPI validation errors instead of printing [object Object]", () => {
    const body = { detail: [{ loc: ["body", "email"], msg: "Value error, Email không hợp lệ" }, { loc: ["body", "password"], msg: "too short" }] };
    expect(errorMessage(body, "x")).toBe("email: Email không hợp lệ; password: too short");
  });
  it("falls back when the body is not JSON", () => {
    expect(errorMessage(null, "fallback")).toBe("fallback");
    expect(errorMessage({ detail: [] }, "fallback")).toBe("fallback");
  });
});

describe("parseVnd", () => {
  it("accepts common Vietnamese separators", () => {
    expect(parseVnd("150.000.000")).toBe(150_000_000);
    expect(parseVnd("150 000 000 ₫")).toBe(150_000_000);
    expect(parseVnd("20,000,000")).toBe(20_000_000);
  });
  it("rejects empty, zero and text", () => {
    expect(parseVnd("")).toBeNull();
    expect(parseVnd("0")).toBeNull();
    expect(parseVnd("12abc")).toBeNull();
    expect(parseVnd("-5")).toBeNull();
  });
});

describe("documents", () => {
  const items = [
    doc({ id: "a", status: "ready" }),
    doc({ id: "b", status: "processing", title: "Supplier Due Diligence", classification: "confidential" }),
    doc({ id: "c", status: "failed", original_filename: "notebook.pdf", title: "Notebook" }),
    doc({ id: "d", status: "uploaded" }),
  ];
  it("counts by status", () => {
    expect(documentStats(items)).toEqual({ total: 4, ready: 1, pending: 2, failed: 1 });
  });
  it("filters by text, classification and status", () => {
    expect(filterDocuments(items, "notebook.PDF", "", "").map((item) => item.id)).toEqual(["c"]);
    expect(filterDocuments(items, "", "confidential", "").map((item) => item.id)).toEqual(["b"]);
    expect(filterDocuments(items, "policy", "", "ready").map((item) => item.id)).toEqual(["a"]);
  });
});

describe("session", () => {
  it("ignores corrupt or incomplete stored users", () => {
    expect(parseUser("{not json")).toBeNull();
    expect(parseUser(JSON.stringify({ name: "Lan" }))).toBeNull();
    expect(parseUser(JSON.stringify({ name: "Lan", organization_id: "acme", roles: ["requester", 3] }))?.roles).toEqual(["requester"]);
  });
  it("splits ACL lists", () => {
    expect(splitList(" Finance, procurement ,,finance")).toEqual(["finance", "procurement"]);
  });
});
