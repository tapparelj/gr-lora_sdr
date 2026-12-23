#ifndef INCLUDED_LORA_HEADER_IMPL_H
#define INCLUDED_LORA_HEADER_IMPL_H

#include <gnuradio/lora_sdr/header.h>

namespace gr {
  namespace lora_sdr {

    class header_impl : public header
    {
     private:
      bool m_impl_head; ///< indicate if the header is implicit
      bool m_has_crc; ///< indicate the presence of a payload crc
      uint8_t m_cr; ///< Transmission coding rate
      uint8_t m_sf; ///< Transmission spreading factor (only used with long interleaving)
      uint8_t m_payload_len; ///< Payload length
      unsigned int m_cnt_nibbles; ///< count the processes nibbles in a frame
      unsigned int m_cnt_header_nibbles; ///< count the number of explicit header nibbles output
      std::vector<uint8_t> m_header; ///< contain the header to prepend

      bool m_li_frame = false; ///< waiting for the whole of a long interleaving frame
      bool m_has_config_tag; ///<indicate that a configuration tag was received


      std::vector<tag_t> m_tags;
      void msg_handler(pmt::pmt_t message);

      /// Fill m_header with the explicit header of the current frame
      void build_header();
      /// Explicit header and long interleaving
      bool li_explicit() const;
      /// Throw if the coding rate and spreading factor can't be used together
      static void check_config(bool impl_head, uint8_t cr, uint8_t sf);
      /// Output a whole long interleaving frame, once all of it is available
      int li_work(const uint8_t *in, uint8_t *out, int ninput, int noutput);

     public:
      header_impl(bool impl_head, bool has_crc, uint8_t cr, uint8_t sf);
      ~header_impl();

      void set_cr(uint8_t cr);
      uint8_t get_cr();
      void set_sf(uint8_t sf);


      void forecast (int noutput_items, gr_vector_int &ninput_items_required);

      int general_work(int noutput_items,
           gr_vector_int &ninput_items,
           gr_vector_const_void_star &input_items,
           gr_vector_void_star &output_items);

    };

  } // namespace lora
} // namespace gr

#endif /* INCLUDED_LORA_HEADER_IMPL_H */
