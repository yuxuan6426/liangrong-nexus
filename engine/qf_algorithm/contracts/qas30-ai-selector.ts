import { createHash } from "node:crypto";

import {
  QAS30_AI_ATTEMPT_AUDIT_SCHEMA_VERSION,
  QAS30_AI_BLOCK_BATCH_INDEX,
  QAS30_AI_DECISION_REASON_CODES,
  QAS30_AI_SELECTION_DECISION_SCHEMA_VERSION,
  QAS30_AI_SELECTION_RECEIPT_SCHEMA_VERSION,
  QAS30_AI_SELECTION_REQUEST_SCHEMA_VERSION,
  QAS30_AI_STAGE,
  QAS30_AI_TARGET_STAGE,
  type Qas30AiAttemptAudit,
  type Qas30AiFeasibleBundle,
  type Qas30AiSelectionDecision,
  type Qas30AiSelectionReceipt,
  type Qas30AiSelectionRequest,
} from "@q-fintelligence/contracts";

import { canonicalV53Json as canonicalJson } from "./canonical-json.js";
import {
  buildV53DeepSeekHttpBody,
  V53DeepSeekAdapter,
  V53DeepSeekError,
  V53_DEEPSEEK_ORIGIN,
  type V53DeepSeekModel,
} from "./deepseek-adapter.js";
import {
  assertV53DispatchEnvelope,
  assertV53ProviderSendAuthorized,
  releaseV53DispatchGuard,
  type V53CommittingDispatchEnvelope,
  type V53DispatchGuard,
  type V53DispatchVerifier,
} from "./dispatch-envelope.js";

export const QAS30_MINIMAX_ORIGIN = "https://api.minimaxi.com/v1" as const;
export const QAS30_MINIMAX_MODEL = "MiniMax-M3" as const;

const IDENTIFIER = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$/u;
const CANDIDATE_ID = /^C(?:0[1-9]|[12][0-9]|30)$/u;
const SHA256 = /^[a-f0-9]{64}$/u;
const GIT_SHA = /^[a-f0-9]{40}$/u;
const MAX_RESPONSE_BYTES = 262_144;
const MAX_CATALOG_BYTES = 1_048_576;
const REQUEST_TIMEOUT_MS = 60_000;

type Qas30ProviderName = "DEEPSEEK" | "MINIMAX";

export interface Qas30AiProviderInvocation {
  readonly request: Qas30AiSelectionRequest;
  readonly dispatch: V53CommittingDispatchEnvelope;
  readonly schemaRepairAttempt: 0 | 1;
  readonly invalidResponseContentSha256: string | null;
  readonly signal?: AbortSignal;
}

export type Qas30AiProviderResponse =
  | {
      readonly kind: "DECISION";
      readonly decision: unknown;
      readonly audit: Qas30AiAttemptAudit;
    }
  | {
      readonly kind: "KNOWN_SCHEMA_INVALID";
      readonly audit: Qas30AiAttemptAudit;
    };

export interface Qas30AiProvider {
  readonly provider: Qas30ProviderName;
  readonly model: string;
  invoke(input: Qas30AiProviderInvocation): Promise<Qas30AiProviderResponse>;
}

export type Qas30PrivateEvidenceClassification =
  | "HTTP_SUCCESS"
  | "KNOWN_SCHEMA_INVALID"
  | "HTTP_FAILURE";

/**
 * C-layer-only wire evidence. Authorization and all other credential-bearing
 * headers are deliberately absent; responseBody contains the exact bounded
 * Provider bytes and must never be copied into a public receipt.
 */
export interface Qas30PrivateProviderEvidence {
  readonly schemaVersion: "qf.qas30.private-provider-evidence.v1";
  readonly provider: Qas30ProviderName;
  readonly operation: "CAPABILITY" | "COMPLETION";
  readonly classification: Qas30PrivateEvidenceClassification;
  readonly origin: typeof V53_DEEPSEEK_ORIGIN | typeof QAS30_MINIMAX_ORIGIN;
  readonly endpoint: "/models" | "/chat/completions";
  readonly runId: string;
  readonly actionId: string;
  readonly attemptId: string;
  readonly leaseId: string;
  readonly fenceToken: string;
  readonly authorizationSha256: string;
  readonly evidencePartition: V53CommittingDispatchEnvelope["evidencePartition"];
  readonly request: {
    readonly method: "GET" | "POST";
    readonly url: string;
    readonly headers: Readonly<Record<string, string>>;
    readonly body: string | null;
    readonly sha256: string;
  };
  readonly response: {
    readonly httpStatus: number;
    readonly providerRequestId: string | "NOT_RETURNED";
    readonly body: string;
    readonly sha256: string;
  };
  readonly capturedAt: string;
  readonly redaction: "CREDENTIAL_HEADERS_OMITTED";
}

/** Implemented by the governed C-layer CAS; resolution means durable commit. */
export interface Qas30PrivateEvidenceSink {
  persist(evidence: Qas30PrivateProviderEvidence): Promise<void>;
}

export class Qas30AiSelectorError extends Error {
  constructor(readonly code: string, message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "Qas30AiSelectorError";
  }
}

export class Qas30AiProviderFailure extends Error {
  constructor(
    readonly code: string,
    readonly category:
      | "EXPLICIT_QUOTA_EXHAUSTED"
      | "UNKNOWN_PROVIDER_OUTCOME"
      | "HTTP_FAILURE"
      | "PROVIDER_CONTRACT_FAILURE",
    message: string,
    readonly audit: Qas30AiAttemptAudit | null = null,
    options?: ErrorOptions,
  ) {
    super(message, options);
    this.name = "Qas30AiProviderFailure";
  }
}

async function persistPrivateEvidence(
  sink: Qas30PrivateEvidenceSink,
  evidence: Qas30PrivateProviderEvidence,
): Promise<void> {
  try {
    await sink.persist(evidence);
  } catch (error) {
    throw new Qas30AiProviderFailure(
      "QAS30_PRIVATE_EVIDENCE_PERSIST_FAILED",
      "UNKNOWN_PROVIDER_OUTCOME",
      "Provider response evidence was not durably committed; replay is forbidden",
      null,
      { cause: error },
    );
  }
}

function redactedRequest(
  method: "GET" | "POST",
  url: string,
  body: string | null,
): Qas30PrivateProviderEvidence["request"] {
  const headers = method === "GET"
    ? { Accept: "application/json" }
    : { Accept: "application/json", "Content-Type": "application/json" };
  const material = canonicalJson({ method, url, headers, body });
  return { method, url, headers, body, sha256: sha256(material) };
}

