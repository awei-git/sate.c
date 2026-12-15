"""Durable single-use claims; unknown outcomes never expire into re-execution.

The database directory must be infrastructure-owned and protected. Host executor
must reconcile a retained UNKNOWN/CLAIMED record using external receipts, never
clear it because time passed. This module deliberately offers no reclaim API.

The one terminal state besides COMPLETED is REJECTED_BEFORE_SWITCH: a precheck
that definitely returned a fixed image rejection before any pending marker,
archive or switch. It releases the workload lock but never the execution:
a replay of the same execution and digest gets the stored rejection back.
"""
import json
import sqlite3


class ReconciliationRequired(RuntimeError):
    pass


# Only these definite image rejections from a completed inspect qualify. Crashes,
# timeouts, pull failures and anything after the pending marker stay CLAIMED.
REJECTABLE_BEFORE_SWITCH = frozenset({'ambiguous_image', 'invalid_runtime_image_boundary',
                                      'workload_image_contract_mismatch'})


class RejectedBeforeSwitch(RuntimeError):
    """Raised only from the activate precheck, before any recorded effect."""
    def __init__(self, receipt):
        super().__init__('rejected_before_switch:' + receipt['reason'])
        self.receipt = receipt


class ReceiptStore:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS receipts (execution TEXT PRIMARY KEY, digest TEXT NOT NULL, workload TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS workload_locks (workload TEXT PRIMARY KEY, execution TEXT NOT NULL UNIQUE)')

    def claim(self, release, *, now):
        candidate = release.candidate
        execution, workload = candidate.fields['execution_id'], candidate.fields['workload']
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old = self.db.execute('SELECT digest, state, receipt FROM receipts WHERE execution=?', (execution,)).fetchone()
            if old:
                if old[0] != candidate.digest:
                    raise ReconciliationRequired('execution_digest_conflict')
                if old[1] == 'COMPLETED':
                    self.db.execute('COMMIT')
                    return json.loads(old[2])
                if old[1] != 'REJECTED_BEFORE_SWITCH':
                    raise ReconciliationRequired('previous_outcome_unknown_do_not_retry')
                rejected = json.loads(old[2])
            else:
                if type(now) is not int or now >= release.expires_at:
                    raise ValueError('approval_expired_before_claim')
                self.db.execute('INSERT INTO workload_locks VALUES (?,?)', (workload, execution))
                self.db.execute('INSERT INTO receipts VALUES (?,?,?,?,NULL)', (execution, candidate.digest, workload, 'CLAIMED'))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        if old:
            # Raised after COMMIT: a replay is a read, never a new claim.
            raise RejectedBeforeSwitch(rejected)
        return None

    def checkpoint(self, release, receipt):
        payload = json.dumps(receipt, sort_keys=True, allow_nan=False)
        if len(payload.encode()) > 16384:
            raise ValueError('checkpoint_too_large')
        updated = self.db.execute("UPDATE receipts SET receipt=? WHERE execution=? AND digest=? AND state='CLAIMED'",
            (payload, release.candidate.fields['execution_id'], release.candidate.digest))
        if updated.rowcount != 1:
            raise ReconciliationRequired('no_matching_live_claim')

    def finish(self, release, receipt):
        # Complete only after an executor has reconciled actual resulting state.
        payload = json.dumps(receipt, sort_keys=True, allow_nan=False)
        if len(payload.encode()) > 16384:
            raise ValueError('receipt_too_large')
        execution = release.candidate.fields['execution_id']
        self.db.execute('BEGIN IMMEDIATE')
        try:
            updated = self.db.execute("UPDATE receipts SET state='COMPLETED', receipt=? WHERE execution=? AND digest=? AND state='CLAIMED'", (payload, execution, release.candidate.digest))
            if updated.rowcount != 1:
                raise ReconciliationRequired('no_matching_live_claim')
            self.db.execute('DELETE FROM workload_locks WHERE execution=?', (execution,))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    def reject_before_switch(self, release, receipt):
        # Terminal, not a reclaim: the execution keeps its row and can never run;
        # only the workload lock is released so a NEW execution can be authorized.
        if receipt.get('reason') not in REJECTABLE_BEFORE_SWITCH:
            raise ReconciliationRequired('not_a_definite_precheck_rejection')
        payload = json.dumps(receipt, sort_keys=True, allow_nan=False)
        execution, workload = release.candidate.fields['execution_id'], release.candidate.fields['workload']
        self.db.execute('BEGIN IMMEDIATE')
        try:
            # receipt IS NULL: no checkpoint was ever journaled for this claim.
            updated = self.db.execute("UPDATE receipts SET state='REJECTED_BEFORE_SWITCH', receipt=? WHERE execution=? AND digest=? AND workload=? AND state='CLAIMED' AND receipt IS NULL",
                (payload, execution, release.candidate.digest, workload))
            released = self.db.execute('DELETE FROM workload_locks WHERE workload=? AND execution=?', (workload, execution))
            if updated.rowcount != 1 or released.rowcount != 1:
                raise ReconciliationRequired('no_matching_unjournaled_claim')
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    def close(self):
        self.db.close()
