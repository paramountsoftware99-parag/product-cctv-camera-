import os
import shutil
import tempfile

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://stock:stock_dev_pw@localhost:5432/stockai_test")
os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="ss-test-")
os.environ["BOOTSTRAP_SUPER_ADMIN_EMAIL"] = "root@test.local"
os.environ["BOOTSTRAP_SUPER_ADMIN_PASSWORD"] = "RootPass#123"
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402


def _reset_db():
    eng = create_engine(os.environ["DATABASE_URL"])
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    command.upgrade(cfg, "head")


_reset_db()

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.core import ratelimit  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
    shutil.rmtree(os.environ["STORAGE_DIR"], ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_rate_limits():
    ratelimit.reset()
    yield


class Api:
    def __init__(self, client, token):
        self.c, self.h = client, {"Authorization": f"Bearer {token}"}

    def get(self, url, **kw):
        return self.c.get("/api/v1" + url, headers=self.h, **kw)

    def post(self, url, **kw):
        return self.c.post("/api/v1" + url, headers=self.h, **kw)

    def put(self, url, **kw):
        return self.c.put("/api/v1" + url, headers=self.h, **kw)

    def delete(self, url, **kw):
        return self.c.delete("/api/v1" + url, headers=self.h, **kw)


def login(client, who, pw) -> Api:
    r = client.post("/api/v1/auth/login", json={"login": who, "password": pw})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return Api(client, r.json()["access_token"])


@pytest.fixture(scope="session")
def root(client):
    return login(client, "root@test.local", "RootPass#123")


def make_company(root, name, admin_user):
    r = root.post("/platform/tenants", json={
        "name": name, "contact_email": f"{admin_user}@example.com", "timezone": "Asia/Kolkata",
        "subscription": {"max_products": 50, "max_cameras": 5, "max_users": 5},
        "admin_full_name": f"{name} Admin", "admin_email": f"{admin_user}@example.com",
        "admin_username": admin_user, "admin_password": "Company#123"})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture(scope="session")
def company_a(client, root):
    t = make_company(root, "Alpha Tiles", "alpha_admin")
    return t, login(client, "alpha_admin", "Company#123")


@pytest.fixture(scope="session")
def company_b(client, root):
    t = make_company(root, "Beta Traders", "beta_admin")
    return t, login(client, "beta_admin", "Company#123")