function privateEvidence(input: {
  provider: Qas30ProviderName;
  operation: "CAPABILITY" | "COMPLETION";
  classification: Qas30PrivateEvidenceClassification;
  origin: typeof V53_DEEPSEEK_ORIGIN | typeof QAS30_MINIMAX_ORIGIN;
  endpoint: "/models" | "/chat/completions";
  dispatch: V53CommittingDispatchEnvelope;
  requestBody: string | null;
  responseBody: string;
  httpStatus: number;
  providerRequestId: string | "NOT_RETURNED";
  capturedAt: string;
}): Qas30PrivateProviderEvidence {
  const url = `${input.origin}${input.endpoint}`;
  return {
    schemaVersion: "qf.qas30.private-provider-evidence.v1",
    provider: input.provider,
    operation: input.operation,
    classification: input.classification,
    origin: input.origin,
    endpoint: input.endpoint,
    runId: input.dispatch.runId,
    actionId: input.dispatch.actionId,
    attemptId: input.dispatch.attemptId,
    leaseId: input.dispatch.leaseId,
    fenceToken: input.dispatch.fenceToken,
    authorizationSha256: input.dispatch.authorizationSha256,
    evidencePartition: input.dispatch.evidencePartition,
    request: redactedRequest(input.requestBody === null ? "GET" : "POST", url, input.requestBody),
    response: {
      httpStatus: input.httpStatus,
      providerRequestId: input.providerRequestId,
      body: input.responseBody,
      sha256: sha256(input.responseBody),
    },
    capturedAt: input.capturedAt,
    redaction: "CREDENTIAL_HEADERS_OMITTED",
  };
}

function sha256(value: string | Uint8Array): string {
  return createHash("sha256").update(value).digest("hex");
}

function plainObject(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function exactKeys(
  value: Record<string, unknown>,
  allowed: readonly string[],
  name: string,
): void {
  const actual = Object.keys(value).sort();
  const expected = [...allowed].sort();
  if (actual.length !== expected.length || actual.some((key, index) => key !== expected[index])) {
    throw new Qas30AiSelectorError(
      "QAS30_AI_SCHEMA_INVALID",
      `${name} must contain exactly the frozen contract keys`,
    );
  }
}

function assertIdentifier(name: string, value: unknown): asserts value is string {
  if (typeof value !== "string" || !IDENTIFIER.test(value)) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", `${name} is invalid`);
  }
}

function assertDigest(name: string, value: unknown): asserts value is string {
  if (typeof value !== "string" || !SHA256.test(value)) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", `${name} must be SHA-256`);
  }
}

function assertNonNegativeInteger(name: string, value: unknown): asserts value is number {
  if (!Number.isSafeInteger(value) || Number(value) < 0) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", `${name} must be a non-negative integer`);
  }
}

function assertFiniteNumber(name: string, value: unknown): asserts value is number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", `${name} must be finite`);
  }
}

const REQUEST_KEYS = [
  "schemaVersion", "stage", "targetStage", "runId", "blockId", "blockBatchIndex",
  "sourceCommitSha", "frozenCandidatePoolSha256",
  "r1SnapshotSha256", "kSnapshotSha256", "activeCalibrationSha256", "providerEpoch",
  "candidates", "feasibleBundles",
] as const;
const CANDIDATE_KEYS = [
  "candidateId", "candidateSpecSha256", "canonicalIrSha256", "qcisSha256",
  "messageLayers", "reuploadCount", "rotationAxis", "localValidationLoss",
  "quboObjectiveDegradation", "compiledDepth", "twoQubitGates", "swapCount",
  "calibrationNoiseProxy",
] as const;
const BUNDLE_KEYS = [
  "bundleId", "bundleSha256", "mappingSnapshotSha256",
  "commonMeasurementPhysicalOrder", "candidateIds",
] as const;

/** Runtime counterpart of the strict JSON Schema; it also binds bundle IDs to candidates. */
export function assertQas30AiSelectionRequest(
  value: unknown,
): asserts value is Qas30AiSelectionRequest {
  const request = plainObject(value);
  if (!request) throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "request must be an object");
  exactKeys(request, REQUEST_KEYS, "request");
  if (request.schemaVersion !== QAS30_AI_SELECTION_REQUEST_SCHEMA_VERSION
    || request.stage !== QAS30_AI_STAGE
    || request.targetStage !== QAS30_AI_TARGET_STAGE
    || request.blockBatchIndex !== QAS30_AI_BLOCK_BATCH_INDEX) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "request version or stage is invalid");
  }
  assertIdentifier("runId", request.runId);
  assertIdentifier("blockId", request.blockId);
  if (request.blockId.length > 128) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "blockId is too long");
  }
  if (typeof request.sourceCommitSha !== "string" || !GIT_SHA.test(request.sourceCommitSha)) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "sourceCommitSha is invalid");
  }
  for (const key of [
    "frozenCandidatePoolSha256", "r1SnapshotSha256", "kSnapshotSha256",
    "activeCalibrationSha256",
  ] as const) assertDigest(key, request[key]);
  assertIdentifier("providerEpoch", request.providerEpoch);
  if (!Array.isArray(request.candidates) || request.candidates.length < 5 || request.candidates.length > 20) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "candidates must contain 5-20 frozen entries");
  }
  const candidateIds = new Set<string>();
  for (const [index, candidateValue] of request.candidates.entries()) {
    const candidate = plainObject(candidateValue);
    if (!candidate) throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", `candidates[${index}] is invalid`);
    exactKeys(candidate, CANDIDATE_KEYS, `candidates[${index}]`);
    if (typeof candidate.candidateId !== "string" || !CANDIDATE_ID.test(candidate.candidateId)
      || candidateIds.has(candidate.candidateId)) {
      throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "candidate IDs must be unique C01-C30 values");
    }
    candidateIds.add(candidate.candidateId);
    for (const key of ["candidateSpecSha256", "canonicalIrSha256", "qcisSha256"] as const) {
      assertDigest(`candidates[${index}].${key}`, candidate[key]);
    }
    for (const key of ["messageLayers", "reuploadCount", "compiledDepth", "twoQubitGates", "swapCount"] as const) {
      assertNonNegativeInteger(`candidates[${index}].${key}`, candidate[key]);
    }
    if (!new Set(["RX", "RY", "RZ"]).has(String(candidate.rotationAxis))) {
      throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "rotationAxis is invalid");
    }
    for (const key of ["localValidationLoss", "quboObjectiveDegradation", "calibrationNoiseProxy"] as const) {
      assertFiniteNumber(`candidates[${index}].${key}`, candidate[key]);
    }
  }
  if (!Array.isArray(request.feasibleBundles)
    || request.feasibleBundles.length < 1
    || request.feasibleBundles.length > 100) {
    throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "feasibleBundles must contain 1-100 entries");
  }
  const bundleIds = new Set<string>();
  for (const [index, bundleValue] of request.feasibleBundles.entries()) {
    const bundle = plainObject(bundleValue);
    if (!bundle) throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", `feasibleBundles[${index}] is invalid`);
    exactKeys(bundle, BUNDLE_KEYS, `feasibleBundles[${index}]`);
    assertIdentifier(`feasibleBundles[${index}].bundleId`, bundle.bundleId);
    if (bundleIds.has(bundle.bundleId)) {
      throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "bundle IDs must be unique");
    }
    bundleIds.add(bundle.bundleId);
    assertDigest(`feasibleBundles[${index}].bundleSha256`, bundle.bundleSha256);
    assertDigest(`feasibleBundles[${index}].mappingSnapshotSha256`, bundle.mappingSnapshotSha256);
    if (!Array.isArray(bundle.commonMeasurementPhysicalOrder)
      || bundle.commonMeasurementPhysicalOrder.length !== 6
      || new Set(bundle.commonMeasurementPhysicalOrder).size !== 6
      || bundle.commonMeasurementPhysicalOrder.some((wire) => typeof wire !== "string" || !IDENTIFIER.test(wire))) {
      throw new Qas30AiSelectorError("QAS30_AI_SCHEMA_INVALID", "bundle measurement order must contain six unique wires");
    }
    if (!Array.isArray(bundle.candidateIds)
      || bundle.candidateIds.length !== 5
      || new Set(bundle.candidateIds).size !== 5
      || bundle.candidateIds.some((candidateId) => typeof candidateId !== "string" || !candidateIds.has(candidateId))) {
      throw new Qas30AiSelectorError(
        "QAS30_AI_SCHEMA_INVALID",
        "each bundle must bind five unique candidates from the frozen request",
      );
    }
  }
}

