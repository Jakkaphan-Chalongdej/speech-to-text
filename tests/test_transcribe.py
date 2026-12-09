"""Unit tests for the pure helpers in transcribe.py (no model needed).

Run:  uv run --with pytest --with faster-whisper pytest tests -q
"""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "plugins/thai-meeting-transcribe/skills/transcribe/scripts/transcribe.py"
)
spec = importlib.util.spec_from_file_location("transcribe", SCRIPT)
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)


def test_fmt_ts():
    assert t.fmt_ts(0) == "00:00:00"
    assert t.fmt_ts(59.9) == "00:00:59"
    assert t.fmt_ts(3725) == "01:02:05"
    assert t.fmt_ts(-3) == "00:00:00"


def test_state_path_for():
    assert t.state_path_for(Path("/a/meeting.txt")) == Path("/a/meeting.transcribe.json")


def test_decide_fresh_when_no_output(tmp_path):
    action, _ = t.decide_action(tmp_path / "m.txt", None, "large-v3-turbo", False)
    assert action == "fresh"


def test_decide_conflict_when_foreign_file(tmp_path):
    out = tmp_path / "m.txt"
    out.write_text("my own notes", encoding="utf-8")
    action, msg = t.decide_action(out, None, "large-v3-turbo", False)
    assert action == "conflict"
    assert "--force" in msg


def test_decide_conflict_on_model_change(tmp_path):
    out = tmp_path / "m.txt"
    out.write_text("", encoding="utf-8")
    state = {"model": "small", "complete": False}
    action, _ = t.decide_action(out, state, "large-v3-turbo", False)
    assert action == "conflict"


def test_decide_resume_and_done(tmp_path):
    out = tmp_path / "m.txt"
    out.write_text("", encoding="utf-8")
    assert t.decide_action(out, {"model": "m", "complete": False, "done_until": 61}, "m", False)[0] == "resume"
    assert t.decide_action(out, {"model": "m", "complete": True}, "m", False)[0] == "done"


def test_force_always_fresh(tmp_path):
    out = tmp_path / "m.txt"
    out.write_text("x", encoding="utf-8")
    assert t.decide_action(out, None, "m", True)[0] == "fresh"


def test_truncate_to_committed(tmp_path):
    out = tmp_path / "m.txt"
    committed = "[00:00:01] สวัสดีครับ\n".encode("utf-8")
    out.write_bytes(committed + "[00:00:05] ครึ่ง".encode("utf-8"))
    t.truncate_to_committed(out, {"bytes": len(committed)})
    assert out.read_bytes() == committed


def test_save_and_load_state_roundtrip(tmp_path):
    p = tmp_path / "m.transcribe.json"
    t.save_state(p, {"model": "m", "note": "ภาษาไทย"})
    assert t.load_state(p) == {"model": "m", "note": "ภาษาไทย"}
    assert json.loads(p.read_text(encoding="utf-8"))["note"] == "ภาษาไทย"
    p.write_text("{broken", encoding="utf-8")
    assert t.load_state(p) is None


def test_collapse_repeats_words():
    text = "อันนี้มันไม่เก็บ " + "ไม่เก็บ " * 30 + "จบ"
    assert t.collapse_repeats(text) == "อันนี้มันไม่เก็บ ไม่เก็บ จบ"


def test_collapse_repeats_phrases():
    text = "อ.เจมส์ " + "ต้องใช้อย่างนั้น " * 20
    assert t.collapse_repeats(text) == "อ.เจมส์ ต้องใช้อย่างนั้น"


def test_collapse_repeats_multiword_phrase():
    text = "ก่อน " + "ไม่ได้ ครับ " * 5 + "หลัง"
    assert t.collapse_repeats(text) == "ก่อน ไม่ได้ ครับ หลัง"


def test_collapse_repeats_glued_thai():
    assert t.collapse_repeats("มีเกราะเกราะเกราะ") == "มีเกราะ"


def test_collapse_repeats_keeps_normal_doubles():
    # Two repeats are normal speech; only 3+ is treated as a loop.
    assert t.collapse_repeats("ใช่ ใช่ ได้ค่ะ") == "ใช่ ใช่ ได้ค่ะ"
    assert t.collapse_repeats("เย็นๆ ค่ะ 55") == "เย็นๆ ค่ะ 55"


def test_strip_foreign_removes_other_scripts_for_thai():
    assert t.strip_foreign("แยกเกิ่งมา으로 ให้เรา", "th") == "แยกเกิ่งมา ให้เรา"
    assert t.strip_foreign("ทำไมก็จะได้ใช้五60 ตอน", "th") == "ทำไมก็จะได้ใช้ 60 ตอน"
    assert t.strip_foreign("แบบ musste Ведь", "th") == "แบบ musste"


