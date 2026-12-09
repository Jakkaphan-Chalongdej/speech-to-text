# thai-meeting-transcribe — ปลั๊กอิน Claude Code ถอดเสียงประชุมภาษาไทย

เวอร์ชันล่าสุด: [v0.3.1](https://github.com/Jakkaphan-Chalongdej/speech-to-text/releases/tag/v0.3.1)
· [รีลีสทั้งหมด](https://github.com/Jakkaphan-Chalongdej/speech-to-text/releases)

ส่งไฟล์เสียงหรือวิดีโอการประชุมให้ Claude Code แล้วจะได้สองไฟล์:

- `ชื่อไฟล์.txt` เป็นข้อความถอดเสียงทั้งหมด มีเวลากำกับทุกบรรทัด เช่น `[00:12:34] ...` เพื่อเอาไปใช้ต่อได้
- `ชื่อไฟล์.summary.md` เป็นสรุปการประชุม มีประเด็นที่หารือ มติ งานที่ต้องทำ และประเด็นค้าง

การถอดเสียงทำบนเครื่องของคุณเองด้วย [Typhoon Whisper Turbo](https://huggingface.co/typhoon-ai/typhoon-whisper-turbo)
(Whisper ที่ฝึกเพิ่มสำหรับภาษาไทย) ผ่าน faster-whisper **เสียงประชุมไม่ถูกส่งออกไปภายนอก** ไม่ต้องใช้ API key และไม่มีค่าใช้จ่าย
(ข้อความถอดเสียงจะถูกส่งให้ Claude อ่านเพื่อทำสรุปตามปกติของ Claude Code)

ใช้ได้กับ:

| ระบบ | รองรับ |
|---|---|
| macOS ชิป M (Apple Silicon) | ✅ ทดสอบแล้ว ใช้ GPU ของ Mac ให้อัตโนมัติ |
| macOS ชิป Intel | ✅ (ยังไม่ได้ทดสอบ) |
| Windows ที่เป็น Intel / AMD (เครื่องส่วนใหญ่) | ✅ (ยังไม่ได้ทดสอบบนเครื่องจริง) ถ้ามีการ์ดจอ NVIDIA จะใช้ GPU ให้อัตโนมัติ ไม่ต้องติดตั้ง CUDA เอง |
| **Windows ARM** เช่น ชิป Snapdragon / Copilot+ PC | ❌ ยังไม่รองรับ เพราะ ctranslate2 ไม่มีเวอร์ชัน Windows ARM ปลั๊กอินจะแจ้งก่อนติดตั้งอะไร |

ดูว่าเครื่อง Windows เป็นแบบไหน: Settings → System → About → System type
ถ้าเขียนว่า "ARM-based processor" แปลว่าเป็น Windows ARM

## ติดตั้ง

พิมพ์ใน Claude Code:

```
/plugin marketplace add Jakkaphan-Chalongdej/speech-to-text
/plugin install thai-meeting-transcribe@speech-to-text
```

แค่นี้ก็ใช้ได้แล้ว ครั้งแรกที่สั่งถอดเสียง ถ้าเครื่องยังไม่มี `uv` (ตัวจัดการ Python ที่ปลั๊กอินใช้)
Claude จะขออนุญาตแล้วติดตั้งให้เอง ไม่ต้องติดตั้ง Python หรือ ffmpeg เอง

มีอะไรใหม่ในแต่ละเวอร์ชัน ดูได้ที่
[หน้ารีลีส](https://github.com/Jakkaphan-Chalongdej/speech-to-text/releases)
(เวอร์ชันล่าสุด [v0.3.1](https://github.com/Jakkaphan-Chalongdej/speech-to-text/releases/tag/v0.3.1)
เพิ่มการใช้ GPU NVIDIA บน Windows และทำให้หยุดงานกลางทางได้ปลอดภัย)

### ถ้าอยากติดตั้ง `uv` เอง (หรือ Claude ติดตั้งให้ไม่สำเร็จ)

macOS:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

ติดตั้งเสร็จแล้วให้ปิดและเปิด Claude Code ใหม่

## วิธีใช้

พิมพ์ใน Claude Code ได้เลย เช่น

```
ถอดเสียงไฟล์ ~/Downloads/ประชุมทีม.m4a แล้วสรุปการประชุมให้หน่อย
```

หรือเรียกคำสั่งตรงๆ:

```
/thai-meeting-transcribe:transcribe ~/Downloads/ประชุมทีม.mp4
```

รองรับไฟล์ทั่วไป เช่น mp3, m4a, wav, mp4, mov, webm

## ควรรู้

- **ครั้งแรกจะช้ากว่าปกติ** เพราะต้องโหลดโมเดลขนาดประมาณ 1.6 GB
- **ความเร็ว (ต่อเสียง 1 ชั่วโมง โดยประมาณ):** Mac ชิป M ประมาณ 30 นาที (ใช้ GPU ของ Mac ให้อัตโนมัติ)
  PC ที่มีการ์ดจอ NVIDIA เร็วกว่า CPU มาก แต่ยังไม่มีตัวเลขที่วัดจากเครื่องจริง
  PC ที่ไม่มีการ์ดจอ NVIDIA ประมาณ 30–60 นาทีหรือนานกว่า
- **การ์ดจอ NVIDIA (Windows และ Linux):** ใช้ GPU ให้อัตโนมัติ **ไม่ต้องติดตั้ง CUDA Toolkit หรือ cuDNN เอง**
  ครั้งแรกที่เจอว่าเครื่องมีการ์ดจอ NVIDIA ปลั๊กอินจะดาวน์โหลดไลบรารี CUDA 12 ที่ต้องใช้ (cuBLAS + cuDNN
  ประมาณ 1.2 GB ใช้พื้นที่ดิสก์หลังแตกไฟล์ราว 3 GB) ครั้งต่อไปใช้ของที่ดาวน์โหลดไว้แล้ว ไม่โหลดซ้ำ
  (ทุกครั้งที่รันด้วย GPU สคริปต์จะเริ่มตัวเองใหม่อีกรอบเพื่อหยิบไลบรารีชุดนี้เข้ามา จึงเห็นข้อความแจ้งทุกครั้ง)
  เครื่องที่ไม่มีการ์ดจอ NVIDIA และ Mac จะไม่ดาวน์โหลดส่วนนี้เลย ถ้า GPU ใช้งานไม่ได้จริง (ไดรเวอร์เก่า หรือ VRAM ไม่พอ)
  จะสลับไปใช้ CPU ให้เอง สั่ง `--device cpu` เพื่อบังคับใช้ CPU ได้
- **คุณภาพขึ้นกับเสียงที่อัด** ช่วงที่คนพูดชัดใกล้ไมค์จะถอดได้แม่นมาก ช่วงที่หลายคนพูดพร้อมกันหรืออยู่ไกลไมค์จะผิดเยอะ
  ปลั๊กอินกรองข้อความวนซ้ำและตัวอักษรภาษาอื่นที่โมเดลแต่งขึ้นออกให้แล้ว
- **ถ้าถอดค้างกลางทาง** (ปิดเครื่อง หรือกดยกเลิก) สั่งใหม่ด้วยไฟล์เดิมได้เลย จะทำต่อจากจุดที่ค้างไว้
- **รันไฟล์เดียวกันซ้อนกันสองรอบไม่ได้** ระหว่างถอดเสียงจะมีไฟล์ `ชื่อไฟล์.transcribe.lock` อยู่
  ถ้าสั่งรันไฟล์เดิมขณะที่รอบก่อนยังทำงาน ปลั๊กอินจะปฏิเสธและบอกให้รอหรือหยุดรอบเดิมก่อน กันไฟล์ผลลัพธ์เสียหาย
  ถ้ารอบเดิมตายไปแล้ว ไฟล์ lock จะหมดอายุเองใน 3 นาที
- ถ้ามีไฟล์ `.txt` ชื่อเดียวกันอยู่แล้วที่ไม่ได้สร้างจากปลั๊กอินนี้ ปลั๊กอินจะไม่เขียนทับ Claude จะถามคุณก่อน
- ไฟล์ `ชื่อไฟล์.transcribe.json` ใช้เก็บสถานะสำหรับทำต่อจากจุดค้าง ลบทิ้งได้เมื่อได้ผลที่ต้องการแล้ว
- ชื่อคนและศัพท์เฉพาะอาจถอดผิด ในสรุปมีเวลาอ้างอิงไว้ให้กลับไปฟังตรวจสอบได้

## สถานะการทดสอบ

- macOS (Apple M5): ทดสอบกับเสียงประชุมภาษาไทยจริง 36 นาที ทั้งการถอดเสียง การทำต่อจากจุดค้าง และการไม่เขียนทับไฟล์ที่มีอยู่
- macOS (Apple M5), [v0.3.1](https://github.com/Jakkaphan-Chalongdej/speech-to-text/releases/tag/v0.3.1): ทดสอบกับคลิปประชุมจริง 20 วินาทีและ 3 นาที ผ่านทุกข้อ
  - ใช้ GPU ของ Mac (MPS) อัตโนมัติ: คลิป 20 วิ ถอดเสร็จใน 7 วิ ส่วน `--device cpu` ใช้ 26 วิ ข้อความต่างกันคำเดียว
  - รันซ้ำไฟล์ที่ถอดจบแล้ว แจ้งว่าเสร็จแล้วและไม่ถอดใหม่
  - ไฟล์ `.transcribe.lock` ถูกสร้างระหว่างรันและหายไปเองเมื่อจบงาน ถ้ามี lock ที่ยังสดอยู่แล้วสั่งรันไฟล์เดิม จะถูกปฏิเสธด้วย exit 3
  - หยุดกลางทางด้วย SIGTERM (สัญญาณเดียวกับที่ใช้สั่งหยุดงาน): ออกด้วย exit 130 ไม่มี traceback ไม่มีโปรเซสค้าง
    และ lock ถูกปล่อย แล้วสั่งรันไฟล์เดิมซ้ำทำต่อจากจุดค้างจนจบได้
  - เส้นทาง Ctrl-C ยืนยันด้วยยูนิตเทสต์ ไม่ใช่การรันจริง เพราะงานที่รันเป็น background job จะ ignore SIGINT ตามกลไกของเชลล์
  - ยูนิตเทสต์ 47 ข้อผ่านทั้งหมด
- โค้ดเส้นทาง GPU ของ NVIDIA (ทั้งการดาวน์โหลดไลบรารี CUDA และการโหลด DLL) ยืนยันด้วยยูนิตเทสต์เท่านั้น ยังไม่เคยรันบนเครื่องที่มีการ์ดจอ NVIDIA จริง

### ผลเทียบโมเดล (คลิปประชุมจริง 5 นาที บน Apple M5)

| โมเดล | เวลา | ความแม่นภาษาไทย |
|---|---|---|
| **Typhoon Whisper Turbo + หน้าต่าง 15 วิ (ค่าเริ่มต้น)** | **147 วิ** | ดีที่สุด เกือบตรงทุกคำในช่วงที่พูดชัด |
| Typhoon Whisper Turbo + หน้าต่าง 30 วิ | 183 วิ | คำถูก แต่ข้อความหายไปเกือบครึ่ง (เกินจำนวน token ต่อหน้าต่าง) |
| Thonburian Whisper medium | 421 วิ | ดี แต่ช้า และข้อความหายแบบเดียวกัน |
| Thonburian Whisper small | 220 วิ | พอใช้ มีวนซ้ำ |
| whisper large-v3-turbo (OpenAI) | 181 วิ | คำไทยผิดเยอะ มีภาษาอื่นปน |

CPU 10 threads ช้ากว่า 4 threads (268 vs 250 วิ) เพราะ efficiency core ถ่วง จึงใช้เฉพาะ performance core
- Windows x64: ยังไม่ได้ทดสอบบนเครื่องจริง (best effort) ตรวจแล้วว่าทุกไลบรารีมีเวอร์ชันสำเร็จรูปสำหรับ Windows x64
  รวมถึง `nvidia-cublas-cu12` และ `nvidia-cudnn-cu12` ที่ใช้เปิด GPU (มี wheel `win_amd64`
  ยกเว้น cublas เวอร์ชันล่าสุดสุด ซึ่ง uv จะถอยไปเวอร์ชันที่มีให้เอง)
  เครื่องที่ไม่มีการ์ดจอ NVIDIA อาจใช้เวลาถอดนานกว่าความยาวเสียง ถ้าเจอปัญหา แจ้งพร้อมข้อความ error ได้เลย
- Windows ARM: ไม่รองรับ (ctranslate2 ไม่มี wheel สำหรับ `win_arm64`)

## สำหรับผู้พัฒนา

```
.claude-plugin/marketplace.json                    # ทำให้ repo นี้เป็น marketplace
plugins/thai-meeting-transcribe/
  .claude-plugin/plugin.json
  skills/transcribe/SKILL.md                       # ขั้นตอนที่ Claude ทำตาม
  skills/transcribe/scripts/transcribe.py          # สคริปต์ถอดเสียง (รันด้วย uv run)
  skills/transcribe/references/summary-template.md
tests/test_transcribe.py
```

รันเทสต์:

```bash
uv run --no-project --python 3.12 --with pytest --with faster-whisper --with "av<19" pytest tests -q
```

ทดสอบสคริปต์ตรงๆ:

```bash
uv run plugins/thai-meeting-transcribe/skills/transcribe/scripts/transcribe.py ไฟล์เสียง.m4a
```
