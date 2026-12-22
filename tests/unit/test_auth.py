"""Tests for authentication and RBAC — Phase 6."""

import pytest
from app.auth import (
    AuthManager,
    Role,
    ROLE_PERMISSIONS,
    User,
    UserContext,
    get_auth_manager,
    reset_auth_manager,
    require_permission,
)


@pytest.fixture(autouse=True)
def fresh_auth():
    """Reset singleton between tests."""
    reset_auth_manager()
    yield
    reset_auth_manager()


class TestAuthManager:
    def test_create_user(self):
        auth = AuthManager()
        user = auth.create_user("test1", "Test User", Role.OPERATOR, "key123")
        assert user.user_id == "test1"
        assert user.name == "Test User"
        assert user.role == Role.OPERATOR
        assert user.is_active is True

    def test_authenticate_valid_key(self):
        auth = AuthManager()
        auth.create_user("op1", "Operator", Role.OPERATOR, "mykey")
        ctx = auth.authenticate("mykey")
        assert ctx is not None
        assert ctx.user_id == "op1"
        assert ctx.role == Role.OPERATOR
        assert "investigate" in ctx.permissions

    def test_authenticate_invalid_key(self):
        auth = AuthManager()
        auth.create_user("op1", "Operator", Role.OPERATOR, "mykey")
        ctx = auth.authenticate("wrongkey")
        assert ctx is None

    def test_authenticate_inactive_user(self):
        auth = AuthManager()
        auth.create_user("op1", "Operator", Role.OPERATOR, "mykey")
        auth.deactivate_user("op1")
        ctx = auth.authenticate("mykey")
        assert ctx is None

    def test_deactivate_user(self):
        auth = AuthManager()
        auth.create_user("u1", "User", Role.VIEWER, "key")
        assert auth.deactivate_user("u1") is True
        user = auth.get_user("u1")
        assert user.is_active is False

    def test_deactivate_nonexistent(self):
        auth = AuthManager()
        assert auth.deactivate_user("nobody") is False

    def test_list_users(self):
        auth = AuthManager()
        auth.create_user("a", "Admin", Role.ADMIN, "k1")
        auth.create_user("v", "Viewer", Role.VIEWER, "k2")
        users = auth.list_users()
        assert len(users) == 2
        ids = {u["user_id"] for u in users}
        assert ids == {"a", "v"}

    def test_generate_api_key(self):
        auth = AuthManager()
        key = auth.generate_api_key()
        assert key.startswith("opspilot_")
        assert len(key) > 20

    def test_get_user(self):
        auth = AuthManager()
        auth.create_user("x", "X", Role.ADMIN, "k")
        user = auth.get_user("x")
        assert user is not None
        assert user.name == "X"
        assert auth.get_user("nope") is None


class TestRolePermissions:
    def test_admin_has_all(self):
        perms = ROLE_PERMISSIONS[Role.ADMIN]
        assert "users:manage" in perms
        assert "investigate" in perms
        assert "settings:write" in perms

    def test_operator_no_user_manage(self):
        perms = ROLE_PERMISSIONS[Role.OPERATOR]
        assert "investigate" in perms
        assert "users:manage" not in perms
        assert "settings:write" not in perms

    def test_viewer_read_only(self):
        perms = ROLE_PERMISSIONS[Role.VIEWER]
        assert "investigations:read" in perms
        assert "investigate" not in perms
        assert "feedback:write" not in perms
        assert "alerts:write" not in perms

    def test_operator_superset_of_viewer(self):
        viewer = ROLE_PERMISSIONS[Role.VIEWER]
        operator = ROLE_PERMISSIONS[Role.OPERATOR]
        assert viewer.issubset(operator)

    def test_admin_superset_of_operator(self):
        operator = ROLE_PERMISSIONS[Role.OPERATOR]
        admin = ROLE_PERMISSIONS[Role.ADMIN]
        assert operator.issubset(admin)


class TestSingleton:
    def test_get_auth_manager_returns_same(self):
        m1 = get_auth_manager()
        m2 = get_auth_manager()
        assert m1 is m2

    def test_reset_creates_new(self):
        m1 = get_auth_manager()
        reset_auth_manager()
        m2 = get_auth_manager()
        assert m1 is not m2


class TestEnvSetup:
    def test_admin_from_env(self, monkeypatch):
        monkeypatch.setenv("OPSPILOT_ADMIN_API_KEY", "envkey123")
        monkeypatch.setenv("OPSPILOT_AUTH_ENABLED", "true")
        auth = AuthManager()
        assert auth.auth_enabled is True
        ctx = auth.authenticate("envkey123")
        assert ctx is not None
        assert ctx.role == Role.ADMIN

    def test_auth_disabled_by_default(self):
        auth = AuthManager()
        assert auth.auth_enabled is False
