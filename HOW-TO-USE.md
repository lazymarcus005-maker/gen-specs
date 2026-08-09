# วิธีใช้งาน — ตั้งแต่ Design จนถึง Export Git Issue

คู่มือผู้ใช้งาน แบ่งเป็น 2 ส่วนที่**แยกขาดจากกัน**:

| ส่วน | ทำอะไร | จบที่ไหน |
|---|---|---|
| [Part 1: API Spec Pipeline](#part-1-api-spec-pipeline-design--spec) | รับ SRS/User Story → ผลิตชุด spec ที่พร้อม generate code | `manifest.yml` มี `status: codegen-ready` |
| [Part 2: Git Issue Export](#part-2-git-issue-export-spec--issues) | แปลง spec package ที่พร้อมแล้ว → Git Issues ให้ coder agent หยิบไปทำทีละใบ | Issue ถูกสร้างและ sync ถูกต้อง |

สองส่วนนี้ใช้ state คนละที่ (`.state/` vs `.issues/`) ลบฝั่งหนึ่งทิ้งอีกฝั่งไม่กระทบ — เอกสารออกแบบเต็มอยู่ที่ [rewrite-prompt.md](rewrite-prompt.md) (Part 1) และ [feature-work-git-issue.md](feature-work-git-issue.md) (Part 2)

---

# การติดตั้ง (ครั้งเดียว ใช้ได้ทั้งสองส่วน)

## สิ่งที่ต้องมีก่อน

| ของ | ใช้ทำอะไร | จำเป็นเมื่อ |
|---|---|---|
| Python 3.10+ พร้อม `pyyaml`, `jsonschema` (`pip install pyyaml jsonschema`) | scripts ทุกตัว | ทั้งสองส่วน |
| Git Bash หรือ shell ที่มี `bash` | รัน `install.sh` | ติดตั้ง |
| โปรเจกต์เป้าหมายเป็น **git repository** | pin commit SHA ลง Issue | Part 2 |
| [GitHub CLI (`gh`)](https://cli.github.com/) + `gh auth login` แล้ว | สร้าง/แก้/อ่านสถานะ Issue | Part 2 — `--live` ทุกคำสั่ง และ dry-run ของ `/spec-sync-issues` (ต้องอ่านสถานะ Issue จริงเพื่อจัดประเภท; dry-run ของ `/spec-export-issues` ไม่ต้องใช้) |

## ติดตั้งเข้าโปรเจกต์เดียว (แนะนำ)

```bash
cd /path/to/gen-specs
./install.sh --target /path/to/your/project
```

ได้ในโปรเจกต์เป้าหมาย:

```text
your-project/
└── .claude/
    ├── agents/           # extractor, gap-analyzer, contract-writer, spec-writer
    ├── commands/         # spec-init, spec-add, spec-run, spec-answer, spec-status,
    │                     # spec-export-issues, spec-sync-issues
    ├── settings.json     # hook validate spec artifact อัตโนมัติ
    └── spec-pipeline/    # scripts + schemas (self-contained)
```

ติดตั้งแบบ global ทุกโปรเจกต์: `./install.sh --global` / ถอน: `./uninstall.sh` (มี `--dry-run` ทั้งคู่)

> **หลังติดตั้ง — สำคัญ**: Claude Code จะยังไม่เห็น agent/command/hook ใหม่จนกว่าจะเปิดเมนู `/hooks` สักครั้งหรือ restart session

---

# การใช้งานกับ Qwen / Ollama (และ model อื่น ๆ)

## หลักการ

ระบบออกแบบให้ mid-tier LLM ตั้งแต่แรก — **Qwen 3.6 35B Q4** รันได้ แต่ต้องลด size budget และใช้ profile ที่เหมาะกับ reasoning ที่จำกัดกว่า Claude/GPT ทุก script ที่ตรวจ budget รับ `--profile <name>` หรืออ่าน `MODEL_PROFILE` env var

## ขั้นตอนติดตั้ง Ollama + Qwen

```bash
ollama pull qwen3.6:35b-q4      # หรือ qwen3:32b สำหรับเวอร์ชันไม่ quantize
ollama run qwen3.6:35b-q4        # ยืนยันว่าทำงานได้
```

## เลือก profile

1. คัดลอก `model-profile.example.yml` → `model-profile.yml` (ที่ repo root)
2. แก้ profile `qwen-35b-q4` ให้ตรงกับ model tag ที่ pull ไว้ (ถ้าใช้ชื่ออื่น)
3. ตั้ง `MODEL_PROFILE=qwen-35b-q4` env var หรือส่ง `--profile qwen-35b-q4` ให้ script ทุกตัว

## ผลกระทบต่อแต่ละส่วน

| ส่วน | ค่า default → qwen-35b-q4 | หมายเหตุ |
|---|---|---|
| `check_budget.py --profile qwen-35b-q4` | per-file 1,500 → **1,000**, per-bundle 6,000 → **3,800** | Qwen มี reasoning budget จำกัดกว่า จึงต้อง compact กว่า |
| `readiness.py --profile qwen-35b-q4` | — | gate sizeBudget ใช้ limit ตาม profile |
| agent prompt (`.claude/agents/*.md`) | `model:` frontmatter | ตั้งไว้ `qwen3.6:35b-q4` (informational — harness ที่ใช้ต้องอ่านค่านี้ dispatch ให้ถูก) |
| `spec-run.md` retry loop | 2 → **3 ครั้ง** | Qwen มัก fail validation ด้วยเหตุผลตื้น ๆ (key order, table format) — ระบบส่ง error กลับเข้า prompt ให้แก้เฉพาะจุด |

## การทดสอบ codegen (DoD #12)

รัน `/spec-codegen-test <story-id> <apiId>` เพื่อ spawn `codegen-worker` (ใช้ Qwen) อ่านเฉพาะ spec package แล้ว generate code ไปยัง sandbox — ผ่านเมื่อ Acceptance Criteria ≥80%

## ข้อควรระวัง

- **Qwen 35B Q4 อาจ invent requirement แทนการสร้าง question** — ระบบมี `scripts/check_no_invent.py` ตรวจ token overlap ระหว่าง `requirements.yml` กับ source cache
- **ผลลัพธ์ non-deterministic** — รันหลายครั้งและดู pass rate จาก `BENCHMARK.md` (ถ้ามี) หรือสร้างใหม่ด้วย `scripts/benchmark.py` (เป็น follow-up แยก — ตอนนี้ยังไม่ implement ดูวิธีรัน manual ใน `BENCHMARK.md`)
- **ภาษา** — prompt ของ agent เปลี่ยนเป็น English-first แล้ว output จะเป็น English เป็นหลัก (ยกเว้น user-facing question text)

---

# Part 1: API Spec Pipeline (Design → Spec)

## 1.1 นี่คืออะไร

Pipeline ที่รับ SRS/User Story และเอกสารประกอบ แล้วผลิต**ชุด specification ขนาดเล็กที่สุดที่เพียงพอ**ให้ LLM ขนาดกลาง generate code ของ Web API ได้ถูกต้องในระดับ logic โดยไม่ต้องกลับไปอ่าน source เดิม — ทุกอย่างเป็นไฟล์ Markdown/YAML บน filesystem, commit เข้า Git ได้ปกติ

## 1.2 คำสั่งที่ใช้

```text
/spec-init      สร้าง workspace ใหม่
/spec-add       ลงทะเบียนเอกสารต้นทาง (SRS, User Story, OpenAPI เก่า, ฯลฯ)
/spec-run       รัน pipeline: ingest → extract → analyze → answer → generate → validate
/spec-answer    ตอบคำถามที่ระบบถามระหว่างทาง
/spec-status    เช็คสถานะปัจจุบัน (read-only)
```

`/spec-run` หยุดเองทุกครั้งที่ต้องการคำตอบจากคุณ (blocking question) — ตอบด้วย `/spec-answer` แล้วเรียก `/spec-run` ซ้ำ ระบบ **resume จาก stage ล่าสุดที่ผ่านเสมอ** ไม่เริ่มใหม่

## 1.3 ตัวอย่างใช้งานจริงทั้งชุด

```text
/spec-init 1234
```
→ สร้าง `story-1234-specs/`

```text
/spec-add 1234 ./docs/srs-claims.md ./docs/user-story-claims.md
```
→ ลงทะเบียน source พร้อม precedence ที่ถูกต้อง (SRS/User Story = precedence 1 = source of truth)

```text
/spec-run 1234
```
→ ไล่ `ingest` → `extract` (requirements.yml) → `analyze` (questions.yml) แล้วหยุดพร้อมคำถาม เช่น:

```text
Q-001 [blocking]: เมื่อไม่พบข้อมูล ควรตอบ HTTP 200 + empty list หรือ HTTP 404?
  แนะนำ: A) HTTP 200 with empty array
```

```text
/spec-answer 1234 Q-001 A
```
→ บันทึก decision — ตอบซ้ำจนกว่า blocking question จะหมด

```text
/spec-run 1234
```
→ เรียกซ้ำ: `answer` ผ่าน → `generate` (OpenAPI contract + spec.md/mapping.md/codegen.yml ต่อ API) → `validate` → รายงานผล

เมื่อ `manifest.yml` มี **`status: codegen-ready`** = Part 1 จบ พร้อมไป Part 2

## 1.4 Output ที่ได้

```text
story-1234-specs/
├── manifest.yml              ← entry point หลัก
├── sources.yml / requirements.yml / questions.yml / decisions.yml
├── diagrams/                    diagram แยกไฟล์ (ถ้ามี)
├── gateway/                     gateway contract (เฉพาะเมื่อ expose ออกนอกจริง)
├── services/<service>/
│   ├── contract.openapi.yml     shape/type ทั้ง service (source เดียว)
│   └── apis/<api>/
│       ├── spec.md              behavior, validation, errors, acceptance criteria
│       ├── mapping.md           field mapping + dependency contract
│       └── codegen.yml          instruction ตรงสำหรับ code generator (มี readOrder)
├── validation-report.yml        ผล readiness gate รายละเอียด
└── .state/                      state ภายในของ pipeline — ห้ามแก้เอง
```

## 1.5 อ่านผล readiness

`/spec-status` หรือเปิด `validation-report.yml` — ทุก gate ต้องผ่าน**หมด**ถึงจะ `ready` (ไม่ใช้คะแนนเฉลี่ย), `items` บอกตรงๆ ว่าติดอะไร ส่วนใหญ่แก้ด้วย `/spec-answer` เพิ่ม Service ที่ `ready` แล้ว**ไปต่อได้ทันที ไม่ต้องรอ service ที่ยัง blocked**

---

# Part 2: Git Issue Export (Spec → Issues)

## 2.1 นี่คืออะไร

แปลง spec package ที่ `codegen-ready` แล้วให้เป็น **Git Issues** ที่ code generator agent หยิบไปทำงานได้ทีละใบ

หลักการที่ต้องรู้ก่อนใช้:

- **Issue เป็น pointer ไม่ใช่สำเนา** — ใน Issue ไม่มีเนื้อ spec เลย มีแค่ path + **commit SHA ที่ pin ไว้** source of truth อยู่ที่ไฟล์ใน `story-*-specs/` ที่เดียว
- **Dry-run เป็นค่า default** — ไม่ใส่ `--live` = ไม่มีอะไรถูกยิงออกไปจริง ปลอดภัย 100%
- **Idempotent** — รันซ้ำกี่ครั้งก็ไม่สร้าง Issue ซ้ำ (จับคู่ด้วย `spec-issue-meta` ที่ฝังท้าย body)
- **ทีละ service** — export เฉพาะ service ที่ `ready` และต้อง confirm ราย service ก่อนยิงจริง

## 2.2 เงื่อนไขก่อน export ได้ (script ตรวจให้ทุกครั้ง)

| เงื่อนไข | ไม่ผ่านแล้วต้องทำอะไร |
|---|---|
| `manifest.yml` เป็น `codegen-ready` (หรือ service เป้าหมายเป็น `ready`) | กลับไป `/spec-run` / `/spec-status` ใน Part 1 |
| spec package **commit เข้า git แล้ว** (working tree สะอาด) | `git add … && git commit` ก่อน — SHA ที่ pin ต้องชี้เนื้อหาที่มีจริงถาวร |
| `gh` login แล้ว + เข้าถึง repo ได้ (export: เฉพาะ `--live` / sync: ทุกครั้ง) | `gh auth login` |

## 2.3 Issue ที่จะได้ต่อ 1 service

```text
Issue #41  [scaffold] service-a: project scaffold + shared dependencies
Issue #42  [api] API-INS-001: GetInsurancePoliciesV1     ← Blocked by: #41
Issue #43  [api] API-INS-002: ...                        ← Blocked by: #41
```

- **Scaffold issue** ต้องเสร็จก่อน: โครง project + DI + shared interface ทุกตัว (รวบจาก `dependencies` ใน codegen.yml ทั้ง service) — กัน agent หลายตัวชนกันบน shared files
- **Per-API issue**: 1 ใบ = 1 `codegen.yml` เป๊ะๆ
- Labels อัตโนมัติ: `spec-gen`, `service:<name>`, `apiId:<id>`, `type:scaffold|api`

## 2.4 ตัวอย่างใช้งานจริง: export ครั้งแรก

**ขั้นที่ 1 — commit spec package ก่อนเสมอ**

```bash
git add story-1234-specs
git commit -m "spec package for STORY-1234"
```

**ขั้นที่ 2 — ดู plan (dry-run, ไม่ยิงอะไรจริง)**

```text
/spec-export-issues 1234
```

ได้ plan เต็มๆ ให้ดูก่อน:

```text
Export plan @ fd351b3  [DRY-RUN (no issue will be created -- pass --live to execute)]

service service-a: 2 issue(s)
  + [create] [scaffold] service-a: project scaffold + shared dependencies
      labels: spec-gen, service:service-a, type:scaffold
  + [create] [api] API-INS-001: GetInsurancePoliciesV1
      labels: spec-gen, service:service-a, apiId:API-INS-001, type:api  blockedBy: scaffold
```

**ขั้นที่ 3 — ยิงจริง**

```text
/spec-export-issues 1234 --live
```

ระบบจะแสดง plan อีกครั้ง แล้ว**ถามยืนยันทีละ service** ตาม `serviceGenerationOrder` — ตอบยืนยันแล้วจึงสร้าง Issue จริง แล้วรายงานเลขที่ได้:

```text
exported service service-a:
  + #41 [scaffold] service-a: project scaffold + shared dependencies (created)
  + #42 [api] API-INS-001: GetInsurancePoliciesV1 (created)
```

export เฉพาะ service เดียวก็ได้: `/spec-export-issues 1234 service-a --live`

**หน้าตา Issue ที่ได้** (per-API) — สังเกตว่าไม่มีเนื้อ spec เลย มีแต่ pointer:

```markdown
## API-INS-001: GetInsurancePoliciesV1

**Blocked by:** #41

**Spec package (source of truth):** `story-1234-specs` @ `fd351b3...`
**Read order** (อ่านตามลำดับนี้เท่านั้น ไม่ต้องอ่านไฟล์อื่น):
1. `story-1234-specs/services/service-a/apis/api-ins-001/codegen.yml`
2. `story-1234-specs/services/service-a/apis/api-ins-001/spec.md`
3. `story-1234-specs/services/service-a/apis/api-ins-001/mapping.md`
4. `story-1234-specs/services/service-a/contract.openapi.yml` (เฉพาะ operationId: GetInsurancePoliciesV1)

### Tasks
- [ ] endpoint + request/response
- [ ] validator (ตาราง Validation ใน spec.md)
- [ ] handler (ตาม Behavior steps ใน spec.md ทุกข้อ)
- [ ] dependency client (ตาม Dependencies ใน mapping.md)
- [ ] unit tests ครอบ Acceptance Criteria ทุกข้อใน spec.md

### Rules for the coding agent
...

<!-- spec-issue-meta: {"storyId":"STORY-1234","apiId":"API-INS-001","specSha":"fd351b3..."} -->
```

**ผลข้างเคียงในโปรเจกต์**: เกิดโฟลเดอร์ `story-1234-specs/.issues/`

```text
.issues/
├── issues-state.json    ← snapshot ปัจจุบัน: service ไหน export แล้ว ได้ Issue เบอร์อะไร pin SHA ไหน
└── issues.log.jsonl     ← audit log ทุก action ที่ยิงออก tracker (append-only)
```

ห้ามแก้สองไฟล์นี้เอง — และถ้าลบทั้งโฟลเดอร์ทิ้ง Pipeline Part 1 ไม่กระทบเลย รวมถึงรัน export ซ้ำก็ยังไม่สร้าง Issue ซ้ำ (ระบบค้น `spec-issue-meta` บน tracker เป็น fallback)

## 2.5 ตัวอย่างใช้งานจริง: spec เปลี่ยนหลัง export (sync)

สถานการณ์: มี decision ใหม่ → `/spec-answer` → `/spec-run` regenerate → commit ใหม่ — Issue ที่ export ไปแล้วจะค้างอยู่ที่ SHA เก่า

```text
/spec-sync-issues 1234
```

dry-run แสดงก่อนว่าจะเกิดอะไรกับใบไหน:

```text
Sync plan -> a9c21f0  [DRY-RUN -- pass --live to execute]

  #42 API-INS-001 [service-a]: re-pin body SHA + comment
      changed: story-1234-specs/services/service-a/apis/api-ins-001/spec.md
```

พอใจแล้วค่อย:

```text
/spec-sync-issues 1234 --live
```

กติกาที่ script ทำให้อัตโนมัติ:

| สภาพ Issue | สิ่งที่เกิด |
|---|---|
| open, ยังไม่มีใครแตะ | อัปเดต pinned SHA ใน body + comment รายชื่อไฟล์ที่เปลี่ยน |
| open, มีคนทำงานอยู่ (มี comment) | **ไม่แตะ body** — comment แจ้ง + ติด label `spec-updated` ให้คนตัดสินเอง |
| body ถูกแก้เองบน tracker (diverged) | **ไม่เขียนทับเด็ดขาด** — รายงานว่า diverged + comment + label |
| closed ไปแล้ว (โค้ด merge แล้ว) | เปิด Issue ใหม่ `type:rework` อ้างใบเดิม |
| ไฟล์ spec ของ API หายไปจาก HEAD (ถูกลบ/ย้าย) | comment แจ้ง + label `spec-updated` ให้คนตัดสิน — ไม่เขียนทับ ไม่ crash |
| ไฟล์ใน read order ไม่เปลี่ยน | **ไม่แตะเลย** — ไม่มี mass-update |
| เคย comment แจ้งสำหรับ SHA นี้ไปแล้ว | ข้าม — รัน `--live` ซ้ำไม่ comment ซ้ำ (เช็คจาก audit log) |

Service ที่มี Issue ค้างแบบ "แจ้งอย่างเดียว" (คนกำลังทำ/diverged/ไฟล์หาย) จะถูกบันทึกเป็น `out-of-sync` ใน `issues-state.json` — กลับเป็น `exported` เองเมื่อ sync รอบถัดไปอัปเดตได้ครบทุกใบ

> **หมายเหตุ**: dry-run ของ sync ต้องอ่านสถานะ Issue จาก GitHub (read-only) จึงต้อง `gh auth login` แล้ว — แต่ยังไม่มีอะไรถูกเขียน/comment ออกไปจนกว่าจะ `--live`

## 2.6 เช็คสถานะ + spec-gap loop

```text
/spec-status 1234
```

นอกจากสถานะ pipeline เดิม จะรายงานเพิ่ม: service ไหน export แล้ว, Issue เบอร์อะไร open/closed, pinned SHA ตามหลัง HEAD หรือไม่ (= ควร sync), และมี Issue `spec-gap` ค้างกี่ใบ

**spec-gap loop**: เมื่อ coding agent เจอ spec ไม่พอ/ขัดแย้งกัน มันจะ comment บน Issue + ติด label `spec-gap` แล้วหยุด — ขาไหลกลับคือ:

```text
อ่านคำถามใน comment ของ Issue
    → /spec-answer 1234 Q-xxx <คำตอบ>        (กลับเข้า Part 1)
    → /spec-run 1234                          (regenerate spec)
    → git commit
    → /spec-sync-issues 1234 --live           (Issue ใบนั้นกลับมา up-to-date เอง)
```

## 2.7 กติกาความปลอดภัย (ระบบบังคับให้ ไม่ต้องจำ)

- ไม่มี `--live` = ไม่มีอะไรถูกยิงจริง — เห็น plan ครบก่อนเสมอ
- `--live` ระดับ script ต้องระบุ `--service` เสมอ (ยิงทีละ service เท่านั้น — command ถามยืนยันให้ทีละตัว)
- export จาก working tree ที่แก้ค้างอยู่ไม่ได้ — ต้อง commit ก่อน
- script **ไม่มีคำสั่งปิด Issue** — การปิด = ตัดสินว่างานเสร็จ เป็นหน้าที่คน/CI
- ทุก action ที่แตะ tracker มี record ใน `issues.log.jsonl` ตรวจย้อนได้หมด
- ไม่แตะ `.state/` ของ Part 1 เด็ดขาด

---

# Troubleshooting รวม

| อาการ | สาเหตุ | แก้ |
|---|---|---|
| `Agent type 'extractor' not found` / command ไม่ขึ้น | เพิ่งติดตั้ง ยังไม่ reload | เปิด `/hooks` หรือ restart session |
| `/spec-run` ค้าง stage เดิมซ้ำๆ | validation ล้มเหลว | อ่าน error — มักเป็น schema/link violation ให้แก้ไฟล์นั้นแล้วรันใหม่ |
| service ไม่ `ready` ทั้งที่ตอบคำถามครบ | gate อื่นไม่ผ่าน (เช่น field ไม่มี mapping) | ดู `items` ใน `validation-report.yml` |
| แก้ไฟล์ใน `story-*-specs/` แล้วโดน block | hook เจอ schema/budget violation จริง | อ่าน reason แล้วแก้ตามนั้น ไม่ใช่ bug |
| export ฟ้อง `uncommitted changes` | spec ยังไม่ commit | `git add` + `git commit` แล้วรันใหม่ |
| export ฟ้อง `tracker not reachable` | `gh` ยังไม่ login หรือ repo ผิด | `gh auth login` / ระบุ `--repo org/repo` |
| export ฟ้อง `cannot derive tracker repo` | โปรเจกต์ไม่มี origin remote | ส่ง `--repo org/repo` ให้ script ตรง ๆ |
| sync รายงาน `DIVERGED` | มีคนแก้ body Issue เองบน tracker | ตั้งใจให้เป็นแบบนี้ — เข้าไปดู Issue แล้วตัดสินเอง ระบบจะไม่เขียนทับให้ |
| ลบ `.issues/` ทิ้งไปแล้ว | ไม่เป็นไร | รัน export ซ้ำ — ระบบ rebuild state จาก `spec-issue-meta` บน tracker ไม่สร้างใบซ้ำ |

# ข้อจำกัดที่รู้อยู่แล้ว

- Tracker รองรับ **GitHub (`gh` CLI) เท่านั้น** — GitLab ออกแบบ interface รอไว้แล้วแต่ยังไม่ implement
- ไฟล์จากรูป/สแกน (PDF/image) คุณภาพ extract ต่ำกว่าไฟล์ text — ตรวจ confidence ที่บันทึกไว้
- Diagram เป็นภาพประกอบ ไม่ใช่ source of truth — ขัดกับ spec.md ให้เชื่อ spec.md
- ตัว **coder agent ที่อ่าน Issue ไปเขียนโค้ดเป็น phase ถัดไป** ยังไม่อยู่ในระบบนี้
