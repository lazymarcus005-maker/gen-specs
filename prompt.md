# Build Prompt: Stateful Specification Refinement Harness for Web API Code Generation

สร้างระบบชื่อชั่วคราวว่า **API Specification Refinement Harness**

ระบบนี้มีหน้าที่รับเอกสาร requirement และ technical resources หลายรูปแบบ จากนั้นวิเคราะห์ เรียบเรียง ตรวจหาข้อมูลที่ขาด ถามคำถามกับผู้ใช้ และสร้างชุด specification สำหรับ Web API ที่มีความละเอียดเพียงพอให้ LLM ขนาดกลางสามารถนำไปสร้างโค้ดต่อได้อย่างแม่นยำ

ระบบนี้ไม่ใช่ code generator โดยตรง แต่เป็นระบบเตรียม specification ให้มีโครงสร้าง ชัดเจน ตรวจสอบย้อนกลับได้ และพร้อมสำหรับ code generation

---

## 1. Main Objective

เป้าหมายหลักของระบบคือ:

1. รับเอกสารต้นทางหลายประเภท
2. สกัด requirement และ technical constraints
3. ทำข้อมูลให้เป็น normalized structure
4. ตรวจหา ambiguity, conflict และ missing information
5. สร้าง open questions เพื่อถามผู้ใช้
6. บันทึกคำตอบและ decision อย่างมี traceability
7. สร้าง implementation-ready specifications
8. ตรวจสอบ consistency ระหว่างเอกสารทั้งหมด
9. ประเมินว่า specification พร้อมสำหรับ code generation หรือไม่
10. รองรับ resume, retry และ incremental regeneration ผ่าน state และ memory

ระบบต้องออกแบบมาให้ LLM ขนาดกลางสามารถทำงานทีละ stage ได้ โดยไม่ต้องอ่านเอกสารทั้งหมดใหม่ทุกครั้ง

---

## 2. Supported Inputs

ระบบต้องรองรับ input ต่อไปนี้:

* Software Requirement Specification หรือ SRS
* User Story
* Acceptance Criteria
* Business Requirement
* Existing API Specification
* OpenAPI หรือ Swagger
* Dependency Specification
* Database Schema
* ER Diagram
* Data Dictionary
* Existing API Overview
* Existing Source Code Overview
* Sequence Diagram
* Flow Diagram
* Network Diagram
* Logical Architecture
* UI Design Specification
* Mock Request และ Response
* Error Catalog
* Security Requirement
* Infrastructure Constraint
* Coding Convention
* Architecture Convention
* เอกสารอื่นที่เกี่ยวข้องกับ feature

Input อาจอยู่ในรูปแบบ:

* Markdown
* Plain text
* YAML
* JSON
* OpenAPI YAML หรือ JSON
* SQL script
* Mermaid
* PDF
* Word document
* Image diagram
* Source code snippets

ทุก input ต้องถูกลงทะเบียนใน source index พร้อมข้อมูล:

* source ID
* filename
* file type
* source category
* checksum
* imported timestamp
* extraction status
* related service
* related feature
* confidence
* notes

---

## 3. System Workflow

ระบบต้องทำงานเป็น stage machine ตามลำดับ:

```text
initialized
    ↓
sources-indexed
    ↓
content-extracted
    ↓
requirements-extracted
    ↓
requirements-normalized
    ↓
impact-analyzed
    ↓
gaps-detected
    ↓
questions-generated
    ↓
waiting-for-answers
    ↓
answers-applied
    ↓
specifications-generated
    ↓
contracts-generated
    ↓
cross-validated
    ↓
codegen-readiness-checked
    ↓
completed
```

กรณีพบข้อผิดพลาด:

```text
stage failed
    ↓
record failure
    ↓
retry current stage
```

กรณีได้รับคำตอบใหม่จากผู้ใช้:

```text
answer received
    ↓
update decision
    ↓
identify affected artifacts
    ↓
invalidate affected artifacts
    ↓
regenerate affected artifacts only
    ↓
cross-validate
    ↓
check codegen readiness
```

ห้าม regenerate เอกสารทั้งหมดโดยไม่จำเป็น

---

## 4. Core Components

ระบบต้องมี component หลักดังนี้

### 4.1 Source Ingestion

รับไฟล์และข้อมูลต้นทาง

หน้าที่:

