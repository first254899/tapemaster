from dataclasses import dataclass, field
from pathlib import Path

from .types import MediaInfo, Segment


@dataclass(eq=False)
class Job:
    path: Path
    status: str = "queued"
    info: MediaInfo | None = None
    segments: list[Segment] = field(default_factory=list)
    output: list[Path] = field(default_factory=list)
    pending_formats: tuple[str, ...] = ()
    error: str = ""


class JobQueue:
    def __init__(self) -> None:
        self.jobs: list[Job] = []
        self.active: Job | None = None

    def add(self, path: Path) -> Job:
        job = Job(path)
        self.jobs.append(job)
        return job

    def remove(self, job: Job) -> None:
        if job is not self.active:
            self.jobs.remove(job)

    def start_next(self) -> Job | None:
        if self.active is not None:
            raise RuntimeError("A job is already running")
        self.active = next((job for job in self.jobs if job.status == "queued"), None)
        if self.active is not None:
            self.active.status = "working"
        return self.active

    def finish(self, status: str, error: str = "") -> None:
        if self.active is None:
            raise RuntimeError("No active job")
        self.active.status = status
        self.active.error = error
        self.active = None
