"""
Tests for the Rack City eCommerce API.

Covers:
- Product catalog endpoints
- Customer OAuth authentication (demo mode)
- Admin Entra ID authentication (demo mode)
- SCIM 2.0 user provisioning endpoints
"""

import pytest
from fastapi.testclient import TestClient

from src.app import app, products
from src.scim import _scim_users

SCIM_TOKEN = "demo-scim-token"
SCIM_HEADERS = {"Authorization": f"Bearer {SCIM_TOKEN}"}

client = TestClient(app, raise_server_exceptions=True)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def reset_scim_users():
    """Clear SCIM user store before each test."""
    _scim_users.clear()
    yield
    _scim_users.clear()


@pytest.fixture(autouse=True)
def reset_products():
    """Restore products to their original state after each test."""
    original = {k: dict(v) for k, v in products.items()}
    yield
    products.clear()
    products.update(original)


# ── Product endpoints ─────────────────────────────────────────────────────────

class TestProducts:
    def test_list_all_products(self):
        resp = client.get("/products")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 5
        assert "heavy-duty-pallet-rack" in data

    def test_get_single_product(self):
        resp = client.get("/products/heavy-duty-pallet-rack")
        assert resp.status_code == 200
        product = resp.json()
        assert product["name"] == "Heavy Duty Pallet Rack"
        assert product["price"] == 1299.99
        assert product["stock"] == 15

    def test_product_not_found(self):
        resp = client.get("/products/nonexistent-product")
        assert resp.status_code == 404

    def test_filter_products_by_category(self):
        resp = client.get("/products?category=Shelving")
        assert resp.status_code == 200
        data = resp.json()
        assert "longspan-shelving" in data
        for product in data.values():
            assert product["category"].lower() == "shelving"

    def test_filter_returns_empty_for_unknown_category(self):
        resp = client.get("/products?category=Nonexistent")
        assert resp.status_code == 200
        assert resp.json() == {}

    def test_root_redirects_to_storefront(self):
        resp = client.get("/", follow_redirects=False)
        assert resp.status_code in (301, 302, 307, 308)
        assert "/static/index.html" in resp.headers["location"]

    def test_products_have_required_fields(self):
        resp = client.get("/products")
        for product in resp.json().values():
            for field in ("id", "name", "description", "price", "category", "stock", "sku"):
                assert field in product, f"Missing field: {field}"


# ── Admin product management ──────────────────────────────────────────────────

