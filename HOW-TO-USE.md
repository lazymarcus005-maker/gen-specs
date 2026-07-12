# วิธีใช้งาน API Spec Pipeline

คู่มือผู้ใช้งาน — สำหรับการออกแบบระบบเต็ม อ่าน [rewrite-prompt.md](rewrite-prompt.md); สำหรับ implementation plan อ่าน [HANDOFF.md](HANDOFF.md)

---

## นี่คืออะไร

Pipeline ที่รับ SRS/User Story และเอกสารประกอบ แล้วผลิต **ชุด specification ขนาดเล็กที่สุดที่เพียงพอ** ให้ LLM ขนาดกลาง generate code ของ Web API ได้ถูกต้องในระดับ logic โดยไม่ต้องกลับไปอ่าน source เดิม

ทำงานผ่าน slash command ใน Claude Code ทั้งหมด ไม่มี web UI ไม่มี database — ทุกอย่างเป็นไฟล์ Markdown/YAML บน filesystem (commit เข้า Git ได้ปกติ)

---

## 1. ติดตั้ง

### สิ่งที่ต้องมีก่อน

- Python 3.10+ พร้อม `pyyaml` และ `jsonschema` (`pip install pyyaml jsonschema`)
- Git Bash (มากับ Git for Windows) หรือ shell ที่มี `bash` — ใช้รัน `install.sh`

### ติดตั้งเข้าโปรเจกต์เดียว (workspace mode — แนะนำ)

```bash
cd /path/to/this/gen-specs/repo
./install.sh --target /path/to/your/project
```

หรือถ้ารันจากในโปรเจกต์เป้าหมายอยู่แล้ว ไม่ต้องใส่ `--target` (ค่า default คือ current directory):

```bash
cd /path/to/your/project
/path/to/gen-specs/install.sh
```

ติดตั้งแล้วจะได้ในโปรเจกต์เป้าหมาย:

```text
your-project/
└── .claude/
    ├── agents/           # extractor, gap-analyzer, contract-writer, spec-writer
    ├── commands/         # spec-init, spec-add, spec-run, spec-answer, spec-status
    ├── settings.json     # hook สำหรับ validate spec artifact อัตโนมัติ
    └── spec-pipeline/    # scripts + schemas (self-contained ไม่ปนกับโค้ดของโปรเจกต์)
```

### ติดตั้งแบบ global (ใช้ได้ทุกโปรเจกต์)

```bash
./install.sh --global
```

ติดตั้งเข้า `~/.claude/` แทน — slash command จะพร้อมใช้ทุกครั้งที่เปิด Claude Code ไม่ว่าจะอยู่โปรเจกต์ไหน

### หลังติดตั้ง — สำคัญ

Claude Code จะยังไม่เห็น agent/hook ที่เพิ่งติดตั้งจนกว่าจะ **เปิดเมนู `/hooks` สักครั้ง หรือ restart session** (ข้อจำกัดของตัว config watcher ไม่ใช่การติดตั้งพัง) ทำอย่างใดอย่างหนึ่งก่อนเริ่มใช้งานจริง

### ถอนการติดตั้ง

```bash
./uninstall.sh --target /path/to/your/project    # หรือ --global
```

ลบเฉพาะไฟล์ที่ installer สร้างเท่านั้น (agent/command ตามชื่อเป๊ะ, hook เฉพาะ entry ของเรา) — agent/command/hook อื่นที่คุณมีอยู่เดิมและ story workspace (`story-*-specs/`) จะไม่ถูกแตะเลย ใช้ `--dry-run` ดูก่อนได้ทั้งสองสคริปต์

---

## 2. Workflow ภาพรวม

```text
/spec-init      สร้าง workspace ใหม่
/spec-add       ลงทะเบียนเอกสารต้นทาง (SRS, User Story, OpenAPI เก่า, ฯลฯ)
/spec-run       รัน pipeline: ingest → extract → analyze → answer → generate → validate
/spec-answer    ตอบคำถามที่ระบบถามระหว่างทาง (ทำซ้ำได้เรื่อยๆ จนกว่าจะครบ)
/spec-status    เช็คสถานะปัจจุบัน ไม่แก้ไขอะไร
```

`/spec-run` จะหยุดเองทุกครั้งที่ต้องการคำตอบจากคุณ (เจอ blocking question) — ตอบผ่าน `/spec-answer` แล้วเรียก `/spec-run` ซ้ำเพื่อไปต่อ ระบบ**resume จาก stage ล่าสุดที่ผ่านเสมอ** ไม่ต้องเริ่มใหม่

---

## 3. ตัวอย่างการใช้งานจริงทั้งชุด

```text
/spec-init 1234
```
→ สร้าง `story-1234-specs/`

```text
/spec-add 1234 ./docs/srs-claims.md ./docs/user-story-claims.md
```
→ ระบบอ่านไฟล์ อ่านพอรู้ว่าเป็น SRS/User Story แล้วลงทะเบียนพร้อม precedence ที่ถูกต้อง (SRS/User Story = precedence 1 คือ source of truth)

```text
/spec-run 1234
```
→ ไล่ผ่าน `ingest` → `extract` (ได้ requirements.yml) → `analyze` (ได้ questions.yml) แล้วหยุด พร้อมแสดงคำถามที่ blocking ให้ตอบ เช่น:

