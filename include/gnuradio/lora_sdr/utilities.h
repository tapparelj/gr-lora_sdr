#ifndef UTILITIES_H
#define UTILITIES_H

#include <cstdint>
#include <string.h>
#include <iomanip>
#include <numeric>
#include <gnuradio/expj.h>
#include <pmt/pmt.h>
#include <volk/volk.h>
#include <algorithm>

// Undefine VOID macro (happens on Windows) so we can use VOID as a symbol type below
#ifdef VOID
#undef VOID
#endif

#define print(message) std::cout<< message <<std::endl
namespace gr {
    namespace lora_sdr {

        // #define THREAD_MEASURE
        
        #define RESET   "\033[0m"
        #define RED     "\033[31m"      /* Red */

        #define MIN_SF  5 //minimum and maximum SF
        #define MAX_SF  12 

        typedef double LLR;    ///< Log-Likelihood Ratio type
        //typedef long double LLR; // 16 Bytes 

        enum Symbol_type {
            VOID,
            UPCHIRP,
            SYNC_WORD,
            DOWNCHIRP,
            QUARTER_DOWN,
            PAYLOAD,
            UNDETERMINED
        };
        #define LDRO_MAX_DURATION_MS 16
        enum ldro_mode {
            DISABLE,
            ENABLE,
            AUTO
        };
        /**
         *  \brief  return the modulus a%b between 0 and (b-1)
         */
        inline long mod(long a, long b)
        { return (a%b+b)%b; }

        inline double double_mod(double a, long b)
        { return fmod(fmod(a,b)+b,b);}

        /**
         *  \brief  Convert an integer into a MSB first vector of bool
         *
         *  \param  integer
         *          The integer to convert
         *  \param  n_bits
         *          The output number of bits
         */
        inline std::vector<bool> int2bool(unsigned int integer,uint8_t n_bits){
                std::vector<bool> vec(n_bits,0);
                int j=n_bits;
                for(int i=0 ;i<n_bits;i++) {
                    vec[--j]=((integer>>i)& 1);
                }
            return vec;

        };
        /**
         *  \brief  Convert a MSB first vector of bool to a integer
         *
         *  \param  b
         *          The boolean vector to convert
         */
        inline uint32_t bool2int(std::vector<bool> b){
            uint32_t integer = std::accumulate(b.begin(), b.end(), 0, [](int x, int y) { return (x << 1) + y; });
            return integer;
        };
         /**
         *  \brief  Return an modulated upchirp using s_f=bw
         *
         *  \param  chirp
         *          The pointer to the modulated upchirp
         *  \param  id
         *          The number used to modulate the chirp
         * \param   sf
         *          The spreading factor to use
         * \param os_factor
         *          The oversampling factor used to generate the upchirp
         */
        inline void build_upchirp(gr_complex* chirp, uint32_t id, uint8_t sf, uint8_t os_factor = 1){
            double N = (1 << sf)  ;
            int n_fold = N* os_factor - id*os_factor;
            for(int n = 0; n < N* os_factor; n++){
                if(n<n_fold)
                    chirp[n] = gr_complex(1.0,0.0)*gr_expj(2.0*M_PI *(n*n/(2*N)/pow(os_factor,2)+(id/N-0.5)*n/os_factor));
                else
                    chirp[n] = gr_complex(1.0,0.0)*gr_expj(2.0*M_PI *(n*n/(2*N)/pow(os_factor,2)+(id/N-1.5)*n/os_factor));

            }
        }

        /**
         *  \brief  Return the reference chirps using s_f=bw
         *
         *  \param  upchirp
         *          The pointer to the reference upchirp
         *  \param  downchirp
         *          The pointer to the reference downchirp
         * \param   sf
         *          The spreading factor to use
         */
        inline void build_ref_chirps(gr_complex* upchirp, gr_complex* downchirp, uint8_t sf, uint8_t os_factor = 1){
            double N = (1 << sf);
            build_upchirp(upchirp,0,sf,os_factor);
            volk_32fc_conjugate_32fc(&downchirp[0], &upchirp[0], N*os_factor);

            // for(uint32_t n = 0; n < N ;n++){
            //     //the scaling factor of 0.9 is here to avoid to saturate the USRP_SINK
            //     upchirp[n] =  gr_complex(0.9f, 0.0f)*gr_expj(2.0 * M_PI * (n*n/(2*N)-0.5*n));
            //     downchirp[n] = gr_complex(0.9f, 0.0f)*gr_expj(-2.0 * M_PI * (n*n/(2*N)-0.5*n));
            // }
        }
         // find most frequency number in vector
        inline int most_frequent(int arr[], int n)
        {
            // Insert all elements in hash.
            std::unordered_map<int, int> hash;
            for (int i = 0; i < n; i++)
                hash[arr[i]]++;
        
            // find the max frequency
            int max_count = 0, res = -1;
            for (auto i : hash) {
                if (max_count < i.second) {
                    res = i.first;
                    max_count = i.second;
                }
            }
        
            return res;
        }

       
        inline std::string random_string(int Nbytes){
        const char* charmap = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
        const size_t charmapLength = strlen(charmap);
        auto generator = [&](){ return charmap[rand()%charmapLength]; };
        std::string result;
        result.reserve(Nbytes);
        std::generate_n(std::back_inserter(result), Nbytes, generator);
        return result;
    }

