#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""The deinterleaver hands out all codewords, however little space there is for them."""

import itertools

import numpy as np
from gnuradio import blocks, gr, gr_unittest

from qa_long_interleaving import frame_tags, lora_sdr

MAX_SF = 12      # LLRs per symbol
N_FRAMES = 3
SPACES = (None, 128, 5, 3, 1)  # highest number of codewords per call


def deinterleave(symbols, sf_app):
    """Symbols of a block (LLRs or bits, MSB first) -> codewords"""
    codewords = np.zeros((sf_app, len(symbols)))
    for i, j in itertools.product(range(len(symbols)), range(sf_app)):
        codewords[(i - j - 1) % sf_app, i] = symbols[i][len(symbols[i]) - sf_app + j]
    return codewords


class qa_deinterleaver(gr_unittest.TestCase):

    def _run(self, bits, sf, tags, soft_decoding, space=None, rate=None):
        """Symbols (n x sf values, positive for a 1) -> codewords as rows of 8 values, and tag offsets. rate limits the
        codewords per second that the next block takes."""
        if soft_decoding:
            llrs = np.zeros((len(bits), MAX_SF))
            llrs[:, :sf] = bits
            # a double is as long as a complex sample; those of small whole numbers are two valid floats
            src = blocks.vector_source_c(llrs.view(np.complex64).ravel(), False, MAX_SF, tags)
            sink, size = blocks.vector_sink_c(8), 8 * gr.sizeof_double
        else:
            values = (bits > 0) @ (1 << np.arange(sf)[::-1])
            src = blocks.vector_source_s(values.tolist(), False, 1, tags)
            sink, size = blocks.vector_sink_b(), gr.sizeof_char
        deinterleaver = lora_sdr.deinterleaver(soft_decoding)
        if space:
            deinterleaver.set_max_noutput_items(space)
        tb = gr.top_block()
        if rate:
            tb.connect(src, deinterleaver, blocks.throttle(size, rate, False), sink)
        else:
            tb.connect(src, deinterleaver, sink)
        tb.run()
        if soft_decoding:
            codewords = np.array(sink.data(), np.complex64).view(np.float64).reshape(-1, 8)
        else:
            codewords = np.array(sink.data(), np.uint8)
        return codewords, [tag.offset for tag in sink.tags()]

    def _frames(self, sf, cr, ldro, n_blocks):
        """Random symbols and tags of N_FRAMES frames, their codewords and the offsets of the tags there"""
        rng = np.random.default_rng(sf * 10 + cr)
        n_symbols = 8 + n_blocks * (4 + cr)
        bits = rng.integers(1, 1000, (N_FRAMES * n_symbols, sf)) * rng.choice((-1, 1), (N_FRAMES * n_symbols, sf))
        first = sf - 2  # codewords of the first block
        tags, codewords, offsets = [], [], []
        for i in range(N_FRAMES):
            symbols = bits[i * n_symbols:(i + 1) * n_symbols]
            tags += frame_tags(i * n_symbols, n_symbols, sf, cr, 255, impl_head=False, ldro=ldro)
            offsets += [len(codewords), len(codewords) + first]
            codewords += list(deinterleave(symbols[:8], first))
            for block in symbols[8:].reshape(n_blocks, 4 + cr, sf):
                codewords += list(deinterleave(block, sf - 2 if ldro else sf))
        return bits, tags, codewords, offsets

    def _check(self, result, codewords, offsets, soft_decoding):
        values, tag_offsets = result
        self.assertEqual(len(values), len(codewords))
        if soft_decoding:
            expected = np.array([np.pad(codeword, (0, 8 - len(codeword))) for codeword in codewords])
        else:
            expected = np.array([(codeword > 0) @ (1 << np.arange(len(codeword))[::-1]) for codeword in codewords])
        np.testing.assert_array_equal(values, expected)
        self.assertEqual(tag_offsets, offsets)

    def test_001_blocks_in_portions(self):
        for sf, cr, ldro in (5, 4, False), (7, 1, False), (7, 2, True), (12, 3, True), (12, 4, False):
            bits, tags, codewords, offsets = self._frames(sf, cr, ldro, 20)
            for soft_decoding, space in itertools.product((False, True), SPACES):
                with self.subTest(sf=sf, cr=cr, ldro=ldro, soft_decoding=soft_decoding, space=space):
                    self._check(self._run(bits, sf, tags, soft_decoding, space), codewords, offsets, soft_decoding)

    def test_002_next_block_is_slower(self):
        """The output buffer is full most of the time, with room for a part of a block."""
        for sf, cr in (5, 4), (7, 1), (12, 1):
            bits, tags, codewords, offsets = self._frames(sf, cr, False, 1500 // sf)
            with self.subTest(sf=sf, cr=cr):
                self._check(self._run(bits, sf, tags, True, rate=20000), codewords, offsets, True)

    def test_003_long_interleaving_in_portions(self):
        """A frame of a single block, with an implicit header, and ordinary frames after it."""
        for sf, cr, pay_len, n_symbols in (7, 7, 255, 590), (12, 5, 1, 1):
            rng = np.random.default_rng(sf)
            bits = rng.integers(1, 1000, (n_symbols, sf)) * rng.choice((-1, 1), (n_symbols, sf))
            tags = frame_tags(0, n_symbols, sf, cr, pay_len, has_crc=pay_len > 1)
            n_codewords = 2 * (pay_len + 2 * (pay_len > 1))  # one per nibble
            next_bits, next_tags, next_codewords, next_offsets = self._frames(sf, 1, False, 5)
            for tag in next_tags:
                tag.offset += n_symbols
            for soft_decoding in False, True:
                for i, space in enumerate(SPACES):
                    with self.subTest(sf=sf, soft_decoding=soft_decoding, space=space):
                        values, offsets = self._run(np.concatenate((bits, next_bits)), sf, tags + next_tags, soft_decoding, space)
                        if i == 0:
                            first = values
                        np.testing.assert_array_equal(values, first)
                        self.assertEqual(offsets[0], 0)
                        self._check((values[n_codewords:], [offset - n_codewords for offset in offsets[1:]]), next_codewords,
                                    next_offsets, soft_decoding)


if __name__ == "__main__":
    gr_unittest.run(qa_deinterleaver)
