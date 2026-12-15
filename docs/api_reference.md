# API reference

_Owner: see docs/TEAM_SPLIT.md. Must match the code - delete anything the repo does not contain._

FastAPI app in `src/claimchecker/api/main.py`. Start it with `make run`. Interactive OpenAPI docs are served at `http://localhost:8000/docs`.

## Endpoints

| Method | Path | Success | Purpose |
|---|---|---|---|
| GET | `/` | 200 | Service name and links: `{"service", "docs", "health", "version"}` |
| GET | `/health` | 200 | Liveness check: `{"status": "ok"}` |
| GET | `/version` | 200 | `{"commit_sha", "model_version"}` from `GIT_SHA` / `MODEL_VERSION` |
| POST | `/claims` | 201 | Extract the bill, apply the policy, store the decision + audit record |
| GET | `/claims/{claim_id}` | 200 | The stored claim form and its decision; 404 if the id is unknown |

## POST /claims

Request body:

| Field | Type | Notes |
|---|---|---|
| `form.employee_id` | string | required |
| `form.grade` | string | required, `G1`–`G9` |
| `form.trip_purpose` | string | optional |
| `form.trip_start`, `form.trip_end` | date | required; `trip_end` must be ≥ `trip_start` |
| `form.submitted_on` | date | required |
| `form.prior_approval_ref` | string | optional (hotels over Rs 4,000/night, R03) |
| `form.manager_note` | string | optional (claims over Rs 10,000, R11) |
| `bill_text` | string | required, non-empty |
| `split` | `"dev"` \| `"test"` \| `"prod"` | optional, default `"prod"` |

Response (201): `claim_id`, `decision` (`approve` \| `reject` \| `needs_more_info`), `rule_id` (e.g. `R02`, or `NONE` on approve), `reason`, `extracted_bill` (the parsed fields), and `retrieved_rules` (the rule IDs that apply to the bill's category).

A duplicate bill is not an error. It returns 201 with `decision: "reject"` and `rule_id: "R06"`.

Errors: **422** for an invalid body, an empty `bill_text`, or `trip_end` before `trip_start`.

```bash
curl -s localhost:8000/claims -H 'content-type: application/json' -d '{
  "form": {"employee_id": "E501", "grade": "G3", "trip_start": "2025-11-01",
           "trip_end": "2025-11-05", "submitted_on": "2025-11-06"},
  "bill_text": "Vendor: Spice Garden\nCategory: meal\nBill No: INV-API-001\nDate: 2025-11-02\nGSTIN: 29ABCDE1234F1Z5\nTotal: Rs 420.00\n"
}'
```

## Storage

Without `DATABASE_URL`, claims are kept in an in-memory repository and are lost on restart. With `DATABASE_URL` set, they're stored in PostgreSQL (`claims`, `bills`, `decisions`, `audit_log`); see `docs/data_model.md`.
