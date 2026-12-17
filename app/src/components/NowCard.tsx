import { useMemo } from "react";
import { CheckCircle2, Cpu, Database, FileText, Globe, Loader2, Terminal, Users, XCircle } from "lucide-react";
import type { LocaleKey } from "@/locales";
import type { Bot, Message } from "@/state/store";
import { useStoreDispatch } from "@/state/store-select";
import type { TurnLive } from "@/state/turn-status";
import { cn } from "@/lib/cn";
import { focusActivityRun } from "@/lib/activity-focus";
import { friendlyNowPhrases, taskSubject } from "@/lib/friendly-activity";
import { t } from "@/lib/i18n";
import { turnNowPhrases } from "@/lib/live-activity";
import { nowSteps, type NowStep, type NowStepState } from "@/lib/now-steps";
import { QF_PRODUCT_MODE } from "@/lib/qf-product";
import type { QfToolStage } from "@/lib/qf-tool-labels";
import { formatElapsed } from "@/lib/working-time";
import { WorkingTimer } from "./WorkingIndicator";

const MARK: Record<NowStepState, string> = { done: "✓", failed: "✕", now: "●" };
const STATE: Record<NowStepState, LocaleKey> = { done: "chat.now.stateDone", failed: "chat.now.stateFailed", now: "chat.now.stateNow" };

function LiveStageIcon({ stage }: { stage?: QfToolStage }) {
  switch (stage) {
    case "quantum":
      return <Cpu size={13} aria-hidden="true" className="shrink-0 text-accent" />;
    case "data":
      return <Database size={13} aria-hidden="true" className="shrink-0 text-sky-600 dark:text-sky-400" />;
    case "compute":
      return <Terminal size={13} aria-hidden="true" className="shrink-0 text-indigo-600 dark:text-indigo-400" />;
    case "browser":
      return <Globe size={13} aria-hidden="true" className="shrink-0 text-blue-600 dark:text-blue-400" />;
    case "collab":
      return <Users size={13} aria-hidden="true" className="shrink-0 text-teal-600 dark:text-teal-400" />;
    default:
      return <FileText size={13} aria-hidden="true" className="shrink-0 text-ink-tertiary" />;
  }
}

