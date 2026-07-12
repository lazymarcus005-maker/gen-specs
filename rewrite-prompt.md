# Build Prompt: API Specification Pipeline for Code Generation

สร้างระบบชื่อชั่วคราวว่า **API Spec Pipeline**

ระบบนี้รับเอกสาร requirement (SRS, User Story และเอกสารประกอบ) แล้วผลิต **ชุด specification ขนาดเล็กที่สุดที่เพียงพอ** ให้ LLM ขนาดกลางนำไป generate code ของ Web API ได้ถูกต้องในระดับ logic โดยไม่ต้องกลับไปอ่าน source document ต้นทาง

ระบบนี้ไม่ใช่ code generator และไม่ใช่ web application — เป็น **pipeline ที่รันผ่าน CLI หรือ agent** ทำงานกับไฟล์ Markdown/YAML บน filesystem ทั้งหมด (Git-friendly)

---

## 1. หลักการสูงสุด (Governing Principles)

กฎเหล่านี้มีลำดับความสำคัญสูงกว่าทุกส่วนของเอกสารนี้:

1. **SRS และ User Story คือ source of truth ของ requirement**
   เมื่อข้อมูลใน source ขัดแย้งกัน ให้ยึดตามลำดับ:

   ```text
   User Decision (คำตอบจากผู้ใช้ใน decision log)
   > SRS / User Story / Acceptance Criteria
   > Existing API Spec / OpenAPI / Database Schema
   > Diagram (sequence, flow, ER)
   > เอกสารประกอบอื่น
   ```

   หาก SRS/User Story ขัดแย้ง*กันเอง*หรือกำกวม → สร้าง open question ห้ามตัดสินใจแทนผู้ใช้

2. **Minimum sufficient output** — สร้างเอกสารน้อยที่สุดที่ code generator ยังทำงานถูก
   ห้ามสร้างไฟล์ที่ไม่มีผลต่อความถูกต้องของ code

3. **Single source per fact** — ข้อมูลแต่ละชนิดอยู่ที่เดียว ไฟล์อื่นอ้างด้วย ID หรือ link ห้ามคัดลอกซ้ำ
   * request/response shape, type, required, nullable → อยู่ใน OpenAPI ของ service เท่านั้น
   * business logic และ flow → อยู่ใน `spec.md` เท่านั้น
   * field mapping และ dependency contract → อยู่ใน `mapping.md` เท่านั้น
   * routing, gateway auth, header transformation → อยู่ใน `gateway/` เท่านั้น
   * diagram → อยู่ใน `diagrams/` เท่านั้น จุดใช้งาน link มา ห้าม embed ซ้ำ

4. **ห้ามเดา** — ข้อมูลสำคัญที่ขาด ให้สร้าง question; ข้อมูลไม่ critical ให้สร้าง assumption พร้อมระบุ confidence และบันทึกไว้เสมอ

5. **Size budget** — เอกสารแต่ละไฟล์ต้องไม่เกิน ~1,500 token และ context ทั้งชุดของ 1 API (spec.md + mapping.md + OpenAPI ส่วนที่เกี่ยว + codegen.yml) ต้องรวมกันไม่เกิน ~6,000 token หากเกิน ให้แตก API ออกเป็นหน่วยย่อยลง ไม่ใช่เขียนไฟล์ให้ยาวขึ้น

---

## 2. Supported Inputs

รองรับ input ต่อไปนี้ (จัดกลุ่มตาม precedence ในข้อ 1):

**Requirement sources (source of truth):**

* SRS
* User Story
* Acceptance Criteria
* Business Requirement

**Technical sources (ใช้เติมรายละเอียด ไม่ override requirement):**

* Existing API Specification / OpenAPI
* Database Schema / ER Diagram / Data Dictionary
* Dependency Specification
* Sequence / Flow Diagram
* Error Catalog
* Security Requirement
* Coding / Architecture Convention
* Mock Request/Response
* Source code snippets

รูปแบบไฟล์: Markdown, plain text, YAML, JSON, OpenAPI, SQL, Mermaid, PDF, Word, image diagram

ทุก input ลงทะเบียนใน `sources.yml` หนึ่งรายการต่อไฟล์:

```yaml
- id: SRC-001
  filename: srs-insurance-v2.docx
  category: srs            # srs | user-story | openapi | db-schema | diagram | convention | other
  precedence: 1            # ตามลำดับในข้อ 1 (เลขน้อย = เชื่อก่อน)
  checksum: sha256:...
  status: extracted
  notes: ""
```

---

## 3. Pipeline Stages

ทำงานเป็น stage machine 6 ขั้น แต่ละ stage มี objective เดียว:

```text
1. ingest       → ลงทะเบียน source, แปลงเป็น text ที่ LLM อ่านได้
2. extract      → สกัด requirement พร้อม source reference และ unique ID
3. analyze      → ตรวจ gap, conflict, missing information → สร้าง open questions
4. answer       → รับคำตอบผู้ใช้ → บันทึก decision → ระบุ artifact ที่กระทบ
5. generate     → สร้าง spec ต่อ API (เฉพาะ artifact ที่ pending หรือ invalidated)
6. validate     → ตรวจ consistency + ประเมิน codegen readiness
```

กติกา:

* stage fail → บันทึกลง `state.json` แล้ว retry stage เดิม
* ได้คำตอบใหม่ → invalidate เฉพาะ artifact ที่กระทบ → กลับไป stage 5 เฉพาะส่วนนั้น → validate ใหม่
* ห้าม regenerate ทุกไฟล์เมื่อมีการเปลี่ยนแปลงเล็กน้อย
* resume ได้จาก stage ล่าสุดที่สำเร็จ โดยไม่ต้องอ่าน source ทั้งหมดใหม่

---

## 4. Output Structure

Output ทั้งหมดของ 1 story:

1 story อาจกระทบได้หลาย service — โครงสร้างจึงแบ่งเป็น 2 ระดับ: **story-level** (requirement, question, decision, diagram ใช้ร่วมกัน) และ **service-level** (contract + API specs ของ service นั้น)

```text
story-xxxx-specs/
├── sources.yml                  # source index + precedence
├── requirements.yml             # requirement ทั้งหมด พร้อม ID และ source ref
├── questions.yml                # open + answered questions
├── decisions.yml                # decision log
├── manifest.yml                 # entry point สำหรับ code generator (ดูข้อ 7)
│
├── diagrams/                    # diagram แยกไฟล์ (Mermaid) — ดูข้อ 4.1
│   ├── DIA-001-component-impact.mmd
│   ├── DIA-002-seq-get-policies.mmd
│   └── DIA-003-er-insurance.mmd
│
├── gateway/
│   ├── gateway-contract.openapi.yml   # route ที่ expose ผ่าน gateway
│   └── gateway-spec.md                # routing, auth, rate limit, header mapping
│
├── services/
│   ├── service-a/
│   │   ├── contract.openapi.yml       # OpenAPI ของ service (source เดียวของ shape/type)
│   │   └── apis/
│   │       ├── api-xxxx-01/
│   │       │   ├── spec.md            # overview + behavior + validation + errors
│   │       │   ├── mapping.md         # field mapping + dependency contracts
│   │       │   └── codegen.yml        # instruction สำหรับ code generator
│   │       └── api-xxxx-02/
│   │           └── ...
│   └── service-b/
│       └── ...
│
├── validation-report.yml        # ผล consistency check + codegen readiness
│
└── .state/
    ├── state.json               # current stage snapshot
    └── state.log.jsonl          # append-only event log
```

รวมต่อ 1 API = **3 ไฟล์**, ต่อ 1 service = OpenAPI 1 ไฟล์, ระดับ story = index/gateway/diagram ตามที่ใช้จริง ห้ามเพิ่มไฟล์ประเภทใหม่โดยไม่มีเหตุผลที่กระทบความถูกต้องของ code และห้ามสร้าง `gateway/` หรือ `diagrams/` เปล่า ๆ ถ้า story ไม่ได้กระทบ gateway หรือไม่มี diagram ที่จำเป็น

**Linking convention:** ทุกการอ้างข้ามไฟล์ใช้ 2 อย่างคู่กัน — unique ID (เช่น `REQ-001`, `DEC-003`, `DIA-002`) และ relative markdown link (เช่น `[REQ-001](../../../../requirements.yml)`) เพื่อให้ทั้งคนและ AI ตามได้

### 4.1 Diagrams