* จัดประเภทเอกสาร
* สร้าง source ID
* เก็บ metadata
* คำนวณ checksum
* ตรวจหาไฟล์ซ้ำ
* เชื่อม source กับ story, service และ feature
* แปลงเนื้อหาให้อยู่ในรูปแบบที่ LLM อ่านได้

### 4.2 Requirement Extractor

สกัดข้อมูลต่อไปนี้:

* Functional Requirement
* Non-functional Requirement
* Business Rule
* Validation Rule
* Security Requirement
* Data Requirement
* Integration Requirement
* API Requirement
* Database Requirement
* Error Handling Requirement
* Logging Requirement
* Observability Requirement
* Performance Requirement
* Constraint
* Assumption
* Dependency
* Acceptance Criteria

ทุก requirement ต้องมี unique ID

ตัวอย่าง:

```yaml
id: REQ-API-001
type: functional
title: Retrieve customer insurance policies
statement: >
  The API must retrieve insurance policies belonging to the
  specified customer.
sourceRefs:
  - sourceId: SRC-001
    section: Acceptance Criteria 1
status: extracted
confidence: high
```

### 4.3 Requirement Normalizer

ทำ requirement ที่ได้จากหลายแหล่งให้อยู่ในรูปแบบเดียวกัน

หน้าที่:

* รวม requirement ที่ซ้ำ
* แยก requirement ที่มีหลาย behavior
* ทำ terminology ให้ตรงกัน
* ระบุ requirement source
* ระบุ confidence
* ระบุ impacted component
* ระบุ requirement status
* ตรวจหา conflict

Requirement status ที่รองรับ:

```text
extracted
normalized
assumed
needs-confirmation
confirmed
conflicted
deprecated
blocked
```

### 4.4 Impact Analyzer

วิเคราะห์ผลกระทบของ feature ต่อ:

* Gateway
* Backend for Frontend
* Web API
* Microservice
* Database
* External API
* Internal API
* Message Queue
* Cache
* Authentication
* Authorization
* Logging
* Monitoring
* Deployment
* Migration
* Existing feature
* Existing API consumer

ผลลัพธ์ต้องสร้าง component impact map และ service dependency graph

### 4.5 Gap and Conflict Detector

ตรวจหาข้อมูลที่ไม่ชัดเจนหรือขาดหาย เช่น:

* ไม่มี HTTP status ที่ชัดเจน
* ไม่ระบุ empty result behavior
* ไม่ระบุ nullable field
* ไม่ระบุ source field สำหรับ response
* ไม่ระบุ validation rule
* ไม่ระบุ sort order
* ไม่ระบุ pagination
* ไม่ระบุ timeout
* ไม่ระบุ retry
* ไม่ระบุ transaction boundary
* ไม่ระบุ idempotency
* ไม่ระบุ authorization
* ไม่ระบุ error mapping
* ข้อมูลใน SRS ขัดกับ OpenAPI
* database type ไม่ตรงกับ API type
* sequence diagram ขัดกับ business rule
* dependency contract ไม่ครบ

ทุก gap ต้อง map กลับไปยัง requirement และ artifact ที่เกี่ยวข้อง

### 4.6 Question Generator

สร้างคำถามสำหรับผู้ใช้เฉพาะเรื่องที่มีผลต่อ implementation

คำถามต้องแบ่งระดับ:

* `blocking`
* `important`
* `optional`

คำถามแต่ละข้อควรมี:

```yaml
id: Q-API-001
category: api-behavior
priority: blocking
question: >
  เมื่อไม่พบข้อมูล ระบบควรตอบ HTTP 200 พร้อม empty list
  หรือ HTTP 404?
reason: >
  User Story ไม่ได้ระบุ no-data behavior
affectedRequirements:
  - REQ-API-001
affectedArtifacts:
  - API-CUS-001/behavior.md
  - API-CUS-001/errors.md
  - service-contract.openapi.yml
options:
  - id: A
    value: HTTP 200 with empty list
    recommended: true
    rationale: Suitable for collection endpoint
  - id: B
    value: HTTP 404
    recommended: false
status: open
answer: null
```

ระบบต้องหลีกเลี่ยงการถามคำถามที่ตอบได้จาก source ที่มีอยู่แล้ว

ระบบควรรวมคำถามที่เกี่ยวข้องกัน เพื่อไม่ให้ถามผู้ใช้ทีละคำถามมากเกินไป

### 4.7 Decision Manager

เมื่อผู้ใช้ตอบคำถาม ระบบต้อง:

* บันทึกคำตอบ
* บันทึก timestamp
* บันทึกผู้ตอบ
* ระบุ decision ID
* update requirement status
* update assumption
* ระบุ artifacts ที่ได้รับผลกระทบ
* invalidate artifacts เหล่านั้น
* บันทึกใน decision log

ตัวอย่าง:

```yaml
id: DEC-API-001
questionId: Q-API-001
decision: Return HTTP 200 with an empty items array
status: confirmed
answeredBy: user
affectedRequirements:
  - REQ-API-001
affectedArtifacts:
  - API-CUS-001/behavior.md
  - API-CUS-001/errors.md
  - service-contract.openapi.yml
```

### 4.8 Specification Generator

สร้าง specification แยกตาม service และ API

ต้องไม่สร้างเอกสารแบบ prose ขนาดใหญ่เพียงไฟล์เดียว

Specification ต้องแบ่งเป็นส่วนย่อยที่ชัดเจน เพื่อให้ model ขนาดกลางอ่านและสร้างโค้ดได้ง่าย

### 4.9 Cross-document Validator

ตรวจสอบ consistency ระหว่าง:

* Requirement
* API behavior
* OpenAPI
* Request และ response
* Validation
* Mapping
* Dependency contract
* Database contract
* Error catalog
* Test cases
* Diagram
* Codegen instruction

ตัวอย่าง validation:

* field ใน response ต้องมี mapping source
* required field ใน OpenAPI ต้องตรงกับ validation
* HTTP status ต้องอยู่ใน error catalog
* business rule ต้องมี test case
* dependency call ใน behavior ต้องมี dependency contract
* database field ต้องมี type และ nullability
* requirement ทุกข้อควร map ไป implementation artifact
* API route ใน overview ต้องตรงกับ OpenAPI
* enum value ต้องตรงกันทุกไฟล์

### 4.10 Codegen Readiness Evaluator

ประเมินว่า specification พร้อมสร้างโค้ดหรือยัง

เงื่อนไขสำคัญ:

```text
ไม่มี blocking question
AND requirement coverage = 100%
AND API contract completeness = 100%
AND field mapping completeness = 100%
AND dependency contract completeness ผ่านเกณฑ์
AND validation behavior completeness ผ่านเกณฑ์
AND error behavior completeness ผ่านเกณฑ์
AND test traceability ผ่านเกณฑ์
```

ห้ามใช้คะแนนเฉลี่ยเพียงอย่างเดียว

Critical gate ต้องผ่านทั้งหมดก่อนเปลี่ยนสถานะเป็น `codegen-ready`

---

## 5. Output Directory Structure

ระบบต้องสร้าง output ตามโครงสร้างนี้:

```text
story-xxxx-specs/
├── 00-input/
│   ├── source-index.yml
│   └── normalized-context.md
│
├── 01-requirements/
│   ├── requirements.yml
│   ├── business-rules.yml
│   ├── assumptions.yml
│   ├── constraints.yml
│   └── terminology.yml
│
├── 02-questions/
│   ├── open-questions.yml
│   ├── answered-questions.yml
│   └── decision-log.md
│
├── 03-feature/
│   ├── feature-overview.md
│   ├── component-impact.md
│   ├── implementation-scope.yml
│   └── traceability-matrix.md
│
├── 04-services/
│   ├── service-a/
│   │   ├── service-overview.md
│   │   ├── service-contract.openapi.yml
│   │   ├── service-manifest.yml
│   │   │
│   │   └── apis/
│   │       ├── api-xxxx-01/
│   │       │   ├── overview.md
│   │       │   ├── request-response.md
│   │       │   ├── behavior.md
│   │       │   ├── validation.md
│   │       │   ├── mapping.md
│   │       │   ├── dependencies.md
│   │       │   ├── errors.md
│   │       │   ├── test-cases.md
│   │       │   └── codegen.yml
│   │       └── api-xxxx-02/
│   │           └── ...
│   └── service-b/
│       └── ...
│
├── 05-dependencies/
│   ├── dependencies-overview.md
│   ├── dependency-a.openapi.yml
│   ├── dependency-a-contract.md
│   ├── dependency-b-contract.md
│   └── dependency-failure-matrix.yml
│
├── 06-database/
│   ├── database-overview.md
│   ├── database-contract.yml
│   ├── data-mapping.md
│   ├── query-contracts/
│   ├── migration/
│   └── rollback/
│
├── 07-gateway/
│   ├── gateway-overview.md
│   └── gateway-contract.openapi.yml
│
├── 08-diagrams/
│   ├── component.mmd
│   ├── sequence/
│   ├── flow/
│   ├── er/
│   └── deployment/
│
├── 09-validation/
│   ├── validation-report.md
│   ├── unresolved-items.yml
│   ├── consistency-report.yml
│   └── codegen-readiness.yml
│
├── 10-codegen/
│   ├── implementation-plan.yml
│   ├── generation-order.yml
│   ├── target-project-map.yml
│   └── definition-of-done.md
│
└── .harness/
    ├── state.json
    ├── state.log.jsonl
    ├── memory.json
    ├── artifact-dependencies.yml
    ├── artifacts.json
    └── checkpoints/
```

