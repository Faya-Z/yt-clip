"""Durable model receipts and usage accounting shared by CLI and studio.

One writer per locked job. Persist intent before dispatch, then the answer before
the completed attempt. Never send new work while an unprocessed receipt exists.
"""
import hashlib
import json
from pathlib import Path
import time

import cloud_editor as cloud


class Pause(Exception):
    pass


class EditorialRejected(ValueError):
    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


# Only fixed validation messages enter logs. Never expose arbitrary response text.
EDITORIAL_ERRORS=frozenset({
    'wrong response identity','invalid decision','invalid block decision','invalid event',
    'event outside reviewed scope','missing event rationale','invalid priority','missing evidence',
    'invalid evidence reference','evidence outside block','evidence unrelated in time',
    'incomplete response; missing blocks are not reviewed','batch scope mismatch','evidence identity mismatch',
    'Edit response identity mismatch','Missing decisions','Invalid edit decision','Invalid edit bounds',
    'Missing editorial anchor','Invalid frame references','Caption pool mismatch','Incomplete edit decisions',
    'Model did not return valid JSON; no output committed. No retry.','Invalid JSON. No retry or saved decision.','Saved identity differs','Invalid ranking JSON','Incomplete or invalid candidate ranking','Edit outside candidate interval','invalid caption review identity','event anchor required','brainstorm 20–30 options','invalid caption text','select exactly five options','invalid selected index','editorial reason required','duplicate selected captions','do not imply user approval','Invalid adaptive screening JSON','Invalid adaptive screening decisions','Invalid adaptive candidate bounds','Incomplete adaptive screening decisions','Saved adaptive screening differs','Invalid initial assessment JSON','Saved initial assessment differs','Invalid grouped editorial JSON','Invalid grouped editorial envelope','Invalid grouped editorial section','Invalid grouped editorial section identity','Incomplete grouped editorial response','Saved grouped editorial response differs','Copied benchmark headline'
})
def editorial_error(exc):
    if isinstance(exc,json.JSONDecodeError):return 'Invalid JSON'
    return str(exc) if str(exc) in EDITORIAL_ERRORS else type(exc).__name__



FIELDS = ('input_tokens', 'output_tokens', 'total_tokens')
STAGES = ('discovery', 'planning', 'editing', 'captions', 'other', 'previous')


def valid_int(v, a, b):
    return type(v) is int and a <= v <= b


def fingerprint(obj):
    # Stable across releases, including whitespace and Unicode escaping.
    encoded = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _usage(obj):
    if not isinstance(obj, dict):
        return {}
    return {k: v for k, v in obj.items() if k in FIELDS and type(v) is int and v >= 0}


def tokens(row):
    usage = _usage(row.get('usage'))
    return usage.get('total_tokens', usage.get('input_tokens', 0) + usage.get('output_tokens', 0))


