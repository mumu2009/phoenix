#!/usr/bin/env python3
"""
remote_training_orchestrator.py

Remote training orchestrator for a single Windows/Linux host behind VPN,
designed to be copy-pasted by a low-skill operator and run with one command.

Hardware target (per user request):
  - 2x Intel Xeon E5-2680 v4  (<= 56 vCPU threads)
  - 128 GB RAM
  - NVIDIA GTX 1680 Super 6 GB
  - ~7 TB SATA storage
  - No RDK X5 / NPU on the remote

Default pipeline (--pipeline multimodal, CURRENT):
  1. Check environment / CUDA.
  2. Optionally download Tiny-ImageNet-200 + MUSAN 16 kHz.
  3. Prepare LLaVA-1.5 vision tower + Qwen2-Audio tower (NOT ViT-G / I-JEPA).
  4. Start multimodal_encdec_server.py (:8085).
  5. Train image/audio decoders (4096-d unit query <-> media) on CUDA.
  6. Train unit-query aligner vs llama3.1 /phx/enc (main-chain signal matrix).
  7. Optional Phoenix runtime hyper-parameter tuning.

Legacy pipeline (--pipeline legacy-additive):
  Old ResNet18 / 1D-audio additive autoencoder path (concept dim 128) kept for
  BPU edge artifacts only.  Do not use it as the active multimodal stack.

Concurrency / OOM policy (6 GB card):
  - Only one GPU training job at a time (image decoder, then audio, then align).
  - Encoder preparation prefers CPU; decoder/align use CUDA + AMP.
  - Watchdog pauses new work if RAM > 85 %, CPU > 95 % or free VRAM < 1 GB.
  - Do NOT curl llama-server /health (cancels in-flight --parallel 1 work).

Usage:
  python tools/remote_training_orchestrator.py \\
      --data-root D:\\\\phoenix_data --download \\
      --device cuda --amp --max-epochs 20 \\
      --llama-url http://127.0.0.1:8082 \\
      run-all

  # Old additive autoencoder path (edge/BPU only):
  python tools/remote_training_orchestrator.py --pipeline legacy-additive ... run-all

See README_REMOTE_TRAINING.md for the operator step-by-step guide.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from typing import Any, List, Optional

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / "runtime_store" / "remote_training_state.json"
LOG_FILE = ROOT / "build" / "remote_training_orchestrator.log"
PID_FILE = ROOT / "build" / "remote_training_orchestrator.pid"


def _mkdir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def log(*parts: Any) -> None:
    line = f"[{_now()}] {' '.join(str(p) for p in parts)}"
    print(line, flush=True)
    _mkdir(LOG_FILE.parent)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        with STATE_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "started_at": _now(),
        "stages": {},
        "processes": {},
        "gpu_training_done": False,
        "cpu_training_done": False,
        "tune_done": False,
    }


def save_state(state: dict[str, Any]) -> None:
    _mkdir(STATE_FILE.parent)
    tmp = STATE_FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(STATE_FILE)


# ---------------------------------------------------------------------------
# Dependency bootstrap
# ---------------------------------------------------------------------------
def check_python_tool(name: str, package: str, optional: bool = False) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        if optional:
            log(f"[warn] optional package '{package}' not installed")
            return False
        log(f"[dep] {package} not found, trying 'pip install {package}' ...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", package])
            return True
        except Exception as exc:
            log(f"[dep] failed to install {package}: {exc}")
            return False


def env_check(args: argparse.Namespace) -> bool:
    log("[env] platform:", platform.system(), platform.release(), platform.machine())
    log("[env] python:", sys.version.split()[0])

    ok = True
    ok &= check_python_tool("torch", "torch>=2.0")
    ok &= check_python_tool("torchvision", "torchvision")
    ok &= check_python_tool("numpy", "numpy>=1.24")
    ok &= check_python_tool("PIL", "Pillow")
    ok &= check_python_tool("psutil", "psutil>=5.9")
    check_python_tool("soundfile", "soundfile", optional=True)
    check_python_tool("librosa", "librosa", optional=True)
    check_python_tool("onnxruntime", "onnxruntime", optional=True)
    check_python_tool("transformers", "transformers", optional=True)
    # Explicitly reject historical ViT-G / I-JEPA training as the active path.
    pipeline = getattr(args, "pipeline", "multimodal")
    if pipeline == "multimodal":
        log("[env] pipeline=multimodal (LLaVA-1.5 + Qwen2-Audio + unit-query align)")
        log("[env] NOTE: ignore vit-g / ijepa / additive_jepa as the active multimodal stack")
    else:
        log("[env] pipeline=legacy-additive (ResNet/1D AE — edge/BPU only)")

    try:
        import torch
        if torch.cuda.is_available():
            log("[env] CUDA available:", torch.cuda.get_device_name(0))
            log("[env] CUDA memory:", round(torch.cuda.get_device_properties(0).total_memory / 1e9, 2), "GB")
        else:
            log("[warn] CUDA not available; training will be very slow on CPU")
    except Exception as exc:
        log("[warn] could not query CUDA:", exc)

    _mkdir(ROOT / "build")
    return ok


# ---------------------------------------------------------------------------
# Resource watchdog
# ---------------------------------------------------------------------------
class ResourceWatchdog:
    """Simple resource monitor.  Call .ok() before starting a new heavy job."""

    def __init__(self, ram_percent: float = 85.0, cpu_percent: float = 95.0, vram_gb: float = 5.0):
        self.ram_percent = ram_percent
        self.cpu_percent = cpu_percent
        self.vram_gb = vram_gb

    def ok(self, wants_gpu: bool = False) -> bool:
        try:
            import psutil
            ram = psutil.virtual_memory()
            cpu = psutil.cpu_percent(interval=0.5)
            ok = ram.percent < self.ram_percent and cpu < self.cpu_percent
            if ok and wants_gpu:
                try:
                    import torch
                    if torch.cuda.is_available():
                        used = torch.cuda.memory_allocated() / 1e9
                        total = torch.cuda.get_device_properties(0).total_memory / 1e9
                        if total - used < self.vram_gb:
                            log(f"[watchdog] GPU too full: {used:.2f}/{total:.2f} GB used")
                            ok = False
                except Exception:
                    pass
            if not ok:
                log(f"[watchdog] wait: RAM={ram.percent:.1f}% CPU={cpu:.1f}%")
            return ok
        except Exception as exc:
            log("[watchdog] error:", exc)
            return True  # don't block if psutil missing


WATCHDOG = ResourceWatchdog()


def wait_for_resources(wants_gpu: bool = False, timeout: float = 600.0) -> bool:
    t0 = time.time()
    while not WATCHDOG.ok(wants_gpu):
        if time.time() - t0 > timeout:
            log("[watchdog] timeout waiting for free resources")
            return False
        time.sleep(2.0)
    return True


# ---------------------------------------------------------------------------
# Process management
# ---------------------------------------------------------------------------
class Job:
    def __init__(self, name: str, cmd: List[str], workdir: Path, wants_gpu: bool = False, log_path: Optional[Path] = None):
        self.name = name
        self.cmd = cmd
        self.workdir = workdir
        self.wants_gpu = wants_gpu
        self.log_path = log_path
        self.proc: Optional[subprocess.Popen] = None
        self.returncode: Optional[int] = None

    def start(self) -> bool:
        if not wait_for_resources(self.wants_gpu):
            return False
        log(f"[job] start {self.name}: {' '.join(self.cmd)}")
        stdout = stderr = None
        if self.log_path:
            _mkdir(self.log_path.parent)
            f = self.log_path.open("a", encoding="utf-8")
            stdout = f
            stderr = subprocess.STDOUT
        try:
            self.proc = subprocess.Popen(
                self.cmd,
                cwd=str(self.workdir),
                stdout=stdout,
                stderr=stderr,
                text=True,
            )
            return True
        except Exception as exc:
            log(f"[job] failed to start {self.name}: {exc}")
            return False

    def poll(self) -> Optional[int]:
        if self.proc is None:
            return None
        self.returncode = self.proc.poll()
        return self.returncode

    def wait(self, timeout: Optional[float] = None) -> int:
        if self.proc is None:
            return -1
        try:
            self.returncode = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return -2
        return self.returncode

    def terminate(self) -> None:
        if self.proc and self.returncode is None:
            try:
                self.proc.terminate()
            except Exception:
                pass

    def kill(self) -> None:
        if self.proc and self.returncode is None:
            try:
                self.proc.kill()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Dataset helpers
# ---------------------------------------------------------------------------
def _call_download_cn(data_root: Path, image: bool = False, audio: bool = False,
                      max_img: int = -1, max_aud: int = -1) -> int:
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "download_datasets_cn.py"),
        "--data-root", str(data_root),
    ]
    if image:
        cmd.append("--image")
    if audio:
        cmd.append("--audio")
    if max_img > 0:
        cmd += ["--max-image-samples", str(max_img)]
    if max_aud > 0:
        cmd += ["--max-audio-samples", str(max_aud)]
    log("[data] downloading from Chinese mirrors:", " ".join(cmd))
    return subprocess.call(cmd)


def discover_or_download_data(args: argparse.Namespace) -> tuple[Optional[Path], Optional[Path]]:
    """Return (image_dir, audio_dir).  If missing and --download, fetch from Chinese mirrors."""
    data_root = Path(args.data_root)
    image_dir = Path(args.video_dataset) if args.video_dataset else data_root / "tiny-imagenet-200"
    audio_dir = Path(args.audio_dataset) if args.audio_dataset else data_root / "musan_16k"

    if image_dir and image_dir.exists():
        log("[data] image dataset:", image_dir)
    elif args.download:
        log("[data] image dataset not found; downloading Tiny-ImageNet from Chinese mirror")
        _call_download_cn(data_root, image=True, max_img=getattr(args, "download_max_image_samples", -1))

    if audio_dir and audio_dir.exists():
        log("[data] audio dataset:", audio_dir)
    elif args.download:
        log("[data] audio dataset not found; downloading MUSAN from ModelScope mirror")
        _call_download_cn(data_root, audio=True, max_aud=getattr(args, "download_max_audio_samples", -1))

    if not image_dir.exists() or not audio_dir.exists():
        log("[data] datasets not available after download; see README_REMOTE_TRAINING.md")
        return None, None

    return image_dir, audio_dir


# ---------------------------------------------------------------------------
# Training helpers
# ---------------------------------------------------------------------------
def build_video_train_cmd(args: argparse.Namespace, image_dir: Path) -> List[str]:
    concept = args.concept_dim
    batch = args.video_batch_size
    epochs = args.max_epochs
    device = args.gpu_device if args.video_device == "auto" else args.video_device
    out = ROOT / "checkpoints" / "remote_video"
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "train_video.py"),
        "--data-dir", str(image_dir),
        "--out-dir", str(out),
        "--resnet", args.video_resnet,
        "--concept", str(concept),
        "--batch-size", str(batch),
        "--epochs", str(epochs),
        "--device", device,
        "--num-workers", str(args.video_workers),
        "--lr", str(args.video_lr),
        "--save-every", str(max(1, epochs // 5)),
    ]
    if not args.video_unfreeze_encoder:
        pass  # default is False, so no flag needed
    else:
        cmd.append("--unfreeze-encoder")
    if args.video_amp:
        cmd.append("--amp")
    return cmd


def build_audio_train_cmd(args: argparse.Namespace, audio_dir: Path) -> List[str]:
    concept = args.concept_dim
    batch = args.audio_batch_size
    epochs = args.max_epochs
    device = args.audio_device
    out = ROOT / "checkpoints" / "remote_audio"
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "train_audio.py"),
        "--data-dir", str(audio_dir),
        "--out-dir", str(out),
        "--scale", args.audio_scale,
        "--concept", str(concept),
        "--batch-size", str(batch),
        "--epochs", str(epochs),
        "--device", device,
        "--num-workers", str(args.audio_workers),
        "--lr", str(args.audio_lr),
        "--save-every", str(max(1, epochs // 5)),
    ]
    if args.audio_amp:
        cmd.append("--amp")
    return cmd


def run_autoencoder_training(args: argparse.Namespace, image_dir: Path, audio_dir: Path) -> int:
    """Run video/audio additive autoencoder training with OOM-safe concurrency."""
    state = load_state()
    state["stages"]["autoencoders"] = {"status": "running", "started": _now()}
    save_state(state)

    jobs: List[Job] = []

    # Decide who gets the GPU.  If both ask for cuda, video takes it (larger model).
    if args.video_device == "auto":
        args.video_device = args.gpu_device
    if args.audio_device == "auto":
        # Put audio on CPU while video uses GPU, unless user forced.
        args.audio_device = "cpu" if args.video_device == args.gpu_device else args.gpu_device

    log(f"[autoenc] video device={args.video_device}, audio device={args.audio_device}")

    video_log = ROOT / "build" / "logs" / "train_video.log"
    audio_log = ROOT / "build" / "logs" / "train_audio.log"

    if not state["stages"]["autoencoders"].get("video_done"):
        jobs.append(Job(
            "train_video",
            build_video_train_cmd(args, image_dir),
            ROOT,
            wants_gpu=(args.video_device == args.gpu_device),
            log_path=video_log,
        ))

    if not state["stages"]["autoencoders"].get("audio_done"):
        jobs.append(Job(
            "train_audio",
            build_audio_train_cmd(args, audio_dir),
            ROOT,
            wants_gpu=(args.audio_device == args.gpu_device),
            log_path=audio_log,
        ))

    # If both want GPU, serialize by only starting the first one now.
    gpu_jobs = [j for j in jobs if j.wants_gpu]
    if len(gpu_jobs) > 1:
        log("[autoenc] both modalities want GPU; only video will start first, audio waits")
        first_gpu = gpu_jobs[0]
        second_gpu = gpu_jobs[1]
        second_gpu.wants_gpu = False
        second_gpu.cmd[second_gpu.cmd.index("--device") + 1] = "cpu"

    # Start all jobs
    for j in jobs:
        if not j.start():
            log(f"[autoenc] failed to start {j.name}")
            return 1

    # Poll until all done
    running = list(jobs)
    while running:
        for j in list(running):
            rc = j.poll()
            if rc is not None:
                log(f"[autoenc] {j.name} finished with exit code {rc}")
                running.remove(j)
                if rc == 0:
                    state["stages"]["autoencoders"][f"{j.name.replace('train_', '')}_done"] = True
                else:
                    state["stages"]["autoencoders"][f"{j.name}_failed"] = True
                save_state(state)
        time.sleep(2.0)

    failed = [j for j in jobs if j.returncode != 0]
    if failed:
        log("[autoenc] at least one training job failed")
        state["stages"]["autoencoders"]["status"] = "failed"
        save_state(state)
        return 1

    log("[autoenc] both autoencoder training stages completed")
    state["stages"]["autoencoders"]["status"] = "completed"
    state["stages"]["autoencoders"]["finished"] = _now()
    save_state(state)
    return 0


# ---------------------------------------------------------------------------
# Export & optional BPU compile
# ---------------------------------------------------------------------------
def run_export(args: argparse.Namespace) -> int:
    state = load_state()
    state["stages"]["export"] = {"status": "running", "started": _now()}
    save_state(state)

    out_root = ROOT / "runtime_store" / "models" / "additive_jepa"
    _mkdir(out_root)

    video_ckpt = ROOT / "checkpoints" / "remote_video" / "best.pt"
    audio_ckpt = ROOT / "checkpoints" / "remote_audio" / "best.pt"

    if not video_ckpt.exists() or not audio_ckpt.exists():
        log("[export] missing checkpoint(s); run train-autoencoders first")
        return 1

    cmds = [
        ("export_video", [sys.executable, str(ROOT / "tools" / "export_multimodal.py"),
                          "--modality", "image",
                          "--checkpoint", str(video_ckpt),
                          "--out-dir", str(out_root / "vision_encoder")]),
        ("export_audio", [sys.executable, str(ROOT / "tools" / "export_multimodal.py"),
                          "--modality", "speech",
                          "--checkpoint", str(audio_ckpt),
                          "--out-dir", str(out_root / "speech_encoder")]),
    ]

    jobs = []
    for name, cmd in cmds:
        j = Job(name, cmd, ROOT)
        if not j.start():
            return 1
        jobs.append(j)

    for j in jobs:
        rc = j.wait()
        if rc != 0:
            log(f"[export] {j.name} failed with code {rc}")
            state["stages"]["export"]["status"] = "failed"
            save_state(state)
            return 1

    log("[export] ONNX export completed:", out_root)
    state["stages"]["export"]["status"] = "completed"
    state["stages"]["export"]["finished"] = _now()
    save_state(state)
    return 0


def run_bpu_compile(args: argparse.Namespace) -> int:
    """Attempt BPU compilation only if the tool chain is present.  Never fail the pipeline."""
    state = load_state()
    state["stages"]["bpu_compile"] = {"status": "checking", "started": _now()}
    save_state(state)

    if platform.system() == "Windows":
        # BPU compiler is Linux-only.  Check for WSL or Docker.
        has_wsl = shutil.which("wsl") is not None
        has_docker = shutil.which("docker") is not None
        if not (has_wsl or has_docker):
            log("[bpu] Windows without WSL/Docker: BPU compile skipped.  Copy ONNX to a Linux hb_mapper host.")
            state["stages"]["bpu_compile"]["status"] = "skipped"
            save_state(state)
            return 0

    # If we reach here, user is on Linux or WSL.  Try to find compile_bpu.sh.
    compile_sh = ROOT / "compile_bpu.sh"
    if not compile_sh.exists():
        log("[bpu] compile_bpu.sh not found; skipping")
        state["stages"]["bpu_compile"]["status"] = "skipped"
        save_state(state)
        return 0

    # Compile the four ONNX models sequentially; keep RAM pressure low.
    out_root = ROOT / "runtime_store" / "models" / "additive_jepa"
    variants = [
        ("vision_encoder", out_root / "vision_encoder"),
        ("vision_decoder", out_root / "vision_decoder"),
        ("speech_encoder", out_root / "speech_encoder"),
        ("speech_decoder", out_root / "speech_decoder"),
    ]

    for mod_name, onnx_dir in variants:
        onnx_path = onnx_dir / "model_encoder.onnx" if "encoder" in mod_name else onnx_dir / "model_decoder.onnx"
        if not onnx_path.exists():
            log(f"[bpu] {onnx_path} missing, skipping {mod_name}")
            continue
        log(f"[bpu] compiling {mod_name} ...")
        cmd = ["bash", str(compile_sh), "--modality", "image" if "vision" in mod_name else "speech",
               "--onnx-dir", str(onnx_dir), "--out-dir", str(onnx_dir / "bpu")]
        try:
            rc = subprocess.call(cmd, cwd=str(ROOT))
            if rc != 0:
                log(f"[bpu] {mod_name} compile returned {rc}; continuing")
            else:
                log(f"[bpu] {mod_name} compiled to {onnx_dir / 'bpu'}")
        except Exception as exc:
            log(f"[bpu] {mod_name} compile error: {exc}")

    state["stages"]["bpu_compile"]["status"] = "attempted"
    state["stages"]["bpu_compile"]["finished"] = _now()
    save_state(state)
    return 0


# ---------------------------------------------------------------------------
# ONNX local evaluation
# ---------------------------------------------------------------------------
def run_evaluate(args: argparse.Namespace) -> int:
    state = load_state()
    state["stages"]["evaluate"] = {"status": "running", "started": _now()}
    save_state(state)

    if not check_python_tool("onnxruntime", "onnxruntime", optional=True):
        log("[eval] onnxruntime not installed, skipping local ORT evaluation")
        state["stages"]["evaluate"]["status"] = "skipped"
        save_state(state)
        return 0

    import numpy as np
    import onnxruntime as ort

    out_root = ROOT / "runtime_store" / "models" / "additive_jepa"
    report = {}
    checks = [
        ("vision_encoder", [1, 3, 224, 224], [1, 128, 1, 1]),
        ("vision_decoder", [1, 128, 1, 1], [1, 3, 224, 224]),
        ("speech_encoder", [1, 1, 1, 16000], [1, 128, 1, 1]),
        ("speech_decoder", [1, 128, 1, 1], [1, 1, 1, 15872]),
    ]

    for mod, in_shape, out_shape in checks:
        d = out_root / mod
        for onnx_name in ("best.onnx", "model_encoder.onnx", "model_decoder.onnx"):
            onnx = d / onnx_name
            if onnx.exists():
                break
        else:
            continue

        log("[eval] running local ORT on", onnx)
        try:
            sess = ort.InferenceSession(str(onnx), providers=["CPUExecutionProvider"])
            inp = sess.get_inputs()[0]
            dummy = np.random.randn(*in_shape).astype(np.float32)
            arr = sess.run(None, {inp.name: dummy})[0]
            finite = bool(np.all(np.isfinite(arr)))
            nonzero = bool(np.any(np.abs(arr) > 1e-7))
            std = float(arr.std())
            report[mod] = {
                "onnx": str(onnx),
                "input_shape": list(in_shape),
                "output_shape": list(arr.shape),
                "expected_shape": list(out_shape),
                "output_finite": finite,
                "output_nonzero": nonzero,
                "output_min": float(arr.min()),
                "output_max": float(arr.max()),
                "output_mean": float(arr.mean()),
                "output_std": std,
                "ok": finite and nonzero and std > 1e-7 and list(arr.shape) == out_shape,
            }
        except Exception as exc:
            report[mod] = {"error": str(exc)}

    log("[eval] report:", json.dumps(report, ensure_ascii=False, indent=2))
    state["stages"]["evaluate"]["report"] = report
    state["stages"]["evaluate"]["status"] = "completed"
    state["stages"]["evaluate"]["finished"] = _now()
    save_state(state)
    return 0


# ---------------------------------------------------------------------------
# Hyper-parameter tuning
# ---------------------------------------------------------------------------
def run_tuning(args: argparse.Namespace) -> int:
    state = load_state()
    state["stages"]["tune"] = {"status": "running", "started": _now()}
    save_state(state)

    cmd = [
        sys.executable,
        str(ROOT / "tools" / "auto_tune_phoenix_params.py"),
        "--scope", "non-vision-speech",
        "--max-evals", str(args.tune_max_evals),
        "--strategy", args.tune_strategy,
        "--timeout", str(args.tune_timeout),
    ]
    if args.tune_dry_run:
        cmd.append("--dry-run")

    j = Job("tune", cmd, ROOT, wants_gpu=False,
            log_path=ROOT / "build" / "logs" / "auto_tune.log")
    if not j.start():
        state["stages"]["tune"]["status"] = "failed"
        save_state(state)
        return 1

    # Tuning can run for hours; poll with a long timeout.
    rc = j.wait(timeout=None)
    if rc != 0:
        log(f"[tune] auto_tune finished with code {rc}")
        state["stages"]["tune"]["status"] = "failed" if rc is None else "completed"
    else:
        log("[tune] auto_tune completed")
        state["stages"]["tune"]["status"] = "completed"
    state["stages"]["tune"]["finished"] = _now()
    save_state(state)
    return 0 if rc == 0 else rc if rc is not None else 1


# ---------------------------------------------------------------------------
# Multimodal (LLaVA / Qwen2-Audio) pipeline — CURRENT
# ---------------------------------------------------------------------------
def _resolve_train_device(args: argparse.Namespace) -> str:
    device = getattr(args, "device", None) or getattr(args, "gpu_device", "cuda")
    if device in ("auto", "cuda"):
        try:
            import torch
            if torch.cuda.is_available():
                return "cuda"
        except Exception:
            pass
        return "cpu"
    return device


def run_prepare_multimodal_encoders(args: argparse.Namespace) -> int:
    """Export LLaVA / Qwen2-Audio towers. Prefer CPU to spare the 6 GB card."""
    state = load_state()
    state["stages"]["prepare_encoders"] = {"status": "running", "started": _now()}
    save_state(state)
    prep_device = getattr(args, "prepare_device", "cpu")
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "prepare_multimodal_encoders.py"),
        "--device", prep_device,
        "--out-dir", str(ROOT / "runtime_store" / "models" / "multimodal_enc"),
    ]
    if getattr(args, "cn_mirror", False):
        cmd.append("--cn-mirror")
    job = Job(
        "prepare_encoders",
        cmd,
        ROOT,
        wants_gpu=(prep_device == "cuda"),
        log_path=ROOT / "build" / "logs" / "prepare_multimodal_encoders.log",
    )
    if not job.start():
        return 1
    rc = job.wait()
    state["stages"]["prepare_encoders"]["status"] = "completed" if rc == 0 else "failed"
    state["stages"]["prepare_encoders"]["finished"] = _now()
    save_state(state)
    return 0 if rc == 0 else rc if rc is not None else 1


def run_multimodal_decoder_training(
    args: argparse.Namespace, image_dir: Path, audio_dir: Path
) -> int:
    """Train decoders via the one-click pipeline, serialised for 6 GB VRAM."""
    state = load_state()
    state["stages"]["multimodal_decoders"] = {"status": "running", "started": _now()}
    save_state(state)

    device = _resolve_train_device(args)
    captions = Path(audio_dir) / "captions.json"
    if not captions.exists():
        caps = {}
        for p in Path(audio_dir).rglob("*.wav"):
            caps[p.name] = p.stem.replace("_", " ").replace("-", " ")
        if caps:
            captions.write_text(json.dumps(caps, ensure_ascii=False, indent=2), encoding="utf-8")
            log(f"[multimodal] wrote weak audio captions -> {captions} ({len(caps)} entries)")

    cmd = [
        sys.executable,
        str(ROOT / "tools" / "run_multimodal_encdec_pipeline.py"),
        "--image-data-dir", str(image_dir),
        "--audio-data-dir", str(audio_dir),
        "--audio-captions", str(captions),
        "--output-dir", str(ROOT / "runtime_store" / "models" / "multimodal_dec"),
        "--device", device,
        "--epochs", str(args.max_epochs),
        "--batch-size", str(getattr(args, "video_batch_size", 8)),
        "--encoder-port", str(getattr(args, "encoder_port", 8085)),
        "--no-parallel-train",
    ]
    if getattr(args, "skip_prepare_encoders", False):
        cmd.append("--no-prepare-encoders")
    if getattr(args, "cn_mirror", False):
        cmd.append("--cn-mirror")
    if getattr(args, "use_caption_loss", False):
        cmd.append("--use-caption-loss")
    if getattr(args, "no_train_image", False):
        cmd.append("--no-train-image")
    if getattr(args, "no_train_audio", False):
        cmd.append("--no-train-audio")

    job = Job(
        "multimodal_decoders",
        cmd,
        ROOT,
        wants_gpu=(device == "cuda"),
        log_path=ROOT / "build" / "logs" / "multimodal_decoders.log",
    )
    if not job.start():
        return 1
    rc = job.wait()
    state["stages"]["multimodal_decoders"]["status"] = "completed" if rc == 0 else "failed"
    state["stages"]["multimodal_decoders"]["finished"] = _now()
    save_state(state)
    return 0 if rc == 0 else rc if rc is not None else 1


def run_unit_query_align(
    args: argparse.Namespace, image_dir: Path, audio_dir: Path
) -> int:
    """Align multimodal unit queries to llama3.1 main-chain space via /phx/enc."""
    import urllib.request as _ur

    state = load_state()
    state["stages"]["unit_query_align"] = {"status": "running", "started": _now()}
    save_state(state)

    device = _resolve_train_device(args)
    captions = Path(audio_dir) / "captions.json"
    cmd = [
        sys.executable,
        str(ROOT / "tools" / "train_unit_query_align.py"),
        "--modality", "both",
        "--image_data_dir", str(image_dir),
        "--audio_data_dir", str(audio_dir),
        "--encoder_url", f"http://127.0.0.1:{getattr(args, 'encoder_port', 8085)}",
        "--llama_url", getattr(args, "llama_url", "http://127.0.0.1:8082"),
        "--text_backend", getattr(args, "text_backend", "phx"),
        "--cache_dir", str(ROOT / "runtime_store" / "multimodal_align_cache"),
        "--output_dir", str(ROOT / "runtime_store" / "models" / "multimodal_align"),
        "--device", device,
        "--epochs", str(max(5, args.max_epochs // 2)),
        "--batch_size", str(getattr(args, "align_batch_size", 32)),
        "--max_samples", str(getattr(args, "align_max_samples", 0)),
    ]
    if captions.exists():
        cmd += ["--captions", str(captions)]
    if getattr(args, "amp", False):
        cmd.append("--amp")

    enc_port = getattr(args, "encoder_port", 8085)
    status_url = f"http://127.0.0.1:{enc_port}/status"
    server_proc = None
    rc = 1
    try:
        try:
            with _ur.urlopen(status_url, timeout=2.0):
                log("[align] enc/dec server already up")
        except Exception:
            log("[align] starting enc/dec server for feature cache ...")
            server_cmd = [
                sys.executable,
                str(ROOT / "tools" / "multimodal_encdec_server.py"),
                "--port", str(enc_port),
                "--device", "cpu",
            ]
            if getattr(args, "cn_mirror", False):
                server_cmd.append("--cn-mirror")
            _mkdir(ROOT / "build" / "logs")
            server_log = (ROOT / "build" / "logs" / "encdec_server_align.log").open(
                "w", encoding="utf-8"
            )
            server_proc = subprocess.Popen(
                server_cmd, cwd=str(ROOT), stdout=server_log, stderr=subprocess.STDOUT
            )
            # Poll enc/dec /status only — never llama /health.
            deadline = time.time() + 180
            ready = False
            while time.time() < deadline:
                try:
                    with _ur.urlopen(status_url, timeout=2.0):
                        ready = True
                        break
                except Exception:
                    time.sleep(1.0)
            if not ready:
                log("[align] enc/dec server failed to start")
                return 1

        job = Job(
            "unit_query_align",
            cmd,
            ROOT,
            wants_gpu=(device == "cuda"),
            log_path=ROOT / "build" / "logs" / "unit_query_align.log",
        )
        if not job.start():
            return 1
        rc = job.wait()
    finally:
        if server_proc is not None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=15)
            except Exception:
                server_proc.kill()

    state["stages"]["unit_query_align"]["status"] = "completed" if rc == 0 else "failed"
    state["stages"]["unit_query_align"]["finished"] = _now()
    save_state(state)
    return 0 if rc == 0 else rc if rc is not None else 1


def run_multimodal_all(
    args: argparse.Namespace, image_dir: Path, audio_dir: Path
) -> int:
    if not getattr(args, "skip_prepare_encoders", False):
        rc = run_prepare_multimodal_encoders(args)
        if rc != 0:
            return rc
    else:
        log("[run-all] skipping encoder prepare (--skip-prepare-encoders)")

    # Decoder pipeline can skip a second prepare.
    args.skip_prepare_encoders = True
    rc = run_multimodal_decoder_training(args, image_dir, audio_dir)
    if rc != 0:
        return rc

    if not getattr(args, "skip_align", False):
        rc = run_unit_query_align(args, image_dir, audio_dir)
        if rc != 0:
            return rc
    else:
        log("[run-all] skipping unit-query align (--skip-align)")

    if args.tune:
        run_tuning(args)

    log("[run-all] multimodal pipeline finished.")
    log("  encoders: runtime_store/models/multimodal_enc/")
    log("  decoders: runtime_store/models/multimodal_dec/")
    log("  aligner:  runtime_store/models/multimodal_align/")
    log("  state:   ", STATE_FILE)
    log("  log:     ", LOG_FILE)
    return 0


# ---------------------------------------------------------------------------
# Full pipeline
# ---------------------------------------------------------------------------
def run_all(args: argparse.Namespace) -> int:
    if not env_check(args):
        return 1

    image_dir, audio_dir = discover_or_download_data(args)
    if not image_dir or not image_dir.exists() or not audio_dir or not audio_dir.exists():
        log("[run-all] datasets not available; see README_REMOTE_TRAINING.md")
        return 1

    pipeline = getattr(args, "pipeline", "multimodal")
    if pipeline == "multimodal":
        return run_multimodal_all(args, image_dir, audio_dir)

    # ---- legacy additive autoencoder path ----
    log("[run-all] LEGACY additive path — not the active multimodal stack")
    rc = run_autoencoder_training(args, image_dir, audio_dir)
    if rc != 0:
        return rc

    rc = run_export(args)
    if rc != 0:
        return rc

    if not getattr(args, "skip_bpu_compile", False):
        run_bpu_compile(args)
    else:
        log("[run-all] skipping BPU compile (--skip-bpu-compile)")

    if not getattr(args, "skip_evaluate", False):
        run_evaluate(args)
    else:
        log("[run-all] skipping ORT evaluation (--skip-evaluate)")

    if args.tune:
        run_tuning(args)

    log("[run-all] legacy pipeline finished.  See:")
    log("  state: ", STATE_FILE)
    log("  log:   ", LOG_FILE)
    return 0


# ---------------------------------------------------------------------------
# Operator commands
# ---------------------------------------------------------------------------
def cmd_status(_args: argparse.Namespace) -> int:
    state = load_state()
    print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


def cmd_stop(_args: argparse.Namespace) -> int:
    if PID_FILE.exists():
        try:
            pid = int(PID_FILE.read_text().strip())
            os.kill(pid, signal.SIGTERM)
            log("[stop] sent SIGTERM to", pid)
        except Exception as exc:
            log("[stop] could not stop pid:", exc)
    return 0


def cmd_operator(_args: argparse.Namespace) -> int:
    print(textwrap.dedent("""
    === Operator checklist (CURRENT: LLaVA multimodal + unit-query align) ===

    Hardware: 2x E5-2680 v4 / 128 GB RAM / GTX 1680 Super 6 GB / ~7 TB disk

    1. Copy the whole phoenix/ tree to the remote host.
    2. Install Python 3.10+ and CUDA torch:
         pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
         pip install -r requirements.txt
         pip install transformers librosa soundfile
    3. Verify GPU:
         python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
    4. Start llama-server WITH /phx/enc (split backend) on :8082 BEFORE align.
       Do NOT curl /health while generation is in flight (--parallel 1).
    5. Run the multimodal pipeline (default):
         python tools/remote_training_orchestrator.py ^
             --data-root D:\\phoenix_data --download ^
             --device cuda --amp --max-epochs 20 ^
             --cn-mirror ^
             --llama-url http://127.0.0.1:8082 ^
             --skip-bpu-compile --skip-evaluate ^
             run-all
    6. Artifacts:
         runtime_store/models/multimodal_enc/     # LLaVA / Qwen towers
         runtime_store/models/multimodal_dec/     # image/audio decoders
         runtime_store/models/multimodal_align/   # unit-query <-> llama3.1 adapter
    7. Status / stop:
         python tools/remote_training_orchestrator.py status
         python tools/remote_training_orchestrator.py stop

    DO NOT use vit-g / I-JEPA / additive_jepa as the active multimodal stack.
    Legacy edge AE only:  --pipeline legacy-additive
    """))
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="remote_training_orchestrator.py",
        description="Remote multimodal / legacy training orchestrator for a single GPU host.",
    )
    p.add_argument("--pipeline", choices=["multimodal", "legacy-additive"], default="multimodal",
                   help="multimodal=LLaVA+Qwen+align (default); legacy-additive=old ResNet/1D AE")
    p.add_argument("--data-root", default=str(ROOT / ".." / "remote_training_data"),
                   help="Default parent directory for downloaded datasets")
    p.add_argument("--video-dataset", default=None,
                   help="Path to image dataset (Tiny-ImageNet-200 or flat images)")
    p.add_argument("--audio-dataset", default=None,
                   help="Path to 16 kHz mono WAV dataset (MUSAN)")
    p.add_argument("--download", action="store_true",
                   help="Download datasets from Chinese mirrors if the folders are missing")
    p.add_argument("--download-max-image-samples", type=int, default=-1)
    p.add_argument("--download-max-audio-samples", type=int, default=-1)
    p.add_argument("--cn-mirror", action="store_true",
                   help="Use hf-mirror.com / ModelScope for encoder downloads")
    p.add_argument("--concept-dim", type=int, default=128,
                   help="(legacy-additive only) concept dimension")
    p.add_argument("--max-epochs", type=int, default=20,
                   help="Training epochs (decoders; align uses max(5, epochs//2))")
    p.add_argument("--device", default="cuda",
                   help="Training device for decoders/aligner: cuda|cpu|auto")
    p.add_argument("--prepare-device", default="cpu",
                   help="Device for encoder export (default cpu to spare 6 GB VRAM)")
    p.add_argument("--amp", action="store_true",
                   help="Enable AMP for unit-query aligner")
    p.add_argument("--encoder-port", type=int, default=8085)
    p.add_argument("--llama-url", default="http://127.0.0.1:8082",
                   help="llama-server base URL providing POST /phx/enc")
    p.add_argument("--text-backend", choices=["phx", "synthetic"], default="phx")
    p.add_argument("--align-batch-size", type=int, default=32)
    p.add_argument("--align-max-samples", type=int, default=0,
                   help="0 = all pairs for aligner feature cache")
    p.add_argument("--skip-prepare-encoders", action="store_true")
    p.add_argument("--skip-align", action="store_true")
    p.add_argument("--use-caption-loss", action="store_true")
    p.add_argument("--no-train-image", action="store_true")
    p.add_argument("--no-train-audio", action="store_true")
    p.add_argument("--video-batch-size", type=int, default=8,
                   help="Decoder / legacy video batch size (keep <=8 on 6 GB)")
    p.add_argument("--audio-batch-size", type=int, default=32)
    p.add_argument("--video-device", default="auto")
    p.add_argument("--audio-device", default="auto")
    p.add_argument("--gpu-device", default="cuda")
    p.add_argument("--video-resnet", default="resnet18",
                   choices=["resnet18", "resnet34", "resnet50"])
    p.add_argument("--video-unfreeze-encoder", action="store_true")
    p.add_argument("--video-workers", type=int, default=2)
    p.add_argument("--audio-workers", type=int, default=4)
    p.add_argument("--video-lr", type=float, default=1e-3)
    p.add_argument("--audio-lr", type=float, default=1e-3)
    p.add_argument("--video-amp", action="store_true")
    p.add_argument("--audio-amp", action="store_true")
    p.add_argument("--audio-scale", default="small",
                   choices=["tiny", "small", "medium", "large", "xlarge"])
    p.add_argument("--tune", action="store_true")
    p.add_argument("--tune-max-evals", type=int, default=20)
    p.add_argument("--tune-strategy", default="ofat",
                   choices=["ofat", "grid", "random", "coordinate", "bayesian"])
    p.add_argument("--tune-timeout", type=int, default=3600)
    p.add_argument("--tune-dry-run", action="store_true")
    p.add_argument("--skip-bpu-compile", action="store_true")
    p.add_argument("--skip-evaluate", action="store_true")

    sub = p.add_subparsers(dest="command", help="sub-command")
    sub.add_parser("env-check", help="Check remote environment")
    sub.add_parser("prepare-encoders", help="Export LLaVA/Qwen encoder towers")
    sub.add_parser("train-multimodal", help="Train multimodal decoders (LLaVA path)")
    sub.add_parser("align-unit-query", help="Train unit-query <-> llama3.1 aligner")
    sub.add_parser("train-autoencoders", help="(legacy) Run additive autoencoder training")
    sub.add_parser("export", help="(legacy) Export best checkpoints to ONNX")
    sub.add_parser("compile-bpu", help="(legacy) Attempt BPU compile")
    sub.add_parser("evaluate", help="(legacy) Run local ORT sanity evaluation")
    sub.add_parser("tune", help="Run Phoenix runtime hyper-parameter tuning")
    sub.add_parser("run-all", help="Run full pipeline (default: multimodal)")
    sub.add_parser("status", help="Show persisted state")
    sub.add_parser("stop", help="Send stop signal to a running orchestrator")
    sub.add_parser("operator", help="Print operator checklist")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    p = build_parser()
    args = p.parse_args(argv)

    if not args.command:
        p.print_help()
        return 0

    PID_FILE.write_text(str(os.getpid()))

    if args.command == "operator":
        return cmd_operator(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "stop":
        return cmd_stop(args)
    if args.command == "env-check":
        return 0 if env_check(args) else 1

    image_dir, audio_dir = None, None
    needs_data = args.command in (
        "train-autoencoders",
        "train-multimodal",
        "align-unit-query",
        "run-all",
    )
    if needs_data:
        image_dir, audio_dir = discover_or_download_data(args)
        if (not image_dir or not image_dir.exists() or
                not audio_dir or not audio_dir.exists()):
            log("[error] datasets missing; use --video-dataset/--audio-dataset or --download")
            return 1

    if args.command == "prepare-encoders":
        return run_prepare_multimodal_encoders(args)
    if args.command == "train-multimodal":
        return run_multimodal_decoder_training(args, image_dir, audio_dir)
    if args.command == "align-unit-query":
        return run_unit_query_align(args, image_dir, audio_dir)
    if args.command == "train-autoencoders":
        return run_autoencoder_training(args, image_dir, audio_dir)
    if args.command == "export":
        return run_export(args)
    if args.command == "compile-bpu":
        return run_bpu_compile(args)
    if args.command == "evaluate":
        return run_evaluate(args)
    if args.command == "tune":
        return run_tuning(args)
    if args.command == "run-all":
        return run_all(args)

    p.print_help()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("[main] interrupted by user")
        sys.exit(130)
