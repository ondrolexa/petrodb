from conftest import PASSWORD


def operations(client):
    """(method, path template) of every operation under /api."""
    return [
        (method, path)
        for path, methods in client.get("/openapi.json").json()["paths"].items()
        if path.startswith("/api/v2/")
        for method in methods
    ]


def test_login_failures(anonymous):
    for username, password in [("admin", "wrong"), ("nobody", PASSWORD)]:
        response = anonymous.post(
            "/token", data={"username": username, "password": password}
        )
        assert response.status_code == 401


def test_every_operation_needs_a_token(anonymous):
    for headers in ({}, {"Authorization": "Bearer nonsense"}):
        for method, path in operations(anonymous):
            url = path.replace("{", "1").replace("}", "")
            response = anonymous.request(method, url, headers=headers)
            assert response.status_code == 401, (method, path, headers)


def test_only_admin_manages_users(admin, alice):
    new_user = {"username": "eve", "password": PASSWORD, "email": "eve@example.com"}
    assert alice.post("/api/v2/user/", json=new_user).status_code == 403
    assert alice.get("/api/v2/users/").status_code == 403
    for action in ("deactivate", "activate"):
        assert alice.put(f"/api/v2/user/1/{action}").status_code == 403
    reset = {"new_password": PASSWORD}
    assert alice.put("/api/v2/user/1/password", json=reset).status_code == 403

    users = admin.get("/api/v2/users/").json()
    assert {u["username"] for u in users} == {"admin", "alice"}
    assert all(set(u) == {"id", "username", "email", "is_active"} for u in users)


def test_user_validation(admin, alice):
    user = {"username": "alice", "password": PASSWORD, "email": "a@example.com"}
    assert admin.post("/api/v2/user/", json=user).status_code == 400
    for change in ({"password": "short"}, {"email": "x"}, {"username": "u" * 33}):
        response = admin.post("/api/v2/user/", json=user | {"username": "new"} | change)
        assert response.status_code == 422, change
