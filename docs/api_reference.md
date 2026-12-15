# API reference

The interactive OpenAPI docs are at `http://localhost:8000/docs`. Code: `backend/main.py` (service endpoints) and `backend/routes.py` (claims, policy).

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness check: `{"status":"ok"}` |
| GET | `/ready` | Dependencies: `{"status":"ok"\|"degraded","database":bool,"ollama":bool}`. Returns 503 if the DB is down. |
| GET | `/version` | `{"commit_sha", "model_version"}` (rules version + LLM + embedding model) |
| POST | `/claims` | JSON: `{"form": ClaimForm, "bill_text": str, "split": "prod"}`. Returns 201 with a decision. |
| POST | `/claims/file` | Multipart: `form_json` (ClaimForm as JSON) + `bill` (.txt or .pdf, ≤ 5 MB) |
| GET | `/claims` | History. Filters: `employee_id`, `start`, `end` (by `submitted_on`), `limit` (1–500) |
| GET | `/claims/{id}` | One claim with its decision. Returns 404 if unknown. |

**ClaimForm:** `employee_id`, `grade` (`G1`–`G9`), `trip_purpose?`, `trip_start`, `trip_end`, `submitted_on`, `prior_approval_ref?`, `manager_note?`.

**Decision response:**
```json
{
  "claim_id": 12, "decision": "reject", "rule_id": "R02",
  "reason": "Non-airport cab ride at 12:30 is before 21:00",
  "explanation": "LLM sentence with the next step, or null if Ollama is down",
  "extracted_bill": {"vendor": "...", "amount": "450.00", "...": "..."},
  "used_llm": true,
  "retrieved_rules": ["R02", "R05", "..."],
  "policy_context": [{"rule_id": "R02", "body": "...", "method": "decided_rule", "score": null},
                     {"rule_id": "R08", "body": "...", "method": "vector", "score": 0.71}],
  "facts": {"meal_total_that_day": "0", "is_duplicate": false, "duplicate_of": null}
}
```

**Errors:**
- 422: invalid form, empty bill, `trip_end < trip_start`, or unreadable upload.
- 413: upload larger than 5 MB.
- 503: database not ready.

```bash
curl -s localhost:8000/claims -H 'content-type: application/json' -d '{
  "form": {"employee_id":"E501","grade":"G3","trip_start":"2025-11-01","trip_end":"2025-11-05","submitted_on":"2025-11-06"},
  "bill_text": "Vendor: Spice Garden\nCategory: meal\nBill No: INV-1\nDate: 2025-11-02\nGSTIN: 29ABCDE1234F1Z5\nTotal: Rs 420.00\n"}'
```
