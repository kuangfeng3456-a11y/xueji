def _plan(api, token, goal_id, days=2):
    response = api(
        "POST",
        f"/api/goals/{goal_id}/plan",
        token=token,
        json={"days": days},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_post_task_status_matches_patch(api, auth, goal, imported_points):
    """鸿蒙客户端用 POST /goals/{goal_id}/tasks/{task_id}/status 更新任务状态。"""
    token = auth["token"]
    _plan(api, token, goal["id"])
    tasks = api("GET", f"/api/goals/{goal['id']}/tasks", token=token).json()
    assert tasks, "计划生成后应有任务"
    task = tasks[0]

    response = api(
        "POST",
        f"/api/goals/{goal['id']}/tasks/{task['id']}/status",
        token=token,
        json={"status": "done"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == task["id"]
    assert body["status"] == "done"


def test_post_task_status_rejects_other_goal(api, auth, goal, imported_points):
    token = auth["token"]
    _plan(api, token, goal["id"])
    tasks = api("GET", f"/api/goals/{goal['id']}/tasks", token=token).json()
    assert tasks
    task_id = tasks[0]["id"]

    response = api(
        "POST",
        f"/api/goals/999999/tasks/{task_id}/status",
        token=token,
        json={"status": "done"},
    )
    assert response.status_code in (403, 404), response.text