Diagram ทุกตัวเป็นไฟล์แยกใน `diagrams/` (Mermaid `.mmd`) มี unique ID ขึ้นต้นด้วย `DIA-` แล้วให้**จุดที่ใช้งานเป็นคน link มา** — ไม่ embed เนื้อ diagram ลงใน spec:

* `spec.md` ที่มี flow ซับซ้อน → link sequence diagram ของตัวเองใน section Behavior
* `manifest.yml` → link component impact diagram ระดับ story
* `mapping.md` ที่มี data model ซับซ้อน → link ER diagram

กติกา:

* Diagram เป็น**ภาพประกอบ ไม่ใช่ source of truth** — เมื่อ diagram ขัดกับ spec.md ให้ยึด spec.md (ตาม precedence ข้อ 1)
* ทุก diagram ต้องถูก link จากอย่างน้อย 1 จุดใช้งาน — diagram ที่ไม่มีใคร link ถือว่าไม่จำเป็น ห้ามสร้าง
* สร้าง diagram เฉพาะเมื่อช่วยให้ code generator เข้าใจ flow ได้ดีกว่าข้อความ (เช่น multi-service sequence) — flow เส้นตรงธรรมดาใช้ numbered steps พอ
* diagram นับรวมใน size budget ของ context ชุดที่ link มันไป

---

## 5. Requirements และ Questions

### 5.1 requirements.yml

ทุก requirement ต้องมี unique ID, source reference และ status:

```yaml
- id: REQ-001
  type: functional          # functional | validation | error | security | data | non-functional
  statement: >
    The API must retrieve insurance policies belonging to the specified customer.
  sourceRefs:
    - { sourceId: SRC-001, section: "Acceptance Criteria 1" }
  status: confirmed         # extracted | needs-confirmation | confirmed | conflicted | deprecated
  confidence: high
```

กติกา extract:

* สกัดเฉพาะสิ่งที่เขียนอยู่ใน source ห้ามออกแบบ solution เพิ่ม
* requirement จาก SRS/User Story ขัดกับ technical source → ยึด SRS/User Story แล้วบันทึก conflict ไว้ใน notes
* requirement ที่กำกวม → status `needs-confirmation` และสร้าง question

### 5.2 questions.yml

สร้างคำถามเฉพาะเรื่องที่**มีผลต่อ implementation** และตอบไม่ได้จาก source ที่มี:

```yaml
- id: Q-001
  priority: blocking        # blocking | important | optional
  question: เมื่อไม่พบข้อมูล ควรตอบ HTTP 200 + empty list หรือ HTTP 404?
  reason: User Story ไม่ระบุ no-data behavior
  affects: [REQ-001, apis/api-xxxx-01]
  options:
    - { id: A, value: "HTTP 200 with empty list", recommended: true }
    - { id: B, value: "HTTP 404" }
  status: open
  answer: null
```

รวมคำถามที่เกี่ยวข้องกันเป็นชุดเดียว ห้ามถามทีละข้อจนผู้ใช้ล้า

### 5.3 decisions.yml

ทุกคำตอบกลายเป็น decision ที่ trace ได้:

```yaml
- id: DEC-001
  questionId: Q-001
  decision: Return HTTP 200 with an empty items array
  answeredBy: user
  answeredAt: 2026-07-12T11:30:00+07:00
  invalidates: [apis/api-xxxx-01/spec.md, contract.openapi.yml]
```

Decision ที่ confirm แล้ว ห้าม model แก้เอง

---

## 6. API Specification Format (3 ไฟล์ต่อ API)

### 6.1 spec.md

โครงสร้างคงที่ (deterministic template, stable section order):

````markdown
# API-XXX-01: <name>

## Overview
- Service: service-a
- Method/Route: GET /v1/customers/{citizenId}/insurance-policies
- Exposed via gateway: yes → [gateway-contract.openapi.yml](../../../../gateway/gateway-contract.openapi.yml)
- Auth: <authentication + authorization>
- Contract: [contract.openapi.yml](../../contract.openapi.yml) → operationId: GetInsurancePoliciesV1
- Requirements: [REQ-001](../../../../requirements.yml), REQ-002
- Decisions: [DEC-001](../../../../decisions.yml)

## Behavior
Sequence: [DIA-002](../../../../diagrams/DIA-002-seq-get-policies.mmd)

