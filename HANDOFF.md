# Handoff: API Spec Pipeline — เริ่มงาน Implementation

> เอกสารส่งต่องานสำหรับ session/ทีมถัดไป — อ่านไฟล์นี้ไฟล์เดียวแล้วเริ่มงานได้เลย
> อัปเดตล่าสุด: 2026-07-12

---

## 1. เป้าหมายของโปรเจกต์ (ห้ามหลุดจากนี้)

สร้าง **pipeline ผลิตชุดเอกสาร specification ขนาดเล็กที่สุดที่เพียงพอ** ให้ **LLM ขนาดกลาง** นำไป generate code ของ Web API ได้ถูกต้อง**ในระดับ logic** โดยไม่ต้องกลับไปอ่าน source document ต้นทาง

เงื่อนไขตายตัวจากเจ้าของงาน:

1. **SRS และ User Story คือ source of truth** — เมื่อ source ขัดกัน ยึด SRS/US เสมอ ถ้า SRS/US เองกำกวม → สร้าง question ถามผู้ใช้ ห้ามเดา
2. **Minimum sufficient output** — แยกหลายไฟล์ได้เพื่อ separate context แต่ต้อง link ถึงกัน ห้ามสร้างไฟล์ที่ไม่กระทบความถูกต้องของ code
3. 1 story กระทบได้**หลาย service** และต้องมี **gateway contract**
4. **Diagram แยกไฟล์** ใน `diagrams/` แล้วให้จุดใช้งาน link มา — diagram เป็นภาพประกอบ ไม่ใช่ source of truth
5. **ไม่สร้าง web platform** — เป็น CLI/agent pipeline บน filesystem (Markdown/YAML, Git-friendly) เท่านั้น

## 2. ไฟล์ในโปรเจกต์ตอนนี้

| ไฟล์ | สถานะ |
|---|---|
| `prompt.md` | spec ฉบับแรก (over-scope: มี web UI + PostgreSQL) — **เก็บไว้อ้างอิง ไม่ใช้แล้ว** |
| `rewrite-prompt.md` | **spec ฉบับใช้งานจริง** — ผ่านการรีวิวและปรับ multi-service/gateway/diagram แล้ว ใช้ไฟล์นี้เป็น requirement ของงาน implement |
| `HANDOFF.md` | ไฟล์นี้ |

ยังไม่มี source code ใด ๆ — งานเริ่มจากศูนย์

## 3. Design decisions ที่ตัดสินใจแล้ว (อย่ารื้อ)

| เรื่อง | ตัดสินใจ | เหตุผล |
|---|---|---|
| รูปแบบระบบ | CLI/agent pipeline บน Claude Code (และ map ไป OpenCode ได้) ไม่มี web UI/DB | Claude Code เป็น harness ให้อยู่แล้ว (agent loop = stage runner, filesystem = state store) |
| ไฟล์ต่อ 1 API | **3 ไฟล์เท่านั้น**: `spec.md`, `mapping.md`, `codegen.yml` | minimum sufficient; request/response shape อยู่ใน OpenAPI ห้ามเขียนซ้ำ |
| Single source per fact | shape→OpenAPI, logic→spec.md, mapping/dependency→mapping.md, routing→gateway/, diagram→diagrams/ | กัน drift ระหว่างไฟล์ ซึ่งอันตรายกับ mid-tier LLM |
| Stage machine | 6 ขั้น: ingest → extract → analyze → answer → generate → validate | ลดจาก 14 ขั้นของฉบับแรก |
| Readiness | Critical gates ต้องผ่านทั้งหมด **ประเมินแยกราย service** — ห้ามใช้คะแนนเฉลี่ย | service ที่ ready generate ได้เลย ไม่รอ service ที่ blocked |
| Size budget | ~1,500 token/ไฟล์, ~6,000 token/context ชุดของ 1 API | เกิน = แตกหน่วยงาน ไม่ใช่เขียนยาวขึ้น |
| Validation | งาน mechanical (link check, schema, budget, gates) เป็น **script ไม่ใช่ LLM** | ผลต้องนิ่ง ทำซ้ำได้ |
| Entry point | `manifest.yml` ระดับ story + `readOrder` ใน codegen.yml ต่อ API | code generator อ่านตามนี้เท่านั้น ไม่แตะ source document |

รายละเอียดเต็ม (โครงสร้าง directory, template ทุกไฟล์, precedence, gates, restrictions) อยู่ใน `rewrite-prompt.md` — **อ่านทั้งไฟล์ก่อนเริ่ม**

## 4. สิ่งที่ต้องสร้าง (scope งานนี้)

สร้างเป็น `.claude/` directory (หรือ plugin) ในโปรเจกต์นี้ ประกอบด้วย:

### 4.1 Commands / Skills — 5 ตัว

| Command | หน้าที่ |
|---|---|
| `/spec-init <story-id>` | สร้าง `story-<id>-specs/` + `state.json` + `sources.yml` เปล่า |
| `/spec-add <files...>` | ลงทะเบียน source: checksum, category, precedence (ตามข้อ 2 ของ rewrite-prompt), แปลง PDF/Word/image เป็น text cache |
| `/spec-run` | Orchestrator: อ่าน `state.json` → ไล่ stage → dispatch subagent → หยุดเมื่อเจอ blocking question หรือครบ pipeline |
| `/spec-answer <q-id>` | บันทึก decision → invalidate เฉพาะ artifact ใน `invalidates` → regenerate เฉพาะนั้น → validate ใหม่ |
| `/spec-status` | สรุป state + readiness ราย service จาก `validation-report.yml` |

Orchestrator เป็น main session (ไม่ใช่ subagent) เพราะต้อง interactive กับผู้ใช้ตอนมี question

