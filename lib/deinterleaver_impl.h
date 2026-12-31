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

      // The present block, with long interleaving or without. Its codewords can be more than there is space for.
      uint32_t m_n_cw = 0;            ///< Codewords of the block
      uint32_t m_cw_cnt = 0;          ///< Codewords handed out
      uint32_t m_symb_left = 0;       ///< Symbols to consume after the last codeword, 0 when no block is waiting
      bool m_has_tag = false;         ///< m_tag is for the next codeword
      tag_t m_tag;                    ///< frame_info tag of the block
      std::vector<uint8_t> m_cw;      ///< Codewords of the block (hard decoding)
      std::vector<LLR> m_llr;         ///< LLRs of the codewords of the block, 8 per codeword (soft decoding)

      /// Start a long interleaving block with the parameters of its frame_info tag.
      void li_start(const tag_t &tag);
      /// Take symbols of a long interleaving block; returns the number of codewords produced.
      int li_work(const uint16_t *in1, const LLR *in2, uint8_t *out1, LLR *out2, int ninput, int noutput);
      /**
       *  \brief  Hand out codewords of a complete block, as many as fit; returns their number.
       *
       *  Symbols of the block stay in the input until all codewords are out (m_symb_left), as general_work() is only called
       *  with input.
       */
      int output_codewords(uint8_t *out1, LLR *out2, int noutput);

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