        /*
         * Coding rate values, as Semtech transceivers and the explicit header use them:
         *   0: no parity, 1-4: 4/5, 4/6, 4/7, 4/8,
         *   5-7: 4/5, 4/6, 4/8 with long interleaving (LI).
         */
        static const uint8_t MAX_CR = 7;

        inline bool cr_is_li(uint8_t cr)
        {
            return cr > 4;
        }

        /// Number of parity bits per codeword of a coding rate value.
        inline uint8_t cr_parity_bits(uint8_t cr)
        {
            return cr_is_li(cr) ? (cr == 7 ? 4 : cr - 4) : cr;
        }

        /**
         * @brief Whether a frame_info tag starts a long interleaving block.
         *
         * That is the part after the explicit header block, or the whole frame in implicit header
         * mode. The tag at the start of any other frame has no coding rate.
         */
        inline bool is_li_block(const pmt::pmt_t &frame_info)
        {
            return cr_is_li(pmt::to_long(pmt::dict_ref(frame_info, pmt::string_to_symbol("cr"), pmt::from_long(0))));
        }

        /**
         * @brief Payload bytes carried by the explicit header block of an LI frame.
         *
         * The explicit header block is the same as without LI (CR 4/8, diagonal, sf - 2
         * codewords, 5 of them for the header), but only whole payload bytes count: with an
         * even sf the last codeword only repeats the next payload nibble and is ignored by
         * receivers. The payload that follows is whitened from the start of the sequence again.
         */
        inline uint32_t li_header_payload_bytes(uint8_t sf, uint32_t pay_len)
        {
            return sf < 7 ? 0 : std::min<uint32_t>(pay_len, (sf - 7) / 2);
        }

        /// Number of codewords in the LI block of a frame.
        inline uint32_t li_codeword_count(uint8_t sf, bool impl_head, uint32_t pay_len, bool has_crc)
        {
            return 2 * (pay_len + (has_crc ? 2 : 0) - (impl_head ? 0 : li_header_payload_bytes(sf, pay_len)));
        }

        /**
         * @brief Bit layout of the long interleaving block.
         *
         * All codewords of a frame, except those of an explicit header block, form one block.
         * They are read out bit position by bit position: the first bit (MSB in the layout
         * of hamming_enc) of every codeword, then the second one, and so on. The stream fills
         * the symbols least significant bit first. Symbols carry sf bits, or sf - 2 (reduced
         * rate) with low datarate optimisation. In implicit header mode the first 8 symbols are
         * reduced rate from SF7 on, as they are without LI. The end of the last symbol is
         * filled with the stream again, taking the next codeword for each bit position.
         *
         * Checked against SX1280, SX1281 and SX1262 frames. The symbol count is the one of the
         * time on air computation in the Semtech drivers.
         */
        class li_layout
        {
        public:
            li_layout() = default;
            li_layout(uint32_t n_codewords, uint8_t cr, uint8_t sf, bool ldro, bool impl_head)
                : n_cw(n_codewords), cw_len(4 + cr_parity_bits(cr)),
                  m_n_first(impl_head && sf >= 7 ? 8 : 0), m_first_bits(sf - 2),
                  m_bits(ldro ? sf - 2 : sf)
            {
                const uint32_t coded = n_cw * cw_len;
                const uint32_t first = m_n_first * m_first_bits;
                n_symb = coded <= first ? (coded + m_first_bits - 1) / m_first_bits
                                        : m_n_first + (coded - first + m_bits - 1) / m_bits;
            }

            uint32_t n_cw = 0;   ///< codewords in the block
            uint8_t cw_len = 0;  ///< bits per codeword
            uint32_t n_symb = 0; ///< symbols in the block

            /// Number of bits carried by a symbol of the block.
            uint8_t symbol_bits(uint32_t symbol) const
            {
                return symbol < m_n_first ? m_first_bits : m_bits;
            }

            /// Position in the stream of the least significant bit of a symbol.
            uint32_t symbol_start(uint32_t symbol) const
            {
                return symbol < m_n_first ? symbol * m_first_bits
                                          : m_n_first * m_first_bits + (symbol - m_n_first) * m_bits;
            }

            /// Codeword and bit (0: MSB) at a stream position. Returns false for the filling at the end.
            bool codeword_bit(uint32_t position, uint32_t &codeword, uint8_t &bit) const
            {
                const uint32_t coded = n_cw * cw_len;
                const bool data = position < coded;
                if (!data)
                    position = (position - coded) % coded;
                bit = position / n_cw;
                codeword = (position + (data ? 0 : 1)) % n_cw;
                return data;
            }

        private:
            uint32_t m_n_first = 0;
            uint8_t m_first_bits = 0;
            uint8_t m_bits = 0;
        };

        /// Layout of the long interleaving block that a frame_info tag starts, see is_li_block().
        inline li_layout li_block_layout(const pmt::pmt_t &frame_info, uint8_t sf)
        {
            const auto get = [&](const char *key) {
                return pmt::dict_ref(frame_info, pmt::string_to_symbol(key), pmt::string_to_symbol("error"));
            };
            // Only an implicit header frame starts with its long interleaving block
            const bool impl_head = pmt::to_bool(get("is_header"));
            return li_layout(li_codeword_count(sf, impl_head, pmt::to_long(get("pay_len")), pmt::to_long(get("crc"))),
                             pmt::to_long(get("cr")), sf, pmt::to_bool(get("ldro")), impl_head);
        }
    }
}
#endif /* UTILITIES_H */