def test_strip_foreign_keeps_thai_and_english_terms():
    s = "ปุ่ม Export PDF ให้ SuperAdmin 5 ระดับ (ประมาณ 69%) “ok” – ใช่ไหม?"
    assert t.strip_foreign(s, "th") == s


def test_strip_foreign_only_applies_to_thai():
    assert t.strip_foreign("Ведь", "ru") == "Ведь"


def test_clean_text_drops_junk_only_lines():
    assert t.clean_text("넥 ...", "th") == ""
    assert t.clean_text("...", "th") == ""
    assert t.clean_text("ได้ค่ะ", "th") == "ได้ค่ะ"


def test_merge_spans_joins_close_spans_up_to_max_len():
    spans = [(0.0, 4.0), (4.5, 9.0), (9.5, 14.0), (14.2, 20.0)]
    assert t.merge_spans(spans, max_len=15) == [[0.0, 14.0], [14.2, 20.0]]


def test_merge_spans_keeps_long_gaps_apart():
    assert t.merge_spans([(0, 3), (10, 12)], max_len=15) == [[0, 3], [10, 12]]


def test_merge_spans_empty():
    assert t.merge_spans([], max_len=15) == []


def test_candidate_devices_always_end_with_cpu():
    assert t.candidate_devices("cpu") == ["cpu"]
    assert t.candidate_devices("mps") == ["mps", "cpu"]
    assert t.candidate_devices("cuda") == ["cuda", "cpu"]
    assert t.candidate_devices("auto")[-1] == "cpu"


def test_auto_tries_cuda_when_an_nvidia_gpu_is_there(monkeypatch):
    monkeypatch.setattr(t, "is_apple_silicon", lambda: False)
    monkeypatch.setattr(t, "has_nvidia_gpu", lambda: True)
    assert t.candidate_devices("auto") == ["cuda", "cpu"]
    monkeypatch.setattr(t, "has_nvidia_gpu", lambda: False)
    assert t.candidate_devices("auto") == ["cpu"]


def test_no_nvidia_gpu_on_mac(monkeypatch):
    monkeypatch.setattr(t.sys, "platform", "darwin")
    assert t.has_nvidia_gpu() is False


def test_register_cuda_runtime_false_without_wheels(monkeypatch):
    monkeypatch.setattr(t, "nvidia_lib_dirs", lambda: [])
    assert t.register_cuda_runtime() is False


def test_ensure_cuda_runtime_skips_cpu_and_mac(monkeypatch):
    def boom():
        raise AssertionError("must not look for a GPU")

    monkeypatch.setattr(t, "register_cuda_runtime", boom)
    t.ensure_cuda_runtime("cpu", [])
    t.ensure_cuda_runtime("mps", [])
    monkeypatch.setattr(t.sys, "platform", "darwin")
    t.ensure_cuda_runtime("auto", [])


def test_ensure_cuda_runtime_does_nothing_when_runtime_is_present(monkeypatch):
    monkeypatch.setattr(t, "register_cuda_runtime", lambda: True)
    monkeypatch.setattr(t, "has_nvidia_gpu", lambda: pytest.fail("should not be reached"))
    t.ensure_cuda_runtime("auto", [])


def test_ensure_cuda_runtime_reruns_through_uv_with_the_cuda_wheels(monkeypatch):
    calls = {}

    def fake_run(cmd, env):
        calls["cmd"], calls["env"] = cmd, env
        return 7

    monkeypatch.setattr(t.sys, "platform", "win32")
    monkeypatch.setattr(t, "register_cuda_runtime", lambda: False)
    monkeypatch.setattr(t, "has_nvidia_gpu", lambda: True)
    monkeypatch.setattr(t, "find_uv", lambda: "/bin/uv")
    monkeypatch.setattr(t, "run_child", fake_run)
    monkeypatch.delenv(t.CUDA_BOOTSTRAP_ENV, raising=False)

    with pytest.raises(SystemExit) as exc:
        t.ensure_cuda_runtime("auto", ["meeting.m4a", "--device", "cuda"])

    assert exc.value.code == 7
    assert calls["cmd"][:2] == ["/bin/uv", "run"]
    assert calls["cmd"].count("--with") == len(t.CUDA_RUNTIME_PACKAGES)
    assert "nvidia-cudnn-cu12>=9,<10" in calls["cmd"]
    assert calls["cmd"][-3:] == ["meeting.m4a", "--device", "cuda"]
    assert calls["cmd"][-4].endswith("transcribe.py")
    assert calls["env"][t.CUDA_BOOTSTRAP_ENV] == "1"


def test_ensure_cuda_runtime_does_not_rerun_itself_twice(monkeypatch):
    monkeypatch.setattr(t, "register_cuda_runtime", lambda: False)
    monkeypatch.setenv(t.CUDA_BOOTSTRAP_ENV, "1")
    monkeypatch.setattr(t, "find_uv", lambda: pytest.fail("should not re-run"))
    t.ensure_cuda_runtime("auto", [])


