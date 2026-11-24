"""Turns user requests plus detected hardware into concrete run settings.

Shared by the CLI and the GUI so both make identical decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from speech2note.config import EngineConfig
from speech2note.diarization_models import speaker_support_status
from speech2note.engine import model_source
from speech2note.hardware import HardwareInfo, WorkerPlan, plan_workers, resolve_device
from speech2note.markdown_writer import OutputPathAllocator

DEFAULT_OUTPUT_DIR = "notes"


@dataclass(frozen=True)
class BatchPlan:
    """Resolved engine settings and worker count for a batch run."""

    engine: EngineConfig
    workers: int


@dataclass(frozen=True)
class SystemSummary:
    """Hardware and the settings that would be used (what ``speech2note info`` shows)."""

    hw: HardwareInfo
    model: str
    device: str
    compute_type: str
    plan: WorkerPlan
    speakers: str
    model_source: str = ""

    def rows(self) -> List[Tuple[str, str]]:
        """Label/value pairs ready for display."""
        hw = self.hw
        gpu = "none" if not hw.has_cuda else f"{hw.cuda_devices} (free memory: {hw.gpu_free_mb or '?'} MB)"
        return [
            ("CPU cores", str(hw.cpu_cores)),
            ("Available RAM", f"{hw.ram_available_mb} MB"),
            ("CUDA GPUs", gpu),
            ("Model", f"{self.model} ({self.model_source})" if self.model_source else self.model),
            ("Device", self.device),
            ("Compute type", self.compute_type),
            ("Workers (auto)",
             f"{self.plan.workers} (CPU threads per worker: {self.plan.cpu_threads})"),
            ("Speaker identification", self.speakers),
        ]


def plan_batch(
    engine: EngineConfig, requested_workers: Optional[int], n_files: int, hw: HardwareInfo
) -> BatchPlan:
    """Resolve device, compute type, workers and CPU threads for a batch run."""
    device, compute_type = resolve_device(engine.device, hw, engine.compute_type)
    plan = plan_workers(requested_workers, n_files, hw, engine.model_size, device)
    resolved = replace(engine, device=device, compute_type=compute_type, cpu_threads=plan.cpu_threads)
    return BatchPlan(resolved, plan.workers)


def plan_live(engine: EngineConfig, hw: HardwareInfo) -> EngineConfig:
    """Resolve device and compute type for live mode (one worker gets all cores)."""
    device, compute_type = resolve_device(engine.device, hw, engine.compute_type)
    return replace(engine, device=device, compute_type=compute_type, cpu_threads=hw.cpu_cores)


def summarize_system(hw: HardwareInfo, model: str, requested_device: str) -> SystemSummary:
    """Describe what auto-configuration would choose on this machine."""
    device, compute_type = resolve_device(requested_device, hw)
    plan = plan_workers(None, hw.cpu_cores, hw, model, device)
    return SystemSummary(hw, model, device, compute_type, plan, speaker_support_status(), model_source(model))


def resolve_live_output(requested: Optional[Path], overwrite: bool) -> Path:
    """Pick the live note path: the requested one or ``notes/live_<timestamp>.md``."""
    path = requested or Path(DEFAULT_OUTPUT_DIR) / f"live_{datetime.now():%Y%m%d_%H%M%S}.md"
    return OutputPathAllocator(path.parent, overwrite).reserve(path)
