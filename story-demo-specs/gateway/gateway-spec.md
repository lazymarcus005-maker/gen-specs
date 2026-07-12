# Gateway Spec: STORY-1234

## Routes

| Public route | Target service | Internal route | Auth |
|---|---|---|---|
| GET /public/v1/insurance-policies | service-a | GET /v1/customers/{citizenId}/insurance-policies (operationId: GetInsurancePoliciesV1) | OAuth2 |

## Header / Parameter Mapping

| Public | Internal | Note |
|---|---|---|
| JWT claim: citizen_id | path: citizenId | gateway injects from token |

## Policies

- Rate limit: 100 req/min per user
- Timeout: 10s
- Do not expose internal error detail; map 5xx to a generic error body
