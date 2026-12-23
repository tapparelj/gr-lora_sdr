/* -*- c++ -*- */
/* 
 * Copyright 2022 Tapparel Joachim @EPFL,TCL.
 * 
 * This is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 3, or (at your option)
 * any later version.
 * 
 * This software is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 * 
 * You should have received a copy of the GNU General Public License
 * along with this software; see the file COPYING.  If not, write to
 * the Free Software Foundation, Inc., 51 Franklin Street,
 * Boston, MA 02110-1301, USA.
 */


#ifndef INCLUDED_LORA_SDR_INTERLEAVER_H
#define INCLUDED_LORA_SDR_INTERLEAVER_H

#include <gnuradio/lora_sdr/api.h>
#include <gnuradio/block.h>

namespace gr {
  namespace lora_sdr {

    /*!
     * \brief <+description of block+>
     * \ingroup lora_sdr
     *
     */
    class LORA_SDR_API interleaver : virtual public gr::block
    {
     public:
      typedef std::shared_ptr<interleaver> sptr;

      virtual void set_cr(uint8_t cr)=0;
      virtual uint8_t get_cr()=0;
      virtual void set_sf(uint8_t sf)=0;
      /*!
       * \brief Return a shared_ptr to a new instance of lora_sdr::interleaver.
       *
       * To avoid accidental use of raw pointers, lora_sdr::interleaver's
       * constructor is in a private implementation
       * class. lora_sdr::interleaver::make is the public interface for
       * creating new instances.
       */
      /*!
       * \param cr coding rate, 5 to 7 for long interleaving (4/5, 4/6 and 4/8), see li_layout
       * \param impl_head implicit header mode. Only used with long interleaving, where a frame
       *        without explicit header is a single block.
       */
      static sptr make(uint8_t cr, uint8_t sf, uint8_t ldro, int bw, bool impl_head = false);
    };

  } // namespace lora_sdr
} // namespace gr

#endif /* INCLUDED_LORA_SDR_INTERLEAVER_H */