1. Validate citizenId.
2. Retrieve customer information via ICustomerService (see [mapping.md](mapping.md)).
3. If customer does not exist, return CUSTOMER_NOT_FOUND.
4. Retrieve insurance policies.
5. Filter policies where status == "ACTIVE".
6. Map response fields (see [mapping.md](mapping.md)).
7. Sort by coverageEndDate descending.
8. Return HTTP 200. If no policies, return HTTP 200 with empty items array (DEC-001).

## Alternative Flows
- Dependency timeout → DEPENDENCY_TIMEOUT (no retry beyond policy in mapping.md)
- Validation failure → VALIDATION_ERROR

## Validation
| Field     | Rule              | Error code          |
|-----------|-------------------|---------------------|
| citizenId | Required          | VALIDATION_REQUIRED |
| citizenId | Exactly 13 digits | INVALID_CITIZEN_ID  |

## Errors
| Error code         | HTTP | Condition               | Retryable |
|--------------------|-----:|-------------------------|-----------|
| VALIDATION_ERROR   |  400 | Invalid request         | No        |
| CUSTOMER_NOT_FOUND |  404 | Customer does not exist | No        |
| DEPENDENCY_TIMEOUT |  504 | Dependency timeout      | Yes       |

## Acceptance Criteria
- AC-1 (REQ-001): valid citizenId with active policies → 200 + sorted list
- AC-2 (DEC-001): valid citizenId, no policies → 200 + empty items
- AC-3: invalid citizenId → 400 VALIDATION_ERROR
````

กติกาการเขียน behavior:

* เขียนเป็น numbered steps ทุก step ต้อง explicit
* ห้ามใช้คำกว้าง: "map accordingly", "handle errors properly", "validate as required", "process response"
* ครอบคลุม: main flow, no-data flow, validation failure, dependency failure, timeout, auth failure
* ทุก step ที่มาจาก decision ให้อ้าง DEC-ID กำกับ
* **ห้าม**เขียน request/response shape ซ้ำในไฟล์นี้ — อ้าง operationId ใน OpenAPI แทน

### 6.2 mapping.md

ทุก output field ต้องมี source ชัดเจน + dependency contract แบบย่อ:

````markdown
# Mapping: API-XXX-01

## Response Field Mapping
| Target field    | Source                   | Transformation    | Fallback     |
|-----------------|--------------------------|-------------------|--------------|
| policyId        | dep.runningNo            | Convert to string | None         |
| productName     | dep.productNameTh        | Trim              | Empty string |
| coverageEndDate | dep.expiryDate           | ISO-8601          | None         |

## Dependencies
### DEP-001: Customer API
- Endpoint: GET /internal/customers/{citizenId}
- Timeout: 5s, Retry: none
- Error mapping: 404 → CUSTOMER_NOT_FOUND, timeout → DEPENDENCY_TIMEOUT
- Auth: internal token
````

ห้ามสร้าง field ที่ไม่มี source โดยไม่บันทึกเป็น assumption

### 6.3 codegen.yml

Instruction สำหรับ code generator — เป็น **entry point ต่อ API** บอกทั้ง "อ่านอะไร" และ "สร้างอะไร":

```yaml
apiId: API-XXX-01
operationId: GetInsurancePoliciesV1
method: GET
route: /v1/customers/{citizenId}/insurance-policies

# ลำดับการอ่าน context — code generator อ่านตามนี้เท่านั้น ไม่ต้องอ่าน source อื่น
readOrder:
  - spec.md
  - mapping.md
  - ../../contract.openapi.yml                          # เฉพาะ operationId นี้
  - ../../../../diagrams/DIA-002-seq-get-policies.mmd   # เฉพาะ diagram ที่ spec.md link (ถ้ามี)

target:
  project: CXNTLAppMyInsurance
  featureFolder: Features/InsurancePolicies/GetAllV1
  runtime: dotnet-8

architecture:
  style: clean-architecture
  requestPattern: cqrs
  handlerPattern: IRequestHandler
  resultPattern: ResultWrapper

libraries:
  validation: FluentValidation
  mapping: Mapster
  testing: xUnit
  mocking: NSubstitute

generate:
  - endpoint
  - request
  - response
  - validator
  - handler
  - dependency-client
  - unit-tests

dependencies:
  - { interface: ICustomerService, method: GetCustomerAsync }
  - { interface: IInsurancePlatformService, method: GetPoliciesAsync }

requirementRefs: [REQ-001, REQ-002]
decisionRefs: [DEC-001]
assumptions: []
blockedBy: []
```