function validateDecision(
  value: unknown,
  request: Qas30AiSelectionRequest,
): Qas30AiSelectionDecision {
  const decision = plainObject(value);
  if (!decision) throw new Qas30AiSelectorError("QAS30_AI_DECISION_SCHEMA_INVALID", "decision must be an object");
  exactKeys(
    decision,
    ["schemaVersion", "stage", "targetStage", "selectedBundleId", "selectedCandidateIds", "reasonCodes"],
    "decision",
  );
  if (decision.schemaVersion !== QAS30_AI_SELECTION_DECISION_SCHEMA_VERSION
    || decision.stage !== QAS30_AI_STAGE
    || decision.targetStage !== QAS30_AI_TARGET_STAGE) {
    throw new Qas30AiSelectorError("QAS30_AI_DECISION_SCHEMA_INVALID", "decision version or stage is invalid");
  }
  assertIdentifier("selectedBundleId", decision.selectedBundleId);
  const bundle = request.feasibleBundles.find((candidate) => candidate.bundleId === decision.selectedBundleId);
  if (!bundle || !Array.isArray(decision.selectedCandidateIds)
    || canonicalJson(decision.selectedCandidateIds) !== canonicalJson(bundle.candidateIds)) {
    throw new Qas30AiSelectorError(
      "QAS30_AI_DECISION_OUTSIDE_FEASIBLE_BUNDLE",
      "decision must select one precomputed bundle without changing candidate membership or order",
    );
  }
  if (!Array.isArray(decision.reasonCodes)
    || decision.reasonCodes.length < 1
    || decision.reasonCodes.length > QAS30_AI_DECISION_REASON_CODES.length
    || new Set(decision.reasonCodes).size !== decision.reasonCodes.length
    || decision.reasonCodes.some((code) => !QAS30_AI_DECISION_REASON_CODES.includes(code as never))) {
    throw new Qas30AiSelectorError("QAS30_AI_DECISION_SCHEMA_INVALID", "decision reasonCodes are invalid");
  }
  return decision as unknown as Qas30AiSelectionDecision;
}

function validateAudit(
  value: Qas30AiAttemptAudit,
  provider: Qas30AiProvider,
  request: Qas30AiSelectionRequest,
  repairAttempt: 0 | 1,
): Qas30AiAttemptAudit {
  const audit = plainObject(value);
  if (!audit) throw new Qas30AiSelectorError("QAS30_AI_AUDIT_INVALID", "provider audit must be an object");
  exactKeys(audit, [
    "schemaVersion", "provider", "origin", "model", "providerEpoch", "providerRequestId",
    "requestSha256", "promptSha256", "responseSha256", "responseContentSha256",
    "httpStatus", "promptTokens", "completionTokens", "totalTokens", "latencyMs",
    "completedAt", "schemaRepairAttempt", "store", "redaction",
  ], "provider audit");
  const expectedOrigin = provider.provider === "DEEPSEEK"
    ? V53_DEEPSEEK_ORIGIN
    : QAS30_MINIMAX_ORIGIN;
  if (audit.schemaVersion !== QAS30_AI_ATTEMPT_AUDIT_SCHEMA_VERSION
    || audit.provider !== provider.provider
    || audit.origin !== expectedOrigin
    || audit.model !== provider.model
    || audit.providerEpoch !== request.providerEpoch
    || audit.schemaRepairAttempt !== repairAttempt
    || audit.store !== false
    || audit.redaction !== "METADATA_ONLY") {
    throw new Qas30AiSelectorError("QAS30_AI_AUDIT_INVALID", "provider audit binding is invalid");
  }
  assertIdentifier("provider audit providerEpoch", audit.providerEpoch);
  if (typeof audit.providerRequestId !== "string"
    || audit.providerRequestId.length < 1
    || audit.providerRequestId.length > 512) {
    throw new Qas30AiSelectorError("QAS30_AI_AUDIT_INVALID", "provider request ID is invalid");
  }
  for (const key of [
    "requestSha256", "promptSha256", "responseSha256", "responseContentSha256",
  ] as const) assertDigest(`provider audit ${key}`, audit[key]);
  for (const key of [
    "httpStatus", "promptTokens", "completionTokens", "totalTokens", "latencyMs",
  ] as const) assertNonNegativeInteger(`provider audit ${key}`, audit[key]);
  if (Number(audit.httpStatus) < 100 || Number(audit.httpStatus) > 599
    || Number(audit.totalTokens) !== Number(audit.promptTokens) + Number(audit.completionTokens)
    || typeof audit.completedAt !== "string"
    || !Number.isFinite(Date.parse(audit.completedAt))) {
    throw new Qas30AiSelectorError("QAS30_AI_AUDIT_INVALID", "provider audit metrics are invalid");
  }
  return value;
}

function promptMessages(
  request: Qas30AiSelectionRequest,
  schemaRepairAttempt: 0 | 1,
  invalidResponseContentSha256: string | null,
): readonly { role: "system" | "user"; content: string }[] {
  const system = [
    "You are the QAS30 LLM_QAS_AUGMENT selector.",
    "Choose exactly one listed feasible bundle; preserve its five candidate IDs and order.",
    "Use only frozen candidate facts plus the R1, K and active-calibration snapshot identities supplied.",
    "Do not consume or infer R2 results. Do not create QCIS, mappings, candidates or shots.",
    "Return only one strict JSON object with schemaVersion, stage, targetStage, selectedBundleId, selectedCandidateIds and reasonCodes.",
  ].join(" ");
  const repair = schemaRepairAttempt === 1
    ? `Schema repair attempt 1 of 1. The known HTTP-success response content SHA-256 was ${invalidResponseContentSha256}. Regenerate from the frozen request; do not replay any external action.`
    : "Initial selection attempt.";
  return [
    { role: "system", content: system },
    { role: "user", content: `${repair}\n${canonicalJson(request)}` },
  ];
}