---

## 6. API Specification Format

API แต่ละตัวต้องมี folder แยก

ตัวอย่าง:

```text
apis/api-ins-001/
├── overview.md
├── request-response.md
├── behavior.md
├── validation.md
├── mapping.md
├── dependencies.md
├── errors.md
├── test-cases.md
└── codegen.yml
```

### 6.1 overview.md

ต้องมี:

* API ID
* API name
* Purpose
* Owner service
* Upstream caller
* Downstream dependencies
* HTTP method
* Route
* Authentication
* Authorization
* Related requirements
* Related business rules
* Related decisions
* Preconditions
* Postconditions

### 6.2 request-response.md

ต้องระบุ:

* Path parameters
* Query parameters
* Headers
* Request body
* Response body
* Field type
* Nullable
* Required
* Default value
* Format
* Example
* Source reference

### 6.3 behavior.md

เขียน behavior เป็น numbered step

ตัวอย่าง:

```text
1. Validate citizenId.
2. Retrieve customer information.
3. If customer does not exist, return CUSTOMER_NOT_FOUND.
4. Retrieve insurance policies.
5. Filter active policies.
6. Map downstream response.
7. Sort by coverageEndDate descending.
8. Return HTTP 200.
```

ต้องมี:

* Main flow
* Alternative flow
* No-data flow
* Dependency failure flow
* Validation failure flow
* Security failure flow
* Timeout flow
* Retry behavior
* Transaction behavior
* Logging behavior

ห้ามใช้คำกว้าง เช่น:

* map accordingly
* handle errors properly
* validate as required
* call related service
* process response

ทุก behavior ต้อง explicit

### 6.4 validation.md

ระบุ validation ต่อ field:

| Field     | Rule              | Error code          | Message                          |
| --------- | ----------------- | ------------------- | -------------------------------- |
| citizenId | Required          | VALIDATION_REQUIRED | citizenId is required            |
| citizenId | Exactly 13 digits | INVALID_CITIZEN_ID  | citizenId must contain 13 digits |

ต้องระบุ:

* request validation
* business validation
* authorization validation
* cross-field validation
* database validation
* dependency validation

### 6.5 mapping.md

ทุก output field ต้องมี source ที่ชัดเจน

| Target field    | Source                   | Transformation    | Required | Fallback     |
| --------------- | ------------------------ | ----------------- | -------- | ------------ |
| policyId        | dependency.runningNo     | Convert to string | Yes      | None         |
| productName     | dependency.productNameTh | Trim              | Yes      | Empty string |
| coverageEndDate | dependency.expiryDate    | ISO-8601          | Yes      | None         |

ห้ามสร้าง field ที่ไม่มี source โดยไม่ระบุ assumption

### 6.6 dependencies.md

แต่ละ dependency ต้องมี:

* Dependency ID
* System name
* Endpoint
* Method
* Request mapping
* Response mapping
* Timeout
* Retry policy
* Circuit breaker policy
* Error mapping
* Authentication
* Mock response
* Fallback behavior
* Requirement references

### 6.7 errors.md

| Error code         | HTTP status | Condition               | Retryable | Source       |
| ------------------ | ----------: | ----------------------- | --------- | ------------ |
| VALIDATION_ERROR   |         400 | Invalid request         | No        | Local        |
| CUSTOMER_NOT_FOUND |         404 | Customer does not exist | No        | Customer API |
| DEPENDENCY_TIMEOUT |         504 | Dependency timeout      | Yes       | Dependency   |
| INTERNAL_ERROR     |         500 | Unhandled exception     | No        | Local        |

### 6.8 test-cases.md

Test case ต้อง trace ไปยัง requirement และ business rule

ต้องครอบคลุม:

* Happy path
* Validation
* No data
* Dependency error
* Timeout
* Mapping
* Authorization
* Sorting
* Pagination
* Boundary value
* Null handling
* Enum mapping
* Retry
* Idempotency
* Transaction rollback

