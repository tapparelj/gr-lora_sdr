#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Payload CRC of short payloads. For 1 byte, an SX1262, LR1110 and LR2021 send that byte followed by 0."""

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


class _Source(gr.basic_block):
    """Sends payloads as messages."""

    def __init__(self):
        gr.basic_block.__init__(self, "source", in_sig=None, out_sig=None)
        self.message_port_register_out(pmt.intern("out"))

    def send(self, payload):
        self.message_port_pub(pmt.intern("out"), pmt.intern(payload))


class qa_crc_verif(gr_unittest.TestCase):

    def _wait_for(self, sink, n):
        deadline = time.time() + 5
        while len(sink.data()) < n and time.time() < deadline:
            time.sleep(0.01)
        return len(sink.data()) >= n

    def test_001_crc_verif(self):
        for payload, crc, valid in (  # CRC as received, low byte first
                ("0b", "0b00", True), ("80", "8000", True), ("00", "0000", True),
                ("80", "8100", False), ("80", "8001", False), ("abcd", "cdab", True), ("abcd", "cdaa", False)):
            with self.subTest(payload=payload, crc=crc):
                info = pmt.dict_add(pmt.make_dict(), pmt.intern("crc"), pmt.from_long(1))
                info = pmt.dict_add(info, pmt.intern("pay_len"), pmt.from_long(len(payload) // 2))
                tag = gr.tag_utils.python_to_tag((0, pmt.intern("frame_info"), info))
                crc_verif = lora_sdr.crc_verif(0, True)
                sink, crc_ok = blocks.vector_sink_b(), blocks.vector_sink_b()
                tb = gr.top_block()
                tb.connect(blocks.vector_source_b(list(bytes.fromhex(payload + crc)), False, 1, [tag]), crc_verif, sink)
                tb.connect((crc_verif, 1), crc_ok)
                tb.run()
                self.assertEqual((bytes(sink.data()).hex(), list(crc_ok.data())), (payload, [int(valid)]))

    def test_002_add_crc(self):
        """The four CRC nibbles that add_crc appends, low nibble first."""
        for payload, crc in (("0b", [0xB, 0, 0, 0]), ("80", [0, 8, 0, 0]), ("abcd", [0xD, 0xC, 0xB, 0xA])):
            with self.subTest(payload=payload):
                source, whitening, sink = _Source(), lora_sdr.whitening(True, False), blocks.vector_sink_b()
                tb = gr.top_block()
                tb.msg_connect((source, "out"), (whitening, "msg"))
                tb.connect(whitening, lora_sdr.add_crc(True), sink)
                tb.start()
                source.send(payload)
                self._wait_for(sink, len(payload) + 4)
                tb.stop()
                tb.wait()
                self.assertEqual(list(sink.data())[-4:], crc)

    def test_003_loopback(self):
        """1-byte payloads don't disturb the frames after them."""
        bw, samp_rate, sf = 125000, 500000, 7
        tx = lora_sdr.lora_sdr_lora_tx(bw=bw, cr=1, has_crc=True, impl_head=False, samp_rate=samp_rate, sf=sf)
        tx.lora_sdr_modulate_0.set_min_output_buffer(4 * (samp_rate // bw << sf))  # frame_sync looks at several symbols
        rx = lora_sdr.lora_sdr_lora_rx(bw=bw, cr=1, has_crc=True, impl_head=False, samp_rate=samp_rate, sf=sf,
                                       print_rx=[False, False])
        source, sink = _Source(), blocks.vector_sink_b()
        tb = gr.top_block()
        tb.msg_connect((source, "out"), (tx, "in"))
        tb.connect(tx, rx, sink)
        tb.start()
        expected = ""
        for payload in ("a", "hello", "b", "c", "gr-lora_sdr", "d"):  # each one after the previous one was received
            source.send(payload)
            expected += payload
            if not self._wait_for(sink, len(expected)):
                break
        tb.stop()
        tb.wait()
        self.assertEqual(bytes(sink.data()), expected.encode())


if __name__ == "__main__":
    gr_unittest.run(qa_crc_verif)
