---
name: transcribe
description: Transcribe a meeting recording (audio or video, Thai by default) to a timestamped .txt file locally with Whisper, then write Thai meeting minutes from it. Use when the user asks to ถอดเสียง, ถอดความ, สรุปประชุม/ทำรายงานการประชุมจากไฟล์เสียงหรือวิดีโอ, or to transcribe/summarize an audio or video file (mp3, m4a, wav, mp4, mov, webm, ...).
argument-hint: <path to audio/video file> [--model small|medium|large-v3-turbo]
---

# Transcribe meeting → .txt + meeting minutes

Everything runs on the user's own machine. Audio never leaves it.

The script lives next to this file: `scripts/transcribe.py` inside this skill's
base directory (shown above as "Base directory for this skill"). Below,
`SCRIPT` means that full path. Always wrap it in double quotes, because paths may contain
spaces. On Windows, use forward slashes in the path.

Talk to the user in Thai unless they write in another language.

## 1. Check the input

- Get the file path from the arguments or the conversation. If none was given, ask for it.
- Confirm the file exists. Any common audio or video format works, and no ffmpeg is needed.
- Outputs go next to the input: `<name>.txt` (transcript) and `<name>.summary.md` (minutes).
  The script also keeps `<name>.transcribe.json` as resume state.

## 1b. Check the machine is supported (Windows only)

Check this before installing anything. If `uname -s` starts with `MINGW`, `MSYS` or `CYGWIN`,
the machine runs Windows. Then check the OS architecture:

```bash
powershell -NoProfile -Command "[System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture"
```

If it prints `Arm64`, **stop here and do not install anything**. Tell the user in Thai:

> เครื่องนี้เป็น Windows ARM (เช่น ชิป Snapdragon) ซึ่งปลั๊กอินยังไม่รองรับ
> เพราะ ctranslate2 ซึ่งเป็นตัวประมวลผลที่ใช้ถอดเสียง ยังไม่มีเวอร์ชันสำหรับ Windows ARM
> ใช้ได้บน Windows ที่เป็น Intel/AMD และบน Mac

(This Windows ARM machine, e.g. with a Snapdragon chip, isn't supported yet, because ctranslate2,
the engine that does the transcription, has no Windows ARM build. The plugin works on Intel/AMD
Windows and on Mac.)

This check reads the OS architecture, not the shell's, so it is still correct when Git Bash
runs under x64 emulation. Any other result (`X64`) is supported, so continue.

## 2. Make sure `uv` is available (install it if needed)

`uv` runs the script and sets up Python and every library on its own. Find it in this order,
and use the first one that works as `UV` from here on:

1. `uv --version`
2. `"$HOME/.local/bin/uv" --version` (the default install location, which may not be on PATH
   yet in this session; it works on Windows Git Bash too)

If neither works, install it **for** the user. Don't send them off to do it themselves.

- First tell them in one or two lines what will happen: it installs `uv` from Astral (the makers
  of uv) using the official installer, about 30 MB, into `~/.local/bin`. It needs no admin rights
  and is used only to run the transcription. Ask for their OK.
- Once they say yes, check the OS with `uname -s` and run:
  - `Darwin` or `Linux`: `curl -LsSf https://astral.sh/uv/install.sh | sh`
  - `MINGW*`, `MSYS*` or `CYGWIN*` (Windows): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- Then check that `"$HOME/.local/bin/uv" --version` works, and use that full path as `UV`
  for the rest of this session. The user doesn't need to restart anything.
- If the install fails (no internet, a company proxy, a blocked script), show the error and the
  command above so they can run it themselves.

## 3. Run the transcription in the background

The run can take a long time, often longer than the 10-minute limit on a Bash call. So
**always start it with the Bash tool's `run_in_background: true`**:

```bash
UV run "SCRIPT" "<input file>"
```

(Here `UV` is either `uv` or `"$HOME/.local/bin/uv"`, whichever step 2 found.)

The default model is Typhoon Whisper Turbo, a Thai fine-tune. It was far more accurate on
real Thai meetings than plain Whisper at the same speed. The device is picked automatically:
NVIDIA GPU, then the Apple GPU on Apple Silicon Macs, then CPU.