```text
Q-001 [blocking]: เมื่อไม่พบข้อมูล ควรตอบ HTTP 200 + empty list หรือ HTTP 404?
  แนะนำ: A) HTTP 200 with empty array
```

```text
/spec-answer 1234 Q-001 A
```
→ บันทึก decision, ตอบซ้ำจนกว่า blocking question จะหมด

```text
/spec-run 1234
```
→ เรียกซ้ำ: stage `answer` ผ่าน (ไม่มี blocking question ค้าง) → `generate` (ได้ OpenAPI contract + spec.md/mapping.md/codegen.yml ต่อ API) → `validate` (เช็ค consistency + คำนวณ readiness) → รายงานผล

```text
/spec-status 1234
```
→ เช็คได้ทุกเมื่อว่าติดอะไรอยู่ โดยไม่แก้ไขอะไร

เมื่อ `manifest.yml` มี `status: codegen-ready` แปลว่าเอกสารพร้อมส่งให้ code generator แล้ว

---

## 4. Output ที่ได้

```text
story-1234-specs/
├── manifest.yml              ← entry point หลัก ให้ code generator เริ่มอ่านที่นี่
├── sources.yml                 source ต้นทางทั้งหมด + precedence
├── requirements.yml             requirement แบบ atomic พร้อม source reference
├── questions.yml / decisions.yml   คำถาม-คำตอบ พร้อม traceability
├── diagrams/                    diagram แยกไฟล์ (ถ้ามี — ไม่บังคับสร้าง)
├── gateway/                     gateway contract (สร้างเฉพาะเมื่อ API ถูก expose ออกนอกจริง)
├── services/<service>/
│   ├── contract.openapi.yml     shape/type ของ API ทั้งหมดใน service นี้ (source เดียว)
│   └── apis/<api>/
│       ├── spec.md              behavior, validation, errors, acceptance criteria
│       ├── mapping.md           field mapping + dependency contract
│       └── codegen.yml          instruction ตรงสำหรับ code generator
├── validation-report.yml        ผล consistency check + readiness gate รายละเอียด
└── .state/                      state ภายใน (resume/retry) — ไม่ต้องแก้เอง
```

**ให้ code generator ใช้งานยังไง**: ชี้มันไปที่ `manifest.yml` ก่อน มันจะเห็นรายชื่อ service/API และ path ของแต่ละ `codegen.yml` แต่ละ `codegen.yml` มี `readOrder` บอกว่าต้องอ่านไฟล์ไหนบ้างสำหรับ API นั้นตัวเดียว (ปกติแค่ 3-4 ไฟล์) — ไม่ต้องอ่าน source เอกสารเดิมเลย

---

## 5. อ่านผล readiness ยังไง

`/spec-status` หรือเปิด `validation-report.yml` เอง จะเห็น per-service gate:

```yaml
status: blocked
services:
  claims-service:
    status: blocked
    gates:
      noBlockingQuestions: { passed: false, items: [Q-003] }
      dependencyContractCompleteness: { passed: true }
      ...
```

ทุก gate ต้องผ่าน**หมด**ถึงจะ `ready` (ไม่ใช้คะแนนเฉลี่ย) — `items` บอกตรงๆ ว่าติดอะไร ส่วนใหญ่แก้ด้วย `/spec-answer` เพิ่ม

Service ที่ `ready` แล้วใช้งานได้ทันที **ไม่ต้องรอ service อื่นที่ยัง blocked**

---

## 6. Troubleshooting

| อาการ | สาเหตุ | แก้ |
|---|---|---|
| `Agent type 'extractor' not found` | เพิ่งติดตั้ง/อัปเดต ยังไม่ reload | เปิด `/hooks` หรือ restart session |
| hook ไม่ทำงานเวลาแก้ไฟล์ | เดียวกับข้างบน | เดียวกับข้างบน |
| `/spec-run` ค้างที่ stage เดิมซ้ำๆ | validation ล้มเหลว | อ่าน error ที่แสดง มักเป็น schema/link violation — ให้ agent แก้ไฟล์นั้นแล้วรันใหม่ |
| service ไม่ `ready` ทั้งที่ตอบคำถามครบแล้ว | gate อื่นที่ไม่ใช่ question ยังไม่ผ่าน (เช่น field ไม่มี mapping) | ดู `items` ใน `validation-report.yml` ตรงๆ |
| แก้ไฟล์ใน `story-*-specs/` แล้วโดน block | hook เจอ schema/budget violation จริง | อ่าน reason ที่ hook ส่งกลับ แก้ตามนั้น ไม่ใช่ bug |

---

## 7. ข้อจำกัดที่รู้อยู่แล้ว

- `contract-writer`/`spec-writer` เพิ่งถูกสร้าง ต้อง reload session ก่อนใช้งานจริงครั้งแรก (ดูข้อ Troubleshooting)
- ไฟล์จากรูป/สแกน (PDF/image) ต้องให้ agent อ่านเองระหว่าง `/spec-add` แล้ว mark-extracted — คุณภาพต่ำกว่าไฟล์ text ให้ตรวจ confidence ที่บันทึกไว้
- Diagram เป็นภาพประกอบ ไม่ใช่ source of truth เสมอ — ขัดกับ spec.md ให้เชื่อ spec.md
