#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Frames so short that they fit in the first interleaver block, with nothing after its 8 symbols."""

import os
import time

import pmt
from gnuradio import blocks, gr, gr_unittest

try:
    from gnuradio import lora_sdr
except ImportError:
    import sys
    dirname, filename = os.path.split(os.path.abspath(__file__))
    sys.path.append(os.path.join(dirname, "bindings"))
    from gnuradio import lora_sdr

BW = 125000


class _Burst(gr.basic_block):
    """Publishes the payloads when the flowgraph starts."""

    def __init__(self, payloads):
        gr.basic_block.__init__(self, "burst", None, None)
        self.payloads = payloads
        self.message_port_register_out(pmt.intern("out"))

    def start(self):
        for payload in self.payloads:
            self.message_port_pub(pmt.intern("out"), pmt.intern(payload))
        return True


class qa_short_frames(gr_unittest.TestCase):

    def _loopback(self, sf, pay_len, has_crc, impl_head):
        """Several frames in a row: the first one was received before, but none after it."""
        payloads = [("%dbcd" % i)[:pay_len] for i in range(4)]
        burst = _Burst(payloads)
        tx = lora_sdr.lora_sdr_lora_tx(bw=BW, cr=1, has_crc=has_crc, impl_head=impl_head, samp_rate=4 * BW, sf=sf,
                                       ldro_mode=0, frame_zero_padd=5 << sf)
        # frame_sync looks at more than one symbol at a time
        tx.lora_sdr_modulate_0.set_min_output_buffer(4 * (4 << sf))
        rx = lora_sdr.lora_sdr_lora_rx(bw=BW, cr=1, has_crc=has_crc, impl_head=impl_head, pay_len=pay_len,
                                       samp_rate=4 * BW, sf=sf, ldro_mode=0, print_rx=[False, False])
        sink = blocks.vector_sink_b()
        tb = gr.top_block()
        tb.msg_connect((burst, "out"), (tx, "in"))
        tb.connect(tx, rx, sink)
        tb.start()
        deadline = time.time() + 5
        while len(sink.data()) < len(payloads) * pay_len and time.time() < deadline:
            time.sleep(0.02)
        tb.stop()
        tb.wait()
        self.assertEqual(bytes(sink.data()), "".join(payloads).encode())

    def test_001_block_with_room_left(self):
        """The number of symbols after the first block was negative and became a huge one."""
        for sf, pay_len, has_crc in ((7, 2, False), (9, 1, True), (12, 2, True)):
            with self.subTest(sf=sf, pay_len=pay_len, has_crc=has_crc):
                self._loopback(sf, pay_len, has_crc, impl_head=True)

    def test_002_full_block(self):
        """The tag for the symbols after the first block ended up on the next frame."""
        for sf, pay_len, has_crc in ((8, 3, False), (10, 2, True)):
            with self.subTest(sf=sf, pay_len=pay_len, has_crc=has_crc):
                self._loopback(sf, pay_len, has_crc, impl_head=True)

    def test_003_padding_after_explicit_header(self):
        """The padding of the first block was given out as payload and stopped dewhitening."""
        for sf, pay_len in ((10, 1), (12, 1), (12, 2)):
            with self.subTest(sf=sf, pay_len=pay_len):
                self._loopback(sf, pay_len, has_crc=False, impl_head=False)


if __name__ == "__main__":
    gr_unittest.run(qa_short_frames)