class TestAdminProducts:
    """Admin endpoints require authentication; we use the demo token flow."""

    def _get_admin_token(self) -> str:
        """Obtain a demo admin JWT via the demo OAuth callback."""
        resp = client.get("/admin/auth/callback?code=demo&state=demo", follow_redirects=False)
        assert resp.status_code in (301, 302, 307, 308)
        cookie = resp.cookies.get("admin_token")
        assert cookie, "Expected admin_token cookie"
        return cookie

    def test_create_product_requires_auth(self):
        resp = client.post("/admin/products", json={"name": "Test Rack", "price": 100.0})
        assert resp.status_code == 401

    def test_create_product(self):
        token = self._get_admin_token()
        new_product = {
            "name": "Test Rack Unit",
            "description": "A test racking unit",
            "price": 499.99,
            "category": "Shelving",
            "sku": "TEST-001",
            "stock": 10,
        }
        resp = client.post(
            "/admin/products",
            json=new_product,
            cookies={"admin_token": token},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "Test Rack Unit"
        assert data["price"] == 499.99

    def test_update_product(self):
        token = self._get_admin_token()
        resp = client.put(
            "/admin/products/longspan-shelving",
            json={"stock": 50},
            cookies={"admin_token": token},
        )
        assert resp.status_code == 200
        assert resp.json()["stock"] == 50

    def test_update_nonexistent_product(self):
        token = self._get_admin_token()
        resp = client.put(
            "/admin/products/does-not-exist",
            json={"stock": 5},
            cookies={"admin_token": token},
        )
        assert resp.status_code == 404

    def test_delete_product(self):
        token = self._get_admin_token()
        resp = client.delete(
            "/admin/products/wire-mesh-deck",
            cookies={"admin_token": token},
        )
        assert resp.status_code == 200
        # Confirm gone
        assert "wire-mesh-deck" not in client.get("/products").json()

    def test_delete_nonexistent_product(self):
        token = self._get_admin_token()
        resp = client.delete(
            "/admin/products/does-not-exist",
            cookies={"admin_token": token},
        )
        assert resp.status_code == 404


# ── Customer OAuth (demo mode) ────────────────────────────────────────────────

class TestCustomerAuth:
    @pytest.mark.parametrize("provider", ["google", "microsoft", "apple"])
    def test_login_redirect(self, provider):
        resp = client.get(f"/auth/login/{provider}", follow_redirects=False)
        assert resp.status_code in (301, 302, 307, 308)

    def test_login_unsupported_provider(self):
        resp = client.get("/auth/login/facebook")
        assert resp.status_code == 400

    @pytest.mark.parametrize("provider", ["google", "microsoft", "apple"])
    def test_oauth_callback_demo_mode(self, provider):
        resp = client.get(
            f"/auth/callback/{provider}?code=demo&state=demo",
            follow_redirects=False,
        )
        assert resp.status_code in (301, 302, 307, 308)
        assert "access_token" in resp.cookies

    @pytest.mark.parametrize("provider", ["google", "microsoft", "apple"])
    def test_customer_profile_after_login(self, provider):
        callback = client.get(
            f"/auth/callback/{provider}?code=demo&state=demo",
            follow_redirects=False,
        )
        token = callback.cookies["access_token"]
        me_resp = client.get("/auth/me", cookies={"access_token": token})
        assert me_resp.status_code == 200
        user = me_resp.json()
        assert user["role"] == "customer"
        assert user["provider"] == provider

    def test_profile_requires_auth(self):
        fresh = TestClient(app, raise_server_exceptions=True)
        resp = fresh.get("/auth/me")
        assert resp.status_code == 401

    def test_logout(self):
        callback = client.get(
            "/auth/callback/google?code=demo&state=demo",
            follow_redirects=False,
        )
        token = callback.cookies["access_token"]
        logout_resp = client.post("/auth/logout", cookies={"access_token": token})
        assert logout_resp.status_code == 200
        assert logout_resp.json() == {"message": "Logged out successfully"}


# ── Admin Entra ID auth (demo mode) ──────────────────────────────────────────

class TestAdminAuth:
    def test_admin_login_redirect(self):
        resp = client.get("/admin/auth/login", follow_redirects=False)
        assert resp.status_code in (301, 302, 307, 308)

    def test_admin_callback_demo_mode(self):
        resp = client.get(
            "/admin/auth/callback?code=demo&state=demo",
            follow_redirects=False,
        )
        assert resp.status_code in (301, 302, 307, 308)
        assert "admin_token" in resp.cookies

    def test_admin_profile_after_login(self):
        callback = client.get(
            "/admin/auth/callback?code=demo&state=demo",
            follow_redirects=False,
        )
        token = callback.cookies["admin_token"]
        me_resp = client.get("/admin/me", cookies={"admin_token": token})
        assert me_resp.status_code == 200
        user = me_resp.json()
        assert user["role"] == "admin"
        assert user["provider"] == "entra_id"

    def test_admin_profile_requires_auth(self):
        fresh = TestClient(app, raise_server_exceptions=True)
        resp = fresh.get("/admin/me")
        assert resp.status_code == 401

    def test_admin_logout(self):
        resp = client.post("/admin/auth/logout")
        assert resp.status_code == 200


# ── SCIM 2.0 endpoints ────────────────────────────────────────────────────────

class TestScim:
    def test_list_users_empty(self):
        resp = client.get("/scim/v2/Users", headers=SCIM_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["totalResults"] == 0
        assert data["Resources"] == []

    def test_list_users_requires_auth(self):
        resp = client.get("/scim/v2/Users")
        assert resp.status_code in (401, 403)

    def test_list_users_wrong_token(self):
        resp = client.get("/scim/v2/Users", headers={"Authorization": "Bearer wrong-token"})
        assert resp.status_code == 401

    def _create_user(self, username="test@example.com", role="standard") -> dict:
        payload = {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
            "userName": username,
            "displayName": "Test User",
            "emails": [{"value": username, "primary": True}],
            "roles": [{"value": role, "primary": True}],
            "active": True,
        }
        resp = client.post("/scim/v2/Users", json=payload, headers=SCIM_HEADERS)
        assert resp.status_code == 201
        return resp.json()

    def test_create_user(self):
        user = self._create_user("alice@example.com", "standard")
        assert user["userName"] == "alice@example.com"
        assert user["roles"][0]["value"] == "standard"
        assert "id" in user

    def test_create_admin_user(self):
        user = self._create_user("admin@example.com", "admin")
        assert user["roles"][0]["value"] == "admin"

    def test_create_duplicate_user(self):
        self._create_user("dup@example.com")
        resp = client.post(
            "/scim/v2/Users",
            json={"userName": "dup@example.com"},
            headers=SCIM_HEADERS,
        )
        assert resp.status_code == 409

    def test_create_user_missing_username(self):
        resp = client.post(
            "/scim/v2/Users",
            json={"displayName": "No Username"},
            headers=SCIM_HEADERS,
        )
        assert resp.status_code == 400

    def test_get_user(self):
        created = self._create_user("get@example.com")
        user_id = created["id"]
        resp = client.get(f"/scim/v2/Users/{user_id}", headers=SCIM_HEADERS)
        assert resp.status_code == 200
        assert resp.json()["userName"] == "get@example.com"

    def test_get_nonexistent_user(self):
        resp = client.get("/scim/v2/Users/does-not-exist", headers=SCIM_HEADERS)
        assert resp.status_code == 404

    def test_replace_user(self):
        created = self._create_user("replace@example.com")
        user_id = created["id"]
        resp = client.put(
            f"/scim/v2/Users/{user_id}",
            json={
                "userName": "replace@example.com",
                "displayName": "Updated Name",
                "roles": [{"value": "admin", "primary": True}],
            },
            headers=SCIM_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["displayName"] == "Updated Name"
        assert data["roles"][0]["value"] == "admin"

    def test_patch_user_active_status(self):
        created = self._create_user("patch@example.com")
        user_id = created["id"]
        resp = client.patch(
            f"/scim/v2/Users/{user_id}",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                "Operations": [{"op": "replace", "path": "active", "value": False}],
            },
            headers=SCIM_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["active"] is False

    def test_delete_user(self):
        created = self._create_user("delete@example.com")
        user_id = created["id"]
        del_resp = client.delete(f"/scim/v2/Users/{user_id}", headers=SCIM_HEADERS)
        assert del_resp.status_code == 204
        # Confirm gone
        get_resp = client.get(f"/scim/v2/Users/{user_id}", headers=SCIM_HEADERS)
        assert get_resp.status_code == 404

    def test_delete_nonexistent_user(self):
        resp = client.delete("/scim/v2/Users/does-not-exist", headers=SCIM_HEADERS)
        assert resp.status_code == 404

    def test_list_users_after_creation(self):
        self._create_user("list1@example.com")
        self._create_user("list2@example.com")
        resp = client.get("/scim/v2/Users", headers=SCIM_HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["totalResults"] == 2
        assert len(data["Resources"]) == 2

    def test_filter_users_by_username(self):
        self._create_user("filter@example.com")
        self._create_user("other@example.com")
        resp = client.get(
            '/scim/v2/Users?filter=userName eq "filter@example.com"',
            headers=SCIM_HEADERS,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["totalResults"] == 1
        assert data["Resources"][0]["userName"] == "filter@example.com"

    def test_scim_response_schema(self):
        created = self._create_user("schema@example.com")
        assert "schemas" in created
        assert "urn:ietf:params:scim:schemas:core:2.0:User" in created["schemas"]
        assert "meta" in created
        assert created["meta"]["resourceType"] == "User"