export function NowCard({ steps, tail, onOpenActivity }: { steps: readonly NowStep[]; tail?: readonly string[]; onOpenActivity?: () => void }) {
  if (QF_PRODUCT_MODE) {
    const runningCount = steps.filter((s) => s.state === "now").length;
    const doneCount = steps.filter((s) => s.state === "done").length;
    return (
      <div
        className="mt-1 flex w-full max-w-[680px] flex-col gap-2 rounded-xl border border-hairline/75 bg-card/95 px-3 py-2.5 shadow-sm"
        data-now-card=""
        data-qf-live-toolchain=""
      >
        <div className="flex items-center justify-between gap-2 border-b border-hairline/50 pb-1.5 text-[11.5px] text-ink-secondary">
          <span className="inline-flex items-center gap-1.5 font-medium text-ink">
            <span className="size-1.5 rounded-full bg-accent animate-pulse" aria-hidden="true" />
            <span>量子金融工具链执行流</span>
          </span>
          <span className="font-mono text-[11px] tabular-nums text-ink-tertiary">
            已完成 {doneCount} / {steps.length} 步{runningCount > 0 ? " · 实时运行中" : ""}
          </span>
        </div>

        {steps.length > 0 && (
          <ol className="flex flex-col gap-1.5">
            {steps.map((step, idx) => (
              <li
                key={step.id}
                className="flex min-w-0 items-center gap-2 text-[12.5px] leading-5"
                data-now-step={step.state}
              >
                <span className="w-4 shrink-0 font-mono text-[11px] tabular-nums text-ink-tertiary">
                  {String(idx + 1).padStart(2, "0")}
                </span>
                {step.state === "now" ? (
                  <Loader2 size={13} aria-hidden="true" className="shrink-0 animate-spin text-accent" />
                ) : step.state === "done" ? (
                  <CheckCircle2 size={13} aria-hidden="true" className="shrink-0 text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <XCircle size={13} aria-hidden="true" className="shrink-0 text-danger" />
                )}
                <LiveStageIcon stage={step.stage} />
                <span
                  dir="auto"
                  title={step.hover}
                  className={cn(
                    "min-w-0 truncate",
                    step.state === "now" ? "font-medium text-ink" : "text-ink-secondary",
                  )}
                >
                  {step.label}
                </span>
                {step.paramHint && (
                  <code className="hidden max-w-[280px] shrink-0 truncate rounded border border-hairline/60 bg-inset px-1.5 py-0.5 font-mono text-[11px] text-ink-tertiary sm:inline-block">
                    {step.paramHint}
                  </code>
                )}
                <span className="ms-auto shrink-0 font-mono text-[11px] tabular-nums text-ink-tertiary">
                  {step.state === "now" && step.startedAt ? (
                    <WorkingTimer since={step.startedAt} />
                  ) : step.durationMs !== undefined && step.durationMs >= 100 ? (
                    step.durationMs < 10_000 ? `${(step.durationMs / 1000).toFixed(1)}s` : formatElapsed(step.durationMs)
                  ) : null}
                </span>
                <span className="sr-only">{t(STATE[step.state])}</span>
              </li>
            ))}
          </ol>
        )}

        {tail && tail.length > 0 && (
          <div>
            <span className="sr-only">{t("chat.now.output")}</span>
            <pre
              dir="ltr"
              data-now-output=""
              className="max-h-36 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-hairline/60 bg-inset px-2.5 py-1.5 font-mono text-[11.5px] leading-[17px] text-ink-secondary"
            >
              {tail.join("\n")}
            </pre>
          </div>
        )}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2" data-now-card="">
      {steps.length > 0 && (
        <ol className="flex flex-col gap-1">
          {steps.map((step) => (
            <li key={step.id} className="flex min-w-0 items-baseline gap-2 text-[13px] leading-5" data-now-step={step.state}>
              <span aria-hidden="true" className="w-3 shrink-0 text-center text-[11px] text-ink-tertiary">{MARK[step.state]}</span>
              <span dir="auto" title={step.hover} className={cn("min-w-0 truncate", step.state === "now" ? "text-ink" : "text-ink-secondary")}>{step.label}</span>
              <span className="sr-only">{t(STATE[step.state])}</span>
            </li>
          ))}
        </ol>
      )}
      {tail && tail.length > 0 && (
        <div>
          <span className="sr-only">{t("chat.now.output")}</span>
          <pre dir="ltr" data-now-output="" className="whitespace-pre-wrap break-words rounded-lg bg-ink/[0.04] px-2 py-1.5 font-mono text-[12px] leading-[18px] text-ink-secondary">{tail.join("\n")}</pre>
        </div>
      )}
      {onOpenActivity && (
        <button type="button" onClick={onOpenActivity} className="self-start rounded text-[13px] text-ink-secondary underline-offset-2 hover:text-ink hover:underline">
          {t("chat.now.openActivity")}
        </button>
      )}
    </div>
  );
}

/** Everything the working line of a bot's chat shows: what is happening now, in each mode's words, how a long step is
 * doing, and the card it unfolds. */
export function useTurnNow(bot: Pick<Bot, "id" | "name" | "threadId" | "tasks">, messages: readonly Message[], lastMessage: Message | undefined, live: TurnLive, advanced: boolean) {
  const dispatch = useStoreDispatch();
  const status = live.status;
  const exact = turnNowPhrases(status, lastMessage);
  const title = bot.tasks?.find((task) => task.threadId === bot.threadId)?.title;
  // Simple mode only, and once per title or loaded page of messages, never per frame.
  const subject = useMemo(() => advanced ? undefined
    : taskSubject(title, messages.flatMap((message) => message.text ? [message.text] : [])), [advanced, title, messages]);
  const shown = advanced ? exact : friendlyNowPhrases(status, lastMessage, subject);
  const steps = useMemo(() => nowSteps(messages, status), [messages, status]);
  const quiet = status && "quiet" in status ? status.quiet : undefined;
  const tail = status?.activity === "command" && "tail" in status ? status.tail : undefined;
  const turnId = live.turnId ?? lastMessage?.turnId;
  const remote = typeof window !== "undefined" && window.ogb?.remoteClient?.active === true;
  const openActivity = remote ? undefined : () => {
    focusActivityRun({ botId: bot.id, threadId: bot.threadId, ...(turnId ? { turnId } : {}) });
    dispatch({ type: "toggleActivity", open: true });
  };
  return {
    phrases: shown?.phrases,
    phase: shown?.phase,
    size: shown?.size,
    detail: advanced ? undefined : exact?.phrases[0],
    hover: exact?.hover,
    quiet,
    stepCount: advanced ? live.toolSteps : undefined,
    cardLabel: t("chat.now.title", { name: bot.name }),
    card: steps.length > 0 || tail?.length ? <NowCard steps={steps} tail={tail} onOpenActivity={openActivity} /> : undefined,
  };
}
