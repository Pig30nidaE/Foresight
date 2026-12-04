"""Small-scope timing and provenance, not a production latency certification."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from importlib.metadata import version
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import time
from typing import Iterator


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Timings:
    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.stages: list[dict] = []

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started = time.perf_counter()
        status = "failed"
        try:
            yield
            status = "ok"
        finally:
            self.stages.append({"stage": name, "seconds": time.perf_counter() - started,
                                "status": status})

    def snapshot(self) -> dict:
        memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        child_memory = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        return {"stages": list(self.stages), "elapsed_seconds": time.perf_counter() - self.started,
                "process_peak_rss_bytes": memory if sys.platform == "darwin" else memory * 1024,
                "terminated_child_peak_rss_bytes": child_memory if sys.platform == "darwin" else child_memory * 1024,
                "memory_scope": "separate Python and largest terminated child peaks; not concurrent total",
                "time_scope": "pilot entry through report and artifact writes; interpreter/import startup excluded",
                "cost": {"currency_cost": None, "reason": "local CPU execution; no price model configured"},
                "concurrency": 1, "requests": 1,
                "percentiles": None, "percentile_reason": "one pilot request is not a latency distribution",
                "latency_gate": "not_evaluated", "gpu": "not_used"}


def provenance(root: Path) -> dict:
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, text=True,
                              capture_output=True, check=False)
    source = Path(__file__).parent
    paths = sorted(p for p in source.rglob("*") if p.is_file()
                   and ".venv" not in p.parts and "__pycache__" not in p.parts
                   and (p.suffix in {".py", ".json", ".toml"} or p.name in {"uv.lock", ".python-version"}))
    return {"code_revision": revision.stdout.strip() if revision.returncode == 0 else None,
            "code_identity": "revision plus exact source checksums (uncommitted code included)",
            "source_sha256": {str(p.relative_to(root)): file_hash(p) for p in paths},
            "python": sys.version, "dependencies": {"chess": version("chess"), "pytest": version("pytest")},
            "hardware": {"platform": platform.platform(), "machine": platform.machine(),
                         "processor": platform.processor(), "logical_cpus": os.cpu_count()},
            "numeric_reproducibility": "Single-thread fixed-node searches with cleared engine state; wall time is not deterministic. Bootstrap/sampling seed fixed. Engine/network/binary changes invalidate labels."}
