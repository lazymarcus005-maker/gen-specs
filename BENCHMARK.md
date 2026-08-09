# Benchmark: API Spec Pipeline กับ Model ต่าง ๆ

> ผลเปรียบเทียบความเสถียรและคุณภาพของ model ที่ใช้รัน pipeline นี้
> อัปเดตเมื่อรัน benchmark ใหม่ — วิธีรันอยู่ในส่วนท้าย

## วิธีอ่านตาราง

- **pass rate** = จำนวนครั้งที่รัน pipeline จน `validate_schema.py` + `check_budget.py` + `check_links.py` ผ่านทั้งหมด หารด้วยจำนวนครั้งที่รัน
- **token/stage** = token ที่ LLM ใช้เฉลี่ยต่อ stage (from `state.log.jsonl`)
- **retry avg** = จำนวน retry เฉลี่ยต่อ stage ที่ fail validation
- **codegen score** = คะแนน `/spec-codegen-test` (DoD #12) — เฉลี่ยจาก N ครั้ง

## ผลลัพธ์

| Model | Profile | N | pass rate | token/stage | retry avg | codegen score | หมายเหตุ |
|---|---|---|---|---|---|---|---|
| Qwen 3.6 35B Q4 | qwen-35b-q4 | — | — | — | — | — | ยังไม่รัน — รัน `scripts/benchmark.py` แล้วแก้ตารางนี้ |
| Qwen 3 32B | qwen-32b | — | — | — | — | — | ยังไม่รัน |
| (baseline) Claude Sonnet | default | — | — | — | — | — | ยังไม่รัน |

## วิธีรัน benchmark

(ยังไม่ implement — issue item 9 ระบุไว้ให้สร้าง `scripts/benchmark.py` ในรอบถัดไป)

เมื่อพร้อม ขั้นตอนคร่าว ๆ:

1. ตั้ง `MODEL_PROFILE=<profile>` env var
2. รัน `/spec-init bench && /spec-add bench <sources> && /spec-run bench` รวม N ครั้ง (ลบ `.state/` และ artifact ทุกครั้ง)
3. เก็บ token usage จาก `.state/state.log.jsonl`, pass/fail จาก validation, retry จาก log
4. รัน `/spec-codegen-test bench <apiId>` รวม N ครั้ง เก็บ score เฉลี่ย
5. แก้ตารางด้านบน + commit `BENCHMARK.md`

## ข้อจำกัดที่รู้

- ผล non-deterministic แม้ same model — รัน ≥3 ครั้งจึงจะเชื่อได้
- codegen score ขึ้นกับ quality ของ spec package ไม่ใช่ model อย่างเดียว — spec ที่ ambiguous ทุก model จะทำผิดเหมือนกัน