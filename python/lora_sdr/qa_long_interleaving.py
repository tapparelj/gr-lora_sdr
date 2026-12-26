#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Long interleaving (coding rates 4/5LI, 4/6LI and 4/8LI) and the SF5/SF6 fine-sync symbols.

Reference data come from two real transceivers:
- SX1280 (RadioMaster Ranger Micro, 2.4 GHz, 812.5 kHz, implicit header, no
  LoRa CRC) running ExpressLRS 3.6.3 (SF6) and 4.1.0 (all other modes),
  recorded with an AD9361-based SDR (LiteX-M2SDR). The payload bytes are
  ExpressLRS packets whose own CRC validates, so they are known exactly.
- SX1262 (915 MHz, 125 kHz, SF11: 500 kHz), sending known payloads with explicit
  and implicit headers, recorded with a LimeSDR over a cable.
"""

import json
import os
import time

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

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qa_data")

SF = 6
BW = 812500
PAY_LEN = 8

# (demodulated SF6 symbol values relative to the preamble, payload bytes)
GOLDEN = [
    ([46, 22, 32, 49, 21, 19, 34, 7, 29, 43, 11, 30, 12, 27, 60, 10, 16, 20, 36, 11, 54, 38],
     "2ceac1410d4e4c2f"),
    ([43, 22, 30, 49, 21, 23, 34, 34, 32, 43, 27, 29, 53, 20, 60, 47, 12, 20, 2, 12, 11, 44],
     "a8ebc1410d4e59cb"),
    ([35, 22, 24, 50, 21, 26, 34, 50, 27, 43, 38, 32, 44, 24, 60, 63, 2, 20, 21, 9, 22, 57],
     "60f0c1410d4e08de"),
]

# One real ExpressLRS 4.1.0 frame per packet rate: (sf, cr as in the header, symbol values as modulate takes
# them, i.e. relative to the preamble, payload bytes). At SF7 and above the first 8 symbols
# are reduced rate (multiples of 4, plus 1).
REAL_FRAMES = {
    "500 Hz, SF5, 4/6LI, 8 bytes": (5, 6, [23, 22, 31, 19, 13, 22, 19, 3, 6, 12, 27, 22, 4, 6, 18, 22, 12, 30, 7, 24],
                                     "b401c1410d4e60f2"),
    "333 Hz, SF5, 4/8LI, 13 bytes": (5, 7, [2, 7, 3, 17, 2, 22, 12, 23, 0, 14, 10, 29, 5, 11, 0, 24, 25, 26, 0, 17, 18,
                                            12, 3, 20, 2, 16, 11, 26, 26, 18, 28, 20, 15, 21, 8, 5, 7, 24, 1, 6, 14, 8],
                                      "10dcc0021054a0c10724a4506e"),
    "150 Hz, SF7, 4/8LI, 8 bytes": (7, 7, [5, 85, 5, 13, 49, 105, 113, 9, 38, 62, 43, 66, 71, 3, 19, 19, 31, 10, 36, 82,
                                           15],
                                     "f4bac0410d4e26e5"),
    "100 Hz, SF7, 4/8LI, 13 bytes": (7, 7, [21, 37, 121, 77, 25, 17, 13, 33, 104, 82, 22, 39, 25, 81, 55, 39, 57, 91,
                                            107, 66, 91, 127, 112, 66, 37, 78, 87, 88, 23, 49, 16, 110],
                                      "0033806431000000000000df1e"),
    "50 Hz, SF8, 4/8LI, 8 bytes": (8, 7, [165, 85, 129, 197, 209, 181, 133, 89, 148, 75, 121, 236, 67, 165, 0, 252, 47,
                                          22],
                                    "1c29c1410d4e26ab"),
}


# Frames of an SX1262: sf, cr, ldro, impl_head, has_crc, payload and symbol values as above.
# Reduced rate symbols (first block, LDRO) are rounded to the value they stand for.
with open(os.path.join(DATA_DIR, "sx1262_li_symbols.json")) as f:
    SX1262_FRAMES = json.load(f)


def frame_info_tag(offset, **info):
    """frame_info tag, with the keys frame_sync uses."""
    to_pmt = {bool: pmt.from_bool, int: pmt.from_long, float: pmt.from_double}
    value = pmt.make_dict()
    for key, v in info.items():
        value = pmt.dict_add(value, pmt.intern(key), to_pmt[type(v)](v))
    return gr.tag_utils.python_to_tag((offset, pmt.intern("frame_info"), value))


def frame_tags(offset, n_symbols, sf, cr, pay_len, impl_head=True, has_crc=False, ldro=False):
    """frame_info tags frame_sync puts on the symbols of a long interleaving frame."""
    info = dict(cr=cr, pay_len=pay_len, crc=int(has_crc), symb_numb=n_symbols, ldro=ldro)
    if impl_head:
        return [frame_info_tag(offset, is_header=True, sf=sf, cfo_int=0, cfo_frac=0.0, **info)]
    return [frame_info_tag(offset, is_header=True, sf=sf, cfo_int=0, cfo_frac=0.0),
            frame_info_tag(offset + 8, is_header=False, err=0, **info)]


def gray_mapped(sf, symbols, ldro=False):
    """What fft_demod and gray_mapping hand the deinterleaver for these symbol values."""
    out = []
    for i, s in enumerate(symbols):
        v = (s - 1) % (1 << sf)  # fft_demod outputs s - 1 ...
        if sf >= 7 and i < 8 or ldro:
            v //= 4              # ... at reduced rate for the first 8 symbols at SF7+, and with LDRO
        out.append(v ^ (v >> 1))
    return out


def read_ci16(name):
    iq = np.fromfile(os.path.join(DATA_DIR, name), dtype=np.int16)
    return (iq[0::2] + 1j * iq[1::2]).astype(np.complex64) / 32768


class _Burst(gr.basic_block):
    """Emits a list of payloads as messages once, then stays idle."""

    def __init__(self, payloads):
        gr.basic_block.__init__(self, "burst", in_sig=None, out_sig=None)
        self.message_port_register_out(pmt.intern("out"))
        self.payloads = payloads

    def start(self):
        for payload in self.payloads:
            self.message_port_pub(pmt.intern("out"), pmt.intern(payload))
        return True


class qa_long_interleaving(gr_unittest.TestCase):

    def setUp(self):
        self.tb = gr.top_block()

    def tearDown(self):
        self.tb = None

    def _deinterleave(self, frames):
        """[(sf, cr, symbols, payload hex)] of one sf/cr -> decoded bytes through deinterleaver ... dewhitening."""
        sf, cr = frames[0][0], frames[0][1]
        symbols, tags = [], []
        for _, _, raw, payload in frames:
            tags += frame_tags(len(symbols), len(raw), sf, cr, len(payload) // 2)
            symbols += gray_mapped(sf, raw)
        src = blocks.vector_source_s(symbols, False, 1, tags)
        header = lora_sdr.header_decoder(True, cr, len(frames[0][3]) // 2, False, 0, False)
        sink = blocks.vector_sink_b()
        self.tb.connect(src, lora_sdr.deinterleaver(False), lora_sdr.hamming_dec(False), header,
                        lora_sdr.dewhitening(), sink)
        self.tb.run()
        return bytes(sink.data())

    def _encode(self, payload, n_symbols, sf, cr, impl_head=True, has_crc=False, ldro=False):
        """payload hex -> symbol values through whitening ... gray_demap"""
        tb = gr.top_block()
        burst = _Burst([payload])
        whitening = lora_sdr.whitening(True, False)
        sink = blocks.vector_sink_i()
        tb.msg_connect((burst, "out"), (whitening, "msg"))
        tb.connect(whitening, lora_sdr.header(impl_head, has_crc, cr, sf), lora_sdr.add_crc(has_crc),
                   lora_sdr.hamming_enc(cr, sf, impl_head), lora_sdr.interleaver(cr, sf, ldro, BW, impl_head),
                   lora_sdr.gray_demap(sf), sink)
        tb.start()
        deadline = time.time() + 5
        while len(sink.data()) < n_symbols and time.time() < deadline:
            time.sleep(0.01)
        tb.stop()
        tb.wait()
        return list(sink.data())

    def test_002_deinterleave_real_sx1280_symbols(self):
        """Demodulated real SX1280 symbols -> deinterleaver -> Hamming -> dewhitening."""
        frames = [(SF, 7, raw, payload) for raw, payload in GOLDEN]
        expected = b"".join(bytes.fromhex(payload) for _, payload in GOLDEN)
        self.assertEqual(self._deinterleave(frames), expected)

    def test_007_deinterleave_real_frames_all_rates(self):
        """One real frame per ExpressLRS packet rate: 4/6LI, 13-byte frames, reduced-rate SF7/SF8 symbols."""
        for name, frame in REAL_FRAMES.items():
            with self.subTest(name):
                self.tb = gr.top_block()
                self.assertEqual(self._deinterleave([frame]).hex(), frame[3])

    def test_008_encode_real_frames_all_rates(self):
        """whitening ... gray_demap reproduce the real SX1280 symbols, padding included."""
        for name, (sf, cr, raw, payload) in REAL_FRAMES.items():
            with self.subTest(name):
                self.assertEqual(self._encode(payload, len(raw), sf, cr), raw)

    def test_015_decode_sx1262_symbols(self):
        """SX1262 frames, explicit and implicit header, CRC and LDRO, from the symbols to the checked payload."""
        for frame in SX1262_FRAMES:
            sf, cr, payload = frame["sf"], frame["cr"], bytes.fromhex(frame["payload"])
            with self.subTest(sf=sf, cr=cr, impl_head=frame["impl_head"], payload=frame["payload"]):
                tb = gr.top_block()
                tags = frame_tags(0, len(frame["symbols"]), sf, cr, len(payload), frame["impl_head"],
                                  frame["has_crc"], frame["ldro"])
                src = blocks.vector_source_s(gray_mapped(sf, frame["symbols"], frame["ldro"]), False, 1, tags)
                header = lora_sdr.header_decoder(frame["impl_head"], cr, len(payload), frame["has_crc"], 2, False)
                sink, crc_ok = blocks.vector_sink_b(), blocks.vector_sink_b()
                crc_verif = lora_sdr.crc_verif(0, True)
                tb.connect(src, lora_sdr.deinterleaver(False), lora_sdr.hamming_dec(False), header,
                           lora_sdr.dewhitening(), crc_verif, sink)
                tb.connect((crc_verif, 1), crc_ok)
                tb.run()
                self.assertEqual(bytes(sink.data()), payload)
                if frame["has_crc"]:
                    self.assertEqual(list(crc_ok.data()), [1])

    def test_016_encode_sx1262_symbols(self):
        """The transmit chain makes the same symbols as an SX1262, including the unused bits."""
        for frame in SX1262_FRAMES:
            with self.subTest(**{key: frame[key] for key in ("sf", "cr", "impl_head", "payload")}):
                symbols = self._encode(frame["payload"], len(frame["symbols"]), frame["sf"], frame["cr"],
                                       frame["impl_head"], frame["has_crc"], frame["ldro"])
                self.assertEqual(symbols, frame["symbols"])

    def _loopback(self, fine_sync=False, soft_decoding=False, sf=SF, cr=7, pay_len=PAY_LEN, impl_head=True,
                  has_crc=False, ldro=0, samp_rate=4 * BW, n_frames=5):
        payloads = [("LI-%04d!" % i).ljust(pay_len, "#")[:pay_len] for i in range(n_frames)]
        burst = _Burst(payloads)
        tx = lora_sdr.lora_sdr_lora_tx(bw=BW, cr=cr, has_crc=has_crc, impl_head=impl_head, samp_rate=samp_rate,
                                       sf=sf, ldro_mode=ldro, frame_zero_padd=1280 << max(0, sf - 8),
                                       fine_sync=fine_sync)
        # frame_sync looks at more than one symbol at a time
        tx.lora_sdr_modulate_0.set_min_output_buffer(4 * (samp_rate // BW << sf))
        rx = lora_sdr.lora_sdr_lora_rx(center_freq=2440000000, bw=BW, cr=cr, has_crc=has_crc, impl_head=impl_head,
                                       pay_len=pay_len, samp_rate=samp_rate, sf=sf, soft_decoding=soft_decoding,
                                       ldro_mode=ldro, print_rx=[False, False], fine_sync=fine_sync)
        sink = blocks.vector_sink_b()
        tb = gr.top_block()
        tb.msg_connect((burst, "out"), (tx, "in"))
        tb.connect(tx, rx, sink)
        tb.start()
        deadline = time.time() + 10
        while len(sink.data()) < len(payloads) * pay_len and time.time() < deadline:
            time.sleep(0.05)
        tb.stop()
        tb.wait()
        self.assertEqual(bytes(sink.data()), "".join(payloads).encode())

    def test_003_loopback(self):
        self._loopback()

    def test_004_loopback_fine_sync(self):
        self._loopback(fine_sync=True)

    def test_005_loopback_soft_decoding(self):
        self._loopback(fine_sync=True, soft_decoding=True)

    def test_009_loopback_cr46_sf5(self):
        self._loopback(fine_sync=True, sf=5, cr=6)

    def test_010_loopback_cr46_sf5_soft_decoding(self):
        self._loopback(fine_sync=True, soft_decoding=True, sf=5, cr=6)

    def test_011_loopback_sf7_13_bytes(self):
        self._loopback(sf=7, pay_len=13)

    def test_012_loopback_sf8_soft_decoding(self):
        self._loopback(soft_decoding=True, sf=8)

    def test_017_loopback_explicit_header(self):
        """All spreading factors and LI rates, with the parameters taken from the header."""
        for sf in range(7, 13):
            with self.subTest(sf=sf):
                self._loopback(sf=sf, cr=5 + sf % 3, impl_head=False, has_crc=True, pay_len=21, samp_rate=2 * BW,
                               soft_decoding=sf % 2 == 0, n_frames=3)

    def test_018_loopback_ldro(self):
        for impl_head in (False, True):
            with self.subTest(impl_head=impl_head):
                self._loopback(sf=8, cr=6, impl_head=impl_head, has_crc=True, pay_len=21, ldro=1)

    def test_019_loopback_long_payload(self):
        """The longest block: more symbols than fit in a buffer between blocks with soft decoding."""
        for impl_head in (False, True):
            with self.subTest(impl_head=impl_head):
                self._loopback(sf=5 if impl_head else 7, cr=7, impl_head=impl_head, has_crc=True, pay_len=253,
                               soft_decoding=True, samp_rate=2 * BW)

    def test_020_loopback_short_payloads(self):
        """Down to frames that end in the header block."""
        for sf, pay_len, has_crc in ((7, 2, False), (9, 1, False), (12, 2, False), (12, 2, True)):
            with self.subTest(sf=sf, pay_len=pay_len, has_crc=has_crc):
                self._loopback(sf=sf, cr=5, impl_head=False, has_crc=has_crc, pay_len=pay_len, samp_rate=2 * BW)

    def test_021_loopback_without_long_interleaving(self):
        for cr in range(5):
            with self.subTest(cr=cr):
                self._loopback(sf=7 + cr % 3, cr=cr, impl_head=cr == 2, has_crc=True, pay_len=21, ldro=cr % 2,
                               soft_decoding=cr > 2)

    def test_022_reduced_rate_tolerates_drift(self):
        """Reduced rate symbols have to decode with an offset of one bin in either direction."""
        sf, n = 8, 256
        t = np.arange(n)
        upchirp = np.exp(2j * np.pi * (t * t / (2 * n) - t / 2))
        values = [0, 1, 63, 32, 21, 42, 7, 60]
        for soft_decoding in (False, True):
            for offset in (-1, 0, 1):
                with self.subTest(offset=offset, soft_decoding=soft_decoding):
                    samples = np.concatenate([upchirp * np.exp(2j * np.pi * (4 * v + 1 + offset) * t / n) for v in values])
                    tag = frame_info_tag(0, is_header=True, sf=sf, cfo_int=0, cfo_frac=0.0)
                    src = blocks.vector_source_c(samples.tolist(), False, 1, [tag])
                    demod = lora_sdr.fft_demod(soft_decoding, True)
                    # soft decoding: 12 doubles per symbol, MSB first, Gray mapped
                    sink = blocks.vector_sink_b(12 * 8) if soft_decoding else blocks.vector_sink_s()
                    tb = gr.top_block()
                    tb.connect(src, demod, sink)
                    tb.run()
                    if soft_decoding:
                        llr = np.frombuffer(bytes(sink.data()), np.float64).reshape(-1, 12)[:, :sf]
                        got = [int("".join("1" if b > 0 else "0" for b in row[2:]), 2) for row in llr]
                        self.assertEqual(got, [v ^ (v >> 1) for v in values])
                    else:
                        self.assertEqual(list(sink.data()), values)

    def test_023_invalid_parameters(self):
        for sf, cr in ((0, 5), (6, 7), (7, 8)):  # an explicit header with LI needs SF7 to SF12
            with self.subTest(sf=sf, cr=cr), self.assertRaises(ValueError):
                lora_sdr.header(False, True, cr, sf)
        lora_sdr.header(False, True, 4)
        lora_sdr.header(True, True, 7)

    def _receive(self, samples, **parameters):
        sf = parameters["sf"]
        src = blocks.vector_source_c(samples.tolist() + [0j] * (40 << sf), False)
        rx = lora_sdr.lora_sdr_lora_rx(print_rx=[False, False], **parameters)
        sink = blocks.vector_sink_b()
        self.tb = gr.top_block()
        self.tb.connect(src, rx, sink)
        self.tb.run()
        return bytes(sink.data()).hex()

    def _real_iq(self, name, center_freq, sf, cr, pay_len, fine_sync):
        # The AD9361 front end of these recordings delivers SX128x frames conjugated
        # (the preamble appears as down-chirps); undo that before the LoRa receiver.
        return self._receive(np.conj(read_ci16(name)), center_freq=center_freq, bw=BW, cr=cr, has_crc=False,
                             impl_head=True, pay_len=pay_len, samp_rate=4 * BW, sf=sf, ldro_mode=0,
                             fine_sync=fine_sync)

    def test_024_real_sx1262_iq(self):
        """Real SX1262 frames, 4/5LI at SF7 and 4/8LI at SF9; the receiver takes the rate from the header."""
        for name, sf, samp_rate in (("sx1262_sf7_cr45li.ci16", 7, 500000), ("sx1262_sf9_cr48li.ci16", 9, 250000)):
            for soft_decoding in (False, True):
                with self.subTest(name, soft_decoding=soft_decoding):
                    self.assertEqual(self._receive(read_ci16(name), center_freq=915000000, bw=125000, sf=sf,
                                                   samp_rate=samp_rate, soft_decoding=soft_decoding),
                                     "0b30557a9fc4e90e33587da2c7")

    def test_025_loopback_255_bytes_with_crc(self):
        """The longest block a header can announce: more codewords than fit in the deinterleaver's output at once."""
        for sf, cr, impl_head in ((7, 7, False), (8, 5, False), (5, 5, True), (6, 6, True), (7, 6, True), (9, 7, True)):
            with self.subTest(sf=sf, cr=cr, impl_head=impl_head):
                self._loopback(sf=sf, cr=cr, impl_head=impl_head, has_crc=True, pay_len=255, soft_decoding=True,
                               samp_rate=2 * BW, n_frames=3)

    def test_026_deinterleave_in_portions(self):
        """The same codewords and tags, however little output space there is."""
        for sf, cr, pay_len, has_crc, n_symb in ((7, 7, 255, True, 590), (12, 5, 1, False, 1)):
            symbols = np.random.default_rng(sf + pay_len).integers(0, 1 << sf, 2 * n_symb).tolist()
            tags = [tag for i in range(2) for tag in frame_tags(i * n_symb, n_symb, sf, cr, pay_len, has_crc=has_crc)]
            n_cw = 2 * (pay_len + 2 * has_crc)
            results = []
            for space in (None, 100, 7, 1):
                with self.subTest(sf=sf, pay_len=pay_len, space=space):
                    deinterleaver = lora_sdr.deinterleaver(False)
                    if space:
                        deinterleaver.set_max_noutput_items(space)
                    sink = blocks.vector_sink_b()
                    tb = gr.top_block()
                    tb.connect(blocks.vector_source_s(symbols, False, 1, tags), deinterleaver, sink)
                    tb.start()
                    deadline = time.time() + 5
                    while len(sink.data()) < 2 * n_cw and time.time() < deadline:
                        time.sleep(0.01)
                    tb.stop()
                    tb.wait()
                    results.append(list(sink.data()))
                    self.assertEqual(len(sink.data()), 2 * n_cw)
                    self.assertEqual([tag.offset for tag in sink.tags()], [0, n_cw])
                    self.assertEqual(results[-1], results[0])

    def test_006_real_sx1280_iq(self):
        """Two real SX1280 frames (3.25 MS/s, channel-centred) through the receiver."""
        self.assertEqual(self._real_iq("sx1280_elrs_sf6_li_2pkt.ci16", 2455400000, SF, 7, PAY_LEN, True),
                         "a8ebc1410d4e59cb" + "a8ecc1410d4e6664")

    def test_013_real_sx1280_iq_sf5_cr46(self):
        """Two real SX1280 frames at SF5, CR 4/6LI (ExpressLRS 500 Hz) through the receiver."""
        self.assertEqual(self._real_iq("sx1280_elrs_sf5_cr46li_2pkt.ci16", 2440400000, 5, 6, 8, True),
                         "b401c1410d4e60f2" + "9401c1410d4e6643")

    def test_014_real_sx1280_iq_sf7_13_bytes(self):
        """Two real 13-byte SX1280 frames at SF7, CR 4/8LI (ExpressLRS 100 Hz Full) through the receiver."""
        self.assertEqual(self._real_iq("sx1280_elrs_sf7_li_13b_2pkt.ci16", 2440400000, 7, 7, 13, False),
                         "0033806431000000000000df1e" + "1042c2021054a0c10724a45eb2")


if __name__ == "__main__":
    gr_unittest.run(qa_long_interleaving)
