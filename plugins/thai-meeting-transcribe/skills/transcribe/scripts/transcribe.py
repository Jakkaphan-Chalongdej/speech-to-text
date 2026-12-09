# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = [
#   "faster-whisper>=1.1.0,<2",
#   # PyAV 19 removed open(metadata_errors=...), which faster-whisper 1.2.x still passes.
#   "av>=11,<19",
# ]
# ///
"""Transcribe an audio/video file (Thai by default) to a timestamped .txt file.

Runs fully on the local machine with faster-whisper. Designed for long
meetings: output is written incrementally and an interrupted run resumes
where it stopped.

Usage:
    uv run transcribe.py <input-file> [--output OUT.txt] [--model NAME]
                         [--language th] [--device auto|cpu|cuda|mps] [--force]

On an NVIDIA machine the CUDA 12 runtime (cuBLAS + cuDNN) is fetched through uv
on first use, because Windows does not ship it; see ensure_cuda_runtime.

Default model: Typhoon Whisper Turbo (typhoon-ai, MIT), Thai fine-tune of
whisper-large-v3-turbo, in the CTranslate2 format faster-whisper needs. On a
real Thai meeting it was far more accurate than plain large-v3-turbo at the
same speed.

Files produced next to the output:
    <name>.txt               timestamped transcript ("[HH:MM:SS] text" per line)
    <name>.transcribe.json   state file used for resume (safe to delete when done)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

SAMPLE_RATE = 16000
STATE_VERSION = 1

# Community CTranslate2 conversion of typhoon-ai/typhoon-whisper-turbo, pinned to
# an exact commit so the downloaded weights can never change underneath users.
DEFAULT_MODEL = "sub247/typhoon-whisper-turbo-ct2"
DEFAULT_MODEL_REVISION = "3322777153e1f149aa2c1988db6b460c1621753c"

# CUDA 12 runtime that ctranslate2 needs for an NVIDIA GPU (cuBLAS 12 + cuDNN 9).
# Windows ships neither, so they are fetched as pip wheels when a GPU is found.
CUDA_RUNTIME_PACKAGES = ("nvidia-cublas-cu12>=12,<13", "nvidia-cudnn-cu12>=9,<10")
# Set on the re-run that already has those wheels, so it never re-runs again.
CUDA_BOOTSTRAP_ENV = "TRANSCRIBE_CUDA_RUNTIME_READY"
# Shared libraries ctranslate2 itself needs; the cuDNN wheel also ships huge
# precompiled-engine libraries, which it loads by itself only when it needs them.
CUDA_PRELOAD_PATTERNS = ("libcublas.so*", "libcublasLt.so*", "libcudnn.so*")

# A run writes its pid into a lock file next to the transcript and refreshes it
# while it works, so a second run cannot append to the same transcript at the
# same time. A lock not refreshed for this long belongs to a dead run.
LOCK_REFRESH_SECONDS = 30
LOCK_STALE_SECONDS = 180

# Exit codes
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_CONFLICT = 3
EXIT_INTERRUPTED = 130


# ---------------------------------------------------------------- helpers ---

def fmt_ts(seconds: float) -> str:
    """Format seconds as HH:MM:SS."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def state_path_for(output: Path) -> Path:
    return output.with_name(output.stem + ".transcribe.json")


