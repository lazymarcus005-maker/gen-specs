# Mapping: API-INS-001

## Response Field Mapping
| Target field    | Source                    | Transformation    | Fallback     |
|------------------|----------------------------|--------------------|--------------|
| policyId         | dep.runningNo              | Convert to string  | None         |
| productName      | dep.productNameTh          | Trim               | Empty string |
| coverageEndDate  | dep.expiryDate              | ISO-8601           | None         |

## Dependencies

### DEP-001: Customer API
- Endpoint: GET /internal/customers/{citizenId}
- Timeout: 5s, Retry: none
- Error mapping: 404 → CUSTOMER_NOT_FOUND, timeout → DEPENDENCY_TIMEOUT
- Auth: internal token

### DEP-002: Insurance Platform API
- Endpoint: GET /internal/policies?customerId={customerId}
- Timeout: 5s, Retry: none
- Error mapping: timeout → DEPENDENCY_TIMEOUT
- Auth: internal token
