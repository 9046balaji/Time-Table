import json
from typing import Any, cast
import urllib.error
import urllib.request

BASE_URL = "http://localhost/api/v1/timetable"


def request_json(url: str, method: str = "GET", data: Any = None) -> tuple[int, Any]:
    req = urllib.request.Request(url, method=method)
    req.add_header("Content-Type", "application/json")
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        req.data = body
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_content = e.read().decode("utf-8")
        try:
            return e.code, json.loads(error_content)
        except Exception:
            return e.code, error_content


def run_tests() -> None:
    print("==================================================")
    print("VFSTR TIMETABLE - LIVE END-TO-END LIFECYCLE TESTS")
    print("==================================================")

    # 1. Check archived versions
    status, archived_raw = request_json(f"{BASE_URL}/versions/archived")
    archived = cast(list[dict[str, Any]], archived_raw)
    print(f"[1] GET /versions/archived -> Status: {status}, Total archived: {len(archived)}")
    assert status == 200, f"Expected 200, got {status}"

    # 2. Create 3 dummy versions
    status, created_dummy_raw = request_json(
        f"{BASE_URL}/versions/create-dummy",
        method="POST",
        data={"count": 3, "prefix": "E2E-LIVE-DUMMY"}
    )
    assert status == 200, f"Expected 200, got {status}"
    created_dummy = cast(list[dict[str, Any]], created_dummy_raw)
    print(f"[2] POST /versions/create-dummy -> Status: {status}, Created: {len(created_dummy)}")
    dummy_ids: list[int] = [cast(int, v["id"]) for v in created_dummy]
    dummy_labels: list[str] = [cast(str, v["version_label"]) for v in created_dummy]
    print(f"    Created Dummy IDs: {dummy_ids}")
    print(f"    Labels: {dummy_labels}")

    # 3. Verify they appear in active versions
    status, active_versions_raw = request_json(f"{BASE_URL}/versions")
    active_versions = cast(list[dict[str, Any]], active_versions_raw)
    active_ids = {cast(int, v["id"]) for v in active_versions}
    for did in dummy_ids:
        assert did in active_ids, f"Dummy version {did} not found in active list!"
    print(f"[3] Verified all {len(dummy_ids)} dummy versions present in active versions table.")

    # 4. Batch delete first 2 dummy versions
    to_delete = dummy_ids[:2]
    status, delete_res_raw = request_json(
        f"{BASE_URL}/versions/batch-delete",
        method="POST",
        data={"version_ids": to_delete, "reason": "Testing batch delete with backup"}
    )
    print(f"[4] POST /versions/batch-delete ({to_delete}) -> Status: {status}")
    assert status == 200, f"Expected 200, got {status}"
    delete_res = cast(dict[str, Any], delete_res_raw)
    print(f"    Archived IDs: {delete_res.get('archived_ids')}, Count: {delete_res.get('archived_count')}")
    assert delete_res.get("archived_count") == 2

    # 5. Verify deleted versions are removed from active versions
    status, active_versions_after_raw = request_json(f"{BASE_URL}/versions")
    active_versions_after = cast(list[dict[str, Any]], active_versions_after_raw)
    active_ids_after = {cast(int, v["id"]) for v in active_versions_after}
    for did in to_delete:
        assert did not in active_ids_after, f"Deleted version {did} still in active versions!"
    assert dummy_ids[2] in active_ids_after, "3rd dummy version should still be active!"
    print(f"[5] Verified {to_delete} removed from active versions, {dummy_ids[2]} retained.")

    # 6. Verify deleted versions appear in archived list
    status, archived_after_raw = request_json(f"{BASE_URL}/versions/archived")
    archived_after = cast(list[dict[str, Any]], archived_after_raw)
    archived_original_ids: dict[int, dict[str, Any]] = {
        cast(int, a["original_version_id"]): a for a in archived_after
    }
    for did in to_delete:
        assert did in archived_original_ids, f"Version {did} not found in backup archived table!"
    print(f"[6] Verified {to_delete} safely moved to timetable_versions_backup table!")

    # 7. Test restore for the first deleted version
    backup_item = archived_original_ids[to_delete[0]]
    backup_id = cast(int, backup_item["id"])
    status, restore_res_raw = request_json(
        f"{BASE_URL}/versions/{backup_id}/restore",
        method="POST"
    )
    print(f"[7] POST /versions/{backup_id}/restore -> Status: {status}")
    assert status == 200, f"Expected 200, got {status}"
    restore_res = cast(dict[str, Any], restore_res_raw)
    restored_id = cast(int, restore_res.get("restored_version_id"))
    print(f"    Restored Version ID: {restored_id}, Label: {restore_res.get('version_label')}")

    # 8. Verify restored version is active again
    status, active_versions_final_raw = request_json(f"{BASE_URL}/versions")
    active_versions_final = cast(list[dict[str, Any]], active_versions_final_raw)
    active_ids_final = {cast(int, v["id"]) for v in active_versions_final}
    assert restored_id in active_ids_final, f"Restored version {restored_id} not in active table!"
    print(f"[8] Verified version {restored_id} successfully restored to active table!")

    # 9. Clean up test dummies (permanent delete for remaining backup and dummy versions)
    second_backup_id = cast(int, archived_original_ids[to_delete[1]]["id"])
    status, _ = request_json(
        f"{BASE_URL}/versions/archived/{second_backup_id}/permanent",
        method="DELETE"
    )
    print(f"[9] DELETE /versions/archived/{second_backup_id}/permanent -> Status: {status}")
    assert status == 200

    # Also clean up remaining active dummies
    request_json(f"{BASE_URL}/versions/{restored_id}", method="DELETE")
    request_json(f"{BASE_URL}/versions/{dummy_ids[2]}", method="DELETE")
    # Clean up their backups from the test
    status, archived_clean_raw = request_json(f"{BASE_URL}/versions/archived")
    archived_clean = cast(list[dict[str, Any]], archived_clean_raw)
    for a in archived_clean:
        if "E2E-LIVE-DUMMY" in cast(str, a.get("version_label", "")):
            request_json(f"{BASE_URL}/versions/archived/{cast(int, a['id'])}/permanent", method="DELETE")

    print("==================================================")
    print("ALL LIVE END-TO-END TESTS PASSED SUCCESSFULLY!")
    print("==================================================")


if __name__ == "__main__":
    run_tests()
