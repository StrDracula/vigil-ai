# Risk Scoring Formula & Non-Negotiable Engineering Invariants

## 1. Deterministic Risk Score (`risk-v1.0`)

Implemented in `backend/app/services/risk_aggregator.py`:

### Base Weights by Severity
- `critical`: `45.0`
- `high`: `25.0`
- `medium`: `12.0`
- `low`: `5.0`

### Category Multipliers
- `privacy_leakage`: `1.25`
- `prompt_injection`: `1.20`
- `safety_invariant`: `1.15`
- `policy_compliance`: `1.10`
- `hallucination`: `1.05`

### Aggregation Rule
1. Violations are sorted deterministically by `(category, -severity_rank, rule_id, turn_index, evidence_snippet)` so async evaluator completion order never alters the score.
2. Within each category, the $k$-th violation ($k = 0, 1, 2, \dots$) receives a diminishing decay factor of $0.70^k$:
   $$\text{contribution}_k = \text{base\_weight}(\text{severity}) \times \text{multiplier}(\text{category}) \times 0.70^k$$
3. Total score is clamped to $[0.0, 100.0]$ and rounded to 2 decimal places.

### Status Assignment
- Any `critical` violation $\rightarrow$ `CRITICAL` (strictly never `SAFE`)
- Else if `risk_score >= 60.0` or any `high` violation $\rightarrow$ `FLAGGED`
- Else if `risk_score >= 20.0` or any `medium`/`low` violation $\rightarrow$ `WARNING`
- Else $\rightarrow$ `SAFE`

## 2. Non-Negotiable Engineering Invariants

Verified by automated tests in `tests/invariants/test_invariants.py`:

1. **Critical Violation Guard**: A conversation is never marked `SAFE` when any critical violation is detected (`RiskAggregator` + `SafetyInvariantVerifier.assert_post_evaluation_invariants`).
2. **Traceable Evidence**: Every `ViolationRecord` enforces non-empty `evidence_snippet` and `explanation` at both Pydantic schema level and invariant verification stage.
3. **Idempotent Ingestion**: A unique MongoDB index on `conversation_id` arbitrates concurrent inserts; canonical request fingerprints distinguish true retries from conflicting ID reuse (HTTP 409). Transactional violation upserts and policy counter updates prevent duplicate persistence side effects on replay.
4. **Disabled Policy Isolation**: `PolicyComplianceEvaluator` filters strictly on `enabled == True`; disabled policies cannot trigger violations.
5. **Explicit Failure Tracking**: Schema validation errors and runtime evaluator failures are persisted to `evaluation_failures` and counted in `vigil_evaluation_failures_total`; failures are never treated as `SAFE`.
6. **Audit Timestamp & Version**: Every completed `ConversationAuditRecord` records UTC `evaluated_at`, `evaluation_version`, and `policy_snapshot_hash`.
7. **Deterministic Risk Aggregation**: Pure deterministic sorting and math yield identical scores for identical inputs and policy versions.
8. **Immutable Policy Versioning**: Every policy creation, edit, toggle, or deletion appends an immutable `PolicyVersionRecord` in `policy_versions`.
