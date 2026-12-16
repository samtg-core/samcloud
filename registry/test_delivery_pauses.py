"""Paused delivery through the existing rail, surface and watch queries."""
import asyncio
import json

import db
import main
import pytest
from test_delivery_context import agent, inbox
from test_registry import client

route = "/api/v1/agents/reader/delivery-pauses"


def setup(client):
    reader = agent(client, 'reader')
    tickets = [client.post('/api/v1/tickets', headers={'X-Session-Id':'session-'+name}, json={'summary': name}).json()['id']
               for name in ('one', 'two')]
    threads = [db.query_one('SELECT thread_id FROM tickets WHERE id=?', (ticket,))['thread_id']
               for ticket in tickets]
    assert len(set(threads))==2, threads
    return reader, threads


def row(tid, recipient='reader'):
    return db.execute("""INSERT INTO notifications(recipient,event_type,actor,payload,thread_id)
                        VALUES(?,?,?,?,?)""",
                      (recipient, 'schedule.fired', 'registry', json.dumps({'body':'work'}), tid))


def hold(client, **kwargs):
    response = client.post(route, json=dict(minutes=60, **kwargs))
    assert response.status_code == 200, response.text
    assert response.json()['drained'] is None
    return response.json()['id']


def ids(rows):
    return [item['id'] for item in rows]


def test_delivery_only_before_limit_and_on_reconnect(client):
    reader, (a,b) = setup(client)
    peer = agent(client,'other')
    other = row(a, 'other')
    ready = row(b)
    pending = row(a)
    key = hold(client, thread_id=a)
    new = row(a)
    assert set(ids(inbox(reader))) == {ready,pending,new}
    for query in (dict(delivery=True),dict(unclaimed=True),dict(undelivered=True),
                  dict(unread=False,undelivered=True),dict(undelivered=True,delivery=True)):
        assert ids(inbox(reader,limit=1,**query)) == [ready]
        assert ids(inbox(peer,**query)) == [other]
    assert ids(reader.get('/api/v1/notifications/watch?timeout=1&settle=0').json()['notifications']) == [ready]
    assert client.get(route).json()['pauses'][0]['unread_undelivered'] == 2
    assert client.delete(route+'/'+key).json()['released']
    assert set(ids(inbox(reader,delivery=True))) == {ready,pending,new}
    assert not client.delete(route+'/'+key).json()['released']


def test_whole_seat_and_thread_overlap(client):
    reader, (a,b) = setup(client)
    x,y,z = row(a),row(b),row(None)
    k = hold(client,thread_id=a)
    seat = hold(client,all_threads=True)
    assert not inbox(reader,delivery=True)
    assert len(inbox(reader)) == 3
    assert client.delete(route+'/'+seat).json()['released']
    assert set(ids(inbox(reader,undelivered=True))) == {y,z}
    assert client.delete(route+'/'+k).json()['released']
    later = hold(client,thread_id=a)
    assert later != k and not client.delete(route+'/'+k).json()['released']
    assert x not in ids(inbox(reader,delivery=True))


def test_expiry_survives_restart_without_synthetic_prompt(client,monkeypatch):
    reader, (a,b) = setup(client)
    old = row(a)
    db.execute("UPDATE notifications SET delivered_to='old' WHERE id=?", (old,))
    key = hold(client,thread_id=a)
    fresh = row(a)
    assert not inbox(reader,undelivered=True)
    db.init_db()
    assert not inbox(reader,undelivered=True)
    db.execute("UPDATE delivery_pauses SET until_s=1 WHERE id=?", (key,))
    assert ids(inbox(reader,undelivered=True)) == [fresh]
    wakes = []
    monkeypatch.setattr(main.event_bus,'emit',lambda *args,**kw: wakes.append((args,kw)))
    main._ring_resumed_deliveries()
    main._ring_resumed_deliveries()
    assert len(wakes)==1 and wakes[0][0][0]=='delivery.resumed'
    assert wakes[0][0][1]==wakes[0][1]['scope']
    assert not wakes[0][0][2]
    assert set(ids(inbox(reader)))=={old,fresh}
    assert not client.get(route).json()['pauses']


def test_previously_fetched_can_receipt(client):
    reader, (a,b) = setup(client)
    accepted = row(a)
    assert ids(inbox(reader,delivery=True)) == [accepted]
    key = hold(client,thread_id=a)
    assert reader.post('/api/v1/notifications/delivered',json=dict(ids=[accepted],conversation_id='already-fetched')).status_code==200
    assert client.delete(route+'/'+key).json()['released']
    assert not inbox(reader,undelivered=True)


