"""The bridge's file protocol on a temp dir: items, manifest, command ledger, heartbeat, maintenance.

brctl (the iCloud download helper) is made unavailable, so the tests run on any OS and never touch iCloud.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mira_bridge  # noqa: E402
from mira_bridge import Bridge  # noqa: E402


@pytest.fixture(autouse=True)
def no_brctl(monkeypatch):
    """Every subprocess call (brctl) behaves as on a machine without it."""
    calls = []

    def missing(cmd, *a, **k):
        calls.append(cmd)
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(mira_bridge.subprocess, 'run', missing)
    return calls


@pytest.fixture
def bridge(tmp_path):
    return Bridge(tmp_path / 'root', user_id='alice')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def manifest(b):
    return read(b.manifest_file)


def write_command(b, cmd_id, stamp='20260326_120000', **fields):
    path = b.commands_dir / f'cmd_{stamp}_{cmd_id}.json'
    path.write_text(json.dumps({'id': cmd_id, 'type': 'new_request', 'sender': 'iphone', **fields}))
    return path


def no_tmp_files(root):
    return not list(Path(root).rglob('*.tmp'))


# --- layout -------------------------------------------------------------------------
def test_layout_is_created_per_user(tmp_path):
    a, b = Bridge(tmp_path, 'alice'), Bridge(tmp_path, 'bob')
    for user in (a, b):
        assert user.items_dir.is_dir() and user.commands_dir.is_dir() and user.archive_dir.is_dir()
    assert a.items_dir == tmp_path / 'users' / 'alice' / 'items'
    assert sorted(x.user_id for x in Bridge.for_all_users(tmp_path)) == ['alice', 'bob']
    assert [x.user_id for x in Bridge.for_all_users(tmp_path / 'empty')] == ['default']


def test_user_config_defaults_and_override(tmp_path):
    b = Bridge(tmp_path, 'alice')
    assert b.agent_name == 'Agent'
    (b.user_dir / 'config.json').write_text(json.dumps({'agent_name': 'Helper'}))
    assert Bridge(tmp_path, 'alice').agent_name == 'Helper'
    (b.user_dir / 'config.json').write_text('{not json')
    assert Bridge(tmp_path, 'alice').agent_name == 'Agent'


# --- items ----------------------------------------------------------------------------
def test_create_item_writes_file_and_manifest(bridge):
    item = bridge.create_item('req_1', 'request', 'Title', 'Please do it', sender='iphone', tags=['t'])
    on_disk = read(bridge.items_dir / 'req_1.json')
    assert on_disk == item
    assert item['status'] == 'queued' and item['messages'][0]['sender'] == 'user'
    assert item['created_at'].endswith('Z') and len(item['created_at']) == len('2026-03-26T12:00:00.000Z')
    m = manifest(bridge)
    assert m['generation'] == 1
    assert m['items'] == [{'id': 'req_1', 'type': 'request', 'status': 'queued', 'updated_at': item['updated_at']}]
    assert no_tmp_files(bridge.bridge_dir)


def test_feed_and_discussion_start_in_their_states(bridge):
    assert bridge.create_feed('feed_1', 'Briefing', 'text', pinned=True)['status'] == 'done'
    assert read(bridge.items_dir / 'feed_1.json')['pinned'] is True
    assert bridge.create_discussion('disc_1', 'Chat', 'hello')['status'] == 'needs-input'
    assert bridge.create_discussion('disc_2', 'Chat', 'hi', sender='user')['status'] == 'queued'
    assert {e['id']: e['status'] for e in manifest(bridge)['items']} == {
        'feed_1': 'done', 'disc_1': 'needs-input', 'disc_2': 'queued'}


def test_append_dedups_and_user_reply_reopens(bridge):
    bridge.create_item('req_1', 'request', 'T', 'first')
    bridge.update_status('req_1', 'done', agent_message='finished')
    gen = manifest(bridge)['generation']
    item = bridge.append_message('req_1', 'user', 'one more thing')
    assert item['status'] == 'queued' and item['messages'][-1]['content'] == 'one more thing'
    again = bridge.append_message('req_1', 'user', 'one more thing')
    assert len(again['messages']) == len(item['messages'])                 # identical repeat is dropped
    assert manifest(bridge)['generation'] == gen + 1
    assert bridge.append_message('missing', 'user', 'x') is None


def test_status_card_is_replaced_and_cleared_on_terminal_state(bridge):
    bridge.create_item('req_1', 'request', 'T', 'go')
    bridge.emit_status_card('req_1', 'working 1m')
    bridge.emit_status_card('req_1', 'working 2m')
    msgs = read(bridge.items_dir / 'req_1.json')['messages']
    cards = [m for m in msgs if m['kind'] == 'status_card']
    assert len(cards) == 1 and json.loads(cards[0]['content'])['text'] == 'working 2m'
    bridge.update_status('req_1', 'failed', error={'code': 'timeout', 'message': 'took too long', 'retryable': True})
    item = read(bridge.items_dir / 'req_1.json')
    assert not [m for m in item['messages'] if m['kind'] == 'status_card']
    assert item['error']['code'] == 'timeout' and item['error']['retryable'] is True
    assert item['messages'][-1]['kind'] == 'error' and item['messages'][-1]['content'] == 'took too long'


def test_tags_pin_share_and_result_path(bridge):
    bridge.create_item('req_1', 'request', 'T', 'go')
    bridge.set_tags('req_1', ['a', 'b'])
    bridge.set_pinned('req_1', True)
    bridge.update_status('req_1', 'done', result_path='out/report.md')
    item = read(bridge.items_dir / 'req_1.json')
    assert item['tags'] == ['a', 'b'] and item['pinned'] and item['result_path'] == 'out/report.md'
    bridge.share_item('req_1')
    shared = read(bridge.bridge_dir / 'shared' / 'items' / 'req_1.json')
    assert shared['shared_by'] == 'alice'


def test_manifest_is_rebuilt_when_unreadable(bridge):
    bridge.create_item('req_1', 'request', 'T', 'a')
    bridge.create_item('req_2', 'request', 'T', 'b')
    bridge.manifest_file.write_text('{broken')
    bridge.set_tags('req_1', ['x'])
    m = manifest(bridge)
    assert sorted(e['id'] for e in m['items']) == ['req_1', 'req_2'] and m['generation'] == 1


# --- heartbeat ---------------------------------------------------------------------
def test_heartbeat(bridge):
    bridge.heartbeat(busy=True, active_count=2, agent_status={'phase': 'explore'})
    hb = read(bridge.heartbeat_file)
    assert hb['status'] == 'online' and hb['busy'] is True and hb['active_count'] == 2
    assert hb['agent_status'] == {'phase': 'explore'}
    age = datetime.now(timezone.utc) - datetime.fromisoformat(hb['timestamp'].replace('Z', '+00:00'))
    assert age < timedelta(seconds=180)


# --- commands and the ledger -----------------------------------------------------------
def test_poll_reads_records_and_deletes(bridge, no_brctl):
    p1 = write_command(bridge, 'c1', title='one')
    p2 = write_command(bridge, 'c2', stamp='20260326_120001', title='two')
    cmds = bridge.poll_commands()
    assert [c['id'] for c in cmds] == ['c1', 'c2']
    assert not p1.exists() and not p2.exists()
    ledger = read(bridge.ledger_file)
    assert set(ledger['processed']) == {'c1', 'c2'} and 'updated_at' in ledger
    assert no_brctl and no_brctl[0][:2] == ['brctl', 'download']             # tried, and survived its absence
    assert bridge.poll_commands() == []


def test_command_already_in_ledger_is_dropped_unread(bridge, monkeypatch):
    write_command(bridge, 'c1')
    assert [c['id'] for c in bridge.poll_commands()] == ['c1']
    again = write_command(bridge, 'c1')        # e.g. a delete that never synced, or a re-upload
    reads = []
    monkeypatch.setattr(bridge, '_try_read_command', lambda p: reads.append(p))
    assert bridge.poll_commands() == [] and reads == [] and not again.exists()


def test_ledger_is_written_before_files_are_deleted(bridge, monkeypatch):
    path = write_command(bridge, 'c1')
    seen = {}
    real_unlink = Path.unlink

    def unlink(self, *a, **k):
        if self == path:
            seen['ledger_at_delete'] = read(bridge.ledger_file)['processed']
            raise PermissionError('sync daemon holds the file')
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, 'unlink', unlink)
    assert [c['id'] for c in bridge.poll_commands()] == ['c1']
    assert 'c1' in seen['ledger_at_delete']
    monkeypatch.setattr(Path, 'unlink', real_unlink)
    assert path.exists() and bridge.poll_commands() == [] and not path.exists()   # cleaned up, not re-delivered


def test_unreadable_command_is_kept_for_the_next_cycle(bridge, monkeypatch):
    monkeypatch.setattr(mira_bridge.time, 'sleep', lambda s: None)
    path = bridge.commands_dir / 'cmd_20260326_120000_c9.json'
    path.write_text('{"id": "c9", "type": "new_req')                       # half-synced
    assert bridge.poll_commands() == []
    assert path.exists() and not bridge.ledger_file.exists()               # not recorded, not deleted
    path.write_text('{"id": "c9", "type": "new_request"}')
    assert [c['id'] for c in bridge.poll_commands()] == ['c9']


def test_requeued_commands_come_first_next_cycle(bridge):
    bridge.requeue_command({'id': 'old', 'item_id': 'req_1'})
    bridge.requeue_command({'id': 'old-again', 'item_id': 'req_1'})        # same item: not queued twice
    write_command(bridge, 'c2')
    assert [c['id'] for c in bridge.poll_commands()] == ['old', 'c2']
    assert not (bridge.user_dir / '.pending_commands.json').exists()


def test_ledger_prunes_entries_older_than_a_week(bridge):
    old = (datetime.now(timezone.utc) - timedelta(days=8)).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    bridge._save_ledger({'processed': {'ancient': old, 'odd': 'not a date'}})
    write_command(bridge, 'c1')
    bridge.poll_commands()
    assert set(read(bridge.ledger_file)['processed']) == {'odd', 'c1'}


def test_temp_copies_are_cleaned_up(bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path / 'tmpdir'))
    (tmp_path / 'tmpdir').mkdir()
    write_command(bridge, 'c1')
    bridge.commands_dir.joinpath('cmd_20260326_120000_c2.json').write_text('{bad')
    monkeypatch.setattr(mira_bridge.time, 'sleep', lambda s: None)
    bridge.poll_commands()
    assert list((tmp_path / 'tmpdir').iterdir()) == []


# --- todos -------------------------------------------------------------------------------
def test_todos(bridge):
    low = bridge.add_todo('later', priority='low')
    high = bridge.add_todo('now', priority='high')
    assert bridge.get_next_todo()['id'] == high['id']
    bridge.add_followup(high['id'], 'started')
    bridge.update_todo(high['id'], status='done')
    assert bridge.get_next_todo()['id'] == low['id']
    assert bridge.load_todos()[1]['followups'][0]['content'] == 'started'
    bridge.remove_todo(low['id'])
    assert [t['id'] for t in bridge.load_todos()] == [high['id']]
    assert bridge.update_todo('missing', status='done') is None


# --- maintenance -------------------------------------------------------------------------
def age_item(b, item_id, **delta):
    path = b.items_dir / f'{item_id}.json'
    item = read(path)
    item['updated_at'] = (datetime.now(timezone.utc) - timedelta(**delta)).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    path.write_text(json.dumps(item))


def test_archive_rules(bridge):
    for i in ('done_old', 'done_new', 'queued_old', 'working_8d', 'working_15d', 'pinned_old', 'ask_answered'):
        bridge.create_item(i, 'request', 'T', 'x')
    bridge.update_status('done_old', 'done'); age_item(bridge, 'done_old', days=8)
    bridge.update_status('done_new', 'done'); age_item(bridge, 'done_new', days=1)
    age_item(bridge, 'queued_old', days=8)
    bridge.update_status('working_8d', 'working'); age_item(bridge, 'working_8d', days=8)
    bridge.update_status('working_15d', 'working'); age_item(bridge, 'working_15d', days=15)
    bridge.update_status('pinned_old', 'done'); bridge.set_pinned('pinned_old', True); age_item(bridge, 'pinned_old', days=30)
    bridge.create_discussion('ask_old', 'Q', 'question?'); age_item(bridge, 'ask_old', hours=13)
    bridge.update_status('ask_answered', 'needs-input'); age_item(bridge, 'ask_answered', hours=13)  # has a user message
    corrupt = bridge.items_dir / 'corrupt.json'
    corrupt.write_text('{oops')
    old = time.time() - 13 * 3600
    os.utime(corrupt, (old, old))

    bridge.archive_done_items(days=7)
    archived = {p.stem for p in bridge.archive_dir.glob('*.json')}
    assert archived == {'done_old', 'queued_old', 'working_15d', 'ask_old'}
    assert all(read(bridge.archive_dir / f'{i}.json')['status'] == 'archived' for i in archived)
    assert not corrupt.exists()
    remaining = {e['id'] for e in manifest(bridge)['items']}
    assert remaining == {'done_new', 'working_8d', 'pinned_old', 'ask_answered'}
