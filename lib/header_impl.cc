#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include <gnuradio/io_signature.h>
#include "header_impl.h"
#include "tables.h"
#include <gnuradio/lora_sdr/utilities.h>
#include <stdexcept>

namespace gr
{
    namespace lora_sdr
    {

        header::sptr
        header::make(bool impl_head, bool has_crc, uint8_t cr, uint8_t sf)
        {
            return gnuradio::get_initial_sptr(new header_impl(impl_head, has_crc, cr, sf));
        }

        /*
     * The private constructor
     */
        header_impl::header_impl(bool impl_head, bool has_crc, uint8_t cr, uint8_t sf)
            : gr::block("header",
                        gr::io_signature::make(1, 1, sizeof(uint8_t)),
                        gr::io_signature::make(1, 1, sizeof(uint8_t)))
        {
            check_config(impl_head, cr, sf);
            m_cr = cr;
            m_sf = sf;
            m_has_crc = has_crc;
            m_impl_head = impl_head;

            m_header.resize(5);

            set_tag_propagation_policy(TPP_DONT);
            m_tags.resize(3);
            m_cnt_header_nibbles = 0;
            m_has_config_tag = false;
        }

        void header_impl::check_config(bool impl_head, uint8_t cr, uint8_t sf)
        {
            if (cr > MAX_CR)
                throw std::invalid_argument("header: the coding rate must be 0 to 7");
            if (cr_is_li(cr) && !impl_head && (sf < 7 || sf > 12))
                throw std::invalid_argument("header: long interleaving (cr 5 to 7) with an explicit header needs the spreading factor, 7 to 12");
        }

        void header_impl::set_cr(uint8_t cr){
            check_config(m_impl_head, cr, m_sf);
            m_cr = cr;
        }

        void header_impl::set_sf(uint8_t sf){
            check_config(m_impl_head, m_cr, sf);
            m_sf = sf;
        }

        bool header_impl::li_explicit() const
        {
            return cr_is_li(m_cr) && !m_impl_head;
        }

        uint8_t header_impl::get_cr(){
            return m_cr;
        }

        void header_impl::build_header()
        {
            //create header
            //payload length
            m_header[0] = (m_payload_len >> 4);
            m_header[1] = (m_payload_len & 0x0F);

            //coding rate and has_crc
            m_header[2] = ((m_cr << 1) | m_has_crc);

            //header checksum
            bool c4 = (m_header[0] & 0b1000) >> 3 ^ (m_header[0] & 0b0100) >> 2 ^ (m_header[0] & 0b0010) >> 1 ^ (m_header[0] & 0b0001);
            bool c3 = (m_header[0] & 0b1000) >> 3 ^ (m_header[1] & 0b1000) >> 3 ^ (m_header[1] & 0b0100) >> 2 ^ (m_header[1] & 0b0010) >> 1 ^ (m_header[2] & 0b0001);
            bool c2 = (m_header[0] & 0b0100) >> 2 ^ (m_header[1] & 0b1000) >> 3 ^ (m_header[1] & 0b0001) ^ (m_header[2] & 0b1000) >> 3 ^ (m_header[2] & 0b0010) >> 1;
            bool c1 = (m_header[0] & 0b0010) >> 1 ^ (m_header[1] & 0b0100) >> 2 ^ (m_header[1] & 0b0001) ^ (m_header[2] & 0b0100) >> 2 ^ (m_header[2] & 0b0010) >> 1 ^ (m_header[2] & 0b0001);
            bool c0 = (m_header[0] & 0b0001) ^ (m_header[1] & 0b0010) >> 1 ^ (m_header[2] & 0b1000) >> 3 ^ (m_header[2] & 0b0100) >> 2 ^ (m_header[2] & 0b0010) >> 1 ^ (m_header[2] & 0b0001);

            m_header[3] = c4;
            m_header[4] = c3 << 3 | c2 << 2 | c1 << 1 | c0;
        }

        int header_impl::li_work(const uint8_t *in, uint8_t *out, int ninput, int noutput)
        {
            // The header block has room for sf - 7 payload nibbles.
            const int block_nibbles = m_sf - 7;
            const int pay_nibbles = 2 * m_payload_len;
            const int head_bytes = li_header_payload_bytes(m_sf, m_payload_len);
            const int n_out = 5 + block_nibbles + pay_nibbles - 2 * head_bytes;
            if (ninput < pay_nibbles || noutput < n_out)
                return 0; // wait for the whole frame

            build_header();
            std::copy(m_header.begin(), m_header.end(), out);
            out += m_header.size();
            for (int i = 0; i < block_nibbles; i++)
                *out++ = i < pay_nibbles ? in[i] : 0;
            // After the header block, the whitening sequence starts again.
            for (int i = 2 * head_bytes; i < pay_nibbles; i++)
            {
                const uint8_t mask = whitening_seq[i / 2] ^ whitening_seq[i / 2 - head_bytes];
                *out++ = in[i] ^ (i % 2 ? mask >> 4 : mask & 0x0F);
            }

            add_item_tag(0, m_tags[0]);
            add_item_tag(0, m_tags[1]);
            if (m_has_config_tag)
                add_item_tag(0, m_tags[2]);
            m_has_config_tag = false;
            m_li_frame = false;
            consume_each(pay_nibbles);
            return n_out;
        }