function auditFromDeepSeekReceipt(
  receipt: Awaited<ReturnType<V53DeepSeekAdapter["complete"]>>,
  request: Qas30AiSelectionRequest,
  promptSha256: string,
  schemaRepairAttempt: 0 | 1,
): Qas30AiAttemptAudit {
  return {
    schemaVersion: QAS30_AI_ATTEMPT_AUDIT_SCHEMA_VERSION,
    provider: "DEEPSEEK",
    origin: V53_DEEPSEEK_ORIGIN,
    model: receipt.actualModel,
    providerEpoch: request.providerEpoch,
    providerRequestId: receipt.providerRequestId,
    requestSha256: receipt.requestSha256,
    promptSha256,
    responseSha256: receipt.responseSha256,
    responseContentSha256: receipt.responseContentSha256,
    httpStatus: receipt.httpStatus,
    promptTokens: receipt.promptTokens,
    completionTokens: receipt.completionTokens,
    totalTokens: receipt.totalTokens,
    latencyMs: receipt.latencyMs,
    completedAt: receipt.completedAt,
    schemaRepairAttempt,
    store: false,
    redaction: "METADATA_ONLY",
  };
}

function responseContentFromProviderEnvelope(serialized: string): string | null {
  try {
    const payload = JSON.parse(serialized) as unknown;
    const object = plainObject(payload);
    const choices = object?.choices;
    if (!Array.isArray(choices) || choices.length !== 1) return null;
    const choice = plainObject(choices[0]);
    const message = plainObject(choice?.message);
    return typeof message?.content === "string" ? message.content : null;
  } catch {
    return null;
  }
}

function deepSeekErrorAudit(
  error: V53DeepSeekError,
  request: Qas30AiSelectionRequest,
  promptSha256: string,
  schemaRepairAttempt: 0 | 1,
  model: V53DeepSeekModel,
): Qas30AiAttemptAudit | null {
  const httpStatus = error.evidence.httpStatus;
  const requestSha256 = error.evidence.requestSha256;
  const responseSha256 = error.evidence.responseSha256;
  const providerBody = error.evidence.providerResponseBody;
  if (!Number.isSafeInteger(httpStatus)
    || typeof requestSha256 !== "string" || !SHA256.test(requestSha256)
    || typeof responseSha256 !== "string" || !SHA256.test(responseSha256)
    || typeof providerBody !== "string") return null;
  const content = responseContentFromProviderEnvelope(providerBody);
  return {
    schemaVersion: QAS30_AI_ATTEMPT_AUDIT_SCHEMA_VERSION,
    provider: "DEEPSEEK",
    origin: V53_DEEPSEEK_ORIGIN,
    model,
    providerEpoch: request.providerEpoch,
    providerRequestId: typeof error.evidence.providerRequestId === "string"
      ? error.evidence.providerRequestId
      : "NOT_RETURNED",
    requestSha256,
    promptSha256,
    responseSha256,
    responseContentSha256: sha256(content ?? providerBody),
    httpStatus: Number(httpStatus),
    promptTokens: 0,
    completionTokens: 0,
    totalTokens: 0,
    latencyMs: 0,
    completedAt: new Date(0).toISOString(),
    schemaRepairAttempt,
    store: false,
    redaction: "METADATA_ONLY",
  };
}

function explicitDeepSeekQuota(error: V53DeepSeekError): boolean {
  // DeepSeek's official error contract assigns 402 exclusively to insufficient
  // balance. 429 is rate limiting and must never activate this fallback.
  return error.code === "V53_DEEPSEEK_COMPLETION_HTTP_402";
}

export interface Qas30DeepSeekCapabilitySnapshot {
  readonly schemaVersion: "qf.qas30.deepseek-capability.v1";
  readonly origin: typeof V53_DEEPSEEK_ORIGIN;
  readonly availableModels: readonly V53DeepSeekModel[];
  readonly selectedModel: V53DeepSeekModel;
  readonly catalogSha256: string;
  readonly catalogCheckedAt: string;
  readonly providerRequestId: string | "NOT_RETURNED";
  readonly httpStatus: 200;
  readonly transportRequestCount: 1;
  readonly automaticRetry: false;
}

function deepSeekEvidenceFromError(input: {
  error: V53DeepSeekError;
  operation: "CAPABILITY" | "COMPLETION";
  dispatch: V53CommittingDispatchEnvelope;
  requestBody: string | null;
  capturedAt: string;
}): Qas30PrivateProviderEvidence | null {
  const body = input.error.evidence.providerResponseBody;
  const status = input.error.evidence.httpStatus;
  if (typeof body !== "string" || !Number.isSafeInteger(status)) return null;
  const providerRequestId = input.error.evidence.providerRequestId;
  return privateEvidence({
    provider: "DEEPSEEK",
    operation: input.operation,
    classification: Number(status) === 200 ? "KNOWN_SCHEMA_INVALID" : "HTTP_FAILURE",
    origin: V53_DEEPSEEK_ORIGIN,
    endpoint: input.operation === "CAPABILITY" ? "/models" : "/chat/completions",
    dispatch: input.dispatch,
    requestBody: input.requestBody,
    responseBody: body,
    httpStatus: Number(status),
    providerRequestId: typeof providerRequestId === "string"
      ? providerRequestId
      : "NOT_RETURNED",
    capturedAt: input.capturedAt,
  });
}

/** QAS facade over the existing official-origin, durable-dispatch DeepSeek adapter. */
export class Qas30GovernedDeepSeekProvider implements Qas30AiProvider {
  readonly provider = "DEEPSEEK" as const;

  constructor(
    private readonly adapter: V53DeepSeekAdapter,
    readonly model: V53DeepSeekModel,
    private readonly evidenceSink: Qas30PrivateEvidenceSink,
    private readonly clock: () => Date = () => new Date(),
  ) {}

