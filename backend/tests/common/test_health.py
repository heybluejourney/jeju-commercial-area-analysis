from fastapi.testclient import TestClient

from app.main import app


def test_health_responds_without_db():
    with TestClient(app) as client:
        res = client.get('/api/health')
    assert res.status_code == 200
    body = res.json()
    assert body['status'] == 'ok'
    assert body['database'] in ('ok', 'not_configured', 'error')
    assert body['aiServer'] in ('ok', 'error')
