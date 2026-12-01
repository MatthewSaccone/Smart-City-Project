"""Exercise the actual CSV pipeline and API, without inventing a forecast."""
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app

def test_demo_history_is_labelled_and_predictions_remain_gated(monkeypatch, auth_headers):
    fixtures=Path(__file__).parent/"fixtures"
    monkeypatch.setenv("S2_HISTORY_CSV",str(fixtures/"EXAMPLE_ONLY_historical_traffic.csv"))
    monkeypatch.setenv("S2_HISTORY_METADATA",str(fixtures/"EXAMPLE_ONLY_history_metadata.json"))
    monkeypatch.setenv("S2_DEMO_DATA","1")
    from datetime import datetime, timezone, timedelta
    with TestClient(app) as c:
        assert c.get("/ready").status_code==200
        r=c.get("/v1/traffic/history/patterns",params={
            "latitude":43.0096,"longitude":-81.2737,"radius_m":500,"timezone":"America/Toronto",
            "start_at":"2026-11-01T00:00:00Z","end_at":"2026-11-11T00:00:00Z","limit":100,
        },headers=auth_headers)
        assert r.status_code==200
        assert r.headers["X-Data-Mode"]=="synthetic-demo"
        assert any(item["observation_count"]>0 for item in r.json()["items"])
        pred=c.post("/v1/traffic/predictions",json={"location":{"latitude":43.0096,"longitude":-81.2737},
            "forecast_time":(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()},headers=auth_headers)
        assert pred.status_code==503
