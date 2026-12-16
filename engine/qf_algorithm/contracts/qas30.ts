export const QAS30_PROTOCOL_SCHEMA_VERSION = "qf.qas30.protocol.v1" as const;
export const EXPERIMENT_REGISTRY_SCHEMA_VERSION = "qf.experiment-registry.v1" as const;
export const LIVE_BATCH_SCHEMA_VERSION = "qf.qas30.live-batch.v1" as const;
export const BATCH_SUBMIT_RECEIPT_SCHEMA_VERSION = "qf.qas30.batch-submit-receipt.v1" as const;
export const QUERY_OBSERVATION_SCHEMA_VERSION = "qf.qas30.query-observation.v1" as const;
export const QAS30_CANDIDATE_SPEC_SCHEMA_VERSION = "qf.qas30.candidate-spec.v1" as const;
export const QAS30_LOGICAL_CIRCUIT_INPUT_SCHEMA_VERSION =
  "qf.qas30.logical-circuit-input.v1" as const;

export const QAS30_TARGET = "tianyan176" as const;
export const QAS30_BATCH_CIRCUIT_COUNT = 5 as const;
export const QAS30_SHOTS_PER_CIRCUIT = 1_000 as const;
export const QAS30_LOCAL_READY_STATE = "READY_FOR_K0" as const;
export const QAS30_HARDWARE_SCORE_COMPONENTS = [
  "localValidationLoss",
  "quboObjectiveDegradation",
  "infeasibleRate",
  "compiledDepth",
  "twoQubitGates",
  "swapCount",
  "calibrationNoiseProxy",
] as const;
export const QAS30_PREDICTOR_FEATURE_WHITELIST = [
  "localValidationLoss",
  "quboObjectiveDegradation",
  "compiledDepth",
  "twoQubitGates",
  "swapCount",
  "calibrationNoiseProxy",
] as const;

export const EXPERIMENT_EVIDENCE_ROLES = [
  "DIRECT_EVIDENCE",
  "EXPLORATORY_EVIDENCE",
  "BOUNDARY_EVIDENCE",
  "DESIGN_READY",
] as const;
export type ExperimentEvidenceRole = (typeof EXPERIMENT_EVIDENCE_ROLES)[number];

export const QAS30_STAGES = ["R1", "R2_AI", "R2_FIXED", "R2_RANDOM"] as const;
export type Qas30Stage = (typeof QAS30_STAGES)[number];

export const QAS30_BATCH_STATES = [
  "READY_FOR_K0",
  "READY_FOR_FIRST_SUBMIT",
  "QUERY_IDS_PERSISTED",
  "PARTIAL_UNKNOWN",
  "IDENTITY_MISMATCH",
  "UNKNOWN_PROVIDER_OUTCOME",
] as const;
export type Qas30BatchState = (typeof QAS30_BATCH_STATES)[number];

export const QAS30_PROTOCOL_STATES = [
  "DESIGN_FROZEN",
  "LOCAL_INPUTS_READY",
  "READY_FOR_K0",
  "K0_CAPTURED",
  "READY_FOR_FIRST_SUBMIT",
  "QUERY_IDS_PERSISTED",
  "RESULTS_OBSERVED",
  "READY_FOR_NEXT_CALIBRATION",
  "CALIBRATION_CAPTURED",
  "PARTIAL_UNKNOWN",
  "UNKNOWN_PROVIDER_OUTCOME",
  "IDENTITY_MISMATCH",
  "QAS30_BATCH_MAPPING_INFEASIBLE",
  "EXPERIMENT_COMPLETE",
] as const;
export type Qas30ProtocolState = (typeof QAS30_PROTOCOL_STATES)[number];

export type Qas30CandidateId = `C${string}`;
export type Sha256Hex = string;
export type GitCommitSha = string;

export interface ExperimentSourceCopy {
  readonly sourcePath: string;
  readonly copiedPath: string;
  readonly sourceSha256: Sha256Hex;
  readonly copiedSha256: Sha256Hex;
  readonly bytes: number;
  readonly license: string;
  readonly redactionStatus: "NOT_REQUIRED" | "APPLIED" | "REVIEWED";
}

export interface ExperimentRegistryRecord {
  readonly schemaVersion: typeof EXPERIMENT_REGISTRY_SCHEMA_VERSION;
  readonly experimentId: string;
  readonly chapter: number;
  readonly claimIds: readonly string[];
  readonly evidenceRole: ExperimentEvidenceRole;
  readonly scientificStatus: string;
  readonly executionStatus: string;
  readonly archiveStatus: string;
  readonly releaseStatus: string;
  readonly runId: string | null;
  readonly dataEpoch: string | null;
  readonly backend: string;
  readonly queryIds: readonly string[];
  readonly parentArtifactSha256s: readonly Sha256Hex[];
  readonly sourceCommitSha: GitCommitSha;
  readonly sourceCopies: readonly ExperimentSourceCopy[];
}

export interface Qas30Candidate {
  readonly schemaVersion: typeof QAS30_CANDIDATE_SPEC_SCHEMA_VERSION;
  readonly candidateId: Qas30CandidateId;
  readonly messageLayers: number;
  readonly reuploadCount: number;
  readonly rotationAxis: "RX" | "RY" | "RZ";
  readonly messageGate: string;
  readonly initialization: string;
  readonly readout: string;
  readonly scientificStatus: "FROZEN_LOCAL_INPUT" | "PROTOCOL_IMPLEMENTATION_FIXTURE";
  readonly candidateSpecSha256: Sha256Hex;
}