def test_explicit_admin_only(client):
    reader,(a,b) = setup(client)
    assert reader.post(route,json=dict(minutes=1,thread_id=a)).status_code==403
    for body in [{},{'minutes':1},{'thread_id':a,'minutes':0},{'all_threads':True,'minutes':1441},
                 {'thread_id':a,'all_threads':True,'minutes':1}]:
        assert client.post(route,json=body).status_code==422
    k=hold(client,thread_id=a)
    assert reader.get(route).status_code==403
    assert reader.delete(route+'/'+k).status_code==403
    assert client.post(route,json=dict(minutes=1,thread_id=a)).status_code==409


def test_bridge_and_surface_share_filter_and_signal(client):
    reader,(a,b) = setup(client)
    for tid in (a,b):
        assert reader.post('/api/v1/wake/threads', json=dict(thread_id=tid,
                          conversation_id='test-bridge',holder='conversation')).status_code==200
    x,y = row(a), row(b)
    key = hold(client,thread_id=a)
    query=dict(for_conversation='test-bridge',undelivered=True,unread=False)
    assert ids(inbox(reader,**query)) == [y]
    db.execute("UPDATE notifications SET read=1 WHERE id=?", (x,))
    assert ids(inbox(reader,**query)) == [y]
    seq = main.event_bus._seq
    assert client.delete(route+'/'+key).json()['released']
    assert set(ids(inbox(reader,**query))) == {x,y}
    assert ids(inbox(reader,**dict(query,unread=True))) == [y]
    signal, = [e for e in main.event_bus.since(seq) if e.type=='delivery.resumed']
    uid = db.query_one("SELECT id FROM users WHERE username='reader'")['id']
    for kind,owner in [('agent','reader'),('device',f'user:{uid}')]:
        auth=main.AuthContext(kind,owner,[])
        assert main._event_for_conversation(auth,signal,'test-bridge')
        assert main._can_see_event(auth,signal)
    other=main.AuthContext('agent','unrelated',[])
    assert not main._event_for_conversation(other,signal,'test-bridge')
    assert not main._can_see_event(other,signal)
    assert not main._can_see_event(main.AuthContext('agent','admin',['*']),signal)
    assert main._can_see_event(main.AuthContext('device',f'user:{uid}',['*']),signal)


def test_pause_during_watch_settle(client,monkeypatch):
    reader,(a,b)=setup(client)
    x,y=row(a),row(b)
    original=asyncio.sleep
    async def trigger(delay):
        if not db.query_one("SELECT * FROM delivery_pauses"):
            hold(client,thread_id=a)
        await original(delay)
    with monkeypatch.context() as ctx:
        ctx.setattr(main.asyncio,'sleep',trigger)
        result=asyncio.run(main._watch_loop(2,None,None,0.1,None,True,'reader',None))
    assert ids(result['notifications'])==[y]
    assert x in ids(inbox(reader))


def test_retry_after_failed_broadcast(client,monkeypatch):
    reader,(a,b) = setup(client)
    key = hold(client,thread_id=a)
    msg=row(a)
    db.execute('UPDATE delivery_pauses SET until_s=1 WHERE id=?',(key,))
    def fail(*args, **kwargs):
        raise RuntimeError('unavailable')
    with monkeypatch.context() as ctx:
        ctx.setattr(main.event_bus,'emit',fail)
        with pytest.raises(RuntimeError):
            main._ring_resumed_deliveries()
    assert ids(inbox(reader,delivery=True))==[msg]
    assert client.get(route).json()['pauses'][0]['state']=='resume_pending'
    main._ring_resumed_deliveries()
    assert client.get(route).json()['pauses']==[]


def test_old_row_and_pending_hint_stay_quiet(client):
    reader,(a,b)=setup(client)
    ticket=db.query_one('SELECT id FROM tickets WHERE thread_id=?',(a,))['id']
    old=row(a)
    db.execute('UPDATE notifications SET thread_id=NULL,ticket_id=? WHERE id=?',(ticket,old))
    normal=row(a)
    other=row(b)
    key=hold(client,thread_id=a)
    assert client.get(route).json()['pauses'][0]['unread_undelivered'] == 2
    visible,=inbox(reader,delivery=True)
    assert visible['id']==other
    assert visible['pending_inbox']['count']==0
    assert set(ids(inbox(reader)))=={old,normal,other}
    client.delete(route+'/'+key)
    assert set(ids(inbox(reader,delivery=True)))=={old,normal,other}