def summarized_usage(rows):
    """Same counters for live polling, old jobs, summaries and the pause limit."""
    stages = {}
    totals = dict.fromkeys(FIELDS, 0)
    count = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        usage = _usage(row.get('usage'))
        if not usage:
            continue
        count += 1
        stage = row.get('stage', 'previous')
        if stage not in STAGES:
            stage = 'other'
        stages[stage] = stages.get(stage, 0) + tokens(row)
        totals['total_tokens'] += tokens(row)
        for field in FIELDS[:2]:
            totals[field] += usage.get(field, 0)
    return dict(reported_by_stage=stages, reported_tokens=totals, usage_records=count)


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > cloud.MAX_RESPONSE * 4:
        raise ValueError('Invalid request journal file')
    value = json.loads(path.read_text('utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('Invalid request journal record')
    return value


class RequestBudget:
    """Recover only exact receipts. Requests left and reported usage are independent."""
    tokens = staticmethod(tokens)

    def __init__(self, root, limit, total_limit, request=None, stop_path=None, token_limit=0):
        if not valid_int(token_limit, 0, 10000000):
            raise ValueError('Invalid token pause')
        if not valid_int(limit, 1, 100) or not valid_int(total_limit, 1, 500):
            raise ValueError('Invalid request cap')
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.limit = limit
        self.total_limit = total_limit
        self.token_limit = token_limit
        self.stop_path = Path(stop_path) if stop_path else None
        self.request = request or cloud.respond
        self.used = self.discovery_repairs = 0
        self.stage = 'other'
        self.entries = []
        for path in sorted(self.root.glob('*.json')):
            row = _read(path)
            i = len(self.entries) + 1
            if (path.name != f'{i:06}.json' or row.get('attempt') != i or
                    row.get('status') not in ('submitted', 'received', 'failed', 'interrupted')):
                raise ValueError('Invalid request journal')
            self.entries.append(row)
        for path in sorted((self.root / 'pending').glob('*.json')):
            self._recover(path)

    def _save(self, row):
        cloud.atomic_json(self.root / f"{row['attempt']:06}.json", row)

    def _recover(self, path):
        receipt = _read(path)
        if 'attempt' not in receipt:
            return  # Older receipts are matched during commit.
        i = receipt['attempt']
        raw = receipt.get('raw')
        checksum = receipt.get('response_sha256')
        key = receipt.get('request_sha256')
        usage = receipt.get('usage', {})
        if (not valid_int(i, 1, len(self.entries)) or not isinstance(raw, str) or
                not isinstance(key, str) or path.name != key + '.json' or
                hashlib.sha256(raw.encode()).hexdigest() != checksum or _usage(usage) != usage):
            raise ValueError('Pending response identity mismatch')
        row = self.entries[i - 1]
        if (row.get('request_sha256') != key or row['status'] not in ('submitted', 'received')
                or row.get('response_sha256', checksum) != checksum):
            raise ValueError('Pending response identity mismatch')
        if row['status'] == 'submitted':
            row.update(status='received', response_sha256=checksum, usage=usage)
            self._save(row)
        if row.get('editorial_committed') is True:
            cloud.retry_file_lock(path.unlink, missing_ok=True)

    @property
    def paused(self):
        return bool(self.stop_path and self.stop_path.exists())

    @property
    def remaining(self):
        if self.paused or self.at_threshold:
            return 0
        return max(0, min(self.limit - self.used, self.total_limit - len(self.entries)))

    def _pending(self):
        return any((self.root / 'pending').glob('*.json'))

    @property
    def recoverable(self):
        return not self.paused and self._pending()

    @property
    def run_tokens(self):
        return sum(tokens(row) for row in self.entries[len(self.entries) - self.used:])

    @property
    def at_threshold(self):
        return bool(self.token_limit and self.run_tokens >= self.token_limit)

    def summary(self):
        return dict(**summarized_usage(self.entries), run_reported_tokens=self.run_tokens,
                    run_token_pause=self.token_limit, run_attempts=self.used,
                    job_attempts=len(self.entries), remaining_this_run=self.remaining,
                    job_attempt_cap=self.total_limit)

    @staticmethod
    def _key(model, content, instructions):
        return fingerprint(dict(model=model, content=content, instructions=instructions))

    def __call__(self, session, model, content, instructions, *, receipt=None):
        key = self._key(model, content, instructions)
        if receipt is not None and receipt != self.root / 'pending' / (key + '.json'):
            raise ValueError('Pending response identity mismatch')
        return self._dispatch(session, model, content, instructions, key, receipt)

    def _dispatch(self, session, model, content, instructions, key, receipt):
        if not self.remaining:
            raise Pause('Request cap reached.')
        if self._pending():
            raise Pause('A saved response belongs to a different step. No new cloud request sent.')
        i = len(self.entries) + 1
        if (self.root / f'{i:06}.json').exists():
            raise ValueError('Attempt exists')
        row = dict(attempt=i, stage=self.stage, model=model, request_sha256=key,
                   images=sum(c['type'] == 'input_image' for c in content),
                   created=int(time.time()), status='submitted')
        self._save(row)
        self.entries.append(row)
        self.used += 1

        def usage(data):
            row['usage'] = _usage(data)

        try:
            raw = self.request(session, model, content, instructions, usage_observer=usage)
        except BaseException as exc:
            row.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed',
                       error_category=type(exc).__name__)
            self._save(row)
            raise
        checksum = hashlib.sha256(raw.encode()).hexdigest()
        if receipt is not None:
            cloud.atomic_json(receipt, dict(attempt=i, request_sha256=key, response_sha256=checksum,
                                            usage=row.get('usage', {}), raw=raw))
        row.update(status='received', response_sha256=checksum)
        self._save(row)
        if row.get('usage'):
            print(f'{self.stage} · {tokens(row):,} reported tokens · {self.run_tokens:,} this run', flush=True)
        else:
            print('Usage unavailable for this request. Token pause counts reported usage only.', flush=True)
        return raw

    def has_pending(self, model, content, instructions):
        # Never hash megabytes of images for every historical prompt when there is no receipt.
        if not self._pending():
            return False
        key = self._key(model, content, instructions)
        return (self.root / 'pending' / (key + '.json')).is_file()

    def editorial(self, session, model, content, instructions, commit):
        if self.paused:
            raise Pause('Pause requested.')
        key = self._key(model, content, instructions)
        path = self.root / 'pending' / (key + '.json')
        if path.exists():
            record = _read(path)
            raw = record['raw']
            checksum = hashlib.sha256(raw.encode()).hexdigest()
            # Prefer the exact attempt if two provider responses happen to be identical.
            row = next((r for r in reversed(self.entries)
                        if r.get('request_sha256') == key and r['status'] == 'received'
                        and r.get('response_sha256') == checksum
                        and r['attempt'] == record.get('attempt', r['attempt'])), None)
            if row is None or record.get('request_sha256') != key:
                raise ValueError('Pending response identity mismatch')
            print('Recovered a previously received response; no new cloud request.', flush=True)
        else:
            raw = self._dispatch(session, model, content, instructions, key, path)
            row = self.entries[-1]
        try:
            commit(raw)
        except (ValueError, cloud.CloudError, KeyError, TypeError) as exc:
            detail = editorial_error(exc)
            rejected = dict(attempt=row['attempt'], request_sha256=key,
                            response_sha256=row['response_sha256'], reason=detail, raw=raw)
            cloud.atomic_json(self.root / 'rejected' / f"{row['attempt']:06}.json", rejected)
            cloud.retry_file_lock(path.unlink, missing_ok=True)
            raise EditorialRejected('Editorial response rejected: ' + detail +
                                    '. Saved in requests/rejected.', reason=detail) from None
        row['editorial_committed'] = True
        self._save(row)
        cloud.retry_file_lock(path.unlink, missing_ok=True)
