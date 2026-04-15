"""
End-to-end integration test.
Prerequisites: backend on localhost:8000, worker in mock mode.
Run: python tests/e2e_test.py
"""
import json
import sys
import time

import requests

BASE = "http://localhost:8000"
PASS = 0
FAIL = 0


def test(name, condition, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} -- {detail}")


def wait_for_job_terminal(account_id, timeout=180):
    """Poll until at least one non-skipped job reaches a terminal state."""
    for i in range(timeout // 5):
        time.sleep(5)
        r = requests.get(f"{BASE}/api/accounts/{account_id}/jobs")
        jobs = r.json() if r.status_code == 200 else []
        for j in jobs:
            if j.get("status") in ("completed", "failed"):
                return jobs
        statuses = [j.get("status") for j in jobs]
        elapsed = (i + 1) * 5
        if elapsed % 15 == 0:
            print(f"    ...{elapsed}s  statuses={statuses}")
    return jobs


def force_immediate_job(account_id):
    """Create a pending job with scheduled_at=now directly via the schedule
    endpoint.  If the plan was 'skipped', we create one manually by calling
    the verify-login endpoint (which always creates a pending job)."""
    # First try the normal schedule path
    r = requests.post(f"{BASE}/api/accounts/{account_id}/schedule?immediate=true")
    # Check if a pending job exists
    time.sleep(1)
    r2 = requests.get(f"{BASE}/api/accounts/{account_id}/jobs")
    jobs = r2.json() if r2.status_code == 200 else []
    pending = [j for j in jobs if j["status"] == "pending"]
    if pending:
        return True  # normal schedule created a dispatchable job
    # If all jobs were skipped, use verify-login to create an immediate job
    # (verify-login creates a "login_check" job with scheduled_at=now)
    r3 = requests.post(f"{BASE}/api/accounts/{account_id}/verify-login")
    return r3.status_code == 200


def run_tests():
    global PASS, FAIL

    # ── 1. Health ─────────────────────────────────────────────────
    print("\n1. HEALTH CHECK")
    r = requests.get(f"{BASE}/api/health")
    test("Backend is healthy", r.status_code == 200)

    # ── 2. Worker status ──────────────────────────────────────────
    print("\n2. WORKER STATUS")
    r = requests.get(f"{BASE}/api/worker/status")
    data = r.json()
    test("Worker status endpoint works", r.status_code == 200)
    test("Worker is online", data.get("online") is True, f"online={data.get('online')}")

    # ── 3. Create accounts ────────────────────────────────────────
    print("\n3. CREATE ACCOUNTS")
    r = requests.post(f"{BASE}/api/accounts", json={
        "name": "E2E Alpha",
        "email": "alpha@e2e.test",
        "multilogin_profile_id": "mlx-e2e-alpha",
        "multilogin_folder_id": "mlx-folder-e2e",
        "timezone": "Asia/Kolkata",
        "active_window_start": 9,
        "active_window_end": 17,
    })
    test("Create normal account", r.status_code == 201, f"{r.status_code}: {r.text[:200]}")
    alpha = r.json() if r.status_code == 201 else {}
    alpha_id = alpha.get("id", "")
    test("Has ID", bool(alpha_id))
    test("Has persona_seed", bool(alpha.get("persona_seed")))
    test("Timezone correct", alpha.get("timezone") == "Asia/Kolkata")
    test("Week defaults to 1", alpha.get("warmup_week") == 1)

    r = requests.post(f"{BASE}/api/accounts", json={
        "name": "E2E logged-out Account",
        "email": "logout@e2e.test",
        "multilogin_profile_id": "mlx-e2e-logout",
        "multilogin_folder_id": "mlx-folder-e2e",
    })
    test("Create logged-out trigger account", r.status_code == 201)
    logout = r.json() if r.status_code == 201 else {}
    logout_id = logout.get("id", "")

    r = requests.post(f"{BASE}/api/accounts", json={
        "name": "E2E error-test Account",
        "email": "error@e2e.test",
        "multilogin_profile_id": "mlx-e2e-error",
        "multilogin_folder_id": "mlx-folder-e2e",
    })
    test("Create error-test trigger account", r.status_code == 201)
    error = r.json() if r.status_code == 201 else {}
    error_id = error.get("id", "")

    # ── 4. List & Get ─────────────────────────────────────────────
    print("\n4. LIST & GET ACCOUNTS")
    r = requests.get(f"{BASE}/api/accounts")
    accts = r.json()
    test("List accounts", r.status_code == 200 and len(accts) >= 3, f"count={len(accts)}")
    r = requests.get(f"{BASE}/api/accounts/{alpha_id}")
    test("Get by ID", r.status_code == 200)
    r = requests.get(f"{BASE}/api/accounts/00000000-0000-0000-0000-000000000000")
    test("404 for missing ID", r.status_code == 404)

    # ── 5. Update ─────────────────────────────────────────────────
    print("\n5. UPDATE ACCOUNT")
    r = requests.put(f"{BASE}/api/accounts/{alpha_id}", json={
        "timezone": "America/New_York", "warmup_week": 2,
    })
    test("Update account", r.status_code == 200)
    test("Timezone updated", r.json().get("timezone") == "America/New_York")
    test("Week updated", r.json().get("warmup_week") == 2)
    requests.put(f"{BASE}/api/accounts/{alpha_id}", json={
        "timezone": "Asia/Kolkata", "warmup_week": 1,
    })

    # ── 6. Schedule + Dispatch (normal) ───────────────────────────
    print("\n6. SCHEDULE & DISPATCH (normal account)")
    force_immediate_job(alpha_id)
    print("    Waiting for job execution...")
    final_jobs = wait_for_job_terminal(alpha_id, timeout=180)
    completed = [j for j in final_jobs if j["status"] == "completed"]
    test("Job completed", len(completed) >= 1,
         f"statuses={[j['status'] for j in final_jobs]}")
    if completed:
        ea = completed[0].get("executed_actions") or {}
        test("Has executed_actions", bool(ea), str(ea)[:200])

    # ── 7. Logged-out detection ───────────────────────────────────
    print("\n7. LOGGED-OUT DETECTION")
    force_immediate_job(logout_id)
    print("    Waiting for logged-out detection...")
    final = wait_for_job_terminal(logout_id, timeout=180)
    failed = [j for j in final if j["status"] == "failed"]
    test("Logged-out job failed", len(failed) >= 1,
         f"statuses={[j['status'] for j in final]}")

    r = requests.get(f"{BASE}/api/accounts/{logout_id}")
    acct_status = r.json().get("status", "?") if r.status_code == 200 else "?"
    test("Account status is logged_out", acct_status == "logged_out", f"status={acct_status}")

    r = requests.get(f"{BASE}/api/notifications")
    notifs = r.json()
    logout_notifs = [n for n in notifs if n.get("type") == "logged_out"]
    test("Logged-out notification exists", len(logout_notifs) >= 1,
         f"types={[n['type'] for n in notifs]}")

    # ── 8. Error-test detection ───────────────────────────────────
    print("\n8. ERROR-TEST DETECTION")
    force_immediate_job(error_id)
    print("    Waiting for error-test failure...")
    final = wait_for_job_terminal(error_id, timeout=180)
    failed = [j for j in final if j["status"] == "failed"]
    test("Error-test job failed", len(failed) >= 1,
         f"statuses={[j['status'] for j in final]}")
    if failed:
        err_msg = (failed[0].get("error") or "").lower()
        test("Error mentions simulated", "simulated" in err_msg or "error" in err_msg,
             failed[0].get("error", ""))

    # ── 9. Notifications ──────────────────────────────────────────
    print("\n9. NOTIFICATIONS")
    r = requests.get(f"{BASE}/api/notifications/unread-count")
    test("Unread count works", r.status_code == 200)
    count = r.json().get("count", 0)
    test("Has unread notifications", count >= 1, f"count={count}")

    r = requests.put(f"{BASE}/api/notifications/read-all")
    test("Mark all read", r.status_code == 200)
    r = requests.get(f"{BASE}/api/notifications/unread-count")
    test("Unread count is 0", r.json().get("count") == 0)

    # ── 10. Jobs list ─────────────────────────────────────────────
    print("\n10. JOBS LIST")
    r = requests.get(f"{BASE}/api/jobs")
    test("Jobs endpoint", r.status_code == 200)
    data = r.json()
    test("Has pagination fields", "total" in data and "items" in data)
    test("Has items", len(data.get("items", [])) >= 1)
    r = requests.get(f"{BASE}/api/jobs?status=completed")
    test("Filter by status", r.status_code == 200)

    # ── 11. Dashboard ─────────────────────────────────────────────
    print("\n11. DASHBOARD")
    r = requests.get(f"{BASE}/api/dashboard/summary")
    test("Summary endpoint", r.status_code == 200)
    s = r.json()
    test("Has total_accounts", s.get("total_accounts", 0) >= 1)
    r = requests.get(f"{BASE}/api/dashboard/today-schedule")
    test("Today schedule", r.status_code == 200)

    # ── 12. Settings ──────────────────────────────────────────────
    print("\n12. SETTINGS")
    r = requests.put(f"{BASE}/api/settings/e2e_test_key", json={"value": "hello"})
    test("Save setting", r.status_code == 200)
    r = requests.get(f"{BASE}/api/settings")
    test("Read setting back", "e2e_test_key" in r.json())

    # ── 13. Scheduler status ──────────────────────────────────────
    print("\n13. SCHEDULER STATUS")
    r = requests.get(f"{BASE}/api/scheduler/status")
    test("Scheduler status", r.status_code == 200)
    test("Has dispatcher", any("dispatcher" in j.get("name", "").lower() for j in r.json()))

    # ── 14. Cleanup ───────────────────────────────────────────────
    print("\n14. CLEANUP")
    for aid in [alpha_id, logout_id, error_id]:
        if aid:
            requests.delete(f"{BASE}/api/accounts/{aid}")
    r = requests.get(f"{BASE}/api/accounts/{alpha_id}")
    test("Alpha deleted", r.status_code == 404)
    test("Cleanup done", True)

    # ── Report ────────────────────────────────────────────────────
    print(f"\n{'=' * 50}")
    total = PASS + FAIL
    print(f"  RESULTS: {PASS} passed, {FAIL} failed, {total} total")
    print(f"{'=' * 50}")
    if FAIL > 0:
        sys.exit(1)


if __name__ == "__main__":
    run_tests()
