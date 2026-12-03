"use client";

import { useEffect, useRef, useState } from "react";

import { API_URL, type LogEntry, type Progress } from "@/lib/api";

export interface SiteEvent {
  id: number;
  url: string;
  status: "done" | "failed" | "skipped";
  error: string | null;
  portfolio: { id: number; name: string | null; title: string | null; score: number; is_portfolio: boolean } | null;
}

interface State {
  jobId: number | null;
  progress: Progress | null;
  logs: LogEntry[];
  sites: SiteEvent[];
  connected: boolean;
  /** Wall-clock ms when `progress` was received, for a locally ticking timer. */
  receivedAt: number;
}

const EMPTY: State = { jobId: null, progress: null, logs: [], sites: [], connected: false, receivedAt: 0 };
const MAX_LOGS = 500;
const MAX_SITES = 100;

/** Subscribes to a job's Server-Sent Events stream. Reconnects automatically. */
export function useJobEvents(jobId: number | null) {
  const [state, setState] = useState<State>(EMPTY);
  const seenLogs = useRef(new Set<number>());

  useEffect(() => {
    if (jobId === null) return;
    seenLogs.current = new Set();
    const source = new EventSource(`${API_URL}/api/jobs/${jobId}/events`);

    const mergeLogs = (current: LogEntry[], incoming: LogEntry[]) => {
      const fresh = incoming.filter((entry) => !seenLogs.current.has(entry.id));
      fresh.forEach((entry) => seenLogs.current.add(entry.id));
      return fresh.length ? [...current, ...fresh].slice(-MAX_LOGS) : current;
    };

    source.addEventListener("open", () => setState((s) => ({ ...s, connected: true })));
    source.addEventListener("error", () => setState((s) => ({ ...s, connected: false })));
    source.addEventListener("snapshot", (event) => {
      const data = JSON.parse((event as MessageEvent).data) as { progress: Progress; logs: LogEntry[] };
      setState((s) => ({
        ...s,
        jobId,
        connected: true,
        progress: data.progress,
        receivedAt: Date.now(),
        logs: mergeLogs(s.jobId === jobId ? s.logs : [], data.logs),
        sites: s.jobId === jobId ? s.sites : [],
      }));
    });
    source.addEventListener("progress", (event) => {
      const progress = JSON.parse((event as MessageEvent).data) as Progress;
      setState((s) => ({ ...s, progress, receivedAt: Date.now() }));
    });
    source.addEventListener("log", (event) => {
      const entry = JSON.parse((event as MessageEvent).data) as LogEntry;
      setState((s) => ({ ...s, logs: mergeLogs(s.logs, [entry]) }));
    });
    source.addEventListener("site", (event) => {
      const site = JSON.parse((event as MessageEvent).data) as SiteEvent;
      setState((s) => ({ ...s, sites: [site, ...s.sites.filter((x) => x.id !== site.id)].slice(0, MAX_SITES) }));
    });
    return () => source.close();
  }, [jobId]);

  return jobId !== null && state.jobId === jobId ? state : { ...EMPTY, connected: state.connected && jobId !== null };
}