def test_ensure_cuda_runtime_falls_back_to_cpu_without_uv(monkeypatch, capsys):
    monkeypatch.setattr(t.sys, "platform", "win32")
    monkeypatch.setattr(t, "register_cuda_runtime", lambda: False)
    monkeypatch.setattr(t, "has_nvidia_gpu", lambda: True)
    monkeypatch.setattr(t, "find_uv", lambda: None)
    monkeypatch.delenv(t.CUDA_BOOTSTRAP_ENV, raising=False)
    t.ensure_cuda_runtime("auto", [])
    assert "CPU" in capsys.readouterr().out


def test_auto_tries_mps_only_on_apple_silicon(monkeypatch):
    monkeypatch.setattr(t, "has_nvidia_gpu", lambda: False)
    monkeypatch.setattr(t, "is_apple_silicon", lambda: True)
    assert t.candidate_devices("auto")[-2:] == ["mps", "cpu"]
    monkeypatch.setattr(t, "is_apple_silicon", lambda: False)
    assert "mps" not in t.candidate_devices("auto")


# --------------------------------------------------- CUDA runtime loading ---

def test_nvidia_lib_dirs_needs_both_packages(monkeypatch, tmp_path):
    class Spec:
        def __init__(self, path):
            self.submodule_search_locations = [str(path)]

    (tmp_path / "cublas" / "bin").mkdir(parents=True)

    def only_cublas(mod):
        return Spec(tmp_path / "cublas") if mod == "nvidia.cublas" else None

    monkeypatch.setattr(t.importlib.util, "find_spec", only_cublas)
    assert t.nvidia_lib_dirs() == []
    assert t.register_cuda_runtime() is False


def test_register_cuda_runtime_adds_dll_dirs_on_windows(monkeypatch, tmp_path):
    added = []
    monkeypatch.setattr(t.sys, "platform", "win32")
    monkeypatch.setattr(t.os, "add_dll_directory", added.append, raising=False)
    monkeypatch.setenv("PATH", "C:\\already")
    monkeypatch.setattr(t, "nvidia_lib_dirs", lambda: [tmp_path / "cublas" / "bin",
                                                       tmp_path / "cudnn" / "bin"])
    assert t.register_cuda_runtime() is True
    assert added == [str(tmp_path / "cublas" / "bin"), str(tmp_path / "cudnn" / "bin")]
    assert t.os.environ["PATH"].startswith(str(tmp_path / "cublas" / "bin"))
    assert t.os.environ["PATH"].endswith("C:\\already")


def test_register_cuda_runtime_preloads_only_what_ctranslate2_needs(monkeypatch, tmp_path):
    import ctypes

    for name in ("libcublas.so.12", "libcublasLt.so.12", "libcudnn.so.9",
                 "libcudnn_engines_precompiled.so.9", "libnvrtc.so.12"):
        (tmp_path / name).touch()
    loaded = []
    monkeypatch.setattr(t.sys, "platform", "linux")
    monkeypatch.setattr(t, "nvidia_lib_dirs", lambda: [tmp_path])
    monkeypatch.setattr(ctypes, "CDLL", lambda path, mode=0: loaded.append(Path(path).name))
    assert t.register_cuda_runtime() is True
    assert sorted(loaded) == ["libcublas.so.12", "libcublasLt.so.12", "libcudnn.so.9"]


# ------------------------------------------------------------- re-run child ---

class FakeProc:
    def __init__(self, rc, alive_after_wait=False):
        self.rc, self.alive = rc, alive_after_wait
        self.returncode, self.signals, self.killed = None, [], False

    def wait(self, timeout=None):
        if not self.alive:
            self.returncode = self.rc
        return self.returncode

    def poll(self):
        return self.returncode

    def send_signal(self, sig):
        self.signals.append(sig)
        self.alive = False
        self.returncode = self.rc

    def kill(self):
        self.killed = True
        self.alive = False
        self.returncode = self.rc


def test_run_child_reports_a_signal_death_like_a_shell(monkeypatch):
    proc = FakeProc(-9)
    monkeypatch.setattr(t.subprocess, "Popen", lambda *a, **k: proc)
    assert t.run_child(["uv", "run"], {}) == 137


def test_run_child_never_leaves_the_child_running(monkeypatch):
    proc = FakeProc(0, alive_after_wait=True)
    monkeypatch.setattr(t.subprocess, "Popen", lambda *a, **k: proc)
    assert t.run_child(["uv", "run"], {}) == 0
    assert proc.signals == [t.signal.SIGTERM]
    assert not proc.killed


# -------------------------------------------------------------------- locks ---

