#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include <gnuradio/io_signature.h>
#include <gnuradio/lora_sdr/utilities.h>

#include "deinterleaver_impl.h"

namespace gr {
    namespace lora_sdr {

        deinterleaver::sptr
        deinterleaver::make(bool soft_decoding) {
            return gnuradio::get_initial_sptr(new deinterleaver_impl( soft_decoding));
        }

        /*
         * The private constructor
         */
        deinterleaver_impl::deinterleaver_impl( bool soft_decoding)
            : gr::block("deinterleaver",
                        gr::io_signature::make(1, 1, soft_decoding ? MAX_SF * sizeof(LLR) : sizeof(uint16_t)),  // In reality: sf_app               < sf
                        gr::io_signature::make(1, 1, soft_decoding ? 8 * sizeof(LLR) : sizeof(uint8_t))),   // In reality: cw_len = cr_app + 4  < 8
              m_soft_decoding(soft_decoding)
               {
            set_tag_propagation_policy(TPP_DONT);
        }

        /*
         * Our virtual destructor.
         */
        deinterleaver_impl::~deinterleaver_impl() {}

        void deinterleaver_impl::forecast(int noutput_items, gr_vector_int &ninput_items_required) {
            ninput_items_required[0] = 1; // an LI block can be shorter than any other block
        }

        void deinterleaver_impl::li_start(const tag_t &tag) {
            if (pmt::to_bool(pmt::dict_ref(tag.value, pmt::string_to_symbol("is_header"), pmt::PMT_F)))
                m_sf = pmt::to_long(pmt::dict_ref(tag.value, pmt::string_to_symbol("sf"), pmt::string_to_symbol("error")));
            m_li = li_block_layout(tag.value, m_sf);
            m_li_tag = tag;
            m_li_symb_cnt = 0;
            m_li_cw_cnt = 0;
            m_li_block = m_li.n_symb > 0;
            if (m_soft_decoding)
                m_li_llr.assign(m_li.n_cw * 8, 0);
            else
                m_li_cw.assign(m_li.n_cw, 0);
        }

        int deinterleaver_impl::li_work(const uint16_t *in1, const LLR *in2, uint8_t *out1, LLR *out2, int ninput, int noutput) {
            int n = 0;
            while (n < ninput && m_li_symb_cnt < m_li.n_symb) {
                const uint32_t start = m_li.symbol_start(m_li_symb_cnt);
                for (uint8_t b = 0; b < m_li.symbol_bits(m_li_symb_cnt); b++) {
                    uint32_t codeword;
                    uint8_t bit;
                    if (!m_li.codeword_bit(start + b, codeword, bit))
                        break;  // only filling from here
                    if (m_soft_decoding)
                        m_li_llr[codeword * 8 + bit] = in2[n * MAX_SF + m_sf - 1 - b];  // LLRs are MSB first
                    else
                        m_li_cw[codeword] |= ((in1[n] >> b) & 1u) << (m_li.cw_len - 1 - bit);
                }
                n++;
                m_li_symb_cnt++;
            }
            if (m_li_symb_cnt < m_li.n_symb) {
                consume_each(n);
                return 0;
            }
            consume_each(n - 1);  // the last symbol stays until all codewords are out, so that we are called again
            return li_output(out1, out2, noutput);
        }

        int deinterleaver_impl::li_output(uint8_t *out1, LLR *out2, int noutput) {
            if (m_li_cw_cnt == 0) {
                m_li_tag.offset = nitems_written(0);
                add_item_tag(0, m_li_tag);
            }
            // The codewords of a long payload can be more than the scheduler ever offers space for at once
            const uint32_t n = std::min<uint32_t>(noutput, m_li.n_cw - m_li_cw_cnt);
            if (m_soft_decoding)
                std::copy_n(m_li_llr.begin() + m_li_cw_cnt * 8, n * 8, out2);
            else
                std::copy_n(m_li_cw.begin() + m_li_cw_cnt, n, out1);
            m_li_cw_cnt += n;
            if (m_li_cw_cnt == m_li.n_cw) {
                consume_each(1);
                m_li_block = false;
            }
            return n;
        }