def test_operator_stays_reachable_during_whole_seat_pause(client):
    reader, (a, _) = setup(client)
    peer = agent(client, 'peer')
    own = route.replace('/reader/', '/admin/')
    for scope in (dict(thread_id=a), dict(all_threads=True)):
        assert client.post(own, json=dict(minutes=30, **scope)).status_code == 409
    assert client.get(own).json()['pauses'] == []
    key = hold(client, all_threads=True)
    pending, operator, other = row(a), row(a, 'admin'), row(a, 'peer')
    assert pending in ids(inbox(reader))
    assert not inbox(reader, delivery=True)
    for seat, expected in ((client, operator), (peer, other)):
        assert expected in ids(inbox(seat))
        assert expected in ids(inbox(seat, delivery=True))
    assert peer.delete(route+'/'+key).status_code == 403
    assert client.get(route).json()['pauses'][0]['id'] == key
    assert client.delete(route+'/'+key).json()['released']
    assert ids(inbox(reader, delivery=True)) == [pending]


def test_resume_on_serving_loop(client, monkeypatch):
    reader,(a,b) = setup(client)
    key = hold(client,thread_id=a)
    signals=[]
    emit=main.event_bus.emit
    def observe(kind,*args,**kwargs):
        if kind=='delivery.resumed':
            signals.append(asyncio.get_running_loop())
        return emit(kind,*args,**kwargs)
    monkeypatch.setattr(main.event_bus,'emit',observe)
    assert client.delete(route+'/'+key).json()['released']
    assert len(signals)==1 and signals[0].is_running()


def test_page_progress_only(client,monkeypatch):
    reader,(a,b)=setup(client)
    key=hold(client,thread_id=a)
    batch=[row(a) for _ in range(101)]
    assert client.delete(route+'/'+key).json()['released']
    wakes=[]
    monkeypatch.setattr(main.event_bus,'emit',lambda *args,**kwargs:wakes.append(args[0]))
    main._ring_resumed_deliveries()
    assert not wakes
    # An unrelated new arrival does not conceal progress on the held set.
    row(b)
    db.execute("UPDATE notifications SET delivered_to='saved' WHERE id=?", (batch[-1],))
    main._ring_resumed_deliveries()
    main._ring_resumed_deliveries()
    assert wakes==['delivery.resumed']
    db.execute("UPDATE notifications SET read=1 WHERE thread_id=?", (a,))
    main._ring_resumed_deliveries()
    assert wakes==['delivery.resumed']
    assert not db.query("SELECT * FROM delivery_catchups")


def test_retry_signal_after_failure(client,monkeypatch):
    reader,(a,b)=setup(client)
    key=hold(client,thread_id=a)
    for _ in range(51):
        n=row(a)
    assert client.delete(route+'/'+key).json()['released']
    db.execute("UPDATE notifications SET read=1 WHERE id=?", (n,))
    def fail(*a,**kw):
        raise RuntimeError('offline')
    with monkeypatch.context() as ctx:
        ctx.setattr(main.event_bus,'emit',fail)
        with pytest.raises(RuntimeError):
            main._ring_resumed_deliveries()
    assert db.query_one("SELECT remaining FROM delivery_catchups")['remaining']==51
    main._ring_resumed_deliveries()
    assert db.query_one("SELECT remaining FROM delivery_catchups")['remaining']==50


def test_skips_legacy_and_unreleased(client):
    reader,(a,b)=setup(client)
    one=hold(client,thread_id=a)
    two=hold(client,thread_id=b)
    for _ in range(51):
        row(a)
        row(b)
        n=row(a)
        db.execute("update notifications set event_type='doc.published' where id=?",(n,))
    assert client.delete(route+'/'+one).json()['released']
    def counts():
        return [r['remaining'] for r in db.query('select remaining from delivery_catchups')]
    assert counts()==[51]
    db.execute("update notifications set delivered_to='done' where thread_id=? and event_type='schedule.fired'",(a,))
    main._advance_delivery_catchups()
    assert counts()==[]
    assert client.delete(route+'/'+two).json()['released']
    assert counts()==[51]
    db.execute("update notifications set delivered_to='done' where thread_id=?",(b,))
    main._advance_delivery_catchups()
    assert counts()==[]

def test_new_hold_during_progress(client):
    reader,(a,b)=setup(client)
    key=hold(client,thread_id=a)
    for _ in range(51):row(a)
    assert client.delete(route+'/'+key).json()['released']
    assert db.query_one('select remaining from delivery_catchups')['remaining']==51
    again=hold(client,thread_id=a)
    main._advance_delivery_catchups()
    assert not db.query('select * from delivery_catchups')
    assert client.delete(route+'/'+again).json()['released']
    assert db.query_one('select remaining from delivery_catchups')['remaining']==51