---

## 7. manifest.yml (Entry Point ระดับ Story)

ไฟล์แรกที่ code generator อ่าน — บอกว่า story นี้กระทบ service ใดบ้าง แต่ละ service มี API อะไร generate ลำดับไหน และ readiness แยกราย service:

```yaml
storyId: STORY-1234
status: waiting-for-user     # in-progress | waiting-for-user | blocked | codegen-ready
impactDiagram: diagrams/DIA-001-component-impact.mmd

gateway:
  affected: true
  contract: gateway/gateway-contract.openapi.yml
  spec: gateway/gateway-spec.md
  status: ready

services:
  - id: service-a
    contract: services/service-a/contract.openapi.yml
    status: ready            # service ที่ผ่าน gate ครบ generate ได้เลย ไม่ต้องรอ service อื่น
    apis:
      - id: API-XXX-01
        path: services/service-a/apis/api-xxxx-01/codegen.yml
        status: ready
        generationOrder: 1
  - id: service-b
    contract: services/service-b/contract.openapi.yml
    status: blocked
    apis:
      - id: API-YYY-01
        path: services/service-b/apis/api-yyyy-01/codegen.yml
        status: blocked
        blockedBy: [Q-002]

# ลำดับ generate ข้าม service เมื่อมี dependency ต่อกัน
# (เช่น service-a เรียก service-b → generate service-b ก่อน)
serviceGenerationOrder: [service-b, service-a]

sharedContext:
  conventions: <project convention summary หรือ path>
openQuestions: [Q-002]
```

กติกา multi-service:

* readiness ประเมิน**ราย service** — service ที่ผ่าน gate ครบมี status `ready` และ generate ได้ทันที ไม่ต้องรอ service ที่ยัง blocked
* API ที่ service หนึ่งเรียกอีก service ใน story เดียวกัน → ฝั่งผู้เรียกอ้าง contract ของฝั่งผู้ให้บริการด้วย relative link ใน `mapping.md` ห้ามลอก schema มาซ้ำ
* `serviceGenerationOrder` ต้องเรียงตาม dependency ระหว่าง service (ผู้ให้บริการมาก่อนผู้เรียก)

### 7.1 Gateway Contracts

สร้างเมื่อ story กระทบ gateway เท่านั้น ประกอบด้วย 2 ไฟล์:

**`gateway/gateway-contract.openapi.yml`** — route ที่ expose สู่ภายนอกผ่าน gateway (path ฝั่ง public ซึ่งอาจต่างจาก path ภายในของ service)

**`gateway/gateway-spec.md`** — พฤติกรรมระดับ gateway ที่ code generator/ผู้ config gateway ต้องรู้:

```markdown
# Gateway Spec: STORY-1234

## Routes
| Public route                          | Target service | Internal route                        | Auth   |
|---------------------------------------|----------------|---------------------------------------|--------|
| GET /public/v1/insurance-policies     | service-a      | GET /v1/customers/{citizenId}/insurance-policies | OAuth2 |

## Header / Parameter Mapping
| Public                | Internal        | Note                        |
|-----------------------|-----------------|-----------------------------|
| JWT claim: citizen_id | path: citizenId | gateway inject จาก token    |

## Policies
- Rate limit: 100 req/min per user
- Timeout: 10s
- ไม่ expose internal error detail — map 5xx → generic error body
```

กติกา:

* route ใน gateway-contract ทุกเส้นต้อง map ไปยัง operationId ที่มีจริงใน contract ของ service ปลายทาง (ตรวจใน validation stage)
* auth ระดับ gateway กับ auth ระดับ service ต้องระบุแยกชัดเจน — ห้ามเขียนรวมกันจนแยกไม่ออกว่าใครตรวจอะไร

---

## 8. Validation และ Codegen Readiness

Stage validate ตรวจแล้วเขียนผลลง `validation-report.yml`:

**Consistency checks:**

