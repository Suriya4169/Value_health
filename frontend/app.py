"""Streamlit dashboard for the Expense Claim Checker.

Talks only to the FastAPI backend (API_URL); never touches the database or the LLM directly.
Run: streamlit run frontend/app.py
"""
from __future__ import annotations

import json
import os
from collections import Counter
from datetime import date, timedelta

import httpx
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
MEAL_CAP = 800
DECISION_STYLE = {
    "approve": ("✅", "Approved", st.success),
    "reject": ("⛔", "Rejected", st.error),
    "needs_more_info": ("❓", "Needs more info", st.warning),
}

st.set_page_config(page_title="Expense Claim Checker", page_icon="🧾", layout="wide")
st.markdown(
    """<style>
    .block-container {padding-top: 2rem;}
    .pill {display:inline-block;padding:2px 10px;border-radius:999px;font-size:0.8rem;font-weight:600;
           background:rgba(128,128,128,.18);margin-right:6px}
    .rule {font-family:monospace;font-weight:700}
    </style>""",
    unsafe_allow_html=True,
)


# ---- API helpers --------------------------------------------------------------------------------------------------

def api(method: str, path: str, quiet: bool = False, **kw):
    try:
        r = httpx.request(method, API_URL + path, timeout=180.0, **kw)
    except httpx.HTTPError as exc:
        if not quiet:
            st.error(f"Backend unreachable at {API_URL} ({type(exc).__name__}). Is the app container running?")
        return None
    if r.status_code >= 400:
        if not quiet:
            st.error(f"Backend error {r.status_code}: {r.text[:400]}")
        return None
    return r.json()


# ---- Example claims (dates relative to today so they always sit inside the trip / submission window) -------------

TODAY = date.today()
BILL_DAY = TODAY - timedelta(days=2)
D = BILL_DAY.isoformat()
EXAMPLES: dict[str, dict] = {
    "Clean meal → approve": {
        "grade": "G3",
        "bill": f"Vendor: Spice Garden\nCategory: meal\nBill No: UI-ML-001\nDate: {D}\nTime: 13:10\n"
                f"GSTIN: 29ABCDE1234F1Z5\n- Masala Dosa 180.00\n- Filter Coffee 70.00\nTotal: Rs 250.00\n",
    },
    "Brand-name beer (LLM catches it) → reject R10": {
        "grade": "G3",
        "bill": f"Vendor: Harbour Bar & Grill\nCategory: meal\nBill No: UI-ML-002\nDate: {D}\n"
                f"GSTIN: 29ABCDE1234F1Z5\n- Kingfisher Pint 350.00\n- Paneer Tikka 280.00\nTotal: Rs 630.00\n",
    },
    "Airport cab → approve": {
        "grade": "G2",
        "bill": f"Vendor: Airport Express Cabs\nCategory: cab\nBill No: UI-CB-001\nDate: {D}\nTime: 10:30\n"
                f"GSTIN: 33AABCS1429B1Z9\nDrop: Airport Terminal 2\nTotal: Rs 792.00\n",
    },
    "Daytime city cab → reject R02": {
        "grade": "G2",
        "bill": f"Vendor: Metro Cabs\nCategory: cab\nBill No: UI-CB-002\nDate: {D}\nTime: 14:15\n"
                f"GSTIN: 33AABCS1429B1Z9\nDrop: Tech Park\nTotal: Rs 410.00\n",
    },
    "Hotel over ₹4,000/night, no approval → needs info R03": {
        "grade": "G4",
        "bill": f"Vendor: Grand Stay Inn\nCategory: hotel\nBill No: UI-HT-001\nDate: {D}\n"
                f"GSTIN: 27AABCU9603R1ZM\nNights: 2\nTotal: Rs 9600.00\n",
    },
    "Messy OCR bill (LLM repairs date/total) → approve": {
        "grade": "G3",
        "bill": f"RAPID RIDES CO\nBill #: UI-CB-003\nDate: {BILL_DAY.strftime('%d-%b-%y')}\nCategory: cab\n"
                f"Time: l0:30\nDrop: Airport Terminal 2\nTotal Amount: ₹l047.56\nGSTIN: 24AABCU9603R1ZM\n",
    },
    "Missing GSTIN → needs info R05": {
        "grade": "G1",
        "bill": f"Vendor: Cafe Horizon\nCategory: meal\nBill No: UI-ML-003\nDate: {D}\nTotal: Rs 310.00\n",
    },
    "1AC train for grade G2 → reject R04": {
        "grade": "G2",
        "bill": f"Vendor: IRCTC Rail\nCategory: train\nBill No: UI-TR-001\nDate: {D}\n"
                f"GSTIN: 27AABCU9603R1ZM\nClass: 1AC\nTotal: Rs 3850.00\n",
    },
}