  async capability(input: {
    readonly dispatch: V53CommittingDispatchEnvelope;
    readonly signal?: AbortSignal;
  }): Promise<Qas30DeepSeekCapabilitySnapshot> {
    try {
      const snapshot = await this.adapter.capability(input);
      const modelAvailable = snapshot.availableModels.includes(this.model);
      await persistPrivateEvidence(this.evidenceSink, privateEvidence({
        provider: "DEEPSEEK",
        operation: "CAPABILITY",
        classification: modelAvailable ? "HTTP_SUCCESS" : "KNOWN_SCHEMA_INVALID",
        origin: V53_DEEPSEEK_ORIGIN,
        endpoint: "/models",
        dispatch: input.dispatch,
        requestBody: null,
        responseBody: snapshot.providerResponseBody,
        httpStatus: 200,
        providerRequestId: snapshot.providerRequestId,
        capturedAt: snapshot.catalogCheckedAt,
      }));
      if (!modelAvailable) {
        throw new Qas30AiProviderFailure(
          "QAS30_DEEPSEEK_MODEL_UNAVAILABLE",
          "PROVIDER_CONTRACT_FAILURE",
          "The official DeepSeek catalog does not contain the frozen QAS model",
        );
      }
      return {
        schemaVersion: "qf.qas30.deepseek-capability.v1",
        origin: V53_DEEPSEEK_ORIGIN,
        availableModels: [...snapshot.availableModels],
        selectedModel: this.model,
        catalogSha256: snapshot.catalogSha256,
        catalogCheckedAt: snapshot.catalogCheckedAt,
        providerRequestId: snapshot.providerRequestId,
        httpStatus: 200,
        transportRequestCount: 1,
        automaticRetry: false,
      };
    } catch (error) {
      if (!(error instanceof V53DeepSeekError)) throw error;
      const evidence = deepSeekEvidenceFromError({
        error,
        operation: "CAPABILITY",
        dispatch: input.dispatch,
        requestBody: null,
        capturedAt: this.clock().toISOString(),
      });
      if (evidence) await persistPrivateEvidence(this.evidenceSink, evidence);
      throw new Qas30AiProviderFailure(
        `QAS30_${error.code}`,
        evidence ? "HTTP_FAILURE" : "UNKNOWN_PROVIDER_OUTCOME",
        "DeepSeek catalog did not produce a usable governed capability snapshot",
        null,
        { cause: error },
      );
    }
  }

  async invoke(input: Qas30AiProviderInvocation): Promise<Qas30AiProviderResponse> {
    const messages = promptMessages(
      input.request,
      input.schemaRepairAttempt,
      input.invalidResponseContentSha256,
    );
    const promptSha256 = sha256(canonicalJson(messages));
    const httpBody = buildV53DeepSeekHttpBody(this.model, messages);
    try {
      const receipt = await this.adapter.complete({
        dispatch: input.dispatch,
        logicalActionId: input.dispatch.actionId,
        freezeManifestSha256: input.request.frozenCandidatePoolSha256,
        model: this.model,
        messages,
        httpBody,
        purpose: "TASK_PLAN",
        ...(input.signal === undefined ? {} : { signal: input.signal }),
      });
      await persistPrivateEvidence(this.evidenceSink, privateEvidence({
        provider: "DEEPSEEK",
        operation: "COMPLETION",
        classification: "HTTP_SUCCESS",
        origin: V53_DEEPSEEK_ORIGIN,
        endpoint: "/chat/completions",
        dispatch: input.dispatch,
        requestBody: canonicalJson(httpBody),
        responseBody: receipt.providerResponseBody,
        httpStatus: receipt.httpStatus,
        providerRequestId: receipt.providerRequestId,
        capturedAt: receipt.completedAt,
      }));
      return {
        kind: "DECISION",
        decision: receipt.decision,
        audit: auditFromDeepSeekReceipt(
          receipt,
          input.request,
          promptSha256,
          input.schemaRepairAttempt,
        ),
      };
    } catch (error) {
      if (!(error instanceof V53DeepSeekError)) throw error;
      const privateRecord = deepSeekEvidenceFromError({
        error,
        operation: "COMPLETION",
        dispatch: input.dispatch,
        requestBody: canonicalJson(httpBody),
        capturedAt: this.clock().toISOString(),
      });
      if (privateRecord) await persistPrivateEvidence(this.evidenceSink, privateRecord);
      const audit = deepSeekErrorAudit(
        error,
        input.request,
        promptSha256,
        input.schemaRepairAttempt,
        this.model,
      );
      if (explicitDeepSeekQuota(error)) {
        throw new Qas30AiProviderFailure(
          "QAS30_DEEPSEEK_EXPLICIT_QUOTA_EXHAUSTED",
          "EXPLICIT_QUOTA_EXHAUSTED",
          "DeepSeek explicitly reported exhausted quota",
          audit,
          { cause: error },
        );
      }
      if (audit?.httpStatus === 200 && new Set([
        "V53_DEEPSEEK_COMPLETION_JSON_INVALID",
        "V53_DEEPSEEK_COMPLETION_SHAPE_INVALID",
        "V53_DEEPSEEK_DECISION_JSON_INVALID",
        "V53_DEEPSEEK_DECISION_SHAPE_INVALID",
      ]).has(error.code)) {
        return { kind: "KNOWN_SCHEMA_INVALID", audit };
      }
      throw new Qas30AiProviderFailure(
        `QAS30_${error.code}`,
        error.outcome === "UNKNOWN_PROVIDER_OUTCOME"
          ? "UNKNOWN_PROVIDER_OUTCOME"
          : "PROVIDER_CONTRACT_FAILURE",
        "DeepSeek QAS selection did not produce a known valid decision",
        audit,
        { cause: error },
      );
    }
  }
}

interface MiniMaxHttpBody {
  readonly model: typeof QAS30_MINIMAX_MODEL;
  readonly messages: readonly { readonly role: "system" | "user"; readonly content: string }[];
  readonly response_format: { readonly type: "json_object" };
  readonly temperature: 0;
  readonly max_tokens: 2048;
  readonly stream: false;
  readonly store: false;
}

export function buildQas30MiniMaxHttpBody(
  messages: readonly { readonly role: "system" | "user"; readonly content: string }[],
): MiniMaxHttpBody {
  return {
    model: QAS30_MINIMAX_MODEL,
    messages: messages.map((message) => ({ ...message })),
    response_format: { type: "json_object" },
    temperature: 0,
    max_tokens: 2_048,
    stream: false,
    store: false,
  };
}

function minimaxOrigin(environment: NodeJS.ProcessEnv): typeof QAS30_MINIMAX_ORIGIN {
  const configured = environment.MINIMAX_BASE_URL?.trim();
  if (configured !== QAS30_MINIMAX_ORIGIN) {
    throw new Qas30AiProviderFailure(
      "QAS30_MINIMAX_ORIGIN_FORBIDDEN",
      "PROVIDER_CONTRACT_FAILURE",
      "MiniMax origin must be the exact official HTTPS v1 origin",
    );
  }
  if (environment.MINIMAX_MODEL?.trim() !== QAS30_MINIMAX_MODEL) {
    throw new Qas30AiProviderFailure(
      "QAS30_MINIMAX_MODEL_CONFIG_INVALID",
      "PROVIDER_CONTRACT_FAILURE",
      "MiniMax model configuration must match the frozen MiniMax-M3 contract",
    );
  }
  if (environment.MINIMAX_CONTEXT_WINDOW_TOKENS?.trim() !== "1000000") {
    throw new Qas30AiProviderFailure(
      "QAS30_MINIMAX_CONTEXT_CONFIG_INVALID",
      "PROVIDER_CONTRACT_FAILURE",
      "MiniMax context-window configuration must match the frozen model contract",
    );
  }
  return QAS30_MINIMAX_ORIGIN;
}