def load_state(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def lock_path_for(output: Path) -> Path:
    return output.with_name(output.stem + ".transcribe.lock")


def read_lock(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def lock_is_active(lock: dict | None, now: float | None = None) -> bool:
    """True while another run still refreshes this lock.

    Only the heartbeat is checked, not the pid: a pid is meaningless once it has
    been reused, and this has to work the same on Windows.
    """
    if not lock:
        return False
    now = time.time() if now is None else now
    try:
        return (now - float(lock.get("heartbeat", 0))) < LOCK_STALE_SECONDS
    except (TypeError, ValueError):
        return False


def write_lock(path: Path, pid: int | None = None) -> None:
    path.write_text(json.dumps({"pid": pid if pid is not None else os.getpid(),
                                "heartbeat": time.time()}), encoding="utf-8")


def release_lock(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def decide_action(output: Path, state: dict | None, model: str, force: bool) -> tuple[str, str]:
    """Decide what to do given existing files.

    Returns (action, message) where action is one of:
      "fresh"    start a new transcript
      "resume"   continue an unfinished transcript
      "done"     transcript already complete, nothing to do
      "conflict" refuse (message explains why)
    """
    if force:
        return "fresh", "starting fresh (--force)"
    if not output.exists():
        return "fresh", "starting new transcript"
    if state is None:
        return (
            "conflict",
            f"{output} already exists and was not created by this tool. "
            "Use --output to pick another file name, or --force to overwrite it.",
        )
    if state.get("model") != model:
        return (
            "conflict",
            f"{output} was started with model '{state.get('model')}', not '{model}'. "
            "Resuming would mix two models. Use --force to start over with the new model.",
        )
    if state.get("complete"):
        return "done", f"{output} is already complete"
    return "resume", f"resuming from {fmt_ts(state.get('done_until', 0.0))}"


def truncate_to_committed(output: Path, state: dict) -> None:
    """Drop any text written after the last committed segment (e.g. after a crash)."""
    committed = int(state.get("bytes", 0))
    with open(output, "r+b") as f:
        f.truncate(committed)


def is_repeat(text: str, recent: list[str]) -> bool:
    """True if this text is the same as each of the last two segments (a loop)."""
    return len(recent) >= 2 and all(t == text for t in recent[-2:])


# Scripts allowed in a Thai transcript: Thai, printable ASCII (English terms,
# digits, punctuation) and general punctuation (curly quotes, dashes, ellipsis).
# Anything else (Hangul, CJK, Cyrillic, Greek, Arabic, ...) is a Whisper
# hallucination on unclear audio.
_NOT_THAI_OR_ASCII = re.compile(r"[^฀-๿\x20-\x7E -⁯]+")
_HAS_CONTENT = re.compile(r"[฀-๿0-9A-Za-z]")
# A run of 2-20 non-space, non-digit characters repeated 3+ times with no
# spaces, e.g. "เกราะเกราะเกราะ". Digits are excluded so "1000000" survives.
_GLUED_LOOP = re.compile(r"([^\s\d]{2,20}?)\1{2,}")


def strip_foreign(text: str, language: str) -> str:
    """Remove characters from scripts that cannot appear in this language's transcript."""
    if language != "th":
        return text
    return " ".join(_NOT_THAI_OR_ASCII.sub(" ", text).split())


def collapse_repeats(text: str, min_repeats: int = 3) -> str:
    """Collapse a word or phrase repeated min_repeats+ times in a row into one copy."""
    words = text.split()
    changed = True
    while changed:
        changed = False
        for n in range(1, 9):
            out: list[str] = []
            i = 0
            while i < len(words):
                gram = words[i:i + n]
                if len(gram) == n:
                    k = 1
                    while words[i + k * n:i + (k + 1) * n] == gram:
                        k += 1
                    if k >= min_repeats:
                        out.extend(gram)
                        i += k * n
                        changed = True
                        continue
                out.append(words[i])
                i += 1
            words = out
    return _GLUED_LOOP.sub(r"\1", " ".join(words))


def merge_spans(spans, max_len: float, max_gap: float = 1.0) -> list[list[float]]:
    """Merge speech spans (start, end) in seconds into windows of at most max_len.

    Neighbouring spans are joined when the gap is short and the result still fits.
    """
    out: list[list[float]] = []
    for s, e in spans:
        if out and s - out[-1][1] <= max_gap and e - out[-1][0] <= max_len:
            out[-1][1] = e
        else:
            out.append([s, e])
    return out


def speech_windows(audio, max_len: float) -> list[float]:
    """Find speech with VAD and return flat [start, end, start, end, ...] in seconds.

    Each window is decoded on its own. Short windows matter for Thai: 30 s of fast
    Thai speech can exceed Whisper's per-window token limit, and models fine-tuned
    without timestamps then silently drop the rest of that window.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    opts = VadOptions(max_speech_duration_s=max_len, min_silence_duration_ms=500)
    spans = [(c["start"] / SAMPLE_RATE, c["end"] / SAMPLE_RATE)
             for c in get_speech_timestamps(audio, opts)]
    return [x for w in merge_spans(spans, max_len) for x in w]


def clean_text(text: str, language: str) -> str:
    """Filter one segment; returns "" when nothing meaningful is left."""
    text = collapse_repeats(strip_foreign(text, language)).strip()
    return text if _HAS_CONTENT.search(text) else ""


# ------------------------------------------------------------- whisper -----

def default_threads() -> int:
    """CPU threads to use.

    Apple Silicon: only the performance cores. Measured on an M5 (4P + 6E), 10
    threads ran slower than 4 because the efficiency cores hold the others back.
    Elsewhere: roughly the physical cores (logical count / 2), between 4 and 8.
    """
    if sys.platform == "darwin":
        try:
            import subprocess

            out = subprocess.run(["sysctl", "-n", "hw.perflevel0.physicalcpu"],
                                 capture_output=True, text=True, timeout=5).stdout.strip()
            if out.isdigit() and int(out) > 0:
                return int(out)
        except Exception:
            pass
    logical = os.cpu_count() or 4
    return max(min(4, logical), min(logical // 2, 8))


def is_apple_silicon() -> bool:
    import platform

    return sys.platform == "darwin" and platform.machine() == "arm64"


def has_nvidia_gpu() -> bool:
    """True when this machine has an NVIDIA GPU with a working driver.

    ctranslate2 counts CUDA devices through the driver, which answers on any
    machine that has the NVIDIA driver installed, with or without a CUDA
    toolkit. nvidia-smi is the fallback, for the case where ctranslate2 itself
    cannot be imported yet.
    """
    if sys.platform == "darwin":
        return False
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return True
    except Exception:
        pass
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False
    try:
        out = subprocess.run([smi, "-L"], capture_output=True, text=True, timeout=20)
        return out.returncode == 0 and "GPU" in out.stdout
    except Exception:
        return False


def nvidia_lib_dirs() -> list[Path]:
    """Library folders of the CUDA runtime wheels, or [] unless both are installed.

    Both cuBLAS and cuDNN have to be there: with only one of them ctranslate2
    cannot use the GPU, and a half-installed environment must not be mistaken
    for a ready one.
    """
    dirs = []
    for mod in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(mod)
        except Exception:
            spec = None
        if not spec or not spec.submodule_search_locations:
            return []
        root = Path(list(spec.submodule_search_locations)[0])
        found = [d for d in (root / "bin", root / "lib") if d.is_dir()]
        if not found:
            return []
        dirs += found
    return dirs


def register_cuda_runtime() -> bool:
    """Make a pip-installed CUDA runtime loadable, and say whether one was found.

    Windows: the DLLs sit in the wheels' bin folders, which are not searched by
    default, so they are added to this process's DLL search path. Linux: the
    libraries are loaded now, so the dynamic linker already has them when
    ctranslate2 is imported later.
    """
    dirs = nvidia_lib_dirs()
    if not dirs:
        return False
    if sys.platform == "win32":
        for d in dirs:
            try:
                os.add_dll_directory(str(d))
            except Exception:
                pass
        os.environ["PATH"] = os.pathsep.join([str(d) for d in dirs]
                                             + [os.environ.get("PATH", "")])
    else:
        import ctypes

        for d in dirs:
            for pattern in CUDA_PRELOAD_PATTERNS:
                for lib in sorted(d.glob(pattern)):
                    try:
                        ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)
                    except OSError:
                        pass
    return True


def find_uv() -> str | None:
    """Path of the uv that runs this script, for re-running it with more packages."""
    home = Path.home() / ".local" / "bin"
    for cand in (os.environ.get("UV"), shutil.which("uv"),
                 str(home / "uv.exe"), str(home / "uv")):
        if cand and Path(cand).is_file():
            return cand
    return None


def run_child(cmd: list[str], env: dict) -> int:
    """Run the GPU-ready re-run, pass signals on to it, and never leave it behind.

    The child does the actual transcribing, so stopping this process must stop
    that one too: an orphan would keep appending to the transcript while a later
    run truncates and rewrites the same files. Ctrl-C is forwarded instead of
    raising here, so the child gets to save its state and only one message is
    printed.
    """
    proc = subprocess.Popen(cmd, env=env)
    previous = {}
    for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            previous[sig] = signal.signal(sig, lambda s, _f: _forward(proc, s))
        except (ValueError, OSError, RuntimeError):
            pass
    try:
        rc = proc.wait()
    finally:
        for sig, old in previous.items():
            try:
                signal.signal(sig, old)
            except (ValueError, OSError, RuntimeError):
                pass
        if proc.poll() is None:
            _forward(proc, getattr(signal, "SIGTERM", signal.SIGABRT))
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        rc = proc.returncode
    # A child killed by signal N reports -N; report it the way a shell would.
    return 128 - rc if rc is not None and rc < 0 else (rc if rc is not None else 1)


def _forward(proc: subprocess.Popen, sig: int) -> None:
    try:
        proc.send_signal(sig)
    except Exception:
        pass


def ensure_cuda_runtime(device: str, argv: list[str]) -> None:
    """Fetch the CUDA 12 runtime on an NVIDIA machine, then re-run this script with it.

    ctranslate2 needs cuBLAS 12 and cuDNN 9 next to it. Windows has neither out
    of the box, so without this the GPU load fails and the run drops to CPU.
    The two pip wheels are about 1.2 GB, so they are only fetched on a machine
    that really has an NVIDIA GPU. The download happens once, but every GPU run
    goes through this re-run, because this process's own environment never
    contains the wheels.
    """
    if device not in ("auto", "cuda") or sys.platform == "darwin":
        return
    if register_cuda_runtime() or os.environ.get(CUDA_BOOTSTRAP_ENV):
        return
    if not has_nvidia_gpu():
        return
    uv = find_uv()
    if not uv:
        print("[transcribe] NVIDIA GPU found, but uv could not be located to add the "
              "CUDA runtime; continuing on CPU", flush=True)
        return
    print("[transcribe] NVIDIA GPU found; starting again with the CUDA 12 runtime it needs "
          "(cuBLAS + cuDNN; about 1.2 GB downloaded the first time, then reused from the "
          "uv cache)", flush=True)
    cmd = [uv, "run"]
    for pkg in CUDA_RUNTIME_PACKAGES:
        cmd += ["--with", pkg]
    cmd += [str(Path(__file__).resolve()), *argv]
    try:
        rc = run_child(cmd, {**os.environ, CUDA_BOOTSTRAP_ENV: "1"})
    except OSError as e:
        print(f"[transcribe] could not add the CUDA runtime ({e}); continuing on CPU",
              flush=True)
        return
    raise SystemExit(rc)


def candidate_devices(device: str) -> list[str]:
    """Devices to try in order. CPU is always the last resort.

    auto: NVIDIA GPU if present, Apple GPU (MPS) on Apple Silicon, then CPU.
    MPS measured ~1.4x faster than CPU on an M5 with the same output quality.
    """
    if device != "auto":
        return [device] if device == "cpu" else [device, "cpu"]
    devices = []
    if has_nvidia_gpu():
        devices.append("cuda")
    if is_apple_silicon():
        devices.append("mps")
    return devices + ["cpu"]


def model_revision(model_name: str, revision: str | None) -> str | None:
    if revision:
        return revision
    return DEFAULT_MODEL_REVISION if model_name == DEFAULT_MODEL else None


def load_model(model_name: str, device: str, threads: int, revision: str | None = None):
    from faster_whisper import WhisperModel
    import numpy as np

    rev = model_revision(model_name, revision)
    for dev in candidate_devices(device):
        compute = "int8" if dev == "cpu" else "auto"
        print(f"[transcribe] loading model '{model_name}' on {dev.upper()} "
              f"({compute}{f', {threads} threads' if dev == 'cpu' else ''})", flush=True)
        try:
            model = WhisperModel(model_name, device=dev, compute_type=compute,
                                 cpu_threads=threads, revision=rev)
            if dev != "cpu":
                # GPU libraries (cuBLAS/cuDNN, Metal) are only touched on first use, so run
                # a one-second warm-up to find out now whether the device really works.
                segs, _ = model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="th")
                list(segs)
            return model, dev
        except Exception as e:  # missing CUDA libs, unsupported device, out of memory...
            if dev == "cpu":
                raise
            print(f"[transcribe] {dev.upper()} not usable ({type(e).__name__}: {e}); trying next device", flush=True)
    raise RuntimeError("no usable device")


def transcribe(args: argparse.Namespace, argv: list[str]) -> int:
    src = Path(args.input).expanduser().resolve()
    if not src.is_file():
        print(f"[transcribe] input file not found: {src}", file=sys.stderr)
        return EXIT_USAGE

    output = Path(args.output).expanduser().resolve() if args.output else src.with_suffix(".txt")
    if output == src:
        print("[transcribe] output path would overwrite the input file", file=sys.stderr)
        return EXIT_USAGE
    spath = state_path_for(output)
    state = load_state(spath)

    action, msg = decide_action(output, state, args.model, args.force)
    print(f"[transcribe] {msg}", flush=True)
    if action == "conflict":
        print(f"[transcribe] ERROR: {msg}", file=sys.stderr)
        return EXIT_CONFLICT
    if action == "done":
        print(f"[transcribe] DONE output={output}", flush=True)
        return EXIT_OK

    lpath = lock_path_for(output)
    lock = read_lock(lpath)
    if lock_is_active(lock):
        print(f"[transcribe] ERROR: another run (pid {lock.get('pid')}) is already writing "
              f"{output}. Wait for it to finish, or stop it, then run this again.",
              file=sys.stderr)
        return EXIT_CONFLICT

    # Only now, with the input and the transcript checked, is it worth fetching
    # a gigabyte of CUDA libraries and starting over.
    ensure_cuda_runtime(args.device, argv)
    write_lock(lpath)
    try:
        return transcribe_audio(args, src, output, spath, state, action == "fresh")
    finally:
        release_lock(lpath)


def transcribe_audio(args: argparse.Namespace, src: Path, output: Path, spath: Path,
                     state: dict | None, fresh: bool) -> int:
    if fresh:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"")
        state = {
            "version": STATE_VERSION,
            "input": str(src),
            "model": args.model,
            "language": args.language,
            "done_until": 0.0,
            "bytes": 0,
            "complete": False,
        }
        save_state(spath, state)
    else:
        truncate_to_committed(output, state)

    lpath = lock_path_for(output)
    last_beat = time.time()

    from faster_whisper import decode_audio

    print(f"[transcribe] reading audio from {src.name}", flush=True)
    audio = decode_audio(str(src), sampling_rate=SAMPLE_RATE)
    total = len(audio) / SAMPLE_RATE
    offset = float(state["done_until"])
    print(f"[transcribe] duration {fmt_ts(total)}; starting at {fmt_ts(offset)}", flush=True)

    model, used_device = load_model(args.model, args.device, args.threads or default_threads(),
                                    args.revision)
    state["device"] = used_device
    save_state(spath, state)

    remaining = audio[int(offset * SAMPLE_RATE):]
    del audio
    windows = speech_windows(remaining, args.window)
    print(f"[transcribe] {len(windows) // 2} speech windows (max {args.window:g}s each)", flush=True)
    if windows:
        segments, _info = model.transcribe(
            remaining,
            language=args.language,
            clip_timestamps=windows,
            condition_on_previous_text=False,
            beam_size=5,
        )
    else:
        segments = []

    started = time.monotonic()
    last_report = 0.0
    recent: list[str] = []
    with open(output, "ab") as out:
        for seg in segments:
            start = offset + seg.start
            end = min(offset + seg.end, total)
            text = seg.text.strip()
            if not args.no_filter:
                text = clean_text(text, args.language)
            if text and not is_repeat(text, recent):
                out.write(f"[{fmt_ts(start)}] {text}\n".encode("utf-8"))
                out.flush()
            recent.append(text)
            recent[:] = recent[-2:]

            state["done_until"] = end
            state["bytes"] = out.tell()
            save_state(spath, state)
            if time.time() - last_beat >= LOCK_REFRESH_SECONDS:
                last_beat = time.time()
                write_lock(lpath)

            now = time.monotonic()
            if now - last_report >= 5 or end >= total:
                last_report = now
                pct = 100.0 * end / total if total else 100.0
                print(
                    f"[transcribe] progress {pct:5.1f}%  {fmt_ts(end)} / {fmt_ts(total)}"
                    f"  (elapsed {fmt_ts(now - started)})",
                    flush=True,
                )

    state["done_until"] = total
    state["complete"] = True
    save_state(spath, state)
    print(f"[transcribe] DONE output={output}", flush=True)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    # Thai text must not crash on Windows consoles using a legacy code page.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

    p = argparse.ArgumentParser(description="Transcribe audio/video to a timestamped .txt (local, faster-whisper).")
    p.add_argument("input", help="audio or video file")
    p.add_argument("--output", help="output .txt path (default: next to the input, same name)")
    p.add_argument("--model", default=DEFAULT_MODEL,
                   help=f"faster-whisper model: Hugging Face repo id, built-in name (e.g. large-v3-turbo) "
                        f"or local folder (default: {DEFAULT_MODEL}, Thai)")
    p.add_argument("--revision", help="model repo commit/branch (default model is pinned)")
    p.add_argument("--language", default="th", help="spoken language code (default: th)")
    p.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda", "mps"],
                   help="auto = NVIDIA GPU if it works, else CPU; mps = Apple GPU (experimental)")
    p.add_argument("--threads", type=int, default=0,
                   help="CPU threads (default: all cores on this machine)")
    p.add_argument("--window", type=float, default=15.0,
                   help="max seconds of speech decoded at once (default: 15; Whisper's limit is 30)")
    p.add_argument("--no-filter", action="store_true",
                   help="keep raw Whisper text (no repeat/foreign-script cleanup)")
    p.add_argument("--force", action="store_true", help="discard any existing transcript and start over")
    args = p.parse_args(argv)
    forwarded = list(argv) if argv is not None else sys.argv[1:]

    # A plain SIGTERM would skip the cleanup that releases the lock file, so turn
    # it into an ordinary exit.
    try:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(EXIT_INTERRUPTED))
    except (ValueError, OSError, RuntimeError):
        pass
    try:
        return transcribe(args, forwarded)
    except KeyboardInterrupt:
        print("\n[transcribe] stopped. Run the same command again to carry on "
              "from where it stopped.", flush=True)
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