def test_lock_is_active_only_while_it_is_refreshed():
    import time as _time

    assert t.lock_is_active(None) is False
    assert t.lock_is_active({}) is False
    assert t.lock_is_active({"heartbeat": "not a number"}) is False
    assert t.lock_is_active({"heartbeat": _time.time()}) is True
    assert t.lock_is_active({"heartbeat": _time.time() - t.LOCK_STALE_SECONDS - 1}) is False


def test_lock_roundtrip(tmp_path):
    lpath = t.lock_path_for(tmp_path / "m.txt")
    assert lpath.name == "m.transcribe.lock"
    t.write_lock(lpath, pid=4242)
    assert t.read_lock(lpath)["pid"] == 4242
    assert t.lock_is_active(t.read_lock(lpath)) is True
    t.release_lock(lpath)
    assert t.read_lock(lpath) is None
    t.release_lock(lpath)  # releasing twice is not an error


def _args(**kw):
    import argparse

    base = dict(input="x.m4a", output=None, model=t.DEFAULT_MODEL, revision=None,
                language="th", device="auto", threads=0, window=15.0,
                no_filter=False, force=False)
    base.update(kw)
    return argparse.Namespace(**base)


def test_a_missing_input_costs_no_cuda_download(monkeypatch, tmp_path):
    monkeypatch.setattr(t, "ensure_cuda_runtime",
                        lambda *a: pytest.fail("must check the input first"))
    assert t.transcribe(_args(input=str(tmp_path / "nope.m4a")), []) == t.EXIT_USAGE


def test_an_already_complete_transcript_costs_no_cuda_download(monkeypatch, tmp_path):
    src = tmp_path / "m.m4a"; src.write_bytes(b"x")
    out = tmp_path / "m.txt"; out.write_text("[00:00:00] hi\n", encoding="utf-8")
    t.save_state(t.state_path_for(out), {"model": t.DEFAULT_MODEL, "complete": True})
    monkeypatch.setattr(t, "ensure_cuda_runtime",
                        lambda *a: pytest.fail("nothing left to transcribe"))
    assert t.transcribe(_args(input=str(src)), []) == t.EXIT_OK


def test_a_second_run_refuses_while_the_first_is_working(monkeypatch, tmp_path):
    src = tmp_path / "m.m4a"; src.write_bytes(b"x")
    t.write_lock(t.lock_path_for(tmp_path / "m.txt"), pid=999999)
    monkeypatch.setattr(t, "ensure_cuda_runtime",
                        lambda *a: pytest.fail("must refuse before any work"))
    assert t.transcribe(_args(input=str(src)), []) == t.EXIT_CONFLICT


def test_a_stale_lock_is_taken_over_and_released(monkeypatch, tmp_path):
    src = tmp_path / "m.m4a"; src.write_bytes(b"x")
    lpath = t.lock_path_for(tmp_path / "m.txt")
    lpath.write_text(json.dumps({"pid": 1, "heartbeat": 0}), encoding="utf-8")
    held = {}
    monkeypatch.setattr(t, "ensure_cuda_runtime", lambda *a: None)
    def record(*a):
        held["lock"] = t.read_lock(lpath)
        return t.EXIT_OK

    monkeypatch.setattr(t, "transcribe_audio", record)
    assert t.transcribe(_args(input=str(src)), []) == t.EXIT_OK
    assert held["lock"]["pid"] == t.os.getpid()
    assert not lpath.exists()


def test_the_lock_is_released_even_when_the_run_fails(monkeypatch, tmp_path):
    src = tmp_path / "m.m4a"; src.write_bytes(b"x")
    lpath = t.lock_path_for(tmp_path / "m.txt")

    def boom(*a):
        raise RuntimeError("no usable device")

    monkeypatch.setattr(t, "ensure_cuda_runtime", lambda *a: None)
    monkeypatch.setattr(t, "transcribe_audio", boom)
    with pytest.raises(RuntimeError):
        t.transcribe(_args(input=str(src)), [])
    assert not lpath.exists()


def test_stopping_the_run_says_so_instead_of_a_traceback(monkeypatch, capsys):
    def interrupt(*a):
        raise KeyboardInterrupt

    monkeypatch.setattr(t, "transcribe", interrupt)
    assert t.main(["m.m4a"]) == t.EXIT_INTERRUPTED
    assert "stopped" in capsys.readouterr().out


def test_default_model_is_pinned():
    assert t.model_revision(t.DEFAULT_MODEL, None) == t.DEFAULT_MODEL_REVISION
    assert t.model_revision("large-v3-turbo", None) is None
    assert t.model_revision(t.DEFAULT_MODEL, "main") == "main"


def test_default_threads_positive():
    assert t.default_threads() >= 1


def test_is_repeat():
    assert not t.is_repeat("a", [])
    assert not t.is_repeat("a", ["a"])
    assert not t.is_repeat("a", ["b", "a"])
    assert t.is_repeat("a", ["a", "a"])