On a machine with an NVIDIA GPU (Windows or Linux), the script needs the CUDA 12 runtime
that Windows doesn't ship, so it pulls two pip packages (cuBLAS + cuDNN, about 1.2 GB, roughly
3 GB on disk once unpacked) through uv and starts itself again with them. You will see
`[transcribe] NVIDIA GPU found; starting again with the CUDA 12 runtime...` in the output.
The download happens only the first time and only on machines that really have an NVIDIA GPU;
that message, and the restart, happen on every GPU run. No CUDA Toolkit install is needed.
Tell the user about the extra download before you wait, so it is not a surprise. If the GPU
still fails, the script says so and continues on CPU by itself.

Optional flags:
- `--model large-v3-turbo` for plain Whisper. Use it only if the meeting is mostly not in Thai,
  and pass `--language` too.
- `--output <path.txt>`
- `--device cpu` if the GPU causes problems.
- `--force` starts over and discards the existing transcript.

Before you wait, tell the user what to expect:
- The first run downloads Python packages and the model (about 1.6 GB), which takes a few minutes,
  plus about 1.2 GB more for the CUDA runtime on a PC with an NVIDIA GPU.
- Time per hour of audio, roughly:
  - Apple Silicon Mac: about 30 minutes.
  - PC without an NVIDIA GPU: 30–60 minutes or more.
  - PC with a working NVIDIA GPU: much faster, but no figure has been measured yet.
- If the run gets interrupted, running the same command again resumes where it stopped.

Then wait for the background-task notification. Don't poll in a loop. If the user
asks how it is going, read the tail of the task output: progress lines look like
`[transcribe] progress  42.0%  00:25:12 / 01:00:00`.

### When the script exits

- `[transcribe] DONE output=...` means success. Continue to step 4.
- Exit code 130 means the run was stopped (Ctrl-C or a kill). The transcript is intact;
  running the same command again carries on from where it stopped.
- Exit code 3 (conflict) has three causes:
  - A `.txt` with that name exists that the tool didn't create. Ask the user whether
    to choose another name (`--output`) or overwrite it (`--force`). Never pick `--force` yourself.
  - The transcript was started with a different model. Ask the user whether to resume
    with the original model or start over with `--force`.
  - Another run is still writing that transcript (the message names its pid). A `.transcribe.lock`
    file next to the transcript says so. Wait for that run, or stop it, then run again. Never
    work around this with `--output` to a second file unless the user asks: two runs on one
    transcript corrupt it. A lock from a run that died stops counting after 3 minutes.
- An install error that mentions `ctranslate2` and `win_arm64` (or another platform tag) means
  the machine isn't supported. Explain it as in step 1b instead of showing the raw error.
- Other errors: show the user the last lines of the output and explain them in plain words.

## 4. Write the meeting minutes

Read the transcript. Each line is `[HH:MM:SS] text`.

- **Short transcript** (under about 1,500 lines): read it all and write the minutes in one pass.
- **Long transcript**: work in parts of about 25 minutes of timestamps, roughly 500–800 lines
  each, using Read with `offset`/`limit`. For each part, write compact notes: topics,
  points raised, decisions, action items, and the timestamps where each appears. Then merge
  the notes into one document. Don't load the whole transcript into context at once.

Rules:
- Use only what the transcript says. Never invent names, numbers, decisions or deadlines.
- Lines can be up to about 15 seconds of speech, so a timestamp marks where that stretch starts.
- Whisper mis-hears names and technical terms. Fix one only when the context makes the
  intended word clear. Otherwise keep it, and mark it `(?)` if it matters.
- Leave out obvious transcription junk, such as repeated phrases or text that appears during silence.
- Add a timestamp after each key point, e.g. `(00:12:34)`, so readers can jump back to that spot in the recording.

Write `<name>.summary.md` next to the transcript using the template in
`references/summary-template.md` (this skill's directory). Leave out any section that
has nothing in it, and don't fill sections with placeholders.

## 5. Report back

Tell the user, in a few lines:
- the paths of the `.txt` and `.summary.md` files,
- the recording length, and whether it ran on GPU or CPU (`device` in the `.transcribe.json` file),
- any parts of the transcript that looked unreliable.

The `.transcribe.json` file can be deleted once the user is happy with the result.
