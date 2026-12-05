"""Domain exceptions for VIGIL AI pipeline and services."""


class VigilError(Exception):
    """Base exception for VIGIL AI."""


class DuplicateConversationError(VigilError):
    """Raised when attempting to insert a duplicate conversation ID."""


class ConversationConflictError(VigilError):
    """Raised when a conversation ID is reused for a different request."""


class PipelineValidationError(VigilError):
    """Raised when ingestion schema validation fails."""


class EvaluationFailureError(VigilError):
    """Raised when an evaluator or pipeline stage fails during execution."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(message)


class InvariantViolationError(VigilError):
    """Raised when a non-negotiable safety or engineering invariant is violated."""


class PolicyNotFoundError(VigilError):
    """Raised when a requested policy cannot be located."""


class PolicyConflictError(VigilError):
    """Raised when a policy changed since the caller read its version."""


class SearchQueryTooLongError(VigilError):
    """Raised when a literal conversation search exceeds its configured limit."""


class CSVExportLimitError(VigilError):
    """Raised when an export would exceed its configured row limit."""
