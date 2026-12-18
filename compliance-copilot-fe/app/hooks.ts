"use client";

import { useCallback, useEffect, useState } from "react";
import { api, describeError } from "../lib/api";
import type { DocumentItem } from "../lib/format";

/** Loads /documents and refreshes every few seconds while something is still being indexed. */
export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    try {
      setDocuments(await api<DocumentItem[]>("/documents"));
      setError("");
    } catch (caught) {
      setError(describeError(caught, "Không tải được danh sách tài liệu."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // Initial fetch on mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload();
  }, [reload]);

  const busy = documents.some((item) => item.status === "uploaded" || item.status === "processing");
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => void reload(), 4000);
    return () => window.clearInterval(timer);
  }, [busy, reload]);

  return { documents, loading, error, reload };
}
