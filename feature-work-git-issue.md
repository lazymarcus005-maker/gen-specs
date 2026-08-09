# Feature: Git Issue Export for Code Generation

> ต่อยอดจาก API Spec Pipeline ([rewrite-prompt.md](rewrite-prompt.md)) — แปลง spec package ที่ `codegen-ready` แล้วให้เป็น Git Issues ที่ code generator agent หยิบไปทำงานได้ทีละใบ
>
> **ขอบเขตของ feature นี้จบที่ "Issue ถูกสร้างและ sync ถูกต้อง"** — ตัว coder agent ที่อ่าน Issue ไปเขียนโค้ดเป็น phase ถัดไป ไม่อยู่ในเอกสารนี้

---

## 1. หลักการ (สืบทอดจาก pipeline เดิม + เพิ่มของใหม่)

1. **Issue เป็น pointer ไม่ใช่สำเนา** — ห้าม paste เนื้อ spec ลง Issue body เด็ดขาด Issue อ้างถึง spec package ด้วย path + **pinned commit SHA** เสมอ source of truth มีที่เดียวคือไฟล์ใน `story-*-specs/`
2. **State ของ feature นี้แยกขาดจาก pipeline เดิม** — เก็บใน `.issues/` ไม่ใช่ `.state/` (ดูข้อ 4) การ export/sync Issue ต้องไม่แตะ `.state/state.json` และ stage machine เดิม (`ingest → … → validate`) ต้องไม่รู้จัก feature นี้เลย — pipeline เดิมจบงานของมันที่ `codegen-ready` แล้ว
3. **Deterministic ก่อน AI** — การแตก Issue เป็นงาน mechanical (ข้อมูลครบใน `manifest.yml` + `codegen.yml` แล้ว) ใช้ script ล้วน ไม่มี LLM ตัดสินใจในเส้นทางนี้
4. **สร้าง Issue คือ external side effect** — ต้องขอ confirm จากผู้ใช้ก่อนยิงจริงเสมอ, มี `--dry-run` เป็น default posture, และ idempotent (รันซ้ำไม่สร้างซ้ำ)
5. **Service-by-service** — export ทีละ service เฉพาะ service ที่ `status: ready` ใน manifest; service ที่ blocked ยังไม่มี Issue จนกว่าจะ ready

---

## 2. Workflow

```text
[pipeline เดิม]                          [feature นี้]

intake (/spec-init, /spec-add)
    ↓
generate docs (/spec-run จน codegen-ready)
    ↓
─────────── เส้นแบ่ง state ───────────
    ↓
plan        อ่าน manifest → คำนวณชุด Issue ที่ควรมี (in-memory)
    ↓
preview     แสดง plan ให้ผู้ใช้เห็นครบก่อน (dry-run เสมอ)
    ↓
confirm     ผู้ใช้ยืนยันเป็นราย service
    ↓
export      สร้าง/อัปเดต Issue ทีละ service ตาม serviceGenerationOrder
    ↓
record      บันทึกผลลง .issues/issues-state.json
    ↓
sync        (เมื่อ spec เปลี่ยนภายหลัง) diff → อัปเดต Issue ที่กระทบ
```

### Preconditions ก่อน export ได้ (ตรวจโดย script ทุกครั้ง)

```text
manifest.yml status == codegen-ready                (ระดับ story)
   หรือ service เป้าหมายมี status == ready          (ระดับ service — export บางส่วนได้)
AND spec package ถูก commit เข้า git แล้ว            (ต้องมี SHA ให้ pin — working tree ที่แก้ค้างอยู่ export ไม่ได้)
AND git remote + issue tracker เข้าถึงได้            (gh auth status / GITLAB_TOKEN)
```

---

## 3. โครงสร้าง Issue ที่สร้าง

### 3.1 ต่อ 1 service ได้ Issue ชุดนี้

```text
Issue #0  [scaffold]  service-<name>: project scaffold + shared dependencies
Issue #1  [api]       API-XXX-001: <operationId>     blockedBy: #0
Issue #2  [api]       API-XXX-002: <operationId>     blockedBy: #0 (+ #1 ถ้า dependency ต่อกัน)
...
```

