# Reimbursement Policy v1.0

Rule IDs are stable. Never renumber; append new rules at the end (R12+).

## Rules

| ID | Scope | Condition | Outcome |
|---|---|---|---|
| R01 | `meal` | Total reimbursable meal amount per employee per calendar day (`facts.meal_total_that_day`, which includes this bill) exceeds Rs 800 (`> 800`). Boundary: `<= 800` passes. | `reject` |
| R02 | `cab` | Reimbursed only if `airport_trip` is true OR ride starts at/after 21:00 (`bill_time >= 21:00`). If `airport_trip` is false and `bill_time` is missing, cannot verify. | `reject` if `not airport_trip` and `bill_time < 21:00`; `needs_more_info` if `not airport_trip` and `bill_time` is missing |
| R03 | `hotel` | Per-night rate (`amount / nights`) exceeds Rs 4,000 (`> 4000`) and `form.prior_approval_ref` is missing/blank. Boundary: `<= 4000` passes. If `nights` is missing or `<= 0`, cannot compute rate. | `needs_more_info` |
| R04 | `train` | Allowed classes by employee grade: `G1`–`G3` allow `Sleeper` (SL), `3AC` (3A); `G4+` (G4, G5, etc.) allow `Sleeper`, `3AC`, `2AC` (2A). `1AC`/`EC`/`CC` or higher are not allowed. If `train_class` is missing, cannot verify. | `reject` if class exceeds grade limit; `needs_more_info` if `train_class` or `grade` is missing/unrecognized |
| R05 | All | Mandatory bill fields must be present and non-empty: `vendor`, `bill_date`, `amount` (`> 0`), `gst_number`, and `category`. | `needs_more_info` |
| R06 | All | Duplicate bill: same `(vendor, bill_number, bill_date, amount)` as an earlier bill (`facts.is_duplicate == True`). | `reject` |
| R07 | All | Late submission: `(form.submitted_on - bill.bill_date).days > 30`. Boundary: `<= 30` days passes. If `bill_date > submitted_on`, date is invalid. | `reject` if `> 30` days; `needs_more_info` if `bill_date > submitted_on` |
| R08 | All | `bill.bill_date` must fall within declared trip dates (`form.trip_start <= bill.bill_date <= form.trip_end`, inclusive). | `needs_more_info` |
| R09 | All | Line items do not add up to the stated total (`bill.total_consistent is False`), total consistency is unreadable (`bill.total_consistent is None`), or `bill.amount is None`. | `needs_more_info` |
| R10 | All | Bill contains alcohol or personal items (`bill.has_restricted_items == True`). | `reject` |
| R11 | All | Single claim amount exceeds Rs 10,000 (`bill.amount > 10000`) and `form.manager_note` is missing/blank. Boundary: `<= 10000` passes. | `needs_more_info` |
| R12 | _(reserved)_ | _(reserved for kickoff rule 1)_ | — |
| R13 | _(reserved)_ | _(reserved for kickoff rule 2)_ | — |
| R14 | _(reserved)_ | _(reserved for kickoff rule 3)_ | — |

## Precedence Order

When multiple rules fire on the same claim, **`reject` beats `needs_more_info` beats `approve`**:

1. **Reject tier** (checked first, in tie-break order):
   `R06` > `R10` > `R07` > `R01` > `R02` > `R04`
2. **Needs-more-info tier** (checked only if no `reject` rule fired, in tie-break order):
   `R09` > `R05` > `R08` > `R03` > `R11` > `R07` (future bill date) > `R02` (missing cab time) > `R04` (missing train class)
3. **Approve tier**:
   If no rule fires, return `approve` with `rule_id = "NONE"`.
