#ifndef INCLUDED_LORA_DEINTERLEAVER_IMPL_H
#define INCLUDED_LORA_DEINTERLEAVER_IMPL_H

// #define GRLORA_DEBUG
#include <gnuradio/lora_sdr/deinterleaver.h>
#include <gnuradio/lora_sdr/utilities.h>

namespace gr {
  namespace lora_sdr {

    class deinterleaver_impl : public deinterleaver
    {
     private:      
      uint8_t m_sf;     ///< Transmission Spreading factor
      uint8_t m_cr;     ///< Transmission Coding rate
      uint8_t sf_app;   ///< Spreading factor to use to deinterleave
      uint8_t cw_len;   ///< Length of a codeword
      bool m_is_header;    ///< Indicate that we need to deinterleave the first block with the default header parameters (cr=4/8, reduced rate)
      bool m_soft_decoding;   ///< Hard/Soft decoding
      bool m_ldro; ///< use low datarate optimization mode
      bool m_li_block = false;        ///< Receiving a long interleaving block
      li_layout m_li;                 ///< Layout of the long interleaving block
      uint32_t m_li_symb_cnt = 0;     ///< Symbols of the block received
      uint32_t m_li_cw_cnt = 0;       ///< Codewords of the block handed out
      tag_t m_li_tag;                 ///< frame_info tag of the block
      std::vector<uint8_t> m_li_cw;   ///< Codewords of the block (hard decoding)
      std::vector<LLR> m_li_llr;      ///< LLRs of the codewords of the block, 8 per codeword (soft decoding)

      /// Start a long interleaving block with the parameters of its frame_info tag.
      void li_start(const tag_t &tag);
      /// Take symbols of a long interleaving block; returns the number of codewords produced.
      int li_work(const uint16_t *in1, const LLR *in2, uint8_t *out1, LLR *out2, int ninput, int noutput);
      /// Hand out codewords of a complete block, as many as fit; returns their number.
      int li_output(uint8_t *out1, LLR *out2, int noutput);

     public:
      deinterleaver_impl(bool soft_decoding);
      ~deinterleaver_impl();

      void forecast (int noutput_items, gr_vector_int &ninput_items_required);

      int general_work(int noutput_items,
           gr_vector_int &ninput_items,
           gr_vector_const_void_star &input_items,
           gr_vector_void_star &output_items);

    };

  } // namespace lora
} // namespace gr

#endif /* INCLUDED_LORA_DEINTERLEAVER_IMPL_H */
