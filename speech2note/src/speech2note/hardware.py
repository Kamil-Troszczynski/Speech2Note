"""Hardware detection and device / worker planning."""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from typing import NamedTuple, Optional, Tuple

from speech2note.exceptions import ConfigError

logger = logging.getLogger(__name__)

CONSERVATIVE_RAM_MB = 2048
DEFAULT_GPU_FREE_MB = 4096
GPU_MAX_AUTO_WORKERS = 2
DEFAULT_MODEL_MEMORY_MB = 3000

# Rough memory footprint (MB) of a loaded model including inference overhead.
MODEL_MEMORY_MB = {
    "tiny": 400,
    "base": 500,
    "small": 1000,
    "medium": 2600,
    "large": 5000,
    "turbo": 3000,
    "distil": 3000,
}


@dataclass(frozen=True)
class HardwareInfo:
    """Snapshot of the machine's resources."""

    cpu_cores: int
    ram_available_mb: int
    cuda_devices: int = 0
    gpu_free_mb: Optional[int] = None
    physical_cores: Optional[int] = None

    @property
    def has_cuda(self) -> bool:
        return self.cuda_devices > 0

    @property
    def compute_threads(self) -> int:
        """Threads worth using for inference: one per physical core.

        Whisper keeps a core's arithmetic units busy, so a second (hyper-threaded) thread on it only
        competes for them: 12 threads on 6 cores took twice as long as 6, with the same text.
        """
        return min(self.physical_cores or self.cpu_cores, self.cpu_cores)


class WorkerPlan(NamedTuple):
    """Number of parallel workers and CPU threads given to each of them."""

    workers: int
    cpu_threads: int


def estimate_model_memory_mb(model_size: str) -> int:
    """Estimate memory needed by one loaded model instance."""
    for prefix, megabytes in MODEL_MEMORY_MB.items():
        if model_size.startswith(prefix):
            return megabytes
    return DEFAULT_MODEL_MEMORY_MB


def detect_cuda_devices() -> int:
    """Return the number of CUDA devices visible to CTranslate2 (0 on any failure)."""
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count())
    except Exception:  # missing package, driver problems, unsupported build
        return 0


def detect_physical_cores() -> Optional[int]:
    """Return the number of physical CPU cores or None if it cannot be determined."""
    try:
        import psutil

        return psutil.cpu_count(logical=False)
    except ImportError:
        return None


def detect_ram_available_mb() -> int:
    """Return available RAM in MB, falling back to a conservative value."""
    try:
        import psutil

        return int(psutil.virtual_memory().available // (1024 * 1024))
    except ImportError:
        pass
    try:
        return int(os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024))
    except (ValueError, OSError, AttributeError):
        logger.debug("Could not determine available RAM, assuming %d MB.", CONSERVATIVE_RAM_MB)
        return CONSERVATIVE_RAM_MB


def detect_gpu_free_mb() -> Optional[int]:
    """Return free VRAM of the first GPU via ``nvidia-smi`` or None if unavailable."""
    try:
        output = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout
        return int(output.splitlines()[0].strip())
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def detect_hardware() -> HardwareInfo:
    """Detect the resources of the current machine."""
    cuda_devices = detect_cuda_devices()
    return HardwareInfo(
        cpu_cores=os.cpu_count() or 1,
        ram_available_mb=detect_ram_available_mb(),
        cuda_devices=cuda_devices,
        gpu_free_mb=detect_gpu_free_mb() if cuda_devices else None,
        physical_cores=detect_physical_cores(),
    )


def resolve_device(requested: str, hw: HardwareInfo, compute_type: str = "auto") -> Tuple[str, str]:
    """Choose ``(device, compute_type)`` from the request and available hardware."""
    if requested == "cuda" and not hw.has_cuda:
        logger.warning("--device cuda requested but no NVIDIA GPU was detected. Using CPU (int8).")
        return "cpu", "int8"
    use_cuda = hw.has_cuda and requested in ("auto", "cuda")
    device = "cuda" if use_cuda else "cpu"
    if compute_type != "auto":
        return device, compute_type
    return device, "float16" if use_cuda else "int8"


def plan_workers(
    requested: Optional[int], n_files: int, hw: HardwareInfo, model_size: str, device: str = "cpu"
) -> WorkerPlan:
    """Decide how many workers to run and how many CPU threads each one gets."""
    if requested is not None and requested < 1:
        raise ConfigError("The number of workers must be >= 1.")
    n_files = max(1, n_files)
    if requested is None:
        workers = _auto_workers(n_files, hw, model_size, device)
    else:
        workers = min(requested, n_files)
        if requested > hw.cpu_cores:
            logger.warning(
                "Number of workers (%d) exceeds the number of CPU cores (%d).", requested, hw.cpu_cores
            )
    return WorkerPlan(workers, max(1, hw.compute_threads // workers))


def _auto_workers(n_files: int, hw: HardwareInfo, model_size: str, device: str) -> int:
    model_mb = estimate_model_memory_mb(model_size)
    if device == "cuda":
        free_mb = hw.gpu_free_mb if hw.gpu_free_mb is not None else DEFAULT_GPU_FREE_MB
        limit = min(free_mb // model_mb, GPU_MAX_AUTO_WORKERS)
    else:
        limit = min(hw.cpu_cores // 4, hw.ram_available_mb // model_mb)
    return max(1, min(limit, n_files))
