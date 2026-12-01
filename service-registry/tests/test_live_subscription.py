"""Real TCP SQLite registry and the shared service lifecycle client, not Docker/PG."""
import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'services'))
from shared.registry_client import RegistryClient


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def launch(tmp_path, port):
    env = os.environ.copy()
    env.pop('REGISTRY_DATABASE_URL', None)
    env.update(REGISTRY_DATABASE_PATH=str(tmp_path/'registry.db'),REGISTRY_API_KEY='test-only-key')
    return subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port),'--log-level','warning'], cwd=ROOT/'service-registry',env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


async def wait_for(fn, timeout=8):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            value=await fn()
            if value: return value
        except httpx.HTTPError:
            pass
        await asyncio.sleep(.1)
    raise AssertionError('condition did not become true')


async def event(client, base, cursor):
    async with client.stream('GET',base+'/v1/events',headers={'Last-Event-ID':str(cursor)},timeout=5) as response:
        response.raise_for_status()
        event_id=None
        async for line in response.aiter_lines():
            if line.startswith('id: '): event_id=int(line[4:])
            if line.startswith('event: '): return event_id,line[7:]
    raise AssertionError('No event received')


def test_real_http_lifecycle_and_reconnect(tmp_path):
    port=free_port(); base=f'http://127.0.0.1:{port}'; proc=launch(tmp_path,port)
    async def scenario():
        async with httpx.AsyncClient(timeout=3) as http:
            await wait_for(lambda: ready(http,base))
            one=RegistryClient('live-traffic','http://127.0.0.1:8181',base,'test-only-key',heartbeat_interval=.25)
            two=RegistryClient('live-traffic','http://127.0.0.1:8182',base,'test-only-key',heartbeat_interval=.25)
            try:
                await one.start(); await one.wait_registered(5)
                first=await event(http,base,0); assert first[1]=='service.registered'
                await two.start(); await two.wait_registered(5)
                second=await event(http,base,first[0]); assert second[1]=='service.registered'
                assert len((await http.get(base+'/v1/services/live-traffic')).json()['instances'])==2
                await two.stop()
                third=await event(http,base,second[0]); assert third[1]=='service.deregistered'
                assert len((await http.get(base+'/v1/services/live-traffic')).json()['instances'])==1
                # Start a new HTTP registry process backed by the same durable SQLite file.
                proc.terminate(); proc.wait(timeout=5)
                replacement=launch(tmp_path,port)
                try:
                    await wait_for(lambda: ready(http,base))
                    assert await event(http,base,second[0])==third
                    assert len((await http.get(base+'/v1/services/live-traffic')).json()['instances'])==1
                    await one.stop()
                    assert (await event(http,base,third[0]))[1]=='service.deregistered'
                finally:
                    replacement.terminate(); replacement.wait(timeout=5)
            finally:
                await two.stop(); await one.stop()
    try: asyncio.run(scenario())
    finally:
        if proc.poll() is None: proc.terminate();proc.wait(timeout=5)


async def ready(http,base):
    return (await http.get(base+'/ready')).status_code==200
