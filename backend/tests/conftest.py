import os
import secrets
from uuid import uuid4

import pytest
from sqlalchemy.engine import make_url

url = make_url(os.environ["DATABASE_URL"])
if (
    os.environ.get("APP_ENV") != "test"
    or url.database != "pantrypal_test"
    or url.host not in (None, "localhost", "127.0.0.1", "db")
    or set(url.query) - {"host", "port"}
    or not str(url.query.get("host", "/")).startswith("/")
):
    raise RuntimeError("Tests require a disposable local pantrypal_test database")
os.environ.update(
    JWT_ACCESS_SECRET=secrets.token_hex(32),
    JWT_REFRESH_SECRET=secrets.token_hex(32),
    APP_BASE_URL="http://localhost:5173",
    ENABLE_EMAIL_INVITES="false",
    ENABLE_SMS_INVITES="false",
)


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app, client=("test-" + uuid4().hex, 1234)) as c:
        yield c


@pytest.fixture
def credentials():
    name = "u" + uuid4().hex[:12]
    return dict(
        username=name,
        password=secrets.token_hex(10),
        email=name + "@example.com",
        full_name="Test User",
    )


@pytest.fixture
def shop(client, credentials):
    data = dict(organization={"name": "Pantry"}, stores=[{"name": "Main"}], admin=credentials)
    assert client.post("/api/auth/register-organization", json=data).status_code == 201
    assert (
        client.post(
            "/api/auth/login", json={k: credentials[k] for k in ("username", "password")}
        ).status_code
        == 200
    )
    return client


@pytest.fixture
def product(shop):
    result = shop.post(
        "/api/products",
        json=dict(
            name="Pear",
            category="Fruit",
            mrp="5.45",
            buying_cost=3,
            quantity_in_stock=10,
            barcode="A001",
        ),
    )
    assert result.status_code == 201, result.text
    return result.json()