async function readBoundedResponse(
  response: Response,
  maximumBytes = MAX_RESPONSE_BYTES,
): Promise<string> {
  const reader = response.body?.getReader();
  if (!reader) return "";
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  while (true) {
    const next = await reader.read();
    if (next.done) break;
    bytes += next.value.byteLength;
    if (bytes > maximumBytes) {
      await reader.cancel();
      throw new Qas30AiProviderFailure(
        "QAS30_MINIMAX_RESPONSE_TOO_LARGE",
        "UNKNOWN_PROVIDER_OUTCOME",
        "MiniMax response exceeded the bounded contract",
      );
    }
    chunks.push(next.value);
  }
  return new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks));
}

function responseRequestId(response: Response): string | "NOT_RETURNED" {
  for (const name of ["x-request-id", "request-id", "trace-id"]) {
    const value = response.headers.get(name)?.trim();
    if (value && value.length <= 512) return value;
  }
  return "NOT_RETURNED";
}

export interface Qas30MiniMaxCapabilitySnapshot {
  readonly schemaVersion: "qf.qas30.minimax-capability.v1";
  readonly origin: typeof QAS30_MINIMAX_ORIGIN;
  readonly model: typeof QAS30_MINIMAX_MODEL;
  readonly available: true;
  readonly catalogSha256: string;
  readonly catalogCheckedAt: string;
  readonly providerRequestId: string | "NOT_RETURNED";
  readonly httpStatus: 200;
  readonly transportRequestCount: 1;
  readonly automaticRetry: false;
}

/** Official MiniMax-M3 boundary, reachable only through an authorized V5.3 dispatch guard. */
export class Qas30MiniMaxM3Provider implements Qas30AiProvider {
  readonly provider = "MINIMAX" as const;
  readonly model = QAS30_MINIMAX_MODEL;
  private readonly fetcher: typeof globalThis.fetch;
  private readonly environment: NodeJS.ProcessEnv;
  private readonly clock: () => Date;

  constructor(private readonly options: {
    readonly verifyDispatch: V53DispatchVerifier;
    readonly evidenceSink: Qas30PrivateEvidenceSink;
    readonly fetch?: typeof globalThis.fetch;
    readonly env?: NodeJS.ProcessEnv;
    readonly now?: () => Date;
  }) {
    this.fetcher = options.fetch ?? globalThis.fetch;
    this.environment = options.env ?? process.env;
    this.clock = options.now ?? (() => new Date());
  }

  /** Observe the official model catalog once; redirects and retries stay disabled. */
  async capability(input: {
    readonly dispatch: V53CommittingDispatchEnvelope;
    readonly signal?: AbortSignal;
  }): Promise<Qas30MiniMaxCapabilitySnapshot> {
    const origin = minimaxOrigin(this.environment);
    const apiKey = this.environment.MINIMAX_API_KEY?.trim();
    if (!apiKey) {
      throw new Qas30AiProviderFailure(
        "QAS30_MINIMAX_UNCONFIGURED",
        "PROVIDER_CONTRACT_FAILURE",
        "MINIMAX_API_KEY is missing",
      );
    }
    let guard: V53DispatchGuard | void = undefined;
    try {
      guard = this.options.verifyDispatch(assertV53DispatchEnvelope(input.dispatch));
      assertV53ProviderSendAuthorized(guard, input.dispatch);
    } catch (error) {
      releaseV53DispatchGuard(guard);
      throw new Qas30AiProviderFailure(
        "QAS30_MINIMAX_DISPATCH_FORBIDDEN",
        "PROVIDER_CONTRACT_FAILURE",
        "MiniMax catalog observation is outside the exact active dispatch lease",
        null,
        { cause: error },
      );
    }
    try {
      const timeout = AbortSignal.timeout(12_000);
      let response: Response;
      try {
        response = await this.fetcher(`${origin}/models`, {
          method: "GET",
          headers: {
            Accept: "application/json",
            Authorization: `Bearer ${apiKey}`,
          },
          redirect: "error",
          signal: input.signal ? AbortSignal.any([input.signal, timeout]) : timeout,
        });
      } catch (error) {
        throw new Qas30AiProviderFailure(
          "QAS30_MINIMAX_CATALOG_OUTCOME_UNKNOWN",
          "UNKNOWN_PROVIDER_OUTCOME",
          "MiniMax catalog request did not produce a complete response; replay is forbidden",
          null,
          { cause: error },
        );
      }
      if (response.url && !response.url.startsWith(`${origin}/`)) {
        throw new Qas30AiProviderFailure(
          "QAS30_MINIMAX_REDIRECT_FORBIDDEN",
          "UNKNOWN_PROVIDER_OUTCOME",
          "MiniMax catalog response escaped the official origin",
        );
      }
      const serialized = await readBoundedResponse(response, MAX_CATALOG_BYTES);
      if (!response.ok) {
        await persistPrivateEvidence(this.options.evidenceSink, privateEvidence({
          provider: "MINIMAX",
          operation: "CAPABILITY",
          classification: "HTTP_FAILURE",
          origin,
          endpoint: "/models",
          dispatch: input.dispatch,
          requestBody: null,
          responseBody: serialized,
          httpStatus: response.status,
          providerRequestId: responseRequestId(response),
          capturedAt: this.clock().toISOString(),
        }));
        throw new Qas30AiProviderFailure(
          `QAS30_MINIMAX_CATALOG_HTTP_${response.status}`,
          "HTTP_FAILURE",
          `MiniMax catalog returned HTTP ${response.status}; automatic replay is forbidden`,
        );
      }
      let payload: Record<string, unknown> | null = null;
      try {
        payload = plainObject(JSON.parse(serialized));
      } catch {
        // A complete malformed response remains a known Provider boundary fact.
      }
      const data = payload?.data;
      const ids = Array.isArray(data)
        ? data.flatMap((entry) => {
          const row = plainObject(entry);
          return typeof row?.id === "string" ? [row.id] : [];
        })
        : [];
      if (!ids.includes(QAS30_MINIMAX_MODEL)) {
        await persistPrivateEvidence(this.options.evidenceSink, privateEvidence({
          provider: "MINIMAX",
          operation: "CAPABILITY",
          classification: "KNOWN_SCHEMA_INVALID",
          origin,
          endpoint: "/models",
          dispatch: input.dispatch,
          requestBody: null,
          responseBody: serialized,
          httpStatus: response.status,
          providerRequestId: responseRequestId(response),
          capturedAt: this.clock().toISOString(),
        }));
        throw new Qas30AiProviderFailure(
          "QAS30_MINIMAX_MODEL_UNAVAILABLE",
          "PROVIDER_CONTRACT_FAILURE",
          "The official MiniMax catalog does not contain the frozen MiniMax-M3 model",
        );
      }
      const checkedAt = this.clock().toISOString();
      await persistPrivateEvidence(this.options.evidenceSink, privateEvidence({
        provider: "MINIMAX",
        operation: "CAPABILITY",
        classification: "HTTP_SUCCESS",
        origin,
        endpoint: "/models",
        dispatch: input.dispatch,
        requestBody: null,
        responseBody: serialized,
        httpStatus: response.status,
        providerRequestId: responseRequestId(response),
        capturedAt: checkedAt,
      }));
      return {
        schemaVersion: "qf.qas30.minimax-capability.v1",
        origin,
        model: QAS30_MINIMAX_MODEL,
        available: true,
        catalogSha256: sha256(serialized),
        catalogCheckedAt: checkedAt,
        providerRequestId: responseRequestId(response),
        httpStatus: 200,
        transportRequestCount: 1,
        automaticRetry: false,
      };
    } finally {
      releaseV53DispatchGuard(guard);
    }
  }

