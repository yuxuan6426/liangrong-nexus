import { memo, useEffect, useMemo, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Cpu, Database, FileText, Globe, Terminal, Users, XCircle } from "lucide-react";
import type { Message } from "@/state/store";
import { describeQfTool, extractOutputSnippet, type QfToolStage } from "@/lib/qf-tool-labels";
import { toolStepLabel } from "@/lib/tool-step-label";
import { formatElapsed } from "@/lib/working-time";
import { cn } from "@/lib/cn";

function StageIcon({ stage, className }: { stage: QfToolStage; className?: string }) {
  switch (stage) {
    case "quantum":
      return <Cpu size={13} aria-hidden="true" className={cn("text-accent", className)} />;
    case "data":
      return <Database size={13} aria-hidden="true" className={cn("text-sky-600 dark:text-sky-400", className)} />;
    case "compute":
      return <Terminal size={13} aria-hidden="true" className={cn("text-indigo-600 dark:text-indigo-400", className)} />;
    case "browser":
      return <Globe size={13} aria-hidden="true" className={cn("text-blue-600 dark:text-blue-400", className)} />;
    case "collab":
      return <Users size={13} aria-hidden="true" className={cn("text-teal-600 dark:text-teal-400", className)} />;
    default:
      return <FileText size={13} aria-hidden="true" className={cn("text-ink-secondary", className)} />;
  }
}

function formatStepDuration(ms: number | undefined): string | undefined {
  if (ms === undefined || ms < 100) return undefined;
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)}s`;
  return formatElapsed(ms);
}

export const QfToolchainRun = memo(function QfToolchainRun({
  messages,
  elapsedLabel,
  forceOpen = false,
}: {
  messages: readonly Message[];
  elapsedLabel?: string;
  forceOpen?: boolean;
}) {
  const [open, setOpen] = useState(forceOpen);
  const [expandedOutputId, setExpandedOutputId] = useState<string | null>(null);

  useEffect(() => {
    if (forceOpen) setOpen(true);
  }, [forceOpen]);

  const rows = useMemo(() => {
    return messages.map((msg, idx) => {
      const tool = msg.tool;
      const meta = tool ? describeQfTool(tool.name, tool.input) : null;
      const title = meta?.doneLabel ?? (tool ? toolStepLabel(tool) : "工具调用");
      const shortTag = meta?.shortTag ?? title;
      const next = messages[idx + 1];
      const deltaMs = next && next.at >= msg.at ? next.at - msg.at : undefined;
      return {
        id: msg.id,
        title,
        shortTag,
        stage: meta?.stage ?? ("compute" as QfToolStage),
        paramHint: meta?.paramHint,
        ok: tool?.ok !== false,
        duration: formatStepDuration(deltaMs),
        output: extractOutputSnippet(tool?.output),
      };
    });
  }, [messages]);

  const tagPreview = useMemo(() => {
    const uniq: string[] = [];
    for (const row of rows) {
      if (!uniq.includes(row.shortTag)) uniq.push(row.shortTag);
    }
    const head = uniq.slice(0, 3).join("、");
    return uniq.length > 3 ? `${head} 等` : head;
  }, [rows]);

  const allOk = rows.every((r) => r.ok);

  return (
    <div className="flex min-w-0 max-w-full flex-col items-start gap-1.5" data-qf-toolchain-run={open ? "open" : "closed"}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="group inline-flex min-w-0 max-w-full cursor-pointer items-center gap-2 rounded-full border border-hairline/70 bg-card px-3 py-1.5 text-[12.5px] text-ink-secondary shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-colors hover:border-accent/40 hover:bg-raised hover:text-ink"
      >
        {allOk ? (
          <CheckCircle2 size={14} aria-hidden="true" className="shrink-0 text-emerald-600 dark:text-emerald-400" />
        ) : (
          <XCircle size={14} aria-hidden="true" className="shrink-0 text-danger" />
        )}
        <span className="shrink-0 font-medium text-ink">本次工具链 · {rows.length} 步</span>
        {tagPreview && (
          <span className="min-w-0 max-w-[340px] truncate text-ink-tertiary">
            （{tagPreview}）
          </span>
        )}
        {elapsedLabel && (
          <span className="shrink-0 text-[11.5px] tabular-nums text-ink-tertiary">· {elapsedLabel}</span>
        )}
        {open ? (
          <ChevronDown size={13} aria-hidden="true" className="shrink-0 text-ink-tertiary group-hover:text-ink" />
        ) : (
          <ChevronRight size={13} aria-hidden="true" className="shrink-0 text-ink-tertiary group-hover:text-ink" />
        )}
      </button>

      {open && (
        <div className="w-full max-w-[700px] rounded-xl border border-hairline/75 bg-card/95 px-3 py-2.5 shadow-sm">
          <ol className="flex flex-col gap-1.5">
            {rows.map((row, idx) => {
              const showOut = expandedOutputId === row.id && Boolean(row.output);
              return (
                <li key={row.id} className="flex flex-col gap-1">
                  <div className="flex min-w-0 items-center gap-2 text-[12.5px] leading-5">
                    <span className="w-4 shrink-0 font-mono text-[11px] tabular-nums text-ink-tertiary">
                      {String(idx + 1).padStart(2, "0")}
                    </span>
                    {row.ok ? (
                      <CheckCircle2 size={13} aria-hidden="true" className="shrink-0 text-emerald-600 dark:text-emerald-400" />
                    ) : (
                      <XCircle size={13} aria-hidden="true" className="shrink-0 text-danger" />
                    )}
                    <StageIcon stage={row.stage} className="shrink-0" />
                    <span className="shrink-0 whitespace-nowrap font-medium text-ink">{row.title}</span>
                    {row.paramHint && (
                      <code className="hidden min-w-0 max-w-[260px] truncate rounded border border-hairline/60 bg-inset px-1.5 py-0.5 font-mono text-[11px] text-ink-secondary sm:inline-block">
                        {row.paramHint}
                      </code>
                    )}
                    <span className="ms-auto flex shrink-0 items-center gap-2">
                      {row.duration && (
                        <span className="font-mono text-[11px] tabular-nums text-ink-tertiary">{row.duration}</span>
                      )}
                      {row.output && (
                        <button
                          type="button"
                          onClick={() => setExpandedOutputId((cur) => (cur === row.id ? null : row.id))}
                          className="cursor-pointer rounded px-1.5 py-0.5 text-[11px] text-accent hover:bg-accent/10"
                        >
                          {showOut ? "收起回执" : "查看回执"}
                        </button>
                      )}
                    </span>
                  </div>
                  {showOut && row.output && (
                    <pre
                      dir="ltr"
                      className="ms-6 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-hairline/60 bg-inset px-2.5 py-2 font-mono text-[11.5px] leading-[18px] text-ink-secondary"
                    >
                      {row.output}
                    </pre>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
});