### 4.2 Subagents — 5 ตัว (`.claude/agents/`)

| Agent | เขียนได้เฉพาะ | กฎสำคัญใน prompt |
|---|---|---|
| `extractor` | `requirements.yml` | SRS/US ชนะทุก source, ห้าม invent requirement, กำกวม → `needs-confirmation` |
| `gap-analyzer` | `questions.yml` | ฝัง gap checklist (HTTP status, no-data, nullable, timeout, retry, auth, error mapping ฯลฯ), รวมคำถามที่เกี่ยวกันเป็นชุด, ห้ามถามสิ่งที่ตอบได้จาก source |
| `spec-writer` | `services/*/apis/<api>/` | **1 invocation ต่อ 1 API** ส่งเฉพาะ relevant context; behavior เป็น numbered steps ห้ามคำกว้าง ("handle errors properly" ฯลฯ); ทุก step จาก decision อ้าง DEC-ID |
| `contract-writer` | `contract.openapi.yml` ราย service + `gateway/` | gateway route ทุกเส้นต้อง map ไป operationId จริง; auth ระดับ gateway/service แยกชัด |
| `validator` | `validation-report.yml` | ตรวจเฉพาะ semantic consistency; mechanical เรียก script; ห้ามแก้ artifact เอง |

### 4.3 Scripts (deterministic) — 4 ตัว (`scripts/`)

| Script | ตรวจอะไร |
|---|---|
| `validate_schema.py` | YAML ทุกไฟล์ตรงกับ JSON Schema (ต้องเขียน schema ~6 ไฟล์: sources, requirements, questions, decisions, codegen, manifest) |
| `check_links.py` | ทุก REQ/DEC/DIA/operationId reference ชี้ของที่มีจริง; diagram ทุกตัวถูก link อย่างน้อย 1 จุด; ไม่มี link เสีย |
| `check_budget.py` | size budget ต่อไฟล์ + ต่อ context ชุด (`readOrder` รวมกัน) |
| `readiness.py` | คำนวณ critical gates ราย service + gateway → เขียนส่วน gates ใน `validation-report.yml` และ update status ใน `manifest.yml` |

### 4.4 Hook — 1 ตัว

`PostToolUse` บน Write/Edit: ถ้าไฟล์อยู่ใต้ `story-*-specs/` → รัน `validate_schema.py` + `check_budget.py` ทันที fail = ตีกลับให้ agent แก้ (นี่คือกลไกบังคับ template จริง ไม่ใช่ขอร้องใน prompt)

### 4.5 Acceptance test

`/spec-codegen-test` — spawn subagent ด้วย **model เล็กกว่า (Haiku/Sonnet)** อ่านเฉพาะ `manifest.yml` + ไฟล์ตาม `readOrder` ของ 1 API แล้ว generate code → เทียบกับ Acceptance Criteria ใน spec.md — ผ่านเมื่อ behavior/mapping/validation/error ตรงครบโดยไม่เปิด source document

## 5. ลำดับงาน (ทำตามนี้)

```text
Step 1: JSON Schemas (6 ไฟล์) + scripts 4 ตัว + hook
        → ทดสอบ script กับ fixture มือก่อน มี LLM เข้ามาเกี่ยวทีหลัง
Step 2: /spec-init + /spec-add + state.json (resume ได้)
Step 3: extractor + gap-analyzer agents + /spec-run (ครึ่งแรกของ pipeline: ingest→extract→analyze)
Step 4: /spec-answer + decision → invalidation logic
Step 5: spec-writer + contract-writer (generate stage, ราย API / ราย service / gateway)
Step 6: validator + readiness → /spec-status
Step 7: /spec-codegen-test — พิสูจน์ DoD ข้อ 12 ด้วย story ตัวอย่างจริง 1 เรื่อง
        (แนะนำ: story insurance policies ที่ใช้เป็นตัวอย่างใน rewrite-prompt.md)
```

Definition of Done ทั้ง 12 ข้ออยู่ใน `rewrite-prompt.md` ข้อ 13

## 6. ความเสี่ยงที่รู้อยู่แล้ว (อย่าเสียเวลาค้นพบซ้ำ)

- **Idempotency ของ LLM stage เป็นได้แค่ประมาณ** — บังคับด้วย template ตายตัว + hook validation ไม่ใช่หวังให้ model นิ่งเอง
- **ห้ามให้ LLM ทำงาน mechanical validation** — ผลไม่นิ่ง ใช้ script เท่านั้น (จึงให้ทำ Step 1 ก่อน)
- **Image diagram extraction คุณภาพต่ำกว่าไฟล์ text** — ตั้ง confidence ต่ำ + สร้าง question ยืนยันเมื่อ extract จากรูป
- **spec-writer ต้องได้ context แคบ** — ถ้า orchestrator เผลอส่งทั้ง story ให้ทุก API จะพังหลัก "relevant context only" และ token บวม
- OpenCode: map ได้เกือบ 1:1 (`.opencode/command/`, `.opencode/agent/` + model ต่อ agent ใน frontmatter) — เก็บเนื้อ prompt/schema/script ไว้ folder กลางแล้วให้ทั้งสองฝั่งเป็น wrapper บาง ๆ

## 7. คำสั่งเริ่มงาน

```text
อ่าน HANDOFF.md และ rewrite-prompt.md ทั้งไฟล์ แล้วเริ่ม Step 1
ตามลำดับงานในข้อ 5 — สร้าง JSON Schemas, scripts, hook พร้อม fixture ทดสอบ
เสร็จแต่ละ step ให้รายงานก่อนไป step ถัดไป
```