### 6.9 codegen.yml

ไฟล์นี้เป็น instruction สำหรับ code generator

ตัวอย่าง:

```yaml
apiId: API-INS-001
operationId: GetInsurancePoliciesV1
method: GET
route: /v1/customers/{citizenId}/insurance-policies

target:
  project: CXNTLAppMyInsurance
  featureFolder: Features/InsurancePolicies/GetAllV1
  runtime: dotnet-8

architecture:
  style: clean-architecture
  requestPattern: cqrs
  handlerPattern: IRequestHandler
  resultPattern: ResultWrapper

generate:
  - endpoint
  - request
  - response
  - validator
  - handler
  - service-interface
  - service-implementation
  - mappings
  - dependency-client
  - unit-tests

libraries:
  validation: FluentValidation
  mapping: Mapster
  mocking: NSubstitute
  testing: xUnit

dependencies:
  - interface: ICustomerService
    method: GetCustomerAsync
  - interface: IInsurancePlatformService
    method: GetPoliciesAsync

requirementRefs:
  - REQ-API-001
  - REQ-API-002
  - BR-INS-003

decisionRefs:
  - DEC-API-001

blockedBy: []
```

---

## 7. State Management

State ต้องแยกจาก specification documents

ใช้ `.harness/state.json` เป็น current snapshot

ตัวอย่าง:

```json
{
  "storyId": "STORY-1234",
  "revision": 7,
  "currentStage": "gaps-detected",
  "status": "waiting-for-user",
  "createdAt": "2026-07-12T10:00:00+07:00",
  "updatedAt": "2026-07-12T11:30:00+07:00",
  "stages": {
    "sources-indexed": {
      "status": "passed",
      "attempt": 1
    },
    "requirements-extracted": {
      "status": "passed",
      "attempt": 1
    },
    "requirements-normalized": {
      "status": "passed",
      "attempt": 1
    },
    "gaps-detected": {
      "status": "passed",
      "attempt": 1
    },
    "questions-generated": {
      "status": "passed",
      "attempt": 1
    },
    "specifications-generated": {
      "status": "pending",
      "attempt": 0
    }
  },
  "blockingQuestionIds": [
    "Q-API-001"
  ]
}
```

ใช้ `.harness/state.log.jsonl` เป็น append-only log

แต่ละ record ต้องมี:

* timestamp
* revision
* event
* stage
* input hash
* output hash
* status
* changed artifacts
* error
* model
* token usage
* duration

ระบบต้อง resume จาก stage ล่าสุดที่สำเร็จแล้วได้

---

## 8. Memory Design

แบ่ง memory เป็น 3 scope

### 8.1 Story Memory

เก็บเฉพาะ story ปัจจุบัน:

* requirement
* answers
* decisions
* assumptions
* terminology
* artifact status

### 8.2 Project Memory

เก็บข้อมูลที่ใช้ข้ามหลาย story:

* tech stack
* framework
* architecture
* folder convention
* naming convention
* result pattern
* error response format
* validation library
* mapping library
* logging policy
* security policy
* standard dependency behavior
* standard timeout
* standard retry

### 8.3 Organization Memory

เก็บมาตรฐานระดับองค์กร:

* API standard
* Security standard
* Compliance requirement
* Observability standard
* Approved library
* PII policy
* Deployment standard

ลำดับ precedence:

```text
Story Decision
>
Story Requirement
>
Project Convention
>
Organization Standard
>
Model Default
```

หากใช้ model default ต้องสร้าง assumption record เสมอ

---

## 9. Artifact Dependency and Invalidation

ระบบต้องสร้าง dependency graph ระหว่าง:

* Source
* Requirement
* Question
* Decision
* API specification
* OpenAPI
* Database contract
* Dependency contract
* Test case
* Diagram
* Codegen instruction

ตัวอย่าง:

```yaml
DEC-API-001:
  affects:
    - 04-services/service-a/apis/api-ins-001/behavior.md
    - 04-services/service-a/apis/api-ins-001/errors.md
    - 04-services/service-a/apis/api-ins-001/test-cases.md
    - 04-services/service-a/service-contract.openapi.yml
```

เมื่อ decision เปลี่ยน ต้อง regenerate เฉพาะ affected artifacts

Artifact ต้องมีสถานะ:

```text
pending
generated
validated
invalidated
failed
blocked
```

---

## 10. Traceability

