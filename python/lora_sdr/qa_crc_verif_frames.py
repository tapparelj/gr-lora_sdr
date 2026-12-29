#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""crc_verif has to give out every frame, however the frames are spread over its calls."""

import os
import random

import numpy as np
import pmt
from gnuradio import blocks, gr, gr_unittest

try:
    from gnuradio import lora_sdr
except ImportError:
    import sys
    dirname, filename = os.path.split(os.path.abspath(__file__))
    sys.path.append(os.path.join(dirname, "bindings"))
    from gnuradio import lora_sdr


class _Source(gr.sync_block):
    """Gives out bytes with their tags, at most max_items per call."""

    def __init__(self, data, tags, max_items):
        gr.sync_block.__init__(self, "source", in_sig=None, out_sig=[np.uint8])
        self.data, self.tags, self.max_items = np.frombuffer(data, np.uint8), tags, max_items

    def work(self, input_items, output_items):
        start = self.nitems_written(0)
        n = min(len(output_items[0]), self.max_items, len(self.data) - start)
        if n == 0:
            return -1
        output_items[0][:n] = self.data[start:start + n]
        for offset, info in self.tags:
            if start <= offset < start + n:
                self.add_item_tag(0, offset, pmt.intern("frame_info"), info)
        return n


def _crc(payload):
    """Payload CRC as in a received frame, low byte first (payloads of 2 bytes or more)."""
    crc = 0
    for byte in payload[:-2]:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ (0x1021 if crc & 0x8000 else 0)) & 0xFFFF
    crc ^= payload[-1] | payload[-2] << 8
    return bytes((crc & 0xFF, crc >> 8))


class qa_crc_verif_frames(gr_unittest.TestCase):

    def _check(self, frames, max_items=10000):
        """Send (payload, has_crc, crc_valid) frames in one stream, at most max_items bytes at a time."""
        data, tags = b"", []
        for payload, has_crc, valid in frames:
            info = pmt.dict_add(pmt.make_dict(), pmt.intern("crc"), pmt.from_long(int(has_crc)))
            info = pmt.dict_add(info, pmt.intern("pay_len"), pmt.from_long(len(payload)))
            tags.append((len(data), info))
            data += payload
            if has_crc:
                crc = _crc(payload)
                data += crc if valid else bytes((crc[0] ^ 1, crc[1]))
        source, sink = _Source(data, tags, max_items), blocks.vector_sink_b()
        tb = gr.top_block()
        tb.connect(source, lora_sdr.crc_verif(0, False), sink)
        tb.run()

        out, received = bytes(sink.data()), []
        starts = [tag.offset for tag in sink.tags()] + [len(out)]
        for tag, start, end in zip(sink.tags(), starts, starts[1:]):
            info = pmt.to_python(tag.value)
            received.append((out[start:end], bool(info["crc"]), info.get("crc_valid", True)))
        self.assertEqual(received, frames)

    def test_001_same_length(self):
        """Two frames in one call: the second one isn't held back."""
        self._check([(b"first", True, True), (b"other", True, True)])

    def test_002_different_lengths(self):
        """Each frame in one call is checked with its own length and CRC setting."""
        self._check([(b"a longer payload", True, True), (b"short", True, True), (b"no CRC", False, True),
                     (b"wrong CRC", True, False), (b"gr-lora_sdr", True, True)])

    def test_003_split_frames(self):
        """Calls that hold the end of one frame and the beginning of the next one."""
        rng = random.Random(1)
        frames = []
        for _ in range(100):
            has_crc = rng.random() < 0.8
            frames.append((bytes(rng.randrange(256) for _ in range(rng.randint(2, 255))), has_crc,
                           not has_crc or rng.random() < 0.8))
        for max_items in (1, 7, 100, 1000, 10000):
            with self.subTest(max_items=max_items):
                self._check(frames, max_items)


if __name__ == "__main__":
    gr_unittest.run(qa_crc_verif_frames)