        /*
     * Our virtual destructor.
     */
        header_impl::~header_impl()
        {
        }

        void
        header_impl::forecast(int noutput_items, gr_vector_int &ninput_items_required)
        {
            ninput_items_required[0] = 1;
        }

        int
        header_impl::general_work(int noutput_items,
                                  gr_vector_int &ninput_items,
                                  gr_vector_const_void_star &input_items,
                                  gr_vector_void_star &output_items)
        {
            const uint8_t *in = (const uint8_t *)input_items[0];
            uint8_t *out = (uint8_t *)output_items[0];
            int nitems_to_process = std::min(ninput_items[0], noutput_items);
            int out_offset = 0;

            // read tags
            std::vector<tag_t> tags;
            get_tags_in_window(tags, 0, 0, ninput_items[0], pmt::string_to_symbol("frame_len"));
            if (tags.size())
            {
                if (tags[0].offset != nitems_read(0))
                    nitems_to_process = std::min(tags[0].offset - nitems_read(0), (uint64_t)noutput_items);
                else
                {
                    if (tags.size() >= 2) //2
                        nitems_to_process = std::min(tags[1].offset - tags[0].offset, (uint64_t)noutput_items);

                    m_payload_len = int(pmt::to_long(tags[0].value) / 2);
                    //pass tags downstream
                    tags[0].offset = nitems_written(0);
                    m_tags[0] = tags[0];

                    get_tags_in_window(tags, 0, 0, 1, pmt::string_to_symbol("payload_str"));
                    tags[0].offset = nitems_written(0);
                    m_cnt_nibbles = 0;

                    m_tags[1] = tags[0];
                    get_tags_in_window(tags, 0, 0, 1, pmt::string_to_symbol("configuration"));
                    if(tags.size() > 0)
                    {
                        tags[0].offset = nitems_written(0);
                        m_tags[2] = tags[0];

                        pmt::pmt_t err = pmt::string_to_symbol("error");
                        int new_cr = pmt::to_long(pmt::dict_ref(tags[0].value, pmt::string_to_symbol("cr"), err));
                        if (new_cr != m_cr) {
                            m_cr = new_cr;
                        }
                        m_sf = pmt::to_long(pmt::dict_ref(tags[0].value, pmt::string_to_symbol("sf"), pmt::from_long(m_sf)));
                        check_config(m_impl_head, m_cr, m_sf);
                        m_has_config_tag = true;
                    }

                    m_li_frame = li_explicit();
                    int frame_len = m_payload_len * 2 + (m_impl_head ? 0 : 5); // 5 being the explicit header length
                    if (m_li_frame) // the payload nibbles left over in the header block are sent again after it
                        frame_len += m_sf - 7 - 2 * li_header_payload_bytes(m_sf, m_payload_len);
                    m_tags[0].value = pmt::from_long(frame_len);
                }
            }

           
            if (m_li_frame)
                return li_work(in, out, ninput_items[0], noutput_items);

            if (m_cnt_nibbles == 0 && !m_impl_head)
            {

                if (m_cnt_header_nibbles == 0)
                {
                    build_header();

                    //add tag
                    add_item_tag(0, m_tags[0]);
                    add_item_tag(0, m_tags[1]);
                    if(m_has_config_tag) add_item_tag(0, m_tags[2]);
                    m_has_config_tag = false;
                }

                for (int i = 0; i < nitems_to_process; i++)
                {
                    if (m_cnt_header_nibbles < 5)
                    {
                        out[i] = m_header[m_cnt_header_nibbles];
                        m_cnt_header_nibbles++;
                        out_offset++;
                    }
                    else
                    {
                        break;
                    }
                    
                }
            }
            if (m_impl_head && m_cnt_nibbles == 0)
            {
                add_item_tag(0, m_tags[0]);
                add_item_tag(0, m_tags[1]);
                if(m_has_config_tag) add_item_tag(0, m_tags[2]);
                m_has_config_tag = false;
            }
            for (int i = out_offset; i < nitems_to_process; i++)
            {
                out[i] = in[i - out_offset];
                m_cnt_nibbles++;
                m_cnt_header_nibbles = 0;
            }
            consume_each(nitems_to_process - out_offset);
            return nitems_to_process;
        }

    } /* namespace lora */
} /* namespace gr */
