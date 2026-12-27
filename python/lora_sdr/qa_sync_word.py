#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# Copyright 2026 Pierros Papadeas.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Conversion of a one-byte sync word into the two sync symbols of the preamble.

An SX126x sends each nibble of the sync word as a signed 4-bit value times 8,
modulo 2^SF: 0x2B (Meshtastic) at SF10 is 16 and -40 = 984. Explicit two-symbol
vectors are used as given."""

import numpy as np
import pmt
from gnuradio import gr, gr_unittest, blocks

try:
    from gnuradio import lora_sdr
except ImportError:
    import os
    import sys
    dirname, filename = os.path.split(os.path.abspath(__file__))
    sys.path.append(os.path.join(dirname, "bindings"))
    from gnuradio import lora_sdr

PREAMBLE_LEN = 8
BW = 125000


def sx126x_sync_symbols(sync_word, sf):
    """Reference: signed nibble times 8, modulo 2^SF."""
    def signed(n):
        return n - 16 if n >= 8 else n
    return [(signed(n) * 8) % (1 << sf) for n in (sync_word >> 4, sync_word & 0x0F)]


def make_tag(offset, key, value):
    tag = gr.tag_t()
    tag.offset = offset
    tag.key = pmt.intern(key)
    tag.value = value
    return tag


def modulate_sync_symbols(sync_word, sf, new_sf=None):
    """Send one frame through modulate and read back the two sync symbols.

    With new_sf, the block is made for `sf` and switched to `new_sf` by a
    configuration tag before the frame."""
    tags = [make_tag(0, "frame_len", pmt.from_long(1))]
    if new_sf is not None:
        config = pmt.make_dict()
        config = pmt.dict_add(config, pmt.intern("sf"), pmt.from_long(new_sf))
        config = pmt.dict_add(config, pmt.intern("bw"), pmt.from_long(BW))
        tags.append(make_tag(0, "configuration", config))
    n = 1 << (sf if new_sf is None else new_sf)
    tb = gr.top_block()
    src = blocks.vector_source_i([0], False, 1, tags)
    mod = lora_sdr.modulate(sf, BW, BW, sync_word, 0, PREAMBLE_LEN)  # samp_rate = bw
    head = blocks.head(gr.sizeof_gr_complex, (PREAMBLE_LEN + 2) * n)
    snk = blocks.vector_sink_c()
    tb.connect(src, mod, head, snk)
    tb.run()
    x = np.array(snk.data())
    downchirp = np.conj(x[:n])  # first preamble upchirp, symbol 0
    return [int(np.argmax(np.abs(np.fft.fft(x[(PREAMBLE_LEN + i) * n:(PREAMBLE_LEN + i + 1) * n] * downchirp))))
            for i in range(2)]


def loopback(tx_sync, rx_sync, sf, payload=b"sync word test"):
    """Modulate one frame with tx_sync, decode it with frame_sync set to rx_sync.
    Returns the payloads decoded with a valid CRC."""
    samp_rate, cr, ldro = 4 * BW, 1, 2
    tb = gr.top_block()
    src = blocks.vector_source_b(list(payload), False, 1,
                                 [make_tag(0, "packet_len", pmt.from_long(len(payload)))])
    chain = [
        lora_sdr.whitening(False, True, ',', 'packet_len'),
        lora_sdr.header(False, True, cr),
        lora_sdr.add_crc(True),
        lora_sdr.hamming_enc(cr, sf),
        lora_sdr.interleaver(cr, sf, ldro, BW),
        lora_sdr.gray_demap(sf),
        lora_sdr.modulate(sf, samp_rate, BW, tx_sync, 8 * (1 << sf), PREAMBLE_LEN),
    ]
    iq = blocks.vector_sink_c()
    tb.connect(src, *chain, iq)
    tb.run()

    samples = list(iq.data()) + [0j] * (20 * (1 << sf) * 4)
    tb = gr.top_block()
    src = blocks.vector_source_c(samples, False)
    fsync = lora_sdr.frame_sync(868100000, BW, sf, False, rx_sync, 4, PREAMBLE_LEN)
    hdec = lora_sdr.header_decoder(False, cr, 255, True, ldro, False)
    chain = [
        fsync,
        lora_sdr.fft_demod(False, True),
        lora_sdr.gray_mapping(False),
        lora_sdr.deinterleaver(False),
        lora_sdr.hamming_dec(False),
        hdec,
        lora_sdr.dewhitening(),
        lora_sdr.crc_verif(0, False),
    ]
    snk = blocks.vector_sink_b()
    for b in [src] + chain[:-1]:  # SF11 and SF12 need more than the default buffers
        b.set_min_output_buffer(1 << 17)
    tb.connect(src, *chain, snk)
    tb.msg_connect((hdec, "frame_info"), (fsync, "frame_info"))
    tb.run()
    data = bytes(snk.data())
    frames = []
    for t in sorted(snk.tags(), key=lambda t: t.offset):
        if pmt.symbol_to_string(t.key) != "frame_info":
            continue
        length = pmt.to_long(pmt.dict_ref(t.value, pmt.intern("pay_len"), pmt.from_long(0)))
        if pmt.to_bool(pmt.dict_ref(t.value, pmt.intern("crc_valid"), pmt.PMT_F)):
            frames.append(data[t.offset:t.offset + length])
    return frames


class qa_sync_word(gr_unittest.TestCase):

    def test_001_reference(self):
        self.assertEqual(sx126x_sync_symbols(0x2B, 10), [16, 984])
        for sf in range(7, 13):
            self.assertEqual(sx126x_sync_symbols(0x12, sf), [8, 16])
            self.assertEqual(sx126x_sync_symbols(0x34, sf), [24, 32])
        for sw in range(256):  # at SF7 the signed form equals nibble * 8
            self.assertEqual(sx126x_sync_symbols(sw, 7), [(sw >> 4) << 3, (sw & 0x0F) << 3])

    def test_002_meshtastic_sf10(self):
        self.assertEqual(modulate_sync_symbols([0x2B], 10), [16, 984])

    def test_003_private_and_public_unchanged(self):
        for sf in range(7, 13):
            self.assertEqual(modulate_sync_symbols([0x12], sf), [8, 16], f"0x12 at SF{sf}")
            self.assertEqual(modulate_sync_symbols([0x34], sf), [24, 32], f"0x34 at SF{sf}")

    def test_004_all_sync_words_sf7_unchanged(self):
        for sw in range(256):
            self.assertEqual(modulate_sync_symbols([sw], 7), [(sw >> 4) << 3, (sw & 0x0F) << 3],
                             f"0x{sw:02X} at SF7")

    def test_005_every_nibble(self):
        # each nibble value in both positions, at every SF
        words = [0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF,
                 0x10, 0x32, 0x54, 0x76, 0x98, 0xBA, 0xDC, 0xFE]
        for sf in range(8, 13):
            for sw in words:
                self.assertEqual(modulate_sync_symbols([sw], sf), sx126x_sync_symbols(sw, sf),
                                 f"0x{sw:02X} at SF{sf}")

    def test_006_explicit_symbols_unchanged(self):
        self.assertEqual(modulate_sync_symbols([16, 88], 10), [16, 88])
        self.assertEqual(modulate_sync_symbols([16, 984], 10), [16, 984])
        self.assertEqual(modulate_sync_symbols([8, 16], 7), [8, 16])

    def test_007_sf_change(self):
        # modulate made for SF7 and switched to SF10 converts 0x2B for SF10
        self.assertEqual(modulate_sync_symbols([0x2B], 7, new_sf=10), [16, 984])
        self.assertEqual(modulate_sync_symbols([16, 88], 7, new_sf=10), [16, 88])

    def test_008_frame_sync_meshtastic(self):
        payload = b"sync word test"
        # a frame with the SX126x symbols for 0x2B, given explicitly
        self.assertEqual(loopback([16, 984], [0x2B], 10, payload), [payload])
        # the old conversion (16, 88) is not the SX126x sync word
        self.assertEqual(loopback([16, 88], [0x2B], 10, payload), [])
        # one-byte sync word on both sides
        self.assertEqual(loopback([0x2B], [0x2B], 10, payload), [payload])
        self.assertEqual(loopback([0x12], [0x12], 7, payload), [payload])

    def test_009_frame_sync_other_sf(self):
        payload = b"sync word test"
        # 0x2B at SF11 (Meshtastic LongFast) is 16 and 2008
        self.assertEqual(loopback([16, 2008], [0x2B], 11, payload), [payload])
        # symbols close to 2^SF
        for sw in (0xAB, 0xFF, 0x88):
            self.assertEqual(loopback(sx126x_sync_symbols(sw, 12), [sw], 12, payload), [payload],
                             f"0x{sw:02X} at SF12")
        self.assertEqual(loopback([0x12], [0x12], 12, payload), [payload])


if __name__ == '__main__':
    gr_unittest.run(qa_sync_word)
