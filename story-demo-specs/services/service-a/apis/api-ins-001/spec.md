# API-INS-001: Get Insurance Policies

## Overview
- Service: service-a
- Method/Route: GET /v1/customers/{citizenId}/insurance-policies
- Exposed via gateway: yes → [gateway-contract.openapi.yml](../../../../gateway/gateway-contract.openapi.yml)
- Auth: internal token (service-to-service); gateway handles end-user OAuth2
- Contract: [contract.openapi.yml](../../contract.openapi.yml) → operationId: GetInsurancePoliciesV1
- Requirements: [REQ-001](../../../../requirements.yml), REQ-002, REQ-003
- Decisions: [DEC-001](../../../../decisions.yml)

## Behavior
Sequence: [DIA-002](../../../../diagrams/DIA-002-seq-get-policies.mmd)

1. Validate citizenId is exactly 13 digits (REQ-002).
2. Retrieve customer information via ICustomerService.GetCustomerAsync (see [mapping.md](mapping.md)).
3. If customer does not exist, return CUSTOMER_NOT_FOUND.
4. Retrieve insurance policies via IInsurancePlatformService.GetPoliciesAsync (see [mapping.md](mapping.md)).
5. Filter policies where status == "ACTIVE" (REQ-003).
6. Map response fields (see [mapping.md](mapping.md)).
7. Sort by coverageEndDate descending (REQ-003).
8. Return HTTP 200. If no policies remain after filtering, return HTTP 200 with empty items array (DEC-001).

## Alternative Flows
- Dependency timeout on either downstream call → DEPENDENCY_TIMEOUT, no retry (see mapping.md)
- citizenId fails validation → VALIDATION_ERROR before any dependency is called

## Validation
| Field     | Rule              | Error code           |
|-----------|-------------------|-----------------------|
| citizenId | Required          | VALIDATION_REQUIRED   |
| citizenId | Exactly 13 digits | INVALID_CITIZEN_ID    |

## Errors
| Error code         | HTTP | Condition                | Retryable |
|---------------------|-----:|---------------------------|-----------|
| VALIDATION_ERROR    |  400 | Invalid citizenId format  | No        |
| CUSTOMER_NOT_FOUND  |  404 | Customer does not exist   | No        |
| DEPENDENCY_TIMEOUT  |  504 | Dependency call timed out | Yes       |

## Acceptance Criteria
- AC-1 (REQ-001, REQ-003): valid citizenId with active policies → 200 + items sorted by coverageEndDate descending
- AC-2 (DEC-001): valid citizenId, no active policies → 200 + empty items array
- AC-3 (REQ-002): citizenId not 13 digits → 400 VALIDATION_ERROR, no dependency called
- AC-4: citizenId not found in Customer API → 404 CUSTOMER_NOT_FOUND