ต้องมี traceability ตั้งแต่ source ถึง codegen instruction

ตัวอย่าง:

| Source  | Requirement | API     | Rule   | Dependency | DB | Test   | Codegen             |
| ------- | ----------- | ------- | ------ | ---------- | -- | ------ | ------------------- |
| SRC-001 | REQ-001     | API-001 | BR-003 | DEP-001    | -  | TC-001 | API-001/codegen.yml |

ต้องตรวจสอบว่า:

* requirement ทุกข้อมี source
* confirmed requirement ทุกข้อมี implementation target
* business rule ทุกข้อมี test
* API ทุกตัวมี contract
* response field ทุกตัวมี mapping
* dependency ทุกตัวมี contract
* DB access ทุกตัวมี query contract
* error ทุกตัวมี test case
* codegen instruction ทุกตัวมี requirement reference

---

## 11. Codegen Readiness

สร้างไฟล์:

```text
09-validation/codegen-readiness.yml
```

ตัวอย่าง:

```yaml
status: blocked
score: 86

criticalGates:
  noBlockingQuestions:
    passed: false
  requirementCoverage:
    passed: true
    value: 100
  apiContractCompleteness:
    passed: true
    value: 100
  fieldMappingCompleteness:
    passed: true
    value: 100
  dependencyContractCompleteness:
    passed: false
    value: 80
  errorBehaviorCompleteness:
    passed: true
    value: 90
  testTraceability:
    passed: true
    value: 95

blockingItems:
  - Q-API-001
  - DEP-INS-001 timeout is undefined

readyServices: []
blockedServices:
  - service-a
```

สถานะที่รองรับ:

```text
not-started
incomplete
waiting-for-user
blocked
review-required
codegen-ready
```

---

## 12. Rules for Medium-sized LLM Compatibility

เอกสารที่สร้างต้องเหมาะกับ model ขนาดกลาง

ใช้หลักต่อไปนี้:

1. แยก specification เป็นไฟล์ขนาดเล็กตาม responsibility
2. ใช้ unique ID ทุก requirement, rule, API, dependency และ decision
3. ใช้ numbered steps แทน paragraph ยาว
4. ใช้ตารางสำหรับ mapping, validation และ errors
5. ใช้ YAML สำหรับ machine-readable instruction
6. ระบุ source reference เสมอ
7. ห้ามให้ model เดาข้อมูลสำคัญ
8. ระบุ assumptions อย่างชัดเจน
9. ไม่ส่ง context ทั้งหมดให้ model ทุก stage
10. ส่งเฉพาะ relevant context ของ artifact ที่กำลังสร้าง
11. จำกัดหนึ่ง stage ให้มี objective เดียว
12. หลัง generate ทุก artifact ต้องมี validation stage
13. ใช้ deterministic template
14. ใช้ stable ordering ของ fields และ sections
15. เก็บ model output ก่อนและหลัง validation
16. ห้าม model ลบ requirement โดยไม่มีเหตุผล
17. ห้าม modelแก้ confirmed decision เอง
18. ห้าม modelสร้าง dependency ที่ไม่มี source หรือ assumption
19. หากข้อมูลไม่พอ ให้สร้าง question แทนการเดา
20. หากเรื่องไม่ critical สามารถสร้าง assumption ได้ แต่ต้องระบุ confidence

---

## 13. Model Roles

แยก role ของ model ตาม stage

### Extractor

หน้าที่:

* อ่าน source
* สกัด facts
* สกัด requirements
* ห้ามออกแบบ solution เพิ่มเอง

### Normalizer

หน้าที่:

* รวมข้อมูลซ้ำ
* จัดประเภท
* ทำ terminology ให้ตรงกัน
* ตรวจ conflict

### Analyst

หน้าที่:

* วิเคราะห์ impact
* วิเคราะห์ missing information
* วิเคราะห์ dependency
* วิเคราะห์ database effect

### Question Generator

หน้าที่:

* สร้างคำถามที่จำเป็น
* จัด priority
* แนะนำตัวเลือก
* อธิบายผลกระทบ

### Specification Writer

หน้าที่:

* สร้าง specification ตาม template
* ใช้เฉพาะ confirmed facts และ documented assumptions
* เชื่อม requirement references

### Contract Generator

หน้าที่:

* สร้าง OpenAPI
* สร้าง dependency contracts
* สร้าง database contracts

### Validator

หน้าที่:

* ตรวจ consistency
* ตรวจ completeness
* ห้ามแก้ artifact โดยตรง
* สร้าง validation findings

