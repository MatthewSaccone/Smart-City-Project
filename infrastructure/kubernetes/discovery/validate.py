"""Offline structural checks; not an API-server dry run."""
from pathlib import Path
import yaml

root=Path(__file__).resolve().parent
objects=list(yaml.safe_load_all((root/'platform.yaml').read_text()))
deploy={o['metadata']['name']:o for o in objects if o['kind']=='Deployment'}
assert len(deploy)==10
assert deploy['registry']['spec']['replicas']==2
for o in objects:
    if o['kind']=='Service':
        selector=o['spec']['selector']; target=deploy[selector['app']]
        assert all(target['spec']['template']['metadata']['labels'][k]==v for k,v in selector.items())
        assert o['spec'].get('type','ClusterIP')=='ClusterIP'
        assert o['spec']['ports'][0]['targetPort']==target['spec']['template']['spec']['containers'][0]['ports'][0]['containerPort']
for name,d in deploy.items():
    pod=d['spec']['template']['spec']; c=pod['containers'][0]
    assert pod['automountServiceAccountToken'] is False
    if name not in ('registry','api-docs','frontend'):
        assert c['readinessProbe']['httpGet']['path']=='/ready'
        assert c['livenessProbe']['httpGet']['path']=='/health'
        assert pod['terminationGracePeriodSeconds']>=30
        assert any(e.get('valueFrom',{}).get('fieldRef',{}).get('fieldPath')=='status.podIP' for e in c['env'])
role=next(o for o in objects if o['kind']=='Role')
assert role['rules'][0]['resourceNames']==['live-traffic']
assert all('*' not in rule['verbs'] for rule in role['rules'])
print(f'PASS: {len(objects)} objects, {len(deploy)} deployments; selectors, ports, probes, pod IP, replica count, RBAC and private services checked.')
