"""Lost admission replies with an isolated registry."""
from test_registry import client  # noqa: F401
from test_lease_groups import hosts  # noqa: F401


def test_recover_original_and_never_regrant(client, hosts):
    url = f'/api/v1/resources/{hosts[0]}/leases'
    body = dict(request_key='unit-1', memory_mb=800, wait=True)
    first = client.post(url, json=body).json()
    assert first['status'] == 'active'
    for mode in (False, True):
        replay = client.post(url, json=dict(body, recover_only=mode)).json()
        assert replay['lease_id'] == first['lease_id']
    assert client.post(url, json=dict(body, memory_mb=100)).status_code == 409
    second = dict(body, request_key='unit-2')
    queued = client.post(url, json=second).json()
    assert queued['status'] == 'queued'
    assert client.post(url, json=second).json()['lease_id'] == queued['lease_id']
    assert client.delete('/api/v1/leases/' + first['lease_id']).is_success
    assert client.post(url, json=second).json()['status'] == 'active'
    assert client.post(url, json=body).json()['status'] == 'released'


def test_abandon_before_delayed_post(client, hosts):
    url = f'/api/v1/resources/{hosts[0]}/leases'
    body = dict(request_key='late', memory_mb=800)
    for mode in (True, False):
        assert client.post(url, json=dict(body, recover_only=mode)).json() == {
            'request_key': 'late', 'status': 'fenced'}
    assert client.post(url, json={'memory_mb': 1000}).json()['status'] == 'active'
