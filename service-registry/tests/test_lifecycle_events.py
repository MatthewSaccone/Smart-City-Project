from datetime import datetime, timedelta, timezone
from app.repository import RegistryRepository
from app.main import create_app
from fastapi.testclient import TestClient


def payload(instance='worker-a'):
    return {'service_id':'live-traffic','instance_id':instance,'endpoint':'http://localhost:8181','version':'1.0','metadata':{'name':'Traffic','description':'Congestion'}}


def test_durable_events_and_resume(tmp_path):
    db = str(tmp_path/'shared.db')
    first, second = RegistryRepository(db), RegistryRepository(db)
    now = datetime.now(timezone.utc)
    first.register(payload(), now)
    event = second.events_after(0)[0]
    assert event['event_type'] == 'service.registered'
    second.register(payload(), now + timedelta(seconds=1))
    second.heartbeat('worker-a', now+timedelta(seconds=2))
    assert first.events_after(event['id']) == []
    assert second.expire(now+timedelta(seconds=17)) == 1
    first.register(payload(), now+timedelta(seconds=18))
    second.deregister('worker-a')
    reopened = RegistryRepository(db)
    assert [e['event_type'] for e in reopened.events_after(event['id'])] == ['service.expired','service.registered','service.deregistered']


def test_search_catalogue_and_endpoint_validation(tmp_path):
    repo = RegistryRepository(str(tmp_path/'registry.db'))
    with TestClient(create_app(repo,api_key='test-key')) as client:
        headers={'X-Registry-API-Key':'test-key'}
        assert client.post('/v1/instances/register',json=payload(),headers=headers).status_code == 201
        assert client.get('/v1/services?q=congestion').json()['services'][0]['url'] == '/services/live-traffic'
        assert client.get('/v1/services?q=weather').json()['services'] == []
        assert client.get('/v1/services/live-traffic').json()['name'] == 'Traffic'
        invalid=payload('worker-b') | {'endpoint':'http://user:password@localhost:8181'}
        assert client.post('/v1/instances/register',json=invalid,headers=headers).status_code == 422
        assert client.get('/v1/events?after=-1').status_code == 400
