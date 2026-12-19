"""Group adjacent context once without suppressing low-signal or quiet blocks.

Only used while preparing a new queue. Saved queues, repairs and validators
keep their original identities. Counts below are transport metrics, not tokens.
"""
from dataclasses import asdict, dataclass
import math

import discovery_v69 as discovery


@dataclass(frozen=True)
class Cost:
    requests: int = 0
    text_bytes: int = 0
    frame_appearances: int = 0
    line_appearances: int = 0
    sheets: int = 0
    pixels: int = 0

    def improves(self, baseline):
        if any(value > getattr(baseline, k) for k, value in asdict(self).items()):
            return False
        # A marginal saving is not worth reordering the priority list.
        return (self.requests < baseline.requests
                or self.text_bytes < baseline.text_bytes * .95
                or self.pixels < baseline.pixels * .95)


def measure(manifest, packets):
    """Simulate the actual one/two-batch size guard without decoding any JPEGs."""
    calls = size = frames = lines = sheets = pixels = 0
    i = 0
    while i < len(packets):
        group = packets[i:i + discovery.MAX_GROUP]
        while True:
            blocks = [b for q in group for b in q['blocks']]
            packet = group[0] if len(group) == 1 else discovery.p.v43.packet(manifest, blocks)
            encoded = discovery.packet_text(packet, [b['id'] for b in blocks], True)
            byte_count = len(encoded.encode('utf-8'))
            n = len(packet['frames'])
            if len(group) == 1 or discovery.fits_pair(byte_count, math.ceil(n / 24)):
                break
            group = group[:1]
        calls += 1
        size += byte_count
        frames += n
        lines += sum(len(track['lines']) for track in packet['tracks'].values())
        sheets += math.ceil(n / 24)
        for start in range(0, n, 24):
            count = min(n - start, 24)
            pixels += min(4, count) * math.ceil(count / 4) * 192 * 136
        i += len(group)
    return Cost(calls, size, frames, lines, sheets, pixels)


def neighboring_order(manifest, order):
    # Rank neighborhoods by their best original lead. Keep the original
    # relative priority inside each neighborhood, including its first lead.
    width = 8 * discovery.MAX_GROUP
    position = {b['id']: i for i, b in enumerate(manifest['blocks'])}
    neighborhoods = {}
    for key in order:
        neighborhoods.setdefault(position[key] // width, []).append(key)
    return [key for group in neighborhoods.values() for key in group]


def schedule(manifest, order, batcher):
    original = batcher(manifest, order)
    if len(original) < 3:
        return original, None
    alternate = neighboring_order(manifest, order)
    if alternate == order:
        return original, None
    candidate = batcher(manifest, alternate)
    if len(candidate) > len(original):
        return original, None
    before = measure(manifest, original)
    after = measure(manifest, candidate)
    if not after.improves(before):
        return original, None
    # Verify packet ownership. Do not accept a cheaper queue with missing,
    # altered or duplicate blocks even if all of its packet IDs are valid.
    source = {b['id']: b for b in manifest['blocks']}
    actual = [b for q in candidate for b in q['blocks']]
    if len(actual) != len(source) or {b['id']: b for b in actual} != source:
        raise ValueError('Discovery schedule changed evidence')
    print(f'Discovery scheduling · all {len(source)} blocks retained · '
          f'{before.line_appearances-after.line_appearances} repeated caption lines and '
          f'{before.frame_appearances-after.frame_appearances} repeated frames avoided '
          f'in the planned first pass.', flush=True)
    return candidate, dict(schema=1, method='adjacent_context', original=asdict(before),
                           planned=asdict(after))