        int deinterleaver_impl::general_work(int noutput_items,
                                             gr_vector_int &ninput_items,
                                             gr_vector_const_void_star &input_items,
                                             gr_vector_void_star &output_items) {
            const uint16_t *in1 = (const uint16_t *)input_items[0];
            const LLR *in2 = (const LLR *)input_items[0];
            uint8_t *out1 = (uint8_t *)output_items[0];
            LLR *out2 = (LLR *)output_items[0];

            if (m_li_block && m_li_symb_cnt == m_li.n_symb)
                return li_output(out1, out2, noutput_items);  // the rest of the codewords

            std::vector<tag_t> tags;
            get_tags_in_window(tags, 0, 0, ninput_items[0], pmt::string_to_symbol("frame_info"));
            int nitems_to_next_tag = ninput_items[0];
            for (const tag_t &tag : tags) {
                if (tag.offset != nitems_read(0)) {
                    nitems_to_next_tag = tag.offset - nitems_read(0);
                    break;
                }
            }
            if (tags.size() && tags[0].offset != nitems_read(0))
                tags.clear();  // only the tag of the block starting here matters below

            if (tags.size()) {
                m_li_block = false;
                if (is_li_block(tags[0].value))
                    li_start(tags[0]);
            }
            if (m_li_block)
                return li_work(in1, in2, out1, out2, nitems_to_next_tag, noutput_items);

            if (tags.size()) {
                pmt::pmt_t err = pmt::string_to_symbol("error");
                m_is_header = pmt::to_bool(pmt::dict_ref(tags[0].value, pmt::string_to_symbol("is_header"), err));
                
                if (m_is_header) {
                    m_sf = pmt::to_long(pmt::dict_ref(tags[0].value, pmt::string_to_symbol("sf"), err));
                    // std::cout<<"deinterleaver_header "<<tags[0].offset<<std::endl;
                    // is_first = true;
                } else {
                    // is_first=false;
                    m_cr = pmt::to_long(pmt::dict_ref(tags[0].value, pmt::string_to_symbol("cr"), err));
                    m_ldro = pmt::to_bool(pmt::dict_ref(tags[0].value,pmt::string_to_symbol("ldro"),err));
                    // std::cout<<"\ndeinter_cr "<<tags[0].offset<<" - cr: "<<(int)m_cr<<"\n";
                }
            }
            sf_app = (m_is_header||m_ldro) ? m_sf - 2 : m_sf;  // Use reduced rate for the first block
            cw_len = m_is_header ? 8 : m_cr + 4;
            // std::cout << "sf_app " << +sf_app << " cw_len " << +cw_len << std::endl;

            if (ninput_items[0] >= cw_len) {  // wait for a full block to deinterleave
                if (tags.size()) {
                    tags[0].offset = nitems_written(0);
                    add_item_tag(0, tags[0]);
                }

                if (m_soft_decoding) {
                    // Create the empty matrices
                    std::vector<LLR> init_LLR1(sf_app, 0);
                    std::vector<std::vector<LLR>> inter_bin(cw_len, init_LLR1);
                    std::vector<LLR> init_LLR2(cw_len, 0);
                    std::vector<std::vector<LLR>> deinter_bin(sf_app, init_LLR2);

                    for (uint32_t i = 0; i < cw_len; i++) {
                        // take only sf_app bits over the sf bits available
                        memcpy(inter_bin[i].data(), in2 + (i * MAX_SF + m_sf - sf_app), sf_app * sizeof(LLR));
                    }

                    // Do the actual deinterleaving
                    for (int32_t i = 0; i < cw_len; i++) {
                        for (int32_t j = 0; j < int(sf_app); j++) {
                            // std::cout << "T["<<i<<"]["<<j<<"] "<< (inter_bin[i][j] > 0) << " ";
                            deinter_bin[mod((i - j - 1), sf_app)][i] = inter_bin[i][j];
                        }
                        // std::cout << std::endl;
                    }

                    for (uint32_t i = 0; i < sf_app; i++) {
                        // Write only the cw_len bits over the 8 bits space available
                        memcpy(out2 + i * 8, deinter_bin[i].data(), cw_len * sizeof(LLR));
                    }

                } 
                else {  // Hard-Decoding
                    // Create the empty matrices
                    std::vector<std::vector<bool>> inter_bin(cw_len);
                    std::vector<bool> init_bit(cw_len, 0);
                    std::vector<std::vector<bool>> deinter_bin(sf_app, init_bit);

                    // convert decimal vector to binary vector of vector
                    for (int i = 0; i < cw_len; i++) {
                        inter_bin[i] = int2bool(in1[i], sf_app);
                    }
#ifdef GRLORA_DEBUG
                    std::cout << "interleaved----" << std::endl;
                    for (uint32_t i = 0u; i < cw_len; i++) {
                        for (int j = 0; j < int(sf_app); j++) {
                            std::cout << inter_bin[i][j];
                        }
                        std::cout << " " << (int)in1[i] << std::endl;
                    }
                    std::cout << std::endl;
#endif
                    // Do the actual deinterleaving
                    for (int32_t i = 0; i < cw_len; i++) {
                        for (int32_t j = 0; j < int(sf_app); j++) {
                            // std::cout << "T["<<i<<"]["<<j<<"] "<< inter_bin[i][j] << " ";
                            deinter_bin[mod((i - j - 1), sf_app)][i] = inter_bin[i][j];
                        }
                        // std::cout << std::endl;
                    }

                    // transform codewords from binary vector to dec
                    for (unsigned int i = 0; i < sf_app; i++) {
                        out1[i] = bool2int(deinter_bin[i]);  // bool2int return uint32_t Maybe explicit conversion to uint8_t
                    }

#ifdef GRLORA_DEBUG
                    std::cout << "codewords----" << std::endl;
                    for (uint32_t i = 0u; i < sf_app; i++) {
                        for (int j = 0; j < int(cw_len); j++) {
                            std::cout << deinter_bin[i][j];
                        }
                        std::cout << " 0x" << std::hex << (int)out1[i] << std::dec << std::endl;
                    }
                    std::cout << std::endl;
#endif
                    // if(is_first)
                    //     add_item_tag(0, nitems_written(0), pmt::string_to_symbol("header_len"), pmt::mp((long)sf_app));//sf_app is the header part size

                    // consume_each(cw_len);
                }
                consume_each(cw_len);

                if (noutput_items < sf_app)
                    std::cout << RED << "[deinterleaver.cc] Not enough output space! " << noutput_items << "/" << sf_app << std::endl;

                return sf_app;
            }
            return 0;
        }
    }  // namespace lora_sdr
} /* namespace gr */