- **Scaffold issue (#0)**: โครง project, DI registration, shared interface ทุกตัวที่ปรากฏใน `dependencies` ของ codegen.yml รวมกันทั้ง service — ต้องเสร็จก่อน per-API issue เริ่ม เพื่อกัน agent หลายตัวชนกันบน shared files
- **Per-API issue**: 1 ใบ = 1 `codegen.yml` เป๊ะๆ ไม่รวม ไม่แตกย่อยกว่านั้น
- ลำดับข้าม service ตาม `serviceGenerationOrder` (service ที่ถูกเรียกมาก่อน service ที่เรียก)

### 3.2 Template ของ per-API issue body

```markdown
## <apiId>: <operationId>

**Spec package (source of truth):** `<repo-path>/story-<id>-specs` @ `<commit-sha>`
**Read order** (อ่านตามลำดับนี้เท่านั้น ไม่ต้องอ่านไฟล์อื่น):
1. `services/<svc>/apis/<api>/codegen.yml`
2. `services/<svc>/apis/<api>/spec.md`
3. `services/<svc>/apis/<api>/mapping.md`
4. `services/<svc>/contract.openapi.yml` (เฉพาะ operationId: <operationId>)

### Tasks
<!-- generate อัตโนมัติจาก `generate:` list ใน codegen.yml -->
- [ ] endpoint + request/response
- [ ] validator (ตาราง Validation ใน spec.md)
- [ ] handler (ตาม Behavior steps ใน spec.md ทุกข้อ)
- [ ] dependency client (ตาม Dependencies ใน mapping.md)
- [ ] unit tests ครอบ Acceptance Criteria ทุกข้อใน spec.md

### Rules for the coding agent
- spec.md/mapping.md/contract คือ source of truth — ห้าม implement ต่างจากที่เขียน
- เจอข้อมูลไม่พอหรือขัดแย้งกัน: **ห้ามเดา** — comment บน issue นี้ + ติด label `spec-gap` + หยุดงานใบนี้
- ห้ามแก้ไฟล์นอก feature folder ของ API นี้ ยกเว้นที่ scaffold issue เตรียมไว้ให้

<!-- spec-issue-meta: {"storyId":"STORY-1234","apiId":"API-XXX-001","specSha":"abc1234"} -->
```

- **Labels**: `spec-gen`, `service:<name>`, `apiId:<id>`, `type:scaffold|api`
- บรรทัด `spec-issue-meta` (HTML comment ท้าย body) คือ machine-readable key ที่ script ใช้จับคู่ Issue ↔ API ตอน sync — ห้าม template ไหนละเว้น

> **หมายเหตุ (model ต่าง ๆ)**: `render_api_body(profile="qwen")` ผลิต variant แบบ English-only, compact สำหรับ mid-tier coder agent (เช่น Qwen 3.6 35B Q4) — ดูวิธีใช้ที่ส่วน "การใช้งานกับ Qwen / Ollama" ใน [HOW-TO-USE.md](HOW-TO-USE.md) ตัว template เดิมในส่วนนี้ไม่เปลี่ยน

---

## 4. State Design (แยกจาก pipeline เดิมโดยสิ้นเชิง)

เก็บใน `story-*-specs/.issues/` — คนละโฟลเดอร์กับ `.state/` ของ pipeline เดิม:

```text
story-xxxx-specs/
├── .state/                  ← ของ pipeline เดิม feature นี้อ่านได้อย่างเดียว ห้ามเขียน
│   └── state.json
└── .issues/                 ← ของ feature นี้
    ├── issues-state.json    ← current snapshot
    └── issues.log.jsonl     ← append-only log ทุก external action
```

### 4.1 issues-state.json

```json
{
  "storyId": "STORY-1234",
  "tracker": "github",
  "repo": "org/claims-service-repo",
  "specSha": "abc1234",
  "services": {
    "claims-service": {
      "status": "exported",
      "scaffoldIssue": 41,
      "apis": {
        "API-CLAIMS-SERVICE-001": { "issue": 42, "state": "open", "specSha": "abc1234" }
      }
    },
    "service-b": { "status": "not-exported" }
  }
}
```

Service status: `not-exported | exported | out-of-sync | closed`

### 4.2 issues.log.jsonl

ทุกครั้งที่แตะ issue tracker (create/update/close/comment) ต้อง append 1 record: timestamp, action, issueNumber, apiId, specSha, dryRun true/false — external side effect ทุกครั้งต้องมีร่องรอยตรวจย้อนได้

---

## 5. Sync และ Drift Handling

เมื่อ spec เปลี่ยนหลัง export (มี decision ใหม่ → `/spec-answer` → artifact invalidated → `/spec-run` regenerate → commit ใหม่):

```text
sync = เทียบ specSha ใน issues-state.json กับ HEAD ของ spec package
    ↓
API ที่ไฟล์ใน readOrder เปลี่ยนระหว่าง 2 SHA
    ↓ (ตรวจด้วย git diff --name-only <old-sha> <new-sha>)
Issue ยัง open  → comment แจ้ง "spec updated: <files>" + อัปเดต pinned SHA ใน body
Issue closed แล้ว (โค้ด merge ไปแล้ว) → เปิด Issue ใหม่ type:rework อ้าง Issue เดิม
API ที่ไฟล์ไม่เปลี่ยน → ไม่แตะ Issue เลย (ห้าม mass-update)
```

กติกา:

- ห้าม sync แบบเขียนทับ body ทั้งใบถ้า coding agent เริ่มงานไปแล้ว (มี branch/PR ผูกอยู่ หรือมี comment จาก agent) — ให้ comment แจ้ง + label `spec-updated` แทน แล้วให้คนตัดสิน
- Issue ที่ผู้ใช้แก้เองบน tracker: script ตรวจเจอว่า body ไม่ตรง template (checksum ของ body ที่เราเขียนล่าสุด เก็บใน log) → รายงานว่า diverged, ไม่เขียนทับเงียบๆ

### spec-gap loop (ขาไหลกลับ)

Issue ที่ถูก label `spec-gap` โดย coding agent คือ input กลับเข้า pipeline เดิม: ผู้ใช้เอาคำถามใน comment ไปเข้า `/spec-answer` (หรือ gap-analyzer round ใหม่) → spec เปลี่ยน → commit → `sync` จะพา Issue นั้นกลับมา up-to-date เอง — feature นี้ไม่ตอบคำถามเอง ไม่แก้ spec เอง

---

## 6. Commands

### `/spec-export-issues <story-id> [service] [--live]`

1. ตรวจ preconditions (ข้อ 2) — ไม่ผ่านข้อไหนรายงานตรงๆ แล้วหยุด
2. อ่าน `manifest.yml` → สร้าง plan: service ไหน ready, จะได้ Issue กี่ใบ (scaffold + per-API), blockedBy อะไร
3. **แสดง plan เต็มๆ ให้ผู้ใช้ดูก่อนเสมอ** (dry-run คือ default — ไม่มี `--live` = ไม่ยิงอะไรจริง)
4. เมื่อผู้ใช้สั่ง `--live`: ยิง `gh issue create` / GitLab API **ทีละ service ตาม serviceGenerationOrder** และขอ confirm ราย service ถ้า export หลาย service ในครั้งเดียว
5. Idempotent: ก่อนสร้างเช็ค `issues-state.json` + ค้นหา issue เดิมจาก `spec-issue-meta` — เจอแล้ว update แทน create, ไม่มีทางได้ใบซ้ำ
6. บันทึกผลลง `.issues/` ทั้ง state และ log

### `/spec-sync-issues <story-id> [--live]`

รัน sync logic ข้อ 5 — dry-run default เหมือนกัน แสดงก่อนว่าจะ comment/update/สร้าง rework ใบไหนบ้าง

### `/spec-status` (ขยายของเดิม)

เพิ่ม section: ถ้ามี `.issues/` ให้รายงาน export status ราย service + จำนวน issue open/closed + `spec-gap` ที่ค้าง

---

## 7. Safety Rules (สรุปรวม)

| กติกา | เหตุผล |
|---|---|
| dry-run เป็น default, `--live` ต้อง explicit | สร้าง issue คือ side effect ภายนอก ย้อนได้ยาก |
| confirm ราย service ก่อนยิงจริง | ผู้ใช้เห็นขอบเขตความเสียหายก่อนเสมอ |
| Issue = pointer + pinned SHA, ห้ามลอกเนื้อ spec | กัน drift / กัน source of truth ซ้อน |
| ห้าม export จาก working tree ที่ยังไม่ commit | SHA ที่ pin ต้องชี้เนื้อหาที่มีจริงถาวร |
| idempotent ด้วย `spec-issue-meta` key | รันซ้ำ/รันพลาดครึ่งทาง ไม่สร้างใบซ้ำ |
| ห้ามเขียนทับ issue ที่คนหรือ agent แตะไปแล้ว | เคารพงานที่กำลังเดิน — comment แจ้งแทน |
| ห้ามแตะ `.state/` ของ pipeline เดิม | สอง state machine แยกขาด พังฝั่งเดียวไม่ลามอีกฝั่ง |
| ทุก external action ลง `issues.log.jsonl` | audit trail ตรวจย้อนได้ทุกการยิง API |
| script ไม่ปิด issue เอง ยกเว้นสั่ง explicit | การปิด issue คือการตัดสินว่างานเสร็จ — เป็นของคน/CI ไม่ใช่ exporter |

---

## 8. สิ่งที่ต้องสร้าง (implementation scope)

| ชิ้น | ลักษณะ | หมายเหตุ |
|---|---|---|
| `scripts/export_issues.py` | Python ล้วน | plan/preview/create/update, idempotent, เขียน `.issues/` |
| `scripts/sync_issues.py` | Python ล้วน | diff SHA → comment/update/rework issue |
| `schemas/issues-state.schema.json` | JSON Schema | validate `.issues/issues-state.json` เหมือน artifact อื่น |
| `.claude/commands/spec-export-issues.md` | command | wrapper + กติกา confirm |
| `.claude/commands/spec-sync-issues.md` | command | wrapper |
| แก้ `.claude/commands/spec-status.md` | เพิ่ม section | รายงาน issue status |
| Fixture + negative tests | เหมือน Step 1 เดิม | ทดสอบกับ `gh --repo` บน test repo หรือ mock ก่อน `--live` จริง |

Tracker รองรับ: GitHub (`gh` CLI) ก่อน, GitLab เป็น interface เดียวกันเพิ่มทีหลัง — ออกแบบ `export_issues.py` ให้ tracker เป็น adapter ตั้งแต่แรก

---

## 9. Definition of Done

1. Export ได้เฉพาะเมื่อ preconditions ผ่านครบ (codegen-ready + committed + tracker เข้าถึงได้)
2. Dry-run แสดง plan ครบถ้วนโดยไม่ยิงอะไรจริง
3. `--live` สร้าง scaffold issue + per-API issue ครบ ทีละ service ตามลำดับ พร้อม labels/blockedBy/pinned SHA
4. รันซ้ำไม่สร้าง issue ซ้ำ (idempotent ผ่าน `spec-issue-meta`)
5. spec เปลี่ยน → `sync` อัปเดตเฉพาะ issue ที่ไฟล์ใน readOrder เปลี่ยนจริง, ไม่แตะใบอื่น
6. Issue ที่มีงานเดินอยู่ไม่ถูกเขียนทับ — ได้ comment + label แทน
7. `.issues/` state แยกขาดจาก `.state/` — ลบ `.issues/` ทิ้งทั้งโฟลเดอร์แล้ว pipeline เดิมยังทำงานปกติทุกอย่าง
8. ทุก external action มี record ใน `issues.log.jsonl`