* ทุก response field ใน mapping.md มี field ตรงกันใน OpenAPI ของ service
* ทุก error code ใน spec.md มีอยู่ในตาราง Errors และตรงกับ OpenAPI responses
* ทุก requirement ที่ confirmed ถูกอ้างโดยอย่างน้อย 1 API
* ทุก behavior step ที่เรียก dependency มี contract ใน mapping.md
* ทุก enum value ตรงกันทุกไฟล์
* ทุก decision ถูกสะท้อนใน artifact ที่มันระบุว่า invalidates
* ทุก route ใน gateway-contract map ไปยัง operationId ที่มีจริงใน service contract
* การเรียกข้าม service ใน mapping.md ชี้ไปยัง operationId ที่มีจริงใน contract ของ service ปลายทาง
* ทุก diagram ใน `diagrams/` ถูก link จากอย่างน้อย 1 จุด และทุก link ไป `DIA-xxx` ชี้ไฟล์ที่มีจริง

**Critical gates (ต้องผ่านทั้งหมด — ห้ามใช้คะแนนเฉลี่ย) ประเมินแยกราย service:**

```text
ไม่มี blocking question ที่กระทบ service นี้
AND ทุก confirmed requirement ของ service ถูก map ไป API
AND ทุก response field มี mapping source
AND ทุก dependency มี timeout + error mapping
AND ทุก error code มี HTTP status + condition
AND gateway route ของ service (ถ้ามี) map ครบ
AND ทุกไฟล์ไม่เกิน size budget
```

service ที่ผ่านครบ → status `ready` ใน manifest และ generate ได้ทันที; story เป็น `codegen-ready` เมื่อทุก service (และ gateway ถ้ากระทบ) ผ่านครบ

```yaml
status: blocked
services:
  service-a:
    status: ready
    gates:
      noBlockingQuestions: { passed: true }
      requirementCoverage: { passed: true }
      fieldMappingCompleteness: { passed: true }
      dependencyContractCompleteness: { passed: true }
      errorCompleteness: { passed: true }
      sizeBudget: { passed: true }
  service-b:
    status: blocked
    gates:
      noBlockingQuestions: { passed: false, items: [Q-002] }
      dependencyContractCompleteness: { passed: false, items: ["DEP-002 timeout undefined"] }
gateway:
  status: ready
  gates:
    routeMapping: { passed: true }
```

---

## 9. State และ Resume

`.state/state.json` เก็บ snapshot ปัจจุบัน:

```json
{
  "storyId": "STORY-1234",
  "revision": 7,
  "currentStage": "analyze",
  "status": "waiting-for-user",
  "stages": {
    "ingest":   { "status": "passed", "attempt": 1 },
    "extract":  { "status": "passed", "attempt": 1 },
    "analyze":  { "status": "passed", "attempt": 1 },
    "generate": { "status": "pending", "attempt": 0 }
  },
  "blockingQuestions": ["Q-002"],
  "invalidatedArtifacts": []
}
```

`.state/state.log.jsonl` เป็น append-only log — แต่ละ record มี: timestamp, revision, stage, event, status, changedArtifacts, error, model, tokenUsage

กติกา:

* resume จาก stage ล่าสุดที่ผ่านได้เสมอ โดยอ่านเฉพาะ artifact ที่จำเป็น
* ทุก stage เป็น idempotent — รันซ้ำด้วย input เดิมต้องได้ผลเดิม
* decision เปลี่ยน → invalidate เฉพาะ artifact ใน `invalidates` ของ decision นั้น

---

## 10. Prompt Contract ต่อ Stage

ทุก stage execution รับ input:

```yaml
storyId: STORY-1234
stage: extract
objective: Extract requirements with source references
inputArtifacts: [sources.yml, .cache/src-001.txt]
outputArtifacts: [requirements.yml]
rules:
  - SRS and User Story override all other sources
  - Do not invent requirements
  - Mark ambiguous items as needs-confirmation
```

และตอบกลับ:

```yaml
stage: extract
status: passed          # passed | failed
summary: Extracted 24 requirements
createdArtifacts: [requirements.yml]
invalidatedArtifacts: []
findings:
  - { severity: warning, message: "Empty result behavior undefined", suggestQuestion: true }
blockingItems: []
```

Output ทุก stage ต้องผ่าน schema validation ก่อนเขียนลงไฟล์

---

## 11. Restrictions

ห้ามระบบ:

* เดา requirement สำคัญโดยไม่สร้าง question หรือ assumption
* ให้ technical source (OpenAPI, DB schema, diagram) override SRS/User Story
* แก้ confirmed decision เอง
* ลบ source reference
* เขียนข้อมูลชนิดเดียวกันซ้ำในหลายไฟล์ (single source per fact)
* สร้างไฟล์เกิน size budget แทนที่จะแตกหน่วยงานให้เล็กลง
* ประกาศ codegen-ready ทั้งที่ยังมี blocking question
* สร้าง response field ที่ไม่มี source และไม่มี assumption record
* embed เนื้อ diagram ลงใน spec หรือลอก schema ข้าม service — ใช้ link/reference เท่านั้น
* ใช้ diagram เป็น source of truth — diagram เป็นภาพประกอบของ spec เสมอ
* regenerate ทุก artifact เมื่อมีการเปลี่ยนแปลงเล็กน้อย

---

## 12. Technical Shape (Phase แรก)

* รูปแบบ: **CLI tool / agent pipeline** — ไม่มี web UI, ไม่มี database server
* ทุก state และ artifact อยู่บน filesystem เป็น Markdown/YAML/JSON (Git เป็น versioning)
* LLM provider เป็น interface เดียว รองรับ OpenAI-compatible API / Ollama / OpenRouter / cloud LLM และ config model ต่อ stage ได้
* Structured output ทุก stage ต้อง validate ด้วย JSON/YAML schema
* รองรับ UTF-8 และภาษาไทย
* Web UI, database, multi-user เป็น phase ถัดไป **หลังจาก** format เอกสารพิสูจน์แล้วว่า code generator ใช้แล้ว gen code ถูก

Commands ขั้นต่ำ:

```text
spec init <story-id>              # สร้าง workspace
spec add <files...>               # ลงทะเบียน source
spec run                          # รัน pipeline จนสุดหรือจนติด question
spec questions                    # แสดง open questions
spec answer <q-id> <answer>       # ตอบคำถาม → invalidate → regenerate
spec status                       # แสดง state + readiness
spec export                       # ตรวจ readiness แล้ว export package
```

---

## 13. Definition of Done

Version แรกเสร็จเมื่อ:

1. init workspace และลงทะเบียน source ได้
2. extract requirement พร้อม source reference และ precedence ถูกต้อง (SRS/User Story ชนะเมื่อ conflict)
3. ตรวจ gap และสร้าง open questions ได้
4. รับคำตอบ → บันทึก decision → invalidate เฉพาะ artifact ที่กระทบ
5. สร้าง spec ครบ 3 ไฟล์ต่อ API + contract.openapi.yml ราย service + manifest.yml
6. รองรับ story ที่กระทบหลาย service — readiness แยกราย service และ generate service ที่ ready ได้โดยไม่รอ service ที่ blocked
7. สร้าง gateway contract + gateway spec เมื่อ story กระทบ gateway และ validate route mapping ได้
8. diagram เป็นไฟล์แยกใน `diagrams/` ทุกตัวถูก link จากจุดใช้งาน และ validate ว่าไม่มี diagram ลอยหรือ link เสีย
9. ทุกไฟล์อยู่ใน size budget และผ่าน consistency check
10. หยุดและรายงานเมื่อมี blocking question — ไม่ประกาศ ready เกินจริง
11. resume และ retry stage ได้จาก state เดิม
12. **Acceptance test สุดท้าย:** ให้ LLM ขนาดกลางอ่านเฉพาะ `manifest.yml` + ไฟล์ตาม `readOrder` ของ 1 API แล้ว generate code ได้ตรง behavior, mapping, validation และ error ทุกข้อ โดยไม่ต้องเปิด source document เลย

---

## 14. Implementation Order

```text
Phase 1: workspace + source ingestion + state.json + resume
Phase 2: extract + requirements.yml (พร้อม precedence rule)
Phase 3: gap detection + questions + decisions + invalidation
Phase 4: generate (spec.md, mapping.md, codegen.yml, OpenAPI, manifest)
Phase 5: validation + readiness gates + export
```

ก่อน implement ให้เขียนเอกสารออกแบบสั้น ๆ ก่อน: `architecture.md`, `stage-machine.md`, `artifact-model.md` — แต่ละไฟล์ไม่เกิน 1 หน้า ตามหลัก minimum sufficient เดียวกับ output ของระบบเอง