DEFAULTS = {
    "employee_id": "E501", "grade": "G3", "purpose": "Client visit",
    "trip_start": TODAY - timedelta(days=4), "trip_end": TODAY - timedelta(days=1), "submitted_on": TODAY,
    "approval": "", "manager_note": "", "bill_text": "",
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)


def load_example() -> None:
    ex = EXAMPLES.get(st.session_state["example"])
    if ex:
        st.session_state.update(DEFAULTS)
        st.session_state["grade"] = ex["grade"]
        st.session_state["bill_text"] = ex["bill"]


# ---- Sidebar ------------------------------------------------------------------------------------------------------

with st.sidebar:
    st.header("🧾 Claim Checker")
    ready = api("GET", "/ready", quiet=True)
    if ready:
        st.markdown(f"{'🟢' if ready['database'] else '🔴'} **Database** (PostgreSQL + pgvector)")
        st.markdown(f"{'🟢' if ready['ollama'] else '🟠'} **Local LLM** (Ollama)"
                    + ("" if ready["ollama"] else " — regex-only mode"))
    else:
        st.markdown("🔴 **Backend unreachable**")
    ver = api("GET", "/version", quiet=True)
    if ver:
        st.caption(f"commit `{ver['commit_sha']}`  \nmodel `{ver['model_version']}`")
    st.divider()
    st.caption(f"API: [{API_URL}/docs]({API_URL}/docs)")
    st.caption("Decisions come from deterministic policy rules R01–R11. The LLM only extracts fields and "
               "words the explanation.")

check_tab, history_tab, policy_tab = st.tabs(["Check a claim", "History", "Policy & retrieval"])


# ---- Check a claim ------------------------------------------------------------------------------------------------

def render_result(res: dict) -> None:
    icon, label, box = DECISION_STYLE.get(res["decision"], ("•", res["decision"], st.info))
    box(f"### {icon} {label} — rule {res['rule_id']}\n{res['reason']}")
    if res.get("explanation"):
        st.markdown(f"**🤖 Explanation** — {res['explanation']}")

    bill, facts = res["extracted_bill"], res["facts"]
    c1, c2, c3 = st.columns([1.3, 0.8, 1.1], gap="large")
    with c1:
        st.markdown("##### 1 · Extracted bill")
        st.markdown(f"<span class='pill'>{'LLM + regex' if res['used_llm'] else 'regex only'}</span>",
                    unsafe_allow_html=True)
        shown = ["vendor", "bill_number", "bill_date", "bill_time", "category", "amount", "gst_number",
                 "nights", "train_class", "airport_trip", "total_consistent", "has_restricted_items"]
        st.dataframe({"field": shown, "value": ["—" if bill.get(f) is None else str(bill.get(f)) for f in shown]},
                     hide_index=True, use_container_width=True)
        for note in bill.get("extraction_notes", []):
            st.caption(f"• {note}")
    with c2:
        st.markdown("##### 2 · Database checks")
        if bill.get("category") == "meal":
            total = float(facts["meal_total_that_day"])
            st.metric("Meals today (incl. this bill)", f"₹{total:,.2f}", f"cap ₹{MEAL_CAP}", delta_color="off")
            st.progress(min(total / MEAL_CAP, 1.0))
        if facts["is_duplicate"]:
            st.error(f"Duplicate of {facts.get('duplicate_of') or 'an earlier bill'}")
        else:
            st.success("No duplicate in bills or 50k history")
        st.caption("Computed in PostgreSQL by `submit_bill()` (unique index + SUM over history).")
    with c3:
        st.markdown("##### 3 · Policy cited")
        for p in res["policy_context"]:
            decided = p.get("method") == "decided_rule"
            tag = "decided" if decided else f"{p.get('method')} {p.get('score')}"
            with st.expander(f"{'⭐ ' if decided else ''}{p['rule_id']} · {tag}", expanded=decided):
                st.write(p["body"])
        st.caption(f"Rules checked for this category: {', '.join(res['retrieved_rules'])}")
    with st.expander("Raw API response"):
        st.json(res)