### Readiness Evaluator

หน้าที่:

* คำนวณ readiness
* ตรวจ critical gates
* ระบุ blocking items

---

## 14. Prompt Contract for Every Stage

ทุก stage execution ต้องรับ input อย่างน้อย:

```yaml
storyId: STORY-1234
stage: requirements-extracted
objective: Extract functional and technical requirements
inputArtifacts:
  - 00-input/normalized-context.md
allowedMemory:
  - project-conventions
outputArtifacts:
  - 01-requirements/requirements.yml
rules:
  - Do not invent missing requirements
  - Preserve source references
  - Mark ambiguous items as needs-confirmation
```

ทุก stage ต้องตอบในรูปแบบ:

```yaml
stage: requirements-extracted
status: passed
summary: Extracted 24 requirements
createdArtifacts:
  - 01-requirements/requirements.yml
updatedArtifacts: []
invalidatedArtifacts: []
findings:
  - id: FIND-001
    severity: warning
    message: Empty result behavior is undefined
blockingItems: []
```

---

## 15. Minimum Viable Product

Version แรกควรรองรับ:

1. สร้าง project หรือ story workspace
2. upload input files
3. index source
4. extract requirement
5. normalize requirement
6. detect gaps
7. generate open questions
8. รับคำตอบจากผู้ใช้
9. บันทึก decisions
10. generate API specifications
11. generate OpenAPI
12. generate dependency contract
13. generate database contract
14. generate traceability matrix
15. run consistency validation
16. generate codegen readiness report
17. resume execution
18. retry failed stage
19. regenerate affected artifacts
20. export specification package

MVP directory อาจลดเหลือ:

```text
story-xxxx-specs/
├── input/
├── requirements/
├── questions/
├── services/
├── dependencies/
├── database/
├── validation/
├── codegen/
└── .harness/
```

---

## 16. Suggested Technical Architecture

ออกแบบระบบเป็น modular monolith ก่อน

Components:

```text
Web UI
    ↓
API
    ↓
Application Orchestrator
    ├── Source Ingestion
    ├── Stage Runner
    ├── Prompt Builder
    ├── LLM Provider
    ├── Requirement Registry
    ├── Question Manager
    ├── Decision Manager
    ├── Artifact Manager
    ├── Validation Engine
    └── State Manager
         ↓
Database + Artifact Storage
```

แนะนำ technology stack:

### Backend

* Python 3.12
* FastAPI
* Pydantic
* SQLAlchemy
* Alembic

หรือสามารถใช้:

* .NET 8
* ASP.NET Core
* Entity Framework Core

ให้เลือก stack เดียวและออกแบบ interface สำหรับ LLM provider เพื่อรองรับ:

* OpenAI-compatible API
* Ollama
* OpenRouter
* Local LLM server
* Cloud LLM

### Database

ใช้ PostgreSQL สำหรับ:

* stories
* sources
* requirements
* questions
* decisions
* stages
* runs
* artifacts
* artifact dependencies
* memory
* validation findings

### Artifact Storage

Version แรกใช้ local filesystem หรือ mounted volume

ในอนาคตสามารถเปลี่ยนเป็น:

* S3
* MinIO
* Azure Blob Storage

### Frontend

* Next.js
* TypeScript
* Tailwind CSS
* Monaco Editor
* Mermaid viewer

หน้าจอหลัก:

1. Story Workspace
2. Source Documents
3. Extracted Requirements
4. Open Questions
5. Decisions
6. Impact Overview
7. Service Specifications
8. API Contract Viewer
9. Validation Findings
10. Codegen Readiness
11. Run History
12. Artifact Diff

---

## 17. API Endpoints for the Harness

สร้าง API ขั้นต่ำ:

```text
POST   /api/stories
GET    /api/stories/{storyId}
POST   /api/stories/{storyId}/sources
GET    /api/stories/{storyId}/sources

POST   /api/stories/{storyId}/runs
POST   /api/stories/{storyId}/resume
POST   /api/stories/{storyId}/stages/{stage}/run
POST   /api/stories/{storyId}/stages/{stage}/retry

GET    /api/stories/{storyId}/requirements
PATCH  /api/stories/{storyId}/requirements/{requirementId}

GET    /api/stories/{storyId}/questions
POST   /api/stories/{storyId}/questions/{questionId}/answer

GET    /api/stories/{storyId}/decisions

GET    /api/stories/{storyId}/artifacts
GET    /api/stories/{storyId}/artifacts/{artifactId}
GET    /api/stories/{storyId}/artifacts/{artifactId}/diff

POST   /api/stories/{storyId}/validate
GET    /api/stories/{storyId}/validation
GET    /api/stories/{storyId}/codegen-readiness

POST   /api/stories/{storyId}/export
```

