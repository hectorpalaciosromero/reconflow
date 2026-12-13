"use client";

import { RotateCw } from "lucide-react";
import type { DLQEvent } from "@/lib/types";

interface DlqPanelProps {
  events: DLQEvent[];
  onReplay: (eventId: string) => Promise<void>;
  busy: boolean;
}

export function DlqPanel({ events, onReplay, busy }: DlqPanelProps) {
  if (events.length === 0) {
    return (
      <div className="rounded-lg border border-[#1F2733] bg-[#10141B] p-10 text-center">
        <p className="text-sm font-medium text-[#D2DCE8]">Dead Letter Queue is empty</p>
        <p className="mt-1 text-xs text-[#7D8B9D]">
          Trigger &ldquo;4. Math Error / DLQ&rdquo; to inspect Error Trigger persistence and replay.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {events.map((ev) => (
        <div
          key={ev.id}
          className="flex flex-col justify-between gap-3 rounded-lg border border-[#1F2733] bg-[#10141B] p-4 sm:flex-row sm:items-center"
        >
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
              <span className="rounded border border-rose-500/35 bg-rose-500/10 px-2 py-0.5 text-[11px] text-rose-300">
                {ev.workflow_name}
              </span>
              <span className="text-[#8B98A9]">{ev.failed_node}</span>
              <span className="text-[#6E7C8F]">·</span>
              <span className="text-[#CBD5E1]">{ev.correlation_id}</span>
            </div>
            <p className="text-xs text-[#D2DCE8]">{ev.error_message}</p>
            <div className="font-mono text-[11px] text-[#7D8B9D]">
              Replays: {ev.replay_count} · Status:{" "}
              {ev.resolved_at ? (
                <span className="text-emerald-300">REPLAYED ({new Date(ev.resolved_at).toLocaleTimeString()})</span>
              ) : (
                <span className="text-amber-300">{ev.raw_payload.retryable === false ? "MANUAL REVIEW" : "PENDING_REPLAY"}</span>
              )}
            </div>
          </div>

          <button
            type="button"
            disabled={busy || Boolean(ev.resolved_at) || ev.raw_payload.retryable === false}
            onClick={() => onReplay(ev.id)}
            className="inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-md border border-[#3B82F6]/40 bg-[#3B82F6]/15 px-3 py-1.5 font-mono text-xs font-medium text-blue-200 transition hover:bg-[#3B82F6]/25 disabled:opacity-50"
          >
            <RotateCw className="h-3.5 w-3.5" />
            {ev.resolved_at ? "Resolved" : ev.raw_payload.retryable === false ? "Check source" : "Replay Event"}
          </button>
        </div>
      ))}
    </div>
  );
}
