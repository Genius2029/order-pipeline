from app.api.main import app
from app.database import get_session


async def test_health_is_ok(api):
    response = await api.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_when_database_is_up(api):
    response = await api.get("/ready")

    assert response.status_code == 200
    assert response.json()["database"] == "up"


async def test_ready_returns_503_when_database_is_down(api):
    class BrokenSession:
        async def execute(self, *args, **kwargs):
            raise ConnectionError("database is down")

    async def broken_session():
        yield BrokenSession()

    app.dependency_overrides[get_session] = broken_session

    response = await api.get("/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"