---

## 18. Non-functional Requirements

ระบบต้องรองรับ:

* resumable execution
* idempotent stage execution
* audit log
* artifact versioning
* deterministic templates
* configurable LLM provider
* configurable model per stage
* token usage tracking
* retry policy
* timeout handling
* structured output validation
* JSON/YAML schema validation
* concurrent story processing
* role-based access ในอนาคต
* export เป็น ZIP
* Git-friendly output
* UTF-8 และภาษาไทย
* diff ระหว่าง artifact revisions
* prompt versioning
* model version tracking

---

## 19. Important Restrictions

ห้ามระบบ:

* สร้าง code production เป็นเป้าหมายหลักใน phase นี้
* เดา requirement สำคัญโดยไม่สร้าง assumption
* เปลี่ยน confirmed decision เอง
* ลบ source reference
* รวมเอกสารทั้งหมดเป็นไฟล์เดียวขนาดใหญ่
* regenerate ทุก artifact เมื่อมีการเปลี่ยนแปลงเล็กน้อย
* ประกาศ codegen-ready หากยังมี blocking question
* ใช้ diagram เป็น source of truth เพียงอย่างเดียว
* สร้าง response field ที่ไม่มี source
* สร้าง database migration โดยไม่มี database impact specification
* แก้ validation finding โดยไม่บันทึก revision

---

## 20. Definition of Done

ระบบ version แรกถือว่าเสร็จเมื่อ:

1. ผู้ใช้สร้าง story workspace ได้
2. upload source document ได้
3. ระบบสร้าง source index ได้
4. ระบบสกัด requirement พร้อม source reference ได้
5. ระบบตรวจหา ambiguity ได้
6. ระบบสร้าง open questions ได้
7. ผู้ใช้ตอบคำถามผ่าน UI หรือ API ได้
8. ระบบบันทึก decision ได้
9. ระบบสร้าง API specification แบบแยกไฟล์ได้
10. ระบบสร้าง OpenAPI ได้
11. ระบบสร้าง dependency และ database contract ได้
12. ระบบสร้าง traceability matrix ได้
13. ระบบตรวจ consistency ได้
14. ระบบสร้าง codegen readiness report ได้
15. ระบบหยุดเมื่อมี blocking question ได้
16. ระบบ resume จาก state เดิมได้
17. ระบบ retry stage ที่ fail ได้
18. ระบบ invalidate และ regenerate เฉพาะ artifact ที่ได้รับผลกระทบได้
19. ระบบ export specification package ได้
20. LLM ขนาดกลางสามารถใช้ `codegen.yml` ร่วมกับ API specification เพื่อสร้างโค้ดต่อได้ โดยไม่ต้องกลับไปอ่าน source document ทั้งหมด

---

## 21. Implementation Instruction

เริ่มสร้างระบบแบบ modular monolith และทำเป็น vertical slice ตามลำดับนี้:

```text
Phase 1
- Story workspace
- Source ingestion
- State management
- Artifact storage

Phase 2
- Requirement extraction
- Requirement registry
- Requirement normalization

Phase 3
- Gap detection
- Open questions
- User answers
- Decision log

Phase 4
- API specification generation
- OpenAPI generation
- Dependency contracts
- Database contracts

Phase 5
- Traceability
- Validation
- Codegen readiness

Phase 6
- Artifact invalidation
- Incremental regeneration
- Diff viewer
- Export
```

สำหรับทุก phase:

1. ออกแบบ domain model
2. ออกแบบ database schema
3. สร้าง API contract
4. implement application service
5. implement persistence
6. สร้าง unit test
7. สร้าง integration test
8. สร้าง sample data
9. สร้าง Docker Compose
10. สร้าง README พร้อมวิธี run

ก่อนเริ่ม implement ให้สร้างเอกสารต่อไปนี้ก่อน:

* architecture.md
* domain-model.md
* database-schema.md
* api-contract.openapi.yml
* stage-machine.md
* artifact-model.md
* memory-model.md
* implementation-plan.md

จากนั้นจึงเริ่มสร้าง source code ตาม phase โดยห้ามข้าม state management, requirement traceability และ structured output validation