export interface Qas30LogicalCircuitInput {
  readonly schemaVersion: typeof QAS30_LOGICAL_CIRCUIT_INPUT_SCHEMA_VERSION;
  readonly candidateId: Qas30CandidateId;
  readonly candidateSpecSha256: Sha256Hex;
  readonly canonicalIrSha256: Sha256Hex;
  readonly canonicalIrArtifactSha256: Sha256Hex;
  readonly parentModelSha256: Sha256Hex;
  readonly qcis: string;
  readonly qcisSha256: Sha256Hex;
  readonly logicalMeasurementOrder: readonly ["Q0", "Q1", "Q2", "Q3", "Q4", "Q5"];
  readonly scientificStatus: "FROZEN_LOCAL_INPUT" | "PROTOCOL_IMPLEMENTATION_FIXTURE";
}

export interface Qas30HardwareScoreComponents {
  readonly localValidationLoss: number;
  readonly quboObjectiveDegradation: number;
  readonly infeasibleRate: number;
  readonly compiledDepth: number;
  readonly twoQubitGates: number;
  readonly swapCount: number;
  readonly calibrationNoiseProxy: number;
}

export interface Qas30CircuitBinding {
  readonly candidateId: Qas30CandidateId;
  readonly qcis: string;
  readonly qcisSha256: Sha256Hex;
  readonly regular: true;
  readonly regularityReceiptSha256: Sha256Hex;
  readonly measurementPhysicalOrder: readonly [string, string, string, string, string, string];
}

export interface Qas30LiveBatch {
  readonly schemaVersion: typeof LIVE_BATCH_SCHEMA_VERSION;
  readonly protocolVersion: typeof QAS30_PROTOCOL_SCHEMA_VERSION;
  readonly runId: string;
  readonly batchId: string;
  readonly stage: Qas30Stage;
  readonly target: typeof QAS30_TARGET;
  readonly shots: typeof QAS30_SHOTS_PER_CIRCUIT;
  readonly state: "READY_FOR_FIRST_SUBMIT";
  readonly sourceCommitSha: GitCommitSha;
  readonly k0ConfigSha256: Sha256Hex;
  readonly mappingSnapshotSha256: Sha256Hex;
  readonly commonMeasurementPhysicalOrder: readonly [
    string,
    string,
    string,
    string,
    string,
    string,
  ];
  readonly candidateIds: readonly [
    Qas30CandidateId,
    Qas30CandidateId,
    Qas30CandidateId,
    Qas30CandidateId,
    Qas30CandidateId,
  ];
  readonly circuits: readonly [
    Qas30CircuitBinding,
    Qas30CircuitBinding,
    Qas30CircuitBinding,
    Qas30CircuitBinding,
    Qas30CircuitBinding,
  ];
}

export interface Qas30QueryBinding {
  readonly candidateId: Qas30CandidateId;
  readonly qcisSha256: Sha256Hex;
  readonly queryId: string;
  readonly position: number;
}

export interface Qas30BatchSubmitReceipt {
  readonly schemaVersion: typeof BATCH_SUBMIT_RECEIPT_SCHEMA_VERSION;
  readonly runId: string;
  readonly batchId: string;
  readonly target: typeof QAS30_TARGET;
  readonly shots: typeof QAS30_SHOTS_PER_CIRCUIT;
  readonly requestSha256: Sha256Hex;
  readonly batchSha256: Sha256Hex;
  readonly providerRequestSha256: Sha256Hex;
  readonly providerResponseSha256: Sha256Hex;
  readonly providerHttpStatus: number;
  readonly providerQueryIds: readonly string[];
  readonly state:
    | "QUERY_IDS_PERSISTED"
    | "PARTIAL_UNKNOWN"
    | "IDENTITY_MISMATCH"
    | "UNKNOWN_PROVIDER_OUTCOME";
  readonly transportRequestCount: 1;
  readonly queryBindings: readonly Qas30QueryBinding[];
  readonly resubmitAllowed: false;
  readonly persistedAt: string;
}

export interface Qas30QueryObservation {
  readonly schemaVersion: typeof QUERY_OBSERVATION_SCHEMA_VERSION;
  readonly runId: string;
  readonly batchId: string;
  readonly queryId: string;
  readonly requestSha256: Sha256Hex;
  readonly providerRequestSha256: Sha256Hex;
  readonly providerHttpStatus: number;
  readonly state: "PENDING" | "COMPLETED" | "FAILED" | "UNKNOWN_RESPONSE";
  readonly transportRequestCount: 1;
  readonly queryAgainAllowed: boolean;
  readonly resubmitAllowed: false;
  readonly observedAt: string;
  readonly providerPayload: unknown;
}

export interface Qas30BudgetManifest {
  readonly primary: { readonly calls: 5; readonly circuits: 25; readonly shots: 25_000 };
  readonly defaultTotal: { readonly calls: 108; readonly circuits: 540; readonly shots: 717_750 };
  readonly maximumTotal: { readonly calls: 158; readonly circuits: 790; readonly shots: 967_750 };
}
