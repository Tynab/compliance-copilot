"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, describeError } from "../lib/api";
import type { DocumentItem } from "../lib/format";

const POLL_MS = 4000;

/** Loads /documents and refreshes every few seconds while something is still being indexed. */
export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // Only the newest request may update state, so a slow older answer never overwrites a newer one.
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const items = await api<DocumentItem[]>("/documents?limit=500");
      if (request !== latest.current) return;
      setDocuments(items);
      setError("");
    } catch (caught) {
      if (request !== latest.current) return;
      setError(describeError(caught, "Không tải được danh sách tài liệu."));
    } finally {
      if (request === latest.current) setLoading(false);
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
    // Wait for each poll to finish before scheduling the next, so requests never pile up.
    let stopped = false;
    let timer = 0;
    const tick = async () => {
      await reload();
      if (!stopped) timer = window.setTimeout(tick, POLL_MS);
    };
    timer = window.setTimeout(tick, POLL_MS);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [busy, reload]);

  return { documents, loading, error, reload };
}
