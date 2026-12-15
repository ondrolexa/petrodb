from conftest import PASSWORD, create

NEW = "another-password-456"


def token(client, username, password):
    return client.post("/token", data={"username": username, "password": password})


def user_id(client):
    return client.get("/api/v2/user/me").json()["id"]


def test_change_own_email_and_password(alice):
    response = alice.put("/api/v2/user/me", json={"email": "new@example.com"})
    assert response.json()["email"] == "new@example.com"

    url = "/api/v2/user/me/password"
    wrong = {"current_password": "wrong", "new_password": NEW}
    assert alice.put(url, json=wrong).status_code == 400
    short = {"current_password": PASSWORD, "new_password": "short"}
    assert alice.put(url, json=short).status_code == 422
    change = {"current_password": PASSWORD, "new_password": NEW}
    assert alice.put(url, json=change).status_code == 204
    assert token(alice, "alice", PASSWORD).status_code == 401
    assert token(alice, "alice", NEW).status_code == 200


def test_admin_resets_password(admin, alice):
    url = f"/api/v2/user/{user_id(alice)}/password"
    assert admin.put(url, json={"new_password": NEW}).status_code == 204
    assert token(alice, "alice", NEW).status_code == 200
    missing = admin.put("/api/v2/user/999/password", json={"new_password": NEW})
    assert missing.status_code == 404


def test_deactivated_user_is_locked_out(admin, alice):
    url = f"/api/v2/user/{user_id(alice)}"
    assert admin.put(f"{url}/deactivate").json()["is_active"] is False
    assert alice.get("/api/v2/projects/").status_code == 401  # token in hand
    assert token(alice, "alice", PASSWORD).status_code == 401
    assert admin.put(f"{url}/activate").json()["is_active"] is True
    assert alice.get("/api/v2/projects/").status_code == 200


def test_deactivation_limits(admin, alice, bob):
    assert admin.put(f"/api/v2/user/{user_id(admin)}/deactivate").status_code == 400
    project = create(alice, "/api/v2/project/", {"name": "Shared"})["id"]
    deactivate = f"/api/v2/user/{user_id(alice)}/deactivate"
    alice.put(f"/api/v2/project/{project}/adduser", json={"username": "bob"})
    assert "Shared" in admin.put(deactivate).json()["detail"]

    # with a second owner it works, and bob is then the one who has to stay
    owner = {"username": "bob", "role": "owner"}
    alice.put(f"/api/v2/project/{project}/setrole", json=owner)
    assert admin.put(deactivate).status_code == 200
    assert admin.put(f"/api/v2/user/{user_id(bob)}/deactivate").status_code == 400
    demote = {"username": "bob", "role": "viewer"}
    response = bob.put(f"/api/v2/project/{project}/setrole", json=demote)
    assert response.status_code == 400  # the other owner is inactive
