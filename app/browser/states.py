from enum import StrEnum


class WorkerState(StrEnum):
    STARTING = "starting"
    READY = "ready"
    BUSY = "busy"
    RECOVERING = "recovering"
    FAILED = "failed"


class SubmissionState(StrEnum):
    PRE_SUBMIT = "pre_submit"
    SUBMITTED = "submitted"
    REJECTED = "rejected"
    STREAMING = "streaming"
    COMPLETED = "completed"
