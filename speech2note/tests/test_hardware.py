"""Device resolution and worker planning (hardware.py) with synthetic HardwareInfo."""

from __future__ import annotations

import logging
import sys

import pytest

from speech2note.exceptions import ConfigError
from speech2note.hardware import (
    GPU_MAX_AUTO_WORKERS,
    HardwareInfo,
    detect_hardware,
    detect_ram_available_mb,
    estimate_model_memory_mb,
    plan_workers,
    resolve_device,
)

CPU_ONLY = HardwareInfo(cpu_cores=4, ram_available_mb=8000)
GPU = HardwareInfo(cpu_cores=8, ram_available_mb=16000, cuda_devices=1, gpu_free_mb=6000)
BIG = HardwareInfo(cpu_cores=12, ram_available_mb=32000)
HW_LOGGER = "speech2note.hardware"




def test_auto_without_gpu_uses_cpu_int8():
    assert resolve_device("auto", CPU_ONLY) == ("cpu", "int8")


def test_auto_with_gpu_uses_cuda_float16():
    assert resolve_device("auto", GPU) == ("cuda", "float16")


def test_forced_cuda_without_gpu_falls_back_to_cpu_with_warning(caplog):
    with caplog.at_level(logging.WARNING, logger=HW_LOGGER):
        device, compute = resolve_device("cuda", CPU_ONLY)

    assert (device, compute) == ("cpu", "int8")
    assert any("cuda" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("hw", [CPU_ONLY, GPU])
def test_explicit_cpu_request_ignores_gpu(hw):
    assert resolve_device("cpu", hw) == ("cpu", "int8")


@pytest.mark.parametrize("hw, device", [(CPU_ONLY, "cpu"), (GPU, "cuda")])
def test_explicit_compute_type_is_respected(hw, device):
    assert resolve_device("auto", hw, "float32") == (device, "float32")



def test_auto_on_small_machine_uses_one_worker():
    plan = plan_workers(None, 10, CPU_ONLY, "small")

    assert plan.workers == 1
    assert plan.cpu_threads == 4


def test_auto_on_larger_machine_scales_workers_by_cores():
    plan = plan_workers(None, 10, BIG, "small")

    assert plan.workers == 3
    assert plan.cpu_threads == 4


def test_very_low_ram_still_gives_one_worker():
    plan = plan_workers(None, 10, HardwareInfo(cpu_cores=16, ram_available_mb=50), "large-v3")

    assert plan.workers == 1


@pytest.mark.parametrize("cores", [1, 2])
def test_tiny_machines_get_at_least_one_cpu_thread(cores):
    plan = plan_workers(None, 5, HardwareInfo(cpu_cores=cores, ram_available_mb=8000), "small")

    assert plan.workers >= 1
    assert plan.cpu_threads >= 1


@pytest.mark.parametrize("cores", [1, 2, 3, 4, 8, 16])
@pytest.mark.parametrize("ram_mb", [0, 500, 4000, 64000])
@pytest.mark.parametrize("requested", [None, 1, 3])
def test_plan_never_yields_zero_workers_or_threads(cores, ram_mb, requested):
    hw = HardwareInfo(cpu_cores=cores, ram_available_mb=ram_mb)

    plan = plan_workers(requested, 7, hw, "medium")

    assert plan.workers >= 1
    assert plan.cpu_threads >= 1


def test_requested_workers_are_clipped_to_number_of_files():
    plan = plan_workers(8, 2, HardwareInfo(cpu_cores=16, ram_available_mb=64000), "tiny")

    assert plan.workers == 2


def test_requested_more_than_cores_logs_warning(caplog):
    hw = HardwareInfo(cpu_cores=4, ram_available_mb=64000)

    with caplog.at_level(logging.WARNING, logger=HW_LOGGER):
        plan = plan_workers(8, 20, hw, "tiny")

    assert plan.workers == 8
    assert any("CPU cores" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("requested", [None, 1, 4])
def test_single_file_always_gets_one_worker(requested):
    plan = plan_workers(requested, 1, BIG, "tiny")

    assert plan.workers == 1


def test_gpu_auto_workers_limited_by_free_vram():
    hw = HardwareInfo(cpu_cores=16, ram_available_mb=64000, cuda_devices=1, gpu_free_mb=2000)

    plan = plan_workers(None, 10, hw, "large-v3", device="cuda")

    assert plan.workers == 1  # 2000 MB free cannot hold a 5000 MB model


def test_gpu_auto_workers_capped_at_maximum_even_with_lots_of_vram():
    hw = HardwareInfo(cpu_cores=16, ram_available_mb=64000, cuda_devices=1, gpu_free_mb=40000)

    plan = plan_workers(None, 10, hw, "small", device="cuda")

    assert plan.workers == GPU_MAX_AUTO_WORKERS


def test_gpu_with_unknown_free_memory_uses_default_budget():
    hw = HardwareInfo(cpu_cores=16, ram_available_mb=64000, cuda_devices=1, gpu_free_mb=None)

    plan = plan_workers(None, 10, hw, "tiny", device="cuda")

    assert 1 <= plan.workers <= GPU_MAX_AUTO_WORKERS


@pytest.mark.parametrize(
    "model, expected",
    [("tiny", 400), ("small.en", 1000), ("large-v3", 5000), ("distil-large-v3", 3000),
     ("/models/custom", 3000)],
)
def test_model_memory_estimate(model, expected):
    assert estimate_model_memory_mb(model) == expected




def test_detect_hardware_returns_sane_values():
    hw = detect_hardware()

    assert hw.cpu_cores >= 1
    assert hw.ram_available_mb > 0
    assert hw.cuda_devices >= 0
    if hw.cuda_devices == 0:
        assert hw.gpu_free_mb is None
    assert hw.has_cuda == (hw.cuda_devices > 0)


def test_ram_detection_falls_back_without_psutil(monkeypatch):
    monkeypatch.setitem(sys.modules, "psutil", None)  # makes `import psutil` raise ImportError

    ram = detect_ram_available_mb()

    assert ram > 0


@pytest.mark.parametrize("requested", [0, -3])
def test_non_positive_requested_workers_raise_config_error(requested):
    with pytest.raises(ConfigError):
        plan_workers(requested, 5, CPU_ONLY, "small")


@pytest.mark.parametrize("physical, n_files, workers, threads", [
    (6, 1, 1, 6),       # hyper-threading: one thread per physical core
    (6, 3, 3, 2),       # shared between workers
    (None, 1, 1, 12),   # unknown: all logical cores
    (16, 1, 1, 12),     # never more than the logical cores available
])
def test_threads_follow_physical_cores(physical, n_files, workers, threads):
    hw = HardwareInfo(cpu_cores=12, ram_available_mb=32000, physical_cores=physical)

    assert plan_workers(None, n_files, hw, "small") == (workers, threads)