  async invoke(input: Qas30AiProviderInvocation): Promise<Qas30AiProviderResponse> {
    const origin = minimaxOrigin(this.environment);
    const apiKey = this.environment.MINIMAX_API_KEY?.trim();
    if (!apiKey) {
      throw new Qas30AiProviderFailure(
        "QAS30_MINIMAX_UNCONFIGURED",
        "PROVIDER_CONTRACT_FAILURE",
        "MINIMAX_API_KEY is missing",
      );
    }
    let guard: V53DispatchGuard | void = undefined;
    try {
      guard = this.options.verifyDispatch(assertV53DispatchEnvelope(input.dispatch));
      assertV53ProviderSendAuthorized(guard, input.dispatch);
    } catch (error) {
      releaseV53DispatchGuard(guard);
      throw new Qas30AiProviderFailure(
        "QAS30_MINIMAX_DISPATCH_FORBIDDEN",
        "PROVIDER_CONTRACT_FAILURE",
        "MiniMax send is outside the exact active dispatch lease",
        null,
        { cause: error },
      );
    }
    try {
      const messages = promptMessages(
        input.request,
        input.schemaRepairAttempt,
        input.invalidResponseContentSha256,
      );
      const promptSha256 = sha256(canonicalJson(messages));
      const body = buildQas30MiniMaxHttpBody(messages);
      const serializedRequest = canonicalJson(body);
      const requestSha256 = sha256(serializedRequest);
      const started = performance.now();
      let response: Response;
      try {
        const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
        response = await this.fetcher(`${origin}/chat/completions`, {
          method: "POST",
          headers: {
            Accept: "application/json",
            Authorization: `Bearer ${apiKey}`,
            "Content-Type": "application/json",
          },
          body: serializedRequest,
          redirect: "error",
          signal: input.signal ? AbortSignal.any([input.signal, timeout]) : timeout,
        });
      } catch (error) {
        throw new Qas30AiProviderFailure(
          "QAS30_MINIMAX_OUTCOME_UNKNOWN",
          "UNKNOWN_PROVIDER_OUTCOME",
          "MiniMax request may have crossed the provider boundary; replay is forbidden",
          null,
          { cause: error },
        );
      }
      if (response.url && !response.url.startsWith(`${origin}/`)) {
        throw new Qas30AiProviderFailure(
          "QAS30_MINIMAX_REDIRECT_FORBIDDEN",
          "UNKNOWN_PROVIDER_OUTCOME",
          "MiniMax response escaped the official origin",
        );
      }
      const serializedResponse = await readBoundedResponse(response);
      const baseAudit = {
        schemaVersion: QAS30_AI_ATTEMPT_AUDIT_SCHEMA_VERSION,
        provider: "MINIMAX" as const,
        origin,
        model: QAS30_MINIMAX_MODEL,
        providerEpoch: input.request.providerEpoch,
        providerRequestId: responseRequestId(response),
        requestSha256,
        promptSha256,
        responseSha256: sha256(serializedResponse),
        httpStatus: response.status,
        latencyMs: Math.round(performance.now() - started),
        completedAt: this.clock().toISOString(),
        schemaRepairAttempt: input.schemaRepairAttempt,
        store: false as const,
        redaction: "METADATA_ONLY" as const,
      };
      if (!response.ok) {
        const audit: Qas30AiAttemptAudit = {
          ...baseAudit,
          responseContentSha256: sha256(serializedResponse),
          promptTokens: 0,
          completionTokens: 0,
          totalTokens: 0,
        };
        await persistPrivateEvidence(this.options.evidenceSink, privateEvidence({
          provider: "MINIMAX",
          operation: "COMPLETION",
          classification: "HTTP_FAILURE",
          origin,
          endpoint: "/chat/completions",
          dispatch: input.dispatch,
          requestBody: serializedRequest,
          responseBody: serializedResponse,
          httpStatus: response.status,
          providerRequestId: responseRequestId(response),
          capturedAt: audit.completedAt,
        }));
        throw new Qas30AiProviderFailure(
          `QAS30_MINIMAX_HTTP_${response.status}`,
          "HTTP_FAILURE",
          `MiniMax returned HTTP ${response.status}; automatic replay is forbidden`,
          audit,
        );
      }
      let payload: Record<string, unknown> | null = null;
      try {
        payload = plainObject(JSON.parse(serializedResponse));
      } catch {
        // A complete HTTP 2xx response is known and may use the one schema-repair allowance.
      }
      const choices = payload?.choices;
      const usage = plainObject(payload?.usage);
      const choice = Array.isArray(choices) && choices.length === 1 ? plainObject(choices[0]) : null;
      const message = plainObject(choice?.message);
      const content = typeof message?.content === "string" ? message.content : null;
      const promptTokens = usage?.prompt_tokens;
      const completionTokens = usage?.completion_tokens;
      const totalTokens = usage?.total_tokens;
      const validProvenance = payload?.model === QAS30_MINIMAX_MODEL
        && content !== null
        && Number.isSafeInteger(promptTokens) && Number(promptTokens) >= 0
        && Number.isSafeInteger(completionTokens) && Number(completionTokens) >= 0
        && Number.isSafeInteger(totalTokens)
        && Number(totalTokens) === Number(promptTokens) + Number(completionTokens);
      const audit: Qas30AiAttemptAudit = {
        ...baseAudit,
        responseContentSha256: sha256(content ?? serializedResponse),
        promptTokens: validProvenance ? Number(promptTokens) : 0,
        completionTokens: validProvenance ? Number(completionTokens) : 0,
        totalTokens: validProvenance ? Number(totalTokens) : 0,
      };
      let decision: unknown;
      let decisionJsonValid = false;
      if (validProvenance) {
        try {
          decision = JSON.parse(content);
          decisionJsonValid = true;
        } catch {
          // A complete HTTP-success body is durably retained before schema repair.
        }
      }
      const classification = validProvenance && decisionJsonValid
        ? "HTTP_SUCCESS"
        : "KNOWN_SCHEMA_INVALID";
      await persistPrivateEvidence(this.options.evidenceSink, privateEvidence({
        provider: "MINIMAX",
        operation: "COMPLETION",
        classification,
        origin,
        endpoint: "/chat/completions",
        dispatch: input.dispatch,
        requestBody: serializedRequest,
        responseBody: serializedResponse,
        httpStatus: response.status,
        providerRequestId: responseRequestId(response),
        capturedAt: audit.completedAt,
      }));
      if (!validProvenance || !decisionJsonValid) return { kind: "KNOWN_SCHEMA_INVALID", audit };
      return { kind: "DECISION", decision, audit };
    } finally {
      releaseV53DispatchGuard(guard);
    }
  }
}

