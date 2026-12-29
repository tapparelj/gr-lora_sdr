#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Explicit header in blocks of different length."""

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


def _frame_info(offset, sf, is_header):
    info = pmt.dict_add(pmt.make_dict(), pmt.intern("is_header"), pmt.from_bool(is_header))
    info = pmt.dict_add(info, pmt.intern("sf"), pmt.from_long(sf))
    return gr.tag_utils.python_to_tag((offset, pmt.intern("frame_info"), info))


class qa_header_decoder(gr_unittest.TestCase):

    def test_001_block_too_short_for_header(self):
        """The first block has 3 codewords at SF5 and 4 at SF6, but a header has 5. Such a frame is reported once as invalid,
        and the next one is decoded."""
        header, payload = [0, 2, 2, 0, 14], [1, 2, 3, 4]  # 2 bytes, CR 4/5, no CRC
        for sf in 5, 6:
            with self.subTest(sf=sf):
                n = sf - 2
                tags = [_frame_info(0, sf, True), _frame_info(n, sf, True), _frame_info(2 * n, 7, True),
                        _frame_info(2 * n + len(header), 7, False)]
                source = blocks.vector_source_b([15] * (2 * n) + header + payload, False, 1, tags)
                header_decoder = lora_sdr.header_decoder(False, 1, 255, False, 0, False)
                sink, messages = blocks.vector_sink_b(), blocks.message_debug()
                tb = gr.top_block()
                tb.connect(source, header_decoder, sink)
                tb.msg_connect((header_decoder, "frame_info"), (messages, "store"))
                tb.start()
                deadline = time.time() + 2
                while (len(sink.data()) < len(payload) or messages.num_messages() < 3) and messages.num_messages() <= 3 and time.time() < deadline:
                    time.sleep(0.01)
                tb.stop()
                tb.wait()
                errors = [pmt.to_python(messages.get_message(i))["err"] for i in range(min(messages.num_messages(), 10))]
                self.assertEqual(errors, [1, 1, 0])
                self.assertEqual(list(sink.data()), payload)


if __name__ == "__main__":
    gr_unittest.run(qa_header_decoder)
