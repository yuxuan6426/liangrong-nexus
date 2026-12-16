import type { LocaleKey } from "@/locales";
import type { Message } from "@/state/store";
import type { LiveStatus } from "@/state/turn-status";
import type { StepQuiet } from "../../shared/turn-progress";
import { t } from "./i18n";
import { toolActivityPhrases, turnNowPhrases } from "./live-activity";
import { QF_PRODUCT_MODE } from "./qf-product";
import { describeQfTool, type QfToolStage } from "./qf-tool-labels";
import { withWhose } from "./tool-step-label";

export type NowStepState = "done" | "failed" | "now";

export interface NowStep {
  id: string;
  label: string;
  state: NowStepState;
  hover?: string;
  stage?: QfToolStage;
  paramHint?: string;
  startedAt?: number;
  durationMs?: number;
}

const DONE_NAMED: Partial<Record<string, LocaleKey>> = {
  command: "chat.now.ranNamed",
  web: "chat.now.searchedWebFor",
  fetch: "chat.now.readSite",
  read: "chat.now.readNamed",
  write: "chat.now.wroteNamed",
  edit: "chat.now.editedNamed",
};

const DONE_PLAIN: Partial<Record<string, LocaleKey>> = {
  "chat.activity.runCommand": "chat.now.ranCommand",
  "chat.activity.searchWeb": "chat.now.searchedWeb",
  "chat.activity.readPage": "chat.now.readPage",
  "chat.activity.readFile": "chat.now.readFile",
  "chat.activity.writeFile": "chat.now.wroteFile",
  "chat.activity.editFile": "chat.now.editedFile",
  "chat.activity.searching": "chat.now.searchedFiles",
};

type StepTool = NonNullable<Message["tool"]>;

export function stepLabel(tool: StepTool, state: NowStepState): string {
  return withWhose(stepWords(tool, state), tool);
}

function stepWords(tool: StepTool, state: NowStepState): string {
  const qf = describeQfTool(tool.name, tool.input);
  if (qf) return state === "now" ? qf.runningLabel : qf.doneLabel;
  const now = toolActivityPhrases(tool);
  if (state === "now") return now.phrases[0]!;
  const named = tool.step && DONE_NAMED[tool.step.activity];
  if (named) return t(named, { target: tool.step!.target });
  const plain = DONE_PLAIN[now.phase];
  return plain ? t(plain) : now.phrases[0]!;
}

const isCall = (message: Message) =>
  message.kind === "activity" && Boolean(message.tool?.itemId) && !message.comm && !message.tool?.rescue;

/** The current ask's tool calls, newest last: what it did and what it is doing, with the live call the chat has no row
 * for yet (a file whose content the engine is still writing). */
export function nowSteps(messages: readonly Message[], status: LiveStatus | null, limit = QF_PRODUCT_MODE ? 12 : 4): NowStep[] {
  const asked = messages.findLastIndex((message) => message.role === "user" && message.kind === "text" && !message.steered);
  const calls = messages.slice(asked + 1).filter(isCall);
  const steps: NowStep[] = calls.map((message, idx) => {
    const tool = message.tool!;
    const state: NowStepState = tool.ok === undefined ? "now" : tool.ok ? "done" : "failed";
    const qf = describeQfTool(tool.name, tool.input);
    const next = calls[idx + 1];
    const durationMs = state !== "now" && next && next.at >= message.at ? next.at - message.at : undefined;
    return {
      id: message.id,
      label: stepLabel(tool, state),
      state,
      ...(tool.step?.detail ? { hover: tool.step.detail } : qf?.paramHint ? { hover: qf.paramHint } : {}),
      ...(qf ? { stage: qf.stage, ...(qf.paramHint ? { paramHint: qf.paramHint } : {}) } : {}),
      startedAt: message.at,
      ...(durationMs !== undefined ? { durationMs } : {}),
    };
  });
  const itemId = status?.itemId;
  const live = itemId && !calls.some((message) => message.tool?.itemId === itemId) ? turnNowPhrases(status) : null;
  if (live) {
    const liveQf = status && "tool" in status && typeof status.tool === "string" ? describeQfTool(status.tool) : null;
    steps.push({
      id: `live:${itemId}`,
      label: live.phrases[0]!,
      state: "now",
      ...(live.hover ? { hover: live.hover } : {}),
      ...(liveQf ? { stage: liveQf.stage, ...(liveQf.paramHint ? { paramHint: liveQf.paramHint } : {}) } : {}),
      startedAt: Date.now(),
    });
  }
  return steps.slice(-limit);
}

const PROCESS_STATE = { network: "chat.liveness.network", busy: "chat.liveness.busy", idle: "chat.liveness.idle" } as const;

/** "last output 2 min ago", or what the call's processes show while it has printed nothing. */
export function quietText(quiet: StepQuiet | undefined, now: number): string | undefined {
  if (!quiet) return undefined;
  if (quiet.kind !== "output") return t(PROCESS_STATE[quiet.kind]);
  const minutes = Math.floor(Math.max(0, now - quiet.at) / 60_000);
  if (minutes < 1) return t("chat.liveness.outputJustNow");
  if (minutes < 60) return t("chat.liveness.outputMinutes", { count: minutes });
  return t("chat.liveness.outputHours", { count: Math.floor(minutes / 60) });
}

export const SILENCE_SHOWN_MS = 2 * 60_000;

/** "nothing new for 5 min" once the whole turn has sent no frame for a while; nothing before that. */
export function silenceText(lastFrame: number, now: number): string | undefined {
  const quietMs = now - lastFrame;
  if (quietMs < SILENCE_SHOWN_MS) return undefined;
  const minutes = Math.floor(quietMs / 60_000);
  if (minutes < 60) return t("chat.liveness.silentMinutes", { count: minutes });
  return t("chat.liveness.silentHours", { count: Math.floor(minutes / 60) });
}