with check_tab:
    st.selectbox("Start from an example", ["— write your own —", *EXAMPLES], key="example", on_change=load_example)
    st.caption("Tip: submit the same example twice to see duplicate-bill detection (R06).")
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Claim form")
        a, b = st.columns(2)
        a.text_input("Employee ID", key="employee_id")
        b.selectbox("Grade", [f"G{i}" for i in range(1, 10)], key="grade")
        st.text_input("Trip purpose", key="purpose")
        a, b, c = st.columns(3)
        a.date_input("Trip start", key="trip_start")
        b.date_input("Trip end", key="trip_end")
        c.date_input("Submitted on", key="submitted_on")
        st.text_input("Prior approval ref (hotels > ₹4,000/night)", key="approval")
        st.text_input("Manager note (claims > ₹10,000)", key="manager_note")
    with right:
        st.subheader("Bill")
        upload = st.file_uploader("Upload a bill (.txt or .pdf)", type=["txt", "pdf"])
        st.text_area("…or paste the bill text", key="bill_text", height=250,
                     placeholder="Vendor: …\nCategory: meal\nBill No: …\nDate: …\nGSTIN: …\nTotal: Rs …")

    form = {
        "employee_id": st.session_state["employee_id"].strip(),
        "grade": st.session_state["grade"],
        "trip_purpose": st.session_state["purpose"] or None,
        "trip_start": st.session_state["trip_start"].isoformat(),
        "trip_end": st.session_state["trip_end"].isoformat(),
        "submitted_on": st.session_state["submitted_on"].isoformat(),
        "prior_approval_ref": st.session_state["approval"] or None,
        "manager_note": st.session_state["manager_note"] or None,
    }
    if st.button("Check claim", type="primary", use_container_width=True):
        if not form["employee_id"]:
            st.warning("Employee ID is required.")
        elif upload is None and not st.session_state["bill_text"].strip():
            st.warning("Upload a bill or paste its text first.")
        else:
            with st.spinner("Extracting → checking the database → applying policy → retrieving rules…"):
                if upload is not None:
                    result = api("POST", "/claims/file", data={"form_json": json.dumps(form)},
                                 files={"bill": (upload.name, upload.getvalue())})
                else:
                    result = api("POST", "/claims", json={"form": form, "bill_text": st.session_state["bill_text"]})
            if result:
                st.session_state["last_result"] = result
    if st.session_state.get("last_result"):
        st.divider()
        st.caption(f"Claim #{st.session_state['last_result']['claim_id']} · saved with its audit record")
        render_result(st.session_state["last_result"])


# ---- History ------------------------------------------------------------------------------------------------------

with history_tab:
    f1, f2, f3 = st.columns(3)
    emp = f1.text_input("Employee ID (blank = everyone)", key="hist_emp")
    start = f2.date_input("Submitted from", TODAY - timedelta(days=400), key="hist_start")
    end = f3.date_input("to", TODAY, key="hist_end")
    params = {"start": start.isoformat(), "end": end.isoformat(), "limit": 500}
    if emp.strip():
        params["employee_id"] = emp.strip()
    rows = api("GET", "/claims", params=params) or []
    counts = Counter(r.get("decision") for r in rows)
    m = st.columns(4)
    m[0].metric("Claims", len(rows))
    m[1].metric("✅ Approved", counts.get("approve", 0))
    m[2].metric("⛔ Rejected", counts.get("reject", 0))
    m[3].metric("❓ Needs info", counts.get("needs_more_info", 0))
    if rows:
        by_rule = Counter(r.get("rule_id") or "—" for r in rows)
        st.markdown("**Decisions by rule**")
        st.bar_chart({"claims": dict(sorted(by_rule.items()))}, horizontal=True)
        st.dataframe(
            rows, use_container_width=True, hide_index=True,
            column_order=["claim_id", "submitted_on", "employee_id", "vendor", "category", "amount",
                          "decision", "rule_id", "reason"],
            column_config={"amount": st.column_config.NumberColumn(format="₹%.2f")},
        )
    else:
        st.caption("No claims in this range yet.")


# ---- Policy & retrieval -------------------------------------------------------------------------------------------

with policy_tab:
    left, right = st.columns([1, 1], gap="large")
    with left:
        st.subheader("Reimbursement policy")
        for rule in api("GET", "/policy", quiet=True) or []:
            with st.expander(f"{rule['rule_id']} · {rule['scope']}"):
                st.write(rule["body"])
    with right:
        st.subheader("Try the retrieval step")
        st.caption("The same search the pipeline runs: pgvector similarity, limited to the bill's category + "
                   "general rules; full-text fallback if embeddings are unavailable.")
        q = st.text_input("Describe a bill or ask about a rule", "taxi from office at 3 pm")
        cat = st.selectbox("Bill category", ["any", "meal", "cab", "hotel", "train"])
        if q.strip() and len(q.strip()) >= 2:
            p = {"q": q.strip(), "k": 4}
            if cat != "any":
                p["category"] = cat
            for hit in api("GET", "/policy/search", params=p) or []:
                score = hit.get("score") or 0
                st.markdown(f"<span class='rule'>{hit['rule_id']}</span> "
                            f"<span class='pill'>{hit['method']} {score:.3f}</span>", unsafe_allow_html=True)
                st.progress(max(0.0, min(float(score), 1.0)))
                st.caption(hit["body"])
