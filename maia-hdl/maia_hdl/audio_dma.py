#
# Copyright (C) 2022-2024 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

from amaranth import *
import amaranth.back.verilog

from math import log2

from . import axi


class AudioDMARead(Elaboratable):
    """Audio DMA Read (RX): FPGA -> DDR -> CPU

    This module implements a cyclic DMA ring buffer for streaming audio
    samples from FPGA to DDR memory for CPU consumption. It supports
    multichannel audio with configurable channel count and ping-pong
    buffering.

    Audio samples are 16-bit PCM at 48 kHz, interleaved by channel.
    The module uses an AXI3 64-bit interface for DDR writes.

    Parameters
    ----------
    base_address : int
        Base address for the ring buffer (default 0x1B00_0000 for RX).
    num_buffers : int
        Number of buffers in the ring (4-8 for ping-pong, default 4).
    buffer_size_bytes : int
        Size of each buffer in bytes (default 256 KB).
    num_channels : int
        Number of audio channels (1-16, default 2 for stereo).
    sample_width : int
        Bits per sample (default 16 for 16-bit PCM).
    axi_width : int
        Data width of the AXI3 port (default 64).
    axi_awidth : int
        Address width of the AXI3 port (default 32).
    name : Optional[str]
        Name for the AXI3 Manager interface.

    Attributes
    ----------
    axi : AXI3 Manager interface
        The AXI3 port used for writing to DDR.
    enable : Signal(), in
        Enable the DMA engine. When deasserted, the engine stops.
    audio_data : Signal(num_channels * sample_width), in
        Interleaved audio samples for all channels.
    audio_valid : Signal(), in
        Audio data valid strobe (48 kHz sample clock).
    current_buffer : Signal(), out
        Index of the buffer currently being written.
    buffer_complete : Signal(), out
        Pulsed when a buffer write completes (interrupt source).
    overflow : Signal(), out
        Overflow error - data lost because buffer wasn't read in time.
    """

    def __init__(self, base_address=0x1B000000, num_buffers=4,
                 buffer_size_bytes=256*1024, num_channels=2,
                 sample_width=16, axi_width=64, axi_awidth=32,
                 name=None):
        # Validate parameters
        if num_channels < 1 or num_channels > 16:
            raise ValueError('num_channels must be between 1 and 16')
        if num_buffers < 2 or num_buffers > 16:
            raise ValueError('num_buffers must be between 2 and 16')
        if sample_width != 16:
            raise ValueError('only 16-bit samples supported')
        if axi_width != 64:
            raise ValueError('only 64-bit AXI supported')

        self.base_address = base_address
        self.num_buffers = num_buffers
        self.buffer_size_bytes = buffer_size_bytes
        self.num_channels = num_channels
        self.sample_width = sample_width
        self.axi_width = axi_width
        self.axi_awidth = axi_awidth

        # Calculate addressing parameters
        self.bytes_per_word = axi_width // 8  # 8 bytes for 64-bit
        self.bytes_per_sample = (sample_width // 8) * num_channels  # bytes per frame
        self.samples_per_word = self.bytes_per_word // self.bytes_per_sample

        # Ensure buffer size is aligned to AXI word size
        if buffer_size_bytes % self.bytes_per_word != 0:
            raise ValueError('buffer_size_bytes must be aligned to AXI word size')

        # Create AXI3 interface
        self.axi = axi.AxiInterface(
            axi.AxiDevice.MANAGER,
            [axi.AxiChannel(axi.AxiDirection.WRITE, axi_awidth, axi_width)],
            axi.AxiVersion.AXI3, name=name)

        # Control signals
        self.enable = Signal()

        # Audio stream interface
        self.audio_data = Signal(num_channels * sample_width)
        self.audio_valid = Signal()

        # Status signals
        self.num_buffers_log2 = (num_buffers - 1).bit_length()
        self.current_buffer = Signal(self.num_buffers_log2)
        self.buffer_complete = Signal()
        self.overflow = Signal()

    def ports(self):
        return self.axi.ports() + [
            self.enable, self.audio_data, self.audio_valid,
            self.current_buffer, self.buffer_complete, self.overflow]

    def elaborate(self, platform):
        m = Module()

        # 16-word burst (optimal for DDR performance)
        burst_len_log2 = 4
        burst_len = 2**burst_len_log2
        bytes_per_word_log2 = int(log2(self.bytes_per_word))

        # Calculate buffer and address parameters
        words_per_buffer = self.buffer_size_bytes // self.bytes_per_word
        words_per_buffer_log2 = int(log2(words_per_buffer))

        # Sample accumulation buffer (to pack multiple samples into 64-bit word)
        samples_per_word = self.samples_per_word
        if samples_per_word > 1:
            sample_buffer = Signal(self.axi_width)
            sample_count = Signal(range(samples_per_word))
            samples_ready = Signal()

            with m.If(self.audio_valid & self.enable):
                with m.If(sample_count == samples_per_word - 1):
                    m.d.sync += [
                        sample_buffer[:(self.num_channels * self.sample_width)].eq(
                            self.audio_data),
                        sample_count.eq(0),
                        samples_ready.eq(1),
                    ]
                with m.Else():
                    m.d.sync += [
                        sample_buffer.eq(Cat(
                            self.audio_data,
                            sample_buffer[:(self.axi_width -
                                          self.num_channels * self.sample_width)])),
                        sample_count.eq(sample_count + 1),
                        samples_ready.eq(0),
                    ]
        else:
            # Each sample frame fills a full word
            sample_buffer = self.audio_data
            samples_ready = self.audio_valid & self.enable

        # FIFO for buffering samples before DMA transfer
        fifo_depth = 64
        fifo_depth_log2 = int(log2(fifo_depth))
        fifo_data = Array([Signal(self.axi_width, name=f'fifo_{i}')
                           for i in range(fifo_depth)])
        fifo_wr_ptr = Signal(fifo_depth_log2 + 1)
        fifo_rd_ptr = Signal(fifo_depth_log2 + 1)
        fifo_empty = Signal(init=1)
        fifo_full = Signal()

        fifo_count = Signal(fifo_depth_log2 + 1)
        m.d.comb += [
            fifo_count.eq(fifo_wr_ptr - fifo_rd_ptr),
            fifo_empty.eq(fifo_count == 0),
            fifo_full.eq(fifo_count >= fifo_depth - 1),
        ]

        # Write to FIFO
        with m.If(samples_ready & ~fifo_full):
            m.d.sync += [
                fifo_data[fifo_wr_ptr[:fifo_depth_log2]].eq(sample_buffer),
                fifo_wr_ptr.eq(fifo_wr_ptr + 1),
            ]
        with m.Elif(samples_ready & fifo_full):
            # Overflow condition
            m.d.sync += self.overflow.eq(1)

        # DMA state machine
        running = Signal()

        # Address generation
        buffer_index = Signal(self.num_buffers_log2)
        word_addr = Signal(words_per_buffer_log2)
        burst_count = Signal(burst_len_log2)

        # Calculate full AXI address
        full_addr = Signal(self.axi_awidth)
        m.d.comb += full_addr.eq(
            self.base_address +
            (buffer_index << (words_per_buffer_log2 + bytes_per_word_log2)) +
            (word_addr << bytes_per_word_log2))

        # AXI write address channel
        m.d.comb += [
            self.axi.awaddr.eq(full_addr),
            self.axi.awlen.eq(burst_len - 1),
            self.axi.awsize.eq(bytes_per_word_log2),
            self.axi.awburst.eq(axi.AxiBurst.INCR),
            self.axi.awcache.eq(0b0011),  # Normal non-cacheable bufferable
            self.axi.awprot.eq(0b0000),
            self.axi.awlock.eq(0),
        ]

        # AXI write data channel
        m.d.comb += [
            self.axi.wdata.eq(fifo_data[fifo_rd_ptr[:fifo_depth_log2]]),
            self.axi.wstrb.eq(-1),
            self.axi.wlast.eq(burst_count == burst_len - 1),
        ]

        # Always ready to receive write responses
        m.d.sync += self.axi.bready.eq(1)

        # Track outstanding bursts to avoid overflow
        outstanding_bursts = Signal(3)
        max_outstanding = 4
        can_start_burst = Signal()
        m.d.comb += can_start_burst.eq(
            (outstanding_bursts < max_outstanding) &
            (fifo_count >= burst_len) &
            self.enable &
            running)

        # State machine for DMA transfers
        with m.FSM() as fsm:
            with m.State('IDLE'):
                with m.If(self.enable):
                    m.d.sync += [
                        running.eq(1),
                        buffer_index.eq(0),
                        word_addr.eq(0),
                        self.overflow.eq(0),
                    ]
                    m.next = 'WAIT_DATA'

            with m.State('WAIT_DATA'):
                with m.If(~self.enable):
                    m.d.sync += running.eq(0)
                    m.next = 'IDLE'
                with m.Elif(can_start_burst):
                    m.d.sync += [
                        self.axi.awvalid.eq(1),
                        burst_count.eq(0),
                    ]
                    m.next = 'ADDR'

            with m.State('ADDR'):
                with m.If(self.axi.aw_handshake()):
                    m.d.sync += [
                        self.axi.awvalid.eq(0),
                        self.axi.wvalid.eq(1),
                        outstanding_bursts.eq(outstanding_bursts + 1),
                    ]
                    m.next = 'DATA'

            with m.State('DATA'):
                with m.If(self.axi.w_handshake()):
                    m.d.sync += [
                        fifo_rd_ptr.eq(fifo_rd_ptr + 1),
                        burst_count.eq(burst_count + 1),
                    ]

                    with m.If(self.axi.wlast):
                        m.d.sync += [
                            self.axi.wvalid.eq(0),
                            word_addr.eq(word_addr + burst_len),
                        ]

                        # Check if buffer is complete
                        next_word_addr = Signal(len(word_addr) + 1)
                        m.d.comb += next_word_addr.eq(word_addr + burst_len)

                        with m.If(next_word_addr >= words_per_buffer):
                            # Buffer complete, move to next buffer
                            m.d.sync += [
                                word_addr.eq(0),
                                buffer_index.eq((buffer_index + 1) % self.num_buffers),
                                self.buffer_complete.eq(1),
                                self.current_buffer.eq(buffer_index),
                            ]
                        with m.Else():
                            m.d.sync += self.buffer_complete.eq(0)

                        m.next = 'WAIT_DATA'

        # Handle write responses
        with m.If(self.axi.bvalid):
            m.d.sync += outstanding_bursts.eq(outstanding_bursts - 1)

        return m


class AudioDMAWrite(Elaboratable):
    """Audio DMA Write (TX): CPU -> DDR -> FPGA

    This module implements a cyclic DMA ring buffer for streaming audio
    samples from DDR memory to FPGA for transmission. It supports
    multichannel audio with configurable channel count and ping-pong
    buffering.

    Audio samples are 16-bit PCM at 48 kHz, interleaved by channel.
    The module uses an AXI3 64-bit interface for DDR reads.

    Parameters
    ----------
    base_address : int
        Base address for the ring buffer (default 0x1C00_0000 for TX).
    num_buffers : int
        Number of buffers in the ring (4-8 for ping-pong, default 4).
    buffer_size_bytes : int
        Size of each buffer in bytes (default 256 KB).
    num_channels : int
        Number of audio channels (1-16, default 2 for stereo).
    sample_width : int
        Bits per sample (default 16 for 16-bit PCM).
    axi_width : int
        Data width of the AXI3 port (default 64).
    axi_awidth : int
        Address width of the AXI3 port (default 32).
    name : Optional[str]
        Name for the AXI3 Manager interface.

    Attributes
    ----------
    axi : AXI3 Manager interface
        The AXI3 port used for reading from DDR.
    enable : Signal(), in
        Enable the DMA engine. When deasserted, the engine stops.
    audio_data : Signal(num_channels * sample_width), out
        Interleaved audio samples for all channels.
    audio_valid : Signal(), out
        Audio data valid strobe (48 kHz sample clock).
    audio_ready : Signal(), in
        Audio sink ready to accept data.
    current_buffer : Signal(), out
        Index of the buffer currently being read.
    buffer_complete : Signal(), out
        Pulsed when a buffer read completes (interrupt source).
    underflow : Signal(), out
        Underflow error - no data available when needed.
    """

    def __init__(self, base_address=0x1C000000, num_buffers=4,
                 buffer_size_bytes=256*1024, num_channels=2,
                 sample_width=16, axi_width=64, axi_awidth=32,
                 name=None):
        # Validate parameters
        if num_channels < 1 or num_channels > 16:
            raise ValueError('num_channels must be between 1 and 16')
        if num_buffers < 2 or num_buffers > 16:
            raise ValueError('num_buffers must be between 2 and 16')
        if sample_width != 16:
            raise ValueError('only 16-bit samples supported')
        if axi_width != 64:
            raise ValueError('only 64-bit AXI supported')

        self.base_address = base_address
        self.num_buffers = num_buffers
        self.buffer_size_bytes = buffer_size_bytes
        self.num_channels = num_channels
        self.sample_width = sample_width
        self.axi_width = axi_width
        self.axi_awidth = axi_awidth

        # Calculate addressing parameters
        self.bytes_per_word = axi_width // 8
        self.bytes_per_sample = (sample_width // 8) * num_channels
        self.samples_per_word = self.bytes_per_word // self.bytes_per_sample

        # Ensure buffer size is aligned to AXI word size
        if buffer_size_bytes % self.bytes_per_word != 0:
            raise ValueError('buffer_size_bytes must be aligned to AXI word size')

        # Create AXI3 interface
        self.axi = axi.AxiInterface(
            axi.AxiDevice.MANAGER,
            [axi.AxiChannel(axi.AxiDirection.READ, axi_awidth, axi_width)],
            axi.AxiVersion.AXI3, name=name)

        # Control signals
        self.enable = Signal()

        # Audio stream interface
        self.audio_data = Signal(num_channels * sample_width)
        self.audio_valid = Signal()
        self.audio_ready = Signal()

        # Status signals
        self.num_buffers_log2 = (num_buffers - 1).bit_length()
        self.current_buffer = Signal(self.num_buffers_log2)
        self.buffer_complete = Signal()
        self.underflow = Signal()

    def ports(self):
        return self.axi.ports() + [
            self.enable, self.audio_data, self.audio_valid, self.audio_ready,
            self.current_buffer, self.buffer_complete, self.underflow]

    def elaborate(self, platform):
        m = Module()

        # 16-word burst
        burst_len_log2 = 4
        burst_len = 2**burst_len_log2
        bytes_per_word_log2 = int(log2(self.bytes_per_word))

        # Calculate buffer and address parameters
        words_per_buffer = self.buffer_size_bytes // self.bytes_per_word
        words_per_buffer_log2 = int(log2(words_per_buffer))

        # Sample unpacking (from 64-bit words to individual samples)
        samples_per_word = self.samples_per_word
        if samples_per_word > 1:
            sample_buffer = Signal(self.axi_width)
            sample_count = Signal(range(samples_per_word))
            sample_available = Signal()

            m.d.comb += self.audio_data.eq(
                sample_buffer[:(self.num_channels * self.sample_width)])
            m.d.comb += self.audio_valid.eq(sample_available)

            with m.If(self.audio_ready & sample_available):
                with m.If(sample_count == samples_per_word - 1):
                    m.d.sync += [
                        sample_count.eq(0),
                        sample_available.eq(0),
                    ]
                with m.Else():
                    m.d.sync += [
                        sample_buffer.eq(sample_buffer >>
                                       (self.num_channels * self.sample_width)),
                        sample_count.eq(sample_count + 1),
                    ]
        else:
            sample_buffer = Signal(self.axi_width)
            sample_available = Signal()
            m.d.comb += [
                self.audio_data.eq(sample_buffer),
                self.audio_valid.eq(sample_available),
            ]

        # FIFO for buffering samples from DMA
        fifo_depth = 64
        fifo_depth_log2 = int(log2(fifo_depth))
        fifo_data = Array([Signal(self.axi_width, name=f'fifo_{i}')
                           for i in range(fifo_depth)])
        fifo_wr_ptr = Signal(fifo_depth_log2 + 1)
        fifo_rd_ptr = Signal(fifo_depth_log2 + 1)
        fifo_empty = Signal(init=1)
        fifo_full = Signal()

        fifo_count = Signal(fifo_depth_log2 + 1)
        m.d.comb += [
            fifo_count.eq(fifo_wr_ptr - fifo_rd_ptr),
            fifo_empty.eq(fifo_count == 0),
            fifo_full.eq(fifo_count >= fifo_depth - 1),
        ]

        # Read from FIFO to sample buffer
        need_data = Signal()
        if samples_per_word > 1:
            m.d.comb += need_data.eq(~sample_available)
        else:
            m.d.comb += need_data.eq(self.audio_ready & sample_available)

        with m.If(need_data & ~fifo_empty):
            m.d.sync += [
                sample_buffer.eq(fifo_data[fifo_rd_ptr[:fifo_depth_log2]]),
                fifo_rd_ptr.eq(fifo_rd_ptr + 1),
                sample_available.eq(1),
            ]
            if samples_per_word > 1:
                m.d.sync += sample_count.eq(0)

        with m.If(need_data & fifo_empty & self.enable):
            # Underflow condition
            m.d.sync += self.underflow.eq(1)

        # DMA state machine
        running = Signal()

        # Address generation
        buffer_index = Signal(self.num_buffers_log2)
        word_addr = Signal(words_per_buffer_log2)
        burst_count = Signal(burst_len_log2)

        # Calculate full AXI address
        full_addr = Signal(self.axi_awidth)
        m.d.comb += full_addr.eq(
            self.base_address +
            (buffer_index << (words_per_buffer_log2 + bytes_per_word_log2)) +
            (word_addr << bytes_per_word_log2))

        # AXI read address channel
        m.d.comb += [
            self.axi.araddr.eq(full_addr),
            self.axi.arlen.eq(burst_len - 1),
            self.axi.arsize.eq(bytes_per_word_log2),
            self.axi.arburst.eq(axi.AxiBurst.INCR),
            self.axi.arcache.eq(0b0011),
            self.axi.arprot.eq(0b0000),
            self.axi.arlock.eq(0),
        ]

        # Track outstanding bursts
        outstanding_bursts = Signal(3)
        max_outstanding = 4
        can_start_burst = Signal()
        m.d.comb += can_start_burst.eq(
            (outstanding_bursts < max_outstanding) &
            ~fifo_full &
            self.enable &
            running)

        # State machine for DMA transfers
        with m.FSM() as fsm:
            with m.State('IDLE'):
                with m.If(self.enable):
                    m.d.sync += [
                        running.eq(1),
                        buffer_index.eq(0),
                        word_addr.eq(0),
                        self.underflow.eq(0),
                    ]
                    m.next = 'PREFETCH'

            with m.State('PREFETCH'):
                # Prefetch data to fill FIFO initially
                with m.If(~self.enable):
                    m.d.sync += running.eq(0)
                    m.next = 'IDLE'
                with m.Elif(can_start_burst):
                    m.d.sync += self.axi.arvalid.eq(1)
                    m.next = 'ADDR'

            with m.State('ADDR'):
                with m.If(self.axi.ar_handshake()):
                    m.d.sync += [
                        self.axi.arvalid.eq(0),
                        self.axi.rready.eq(1),
                        burst_count.eq(0),
                        outstanding_bursts.eq(outstanding_bursts + 1),
                    ]
                    m.next = 'DATA'

            with m.State('DATA'):
                with m.If(self.axi.r_handshake()):
                    m.d.sync += [
                        fifo_data[fifo_wr_ptr[:fifo_depth_log2]].eq(self.axi.rdata),
                        fifo_wr_ptr.eq(fifo_wr_ptr + 1),
                        burst_count.eq(burst_count + 1),
                    ]

                    with m.If(self.axi.rlast):
                        m.d.sync += [
                            self.axi.rready.eq(0),
                            word_addr.eq(word_addr + burst_len),
                            outstanding_bursts.eq(outstanding_bursts - 1),
                        ]

                        # Check if buffer is complete
                        next_word_addr = Signal(len(word_addr) + 1)
                        m.d.comb += next_word_addr.eq(word_addr + burst_len)

                        with m.If(next_word_addr >= words_per_buffer):
                            # Buffer complete, move to next buffer
                            m.d.sync += [
                                word_addr.eq(0),
                                buffer_index.eq((buffer_index + 1) % self.num_buffers),
                                self.buffer_complete.eq(1),
                                self.current_buffer.eq(buffer_index),
                            ]
                        with m.Else():
                            m.d.sync += self.buffer_complete.eq(0)

                        m.next = 'PREFETCH'

        return m


def gen_verilog():
    """Generate Verilog for testing"""
    with open('audio_dma_read.v', 'w') as f:
        m = AudioDMARead(
            base_address=0x1B000000,
            num_buffers=4,
            buffer_size_bytes=256*1024,
            num_channels=2,
            name='audio_rx')
        f.write(
            amaranth.back.verilog.convert(
                m,
                name='audio_dma_read',
                ports=m.ports(),
                emit_src=False))

    with open('audio_dma_write.v', 'w') as f:
        m = AudioDMAWrite(
            base_address=0x1C000000,
            num_buffers=4,
            buffer_size_bytes=256*1024,
            num_channels=2,
            name='audio_tx')
        f.write(
            amaranth.back.verilog.convert(
                m,
                name='audio_dma_write',
                ports=m.ports(),
                emit_src=False))


if __name__ == '__main__':
    gen_verilog()