export interface Qas30AiSelectionInput {
  readonly request: Qas30AiSelectionRequest;
  readonly deepSeekDispatches: readonly V53CommittingDispatchEnvelope[];
  readonly minimaxDispatches: readonly V53CommittingDispatchEnvelope[];
  readonly signal?: AbortSignal;
}

/**
 * C-layer receipt archive boundary. A successful provider decision is not
 * usable by an outer orchestration until this exact redacted receipt commits.
 */
export interface Qas30AiSelectionReceiptSink {
  persist(receipt: Qas30AiSelectionReceipt): Promise<void>;
}

export class Qas30AiSelector {
  constructor(
    private readonly deepSeek: Qas30AiProvider,
    private readonly minimax: Qas30AiProvider | null,
    private readonly receiptSink: Qas30AiSelectionReceiptSink | null = null,
  ) {
    if (deepSeek.provider !== "DEEPSEEK" || (minimax && minimax.provider !== "MINIMAX")) {
      throw new Qas30AiSelectorError("QAS30_AI_PROVIDER_INVALID", "selector providers are invalid");
    }
  }

  private async selectWithProvider(
    provider: Qas30AiProvider,
    request: Qas30AiSelectionRequest,
    dispatches: readonly V53CommittingDispatchEnvelope[],
    prefixAudits: readonly Qas30AiAttemptAudit[],
    signal?: AbortSignal,
  ): Promise<{ decision: Qas30AiSelectionDecision; attempts: readonly Qas30AiAttemptAudit[] }> {
    if (dispatches.length < 1 || dispatches.length > 2) {
      throw new Qas30AiSelectorError(
        "QAS30_AI_DISPATCH_COUNT_INVALID",
        "one initial dispatch and at most one schema-repair dispatch are allowed",
      );
    }
    const attempts = [...prefixAudits];
    const initial = await provider.invoke({
      request,
      dispatch: dispatches[0]!,
      schemaRepairAttempt: 0,
      invalidResponseContentSha256: null,
      ...(signal === undefined ? {} : { signal }),
    });
    attempts.push(validateAudit(initial.audit, provider, request, 0));
    if (initial.kind === "DECISION") {
      try {
        return { decision: validateDecision(initial.decision, request), attempts };
      } catch (error) {
        if (!(error instanceof Qas30AiSelectorError)) throw error;
      }
    }
    if (!dispatches[1]) {
      throw new Qas30AiSelectorError(
        "QAS30_AI_SCHEMA_REPAIR_DISPATCH_MISSING",
        "known HTTP-success schema failure requires one separately authorized repair dispatch",
      );
    }
    const repair = await provider.invoke({
      request,
      dispatch: dispatches[1],
      schemaRepairAttempt: 1,
      invalidResponseContentSha256: initial.audit.responseContentSha256,
      ...(signal === undefined ? {} : { signal }),
    });
    attempts.push(validateAudit(repair.audit, provider, request, 1));
    if (repair.kind !== "DECISION") {
      throw new Qas30AiSelectorError(
        "QAS30_AI_SCHEMA_REPAIR_EXHAUSTED",
        "the single schema-repair attempt did not produce a conforming decision",
      );
    }
    try {
      return { decision: validateDecision(repair.decision, request), attempts };
    } catch (error) {
      throw new Qas30AiSelectorError(
        "QAS30_AI_SCHEMA_REPAIR_EXHAUSTED",
        "the single schema-repair attempt produced a nonconforming decision",
        { cause: error },
      );
    }
  }

  async select(input: Qas30AiSelectionInput): Promise<Qas30AiSelectionReceipt> {
    assertQas30AiSelectionRequest(input.request);
    const requestSha256 = sha256(canonicalJson(input.request));
    let selected: {
      decision: Qas30AiSelectionDecision;
      attempts: readonly Qas30AiAttemptAudit[];
    };
    let provider = this.deepSeek;
    let fallbackFrom: "DEEPSEEK_EXPLICIT_QUOTA_EXHAUSTED" | null = null;
    try {
      selected = await this.selectWithProvider(
        this.deepSeek,
        input.request,
        input.deepSeekDispatches,
        [],
        input.signal,
      );
    } catch (error) {
      if (!(error instanceof Qas30AiProviderFailure)
        || error.category !== "EXPLICIT_QUOTA_EXHAUSTED") throw error;
      if (!this.minimax) {
        throw new Qas30AiSelectorError(
          "QAS30_MINIMAX_FALLBACK_UNAVAILABLE",
          "DeepSeek quota is exhausted but the governed MiniMax fallback is unavailable",
          { cause: error },
        );
      }
      provider = this.minimax;
      fallbackFrom = "DEEPSEEK_EXPLICIT_QUOTA_EXHAUSTED";
      const quotaAudit = error.audit
        ? validateAudit(error.audit, this.deepSeek, input.request, 0)
        : null;
      selected = await this.selectWithProvider(
        this.minimax,
        input.request,
        input.minimaxDispatches,
        quotaAudit ? [quotaAudit] : [],
        input.signal,
      );
    }
    const decisionSha256 = sha256(canonicalJson(selected.decision));
    const receipt: Qas30AiSelectionReceipt = {
      schemaVersion: QAS30_AI_SELECTION_RECEIPT_SCHEMA_VERSION,
      stage: QAS30_AI_STAGE,
      targetStage: QAS30_AI_TARGET_STAGE,
      runId: input.request.runId,
      blockId: input.request.blockId,
      blockBatchIndex: QAS30_AI_BLOCK_BATCH_INDEX,
      requestSha256,
      decisionSha256,
      activeCalibrationSha256: input.request.activeCalibrationSha256,
      providerEpoch: input.request.providerEpoch,
      provider: provider.provider,
      model: provider.model,
      fallbackFrom,
      decision: selected.decision,
      attempts: selected.attempts,
    };
    if (this.receiptSink) {
      try {
        await this.receiptSink.persist(receipt);
      } catch (error) {
        throw new Qas30AiProviderFailure(
          "QAS30_AI_SELECTION_RECEIPT_PERSIST_FAILED",
          "UNKNOWN_PROVIDER_OUTCOME",
          "The selected provider outcome is not usable until its receipt is durably archived",
          null,
          { cause: error },
        );
      }
    }
    return receipt;
  }
}

export function qas30FeasibleBundleForDecision(
  request: Qas30AiSelectionRequest,
  decision: Qas30AiSelectionDecision,
): Qas30AiFeasibleBundle {
  assertQas30AiSelectionRequest(request);
  const validated = validateDecision(decision, request);
  return request.feasibleBundles.find((bundle) => bundle.bundleId === validated.selectedBundleId)!;
}
