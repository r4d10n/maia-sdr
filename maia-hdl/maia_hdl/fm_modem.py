#
# Copyright (C) 2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

import argparse

from amaranth import *
from amaranth.lib.cdc import FFSynchronizer, PulseSynchronizer
from amaranth.lib import enum
import amaranth.back.verilog

from .axi4_lite import Axi4LiteRegisterBridge
from .cdc import RegisterCDC
from .dma import DmaStreamWrite
from .pluto_platform import PlutoPlatform
from .register import Access, Field, Registers, Register, RegisterMap

# IP core version
_version = '0.1.0'


class FMModemConfig:
    """FM Modem configuration

    This class defines configuration parameters for the FM modem.
    """
    def __init__(self):
        # Platform identifier
        self.platform = 1

        # Channelizer configuration
        self.num_channels = 8  # Number of FM channels
        self.channelizer_taps = 256  # Polyphase filter taps per phase
        self.input_width = 16  # Input IQ sample width

        # FM demodulator configuration
        self.demod_width = 16  # Demodulator internal width
        self.audio_width = 16  # Output audio sample width
        self.deemph_tau = 50e-6  # De-emphasis time constant (50us for WFM)

        # Audio DMA configuration
        self.audio_dma_start = 0x0300_0000
        self.audio_dma_end = 0x1000_0000
        self.audio_buffer_size = 4096  # samples per channel

        # Clock configuration
        self.input_rate = 61.44e6  # Input sample rate (Hz)
        self.channel_rate = 256e3  # Per-channel sample rate (Hz)
        self.audio_rate = 48e3  # Audio output rate (Hz)

    def validate(self):
        """Validate configuration parameters"""
        assert self.platform >= 0 and self.platform < 256
        assert self.num_channels > 0 and self.num_channels <= 16
        assert self.num_channels.bit_count() == 1  # must be power of 2
        assert self.channelizer_taps > 0
        assert self.input_width > 0 and self.input_width <= 32
        assert self.audio_width > 0 and self.audio_width <= 32
        assert self.audio_dma_start < self.audio_dma_end
        assert (self.audio_dma_end - self.audio_dma_start) >= \
            (self.audio_buffer_size * self.num_channels * (self.audio_width // 8))


class PolyphaseChannelizer(Elaboratable):
    """Polyphase Channelizer

    Splits input IQ stream into M parallel channels using polyphase
    filtering and FFT.

    Parameters
    ----------
    num_channels : int
        Number of output channels (must be power of 2)
    taps_per_phase : int
        Number of filter taps per polyphase branch
    width_in : int
        Input sample width
    width_out : int
        Output sample width

    Attributes
    ----------
    re_in : Signal(signed(width_in)), in
        Input real part
    im_in : Signal(signed(width_in)), in
        Input imaginary part
    strobe_in : Signal(), in
        Input sample strobe
    re_out : Array of Signal(signed(width_out)), out
        Output real parts (one per channel)
    im_out : Array of Signal(signed(width_out)), out
        Output imaginary parts (one per channel)
    strobe_out : Signal(), out
        Output sample strobe (common for all channels)
    coeff_addr : Signal(), in
        Coefficient memory write address
    coeff_data : Signal(18), in
        Coefficient data to write
    coeff_wren : Signal(), in
        Coefficient write enable
    """
    def __init__(self, num_channels=8, taps_per_phase=32,
                 width_in=16, width_out=16):
        self.num_channels = num_channels
        self.taps_per_phase = taps_per_phase
        self.width_in = width_in
        self.width_out = width_out

        # Input interface
        self.re_in = Signal(signed(width_in))
        self.im_in = Signal(signed(width_in))
        self.strobe_in = Signal()

        # Output interface (arrays for each channel)
        self.re_out = Array([Signal(signed(width_out), name=f're_out_{i}')
                            for i in range(num_channels)])
        self.im_out = Array([Signal(signed(width_out), name=f'im_out_{i}')
                            for i in range(num_channels)])
        self.strobe_out = Signal()

        # Coefficient loading interface
        self.coeff_addr = Signal(range(num_channels * taps_per_phase))
        self.coeff_data = Signal(signed(18))
        self.coeff_wren = Signal()

    def elaborate(self, platform):
        m = Module()

        # TODO: Implement polyphase channelizer
        # This is a placeholder implementation that will be replaced
        # with actual polyphase filtering + FFT

        # For now, just replicate input to all channels
        with m.If(self.strobe_in):
            for i in range(self.num_channels):
                m.d.sync += [
                    self.re_out[i].eq(self.re_in),
                    self.im_out[i].eq(self.im_in),
                ]
            m.d.sync += self.strobe_out.eq(1)
        with m.Else():
            m.d.sync += self.strobe_out.eq(0)

        return m


class FMDemodulator(Elaboratable):
    """FM Demodulator

    Performs FM demodulation on a single channel using arctan approximation
    and de-emphasis filtering.

    Parameters
    ----------
    width_in : int
        Input IQ sample width
    width_out : int
        Output audio sample width
    sample_rate : float
        Input sample rate (Hz)
    audio_rate : float
        Output audio sample rate (Hz)
    tau : float
        De-emphasis time constant (seconds)

    Attributes
    ----------
    re_in : Signal(signed(width_in)), in
        Input real part
    im_in : Signal(signed(width_in)), in
        Input imaginary part
    strobe_in : Signal(), in
        Input sample strobe
    audio_out : Signal(signed(width_out)), out
        Output audio sample
    strobe_out : Signal(), out
        Output sample strobe
    squelch_threshold : Signal(16), in
        Squelch threshold (signal power)
    squelch_open : Signal(), out
        Squelch status (1=open, 0=closed)
    """
    def __init__(self, width_in=16, width_out=16,
                 sample_rate=256e3, audio_rate=48e3, tau=50e-6):
        self.width_in = width_in
        self.width_out = width_out
        self.sample_rate = sample_rate
        self.audio_rate = audio_rate
        self.tau = tau

        # Input interface
        self.re_in = Signal(signed(width_in))
        self.im_in = Signal(signed(width_in))
        self.strobe_in = Signal()

        # Output interface
        self.audio_out = Signal(signed(width_out))
        self.strobe_out = Signal()

        # Control interface
        self.squelch_threshold = Signal(16)
        self.squelch_open = Signal()

    def elaborate(self, platform):
        m = Module()

        # TODO: Implement FM demodulator with:
        # 1. Delay and multiply for frequency discrimination
        # 2. CORDIC arctan for phase extraction
        # 3. De-emphasis filter (1st order IIR)
        # 4. Decimation to audio rate
        # 5. Squelch based on signal power

        # Placeholder: pass through I channel as audio
        decimation = int(self.sample_rate / self.audio_rate)
        counter = Signal(range(decimation))

        with m.If(self.strobe_in):
            with m.If(counter == decimation - 1):
                m.d.sync += [
                    self.audio_out.eq(self.re_in),
                    self.strobe_out.eq(1),
                    counter.eq(0),
                    self.squelch_open.eq(1),
                ]
            with m.Else():
                m.d.sync += [
                    self.strobe_out.eq(0),
                    counter.eq(counter + 1),
                ]
        with m.Else():
            m.d.sync += self.strobe_out.eq(0)

        return m


class AudioMultiplexer(Elaboratable):
    """Audio Multiplexer

    Multiplexes audio from multiple FM channels into interleaved stream
    for DMA transfer.

    Parameters
    ----------
    num_channels : int
        Number of audio channels
    width : int
        Audio sample width

    Attributes
    ----------
    audio_in : Array of Signal(signed(width)), in
        Input audio samples (one per channel)
    strobe_in : Signal(), in
        Input sample strobe (common for all channels)
    enable : Array of Signal(), in
        Enable mask for each channel
    stream_data : Signal(64), out
        Output stream data
    stream_valid : Signal(), out
        Output stream valid
    stream_ready : Signal(), in
        Output stream ready
    """
    def __init__(self, num_channels=8, width=16):
        self.num_channels = num_channels
        self.width = width

        # Input interface
        self.audio_in = Array([Signal(signed(width), name=f'audio_in_{i}')
                              for i in range(num_channels)])
        self.strobe_in = Signal()
        self.enable = Array([Signal(name=f'enable_{i}')
                            for i in range(num_channels)])

        # Stream output interface
        samples_per_word = 64 // width
        self.stream_data = Signal(64)
        self.stream_valid = Signal()
        self.stream_ready = Signal()

    def elaborate(self, platform):
        m = Module()

        # Calculate samples per 64-bit word
        samples_per_word = 64 // self.width

        # Channel counter
        ch_counter = Signal(range(self.num_channels))
        # Word packing counter
        word_counter = Signal(range(samples_per_word))
        # Packed word buffer
        word_buffer = Signal(64)

        with m.If(self.strobe_in):
            # Pack sample into buffer
            sample = Signal(signed(self.width))
            m.d.comb += sample.eq(
                Mux(self.enable[ch_counter], self.audio_in[ch_counter], 0))

            word_offset = word_counter * self.width
            m.d.sync += word_buffer[word_offset:][:self.width].eq(sample)

            # Advance counters
            with m.If(word_counter == samples_per_word - 1):
                # Word is complete, send to stream
                m.d.sync += [
                    self.stream_data.eq(word_buffer),
                    self.stream_valid.eq(1),
                    word_counter.eq(0),
                ]
            with m.Else():
                m.d.sync += [
                    word_counter.eq(word_counter + 1),
                    self.stream_valid.eq(0),
                ]

            # Advance channel counter
            with m.If(ch_counter == self.num_channels - 1):
                m.d.sync += ch_counter.eq(0)
            with m.Else():
                m.d.sync += ch_counter.eq(ch_counter + 1)

        # Clear valid when data is consumed
        with m.If(self.stream_valid & self.stream_ready):
            m.d.sync += self.stream_valid.eq(0)

        return m


class FMModem(Elaboratable):
    """FM Modem top level

    This elaboratable is the top-level FM modem IP core that integrates:
    - Polyphase channelizer for multi-channel reception
    - Multiple FM demodulators (one per channel)
    - Audio multiplexer and DMA for audio output
    - AXI4-Lite register interface for control
    - Clock domain crossings

    Parameters
    ----------
    config : FMModemConfig
        Configuration parameters
    """
    def __init__(self, config=FMModemConfig()):
        config.validate()
        self.config = config

        # Clock domains
        self.s_axi_lite = ClockDomain()
        self.sampling = ClockDomain()
        self.sync = ClockDomain()

        # AXI4-Lite interface
        self.axi4_awidth = 4
        self.axi4lite = Axi4LiteRegisterBridge(
            self.axi4_awidth, name='s_axi_lite')

        # Control registers
        self.control_registers = Registers(
            'control',
            {
                0b00: Register(
                    'product_id', [
                        Field('product_id', Access.R, 32, 0x464d4d44)  # 'FMMD'
                    ]),
                0b01: Register('version', [
                    Field('bugfix', Access.R, 8,
                          int(_version.split('.')[2])),
                    Field('minor', Access.R, 8,
                          int(_version.split('.')[1])),
                    Field('major', Access.R, 8,
                          int(_version.split('.')[0])),
                    Field('platform', Access.R, 8, config.platform),
                ]),
                0b10: Register('control', [
                    Field('reset', Access.RW, 1, 1),
                    Field('enable', Access.RW, 1, 0),
                ]),
                0b11: Register('interrupts', [
                    Field('audio_dma', Access.Rsticky, 1, 0),
                ], interrupt=True),
            },
            2)

        # FM modem registers
        self.fm_registers = Registers(
            'fm',
            {
                0b0000: Register('channel_enable', [
                    Field('channel_mask', Access.RW, config.num_channels, 0),
                ]),
                0b0001: Register('squelch', [
                    Field('threshold', Access.RW, 16, 0),
                    Field('ch0_open', Access.R, 1, 0),
                    Field('ch1_open', Access.R, 1, 0),
                    Field('ch2_open', Access.R, 1, 0),
                    Field('ch3_open', Access.R, 1, 0),
                    Field('ch4_open', Access.R, 1, 0),
                    Field('ch5_open', Access.R, 1, 0),
                    Field('ch6_open', Access.R, 1, 0),
                    Field('ch7_open', Access.R, 1, 0),
                ]),
                0b0010: Register('channelizer_coeff_addr', [
                    Field('addr', Access.RW, 12, 0),
                ]),
                0b0011: Register('channelizer_coeff', [
                    Field('wren', Access.Wpulse, 1, 0),
                    Field('data', Access.RW, 18, 0),
                ]),
                0b0100: Register('audio_dma_control', [
                    Field('start', Access.Wpulse, 1, 0),
                    Field('stop', Access.Wpulse, 1, 0),
                    Field('running', Access.R, 1, 0),
                ]),
                0b0101: Register('audio_dma_address', [
                    Field('next_address', Access.R, 32, 0),
                ]),
                0b0110: Register('status', [
                    Field('channelizer_overflow', Access.R, 1, 0),
                    Field('demod_overflow', Access.R, 8, 0),
                ]),
            },
            3)

        # Register map
        metadata = {
            'vendor': 'Daniel Estevez',
            'vendorID': 'destevez.net',
            'name': 'FM Modem',
            'series': 'Maia SDR',
            'version': _version,
            'description': f'FM Modem IP core (platform {config.platform})',
            'licenseText': ('SPDX-License-Identifier: MIT '
                            'Copyright (C) Daniel Estevez 2025'),
        }
        self.register_map = RegisterMap({
            0x0: self.control_registers,
            0x10: self.fm_registers,
        }, metadata)

        # Channelizer
        self.channelizer = PolyphaseChannelizer(
            num_channels=config.num_channels,
            taps_per_phase=config.channelizer_taps,
            width_in=config.input_width,
            width_out=config.demod_width)

        # FM demodulators (one per channel)
        self.demodulators = [
            FMDemodulator(
                width_in=config.demod_width,
                width_out=config.audio_width,
                sample_rate=config.channel_rate,
                audio_rate=config.audio_rate,
                tau=config.deemph_tau)
            for _ in range(config.num_channels)]

        # Audio multiplexer
        self.audio_mux = AudioMultiplexer(
            num_channels=config.num_channels,
            width=config.audio_width)

        # Audio DMA
        self.audio_dma = DmaStreamWrite(
            config.audio_dma_start,
            config.audio_dma_end,
            width=64,
            name='m_axi_audio')

        # Top-level I/O
        self.iq_in_width = config.input_width
        self.re_in = Signal(signed(self.iq_in_width))
        self.im_in = Signal(signed(self.iq_in_width))
        self.strobe_in = Signal()
        self.interrupt_out = Signal()

    def ports(self):
        """Return list of ports for Verilog generation"""
        return (
            self.axi4lite.axi.ports()
            + self.audio_dma.axi.ports()
            + [
                self.re_in,
                self.im_in,
                self.strobe_in,
                self.interrupt_out,
                self.s_axi_lite.clk,
                self.s_axi_lite.rst,
                self.sampling.clk,
                self.sync.clk,
                self.sync.rst,
            ]
        )

    def svd(self):
        """Generate SVD (System View Description) for registers"""
        return self.register_map.svd()

    def elaborate(self, platform):
        m = Module()

        # Add clock domains
        m.domains += [
            self.s_axi_lite,
            self.sampling,
            self.sync,
        ]

        # AXI4-Lite interface (s_axi_lite domain)
        s_axi_lite_renamer = DomainRenamer({'sync': 's_axi_lite'})
        m.submodules.axi4lite = s_axi_lite_renamer(self.axi4lite)
        m.submodules.control_registers = s_axi_lite_renamer(
            self.control_registers)

        # FM registers (sync domain) with CDC
        m.submodules.fm_registers = self.fm_registers
        m.submodules.fm_registers_cdc = fm_registers_cdc = RegisterCDC(
            's_axi_lite', 'sync', self.fm_registers.aw)

        # Channelizer (sync domain)
        m.submodules.channelizer = self.channelizer

        # FM demodulators (sync domain)
        for i, demod in enumerate(self.demodulators):
            m.submodules[f'demod_{i}'] = demod

        # Audio multiplexer (sync domain)
        m.submodules.audio_mux = self.audio_mux

        # Audio DMA (sync domain)
        sync_dma_renamer = DomainRenamer({'sync': 'sync'})
        m.submodules.audio_dma = sync_dma_renamer(self.audio_dma)

        # Input sampling CDC: sampling -> sync
        re_in_sync = Signal(signed(self.iq_in_width))
        im_in_sync = Signal(signed(self.iq_in_width))
        strobe_in_sync = Signal()

        # Simple 2-FF synchronizer for strobe
        m.submodules.strobe_sync = strobe_sync = FFSynchronizer(
            self.strobe_in, strobe_in_sync, o_domain='sync', stages=2)

        # Register data on strobe in sampling domain, then sync to sync domain
        re_sampled = Signal(signed(self.iq_in_width))
        im_sampled = Signal(signed(self.iq_in_width))
        with m.If(self.strobe_in):
            m.d.sampling += [
                re_sampled.eq(self.re_in),
                im_sampled.eq(self.im_in),
            ]
        m.submodules.re_sync = FFSynchronizer(
            re_sampled, re_in_sync, o_domain='sync', stages=2)
        m.submodules.im_sync = FFSynchronizer(
            im_sampled, im_in_sync, o_domain='sync', stages=2)

        # Connect input to channelizer
        m.d.comb += [
            self.channelizer.re_in.eq(re_in_sync),
            self.channelizer.im_in.eq(im_in_sync),
            self.channelizer.strobe_in.eq(strobe_in_sync),
            self.channelizer.coeff_addr.eq(
                self.fm_registers['channelizer_coeff_addr']['addr']),
            self.channelizer.coeff_data.eq(
                self.fm_registers['channelizer_coeff']['data']),
            self.channelizer.coeff_wren.eq(
                self.fm_registers['channelizer_coeff']['wren']),
        ]

        # Connect channelizer outputs to demodulators
        squelch_threshold = self.fm_registers['squelch']['threshold']
        for i, demod in enumerate(self.demodulators):
            m.d.comb += [
                demod.re_in.eq(self.channelizer.re_out[i]),
                demod.im_in.eq(self.channelizer.im_out[i]),
                demod.strobe_in.eq(self.channelizer.strobe_out),
                demod.squelch_threshold.eq(squelch_threshold),
            ]
            # Connect squelch status to register
            if i < 8:
                m.d.comb += self.fm_registers['squelch'][f'ch{i}_open'].eq(
                    demod.squelch_open)

        # Connect demodulator outputs to audio multiplexer
        channel_mask = self.fm_registers['channel_enable']['channel_mask']
        for i, demod in enumerate(self.demodulators):
            m.d.comb += [
                self.audio_mux.audio_in[i].eq(demod.audio_out),
                self.audio_mux.enable[i].eq(channel_mask[i]),
            ]

        # Use first demodulator's strobe for audio mux
        m.d.comb += self.audio_mux.strobe_in.eq(
            self.demodulators[0].strobe_out)

        # Connect audio multiplexer to DMA
        m.d.comb += [
            self.audio_dma.stream_data.eq(self.audio_mux.stream_data),
            self.audio_dma.stream_valid.eq(self.audio_mux.stream_valid),
            self.audio_mux.stream_ready.eq(self.audio_dma.stream_ready),
            self.audio_dma.start.eq(
                self.fm_registers['audio_dma_control']['start']),
            self.audio_dma.stop.eq(
                self.fm_registers['audio_dma_control']['stop']),
            self.fm_registers['audio_dma_control']['running'].eq(
                ~self.audio_dma.finished),
            self.fm_registers['audio_dma_address']['next_address'].eq(
                self.audio_dma.next_address),
        ]

        # Register bus routing (s_axi_lite domain)
        address = Signal(self.axi4_awidth, reset_less=True)
        wdata = Signal(32, reset_less=True)
        fm_regs_select = self.axi4lite.address[3] == 1
        control_regs_select = self.axi4lite.address[3] == 0

        m.d.s_axi_lite += [
            self.axi4lite.rdata.eq(self.control_registers.rdata
                                   | fm_registers_cdc.i_rdata),
            self.axi4lite.rdone.eq(self.control_registers.rdone
                                   | fm_registers_cdc.i_rdone),
            self.axi4lite.wdone.eq(self.control_registers.wdone
                                   | fm_registers_cdc.i_wdone),
            self.control_registers.ren.eq(
                self.axi4lite.ren & control_regs_select),
            self.control_registers.wstrobe.eq(
                Mux(control_regs_select, self.axi4lite.wstrobe, 0)),
            fm_registers_cdc.i_ren.eq(
                self.axi4lite.ren & fm_regs_select),
            fm_registers_cdc.i_wstrobe.eq(
                Mux(fm_regs_select, self.axi4lite.wstrobe, 0)),
            address.eq(self.axi4lite.address),
            wdata.eq(self.axi4lite.wdata),
        ]

        m.d.comb += [
            self.control_registers.address.eq(address),
            self.control_registers.wdata.eq(wdata),
            fm_registers_cdc.i_address.eq(address),
            fm_registers_cdc.i_wdata.eq(wdata),
        ]

        # FM registers in sync domain
        m.d.comb += [
            self.fm_registers.ren.eq(fm_registers_cdc.o_ren),
            self.fm_registers.wstrobe.eq(fm_registers_cdc.o_wstrobe),
            self.fm_registers.address.eq(fm_registers_cdc.o_address),
            self.fm_registers.wdata.eq(fm_registers_cdc.o_wdata),
            fm_registers_cdc.o_rdone.eq(self.fm_registers.rdone),
            fm_registers_cdc.o_wdone.eq(self.fm_registers.wdone),
            fm_registers_cdc.o_rdata.eq(self.fm_registers.rdata),
        ]

        # Internal resets
        for internal in ['sync', 'sampling']:
            setattr(m.submodules, f'{internal}_rst', FFSynchronizer(
                self.control_registers['control']['reset'],
                ResetSignal(internal), o_domain=internal,
                init=1))

        # Interrupt handling (s_axi_lite domain)
        m.submodules.sync_audio_interrupt = sync_audio_interrupt = \
            PulseSynchronizer(i_domain='sync', o_domain='s_axi_lite')

        m.d.comb += [
            sync_audio_interrupt.i.eq(self.audio_dma.finished),
            self.control_registers['interrupts']['audio_dma'].eq(
                sync_audio_interrupt.o),
            self.interrupt_out.eq(self.control_registers['interrupts'].interrupt),
        ]

        return m


def write_svd(path, config=FMModemConfig()):
    """Write SVD (System View Description) file"""
    top = FMModem(config)
    with open(path, 'wb') as f:
        f.write(top.svd())


def write_tcl(path, version=_version):
    """Write TCL script for IP core packaging"""
    tcl_script = f"""# Package FM Modem IP core

create_project fm_modem . -force
add_files fm_modem.v
set_property top top [current_fileset]
load_features ipservices
ipx::package_project -import_files -root_dir . -vendor maia-sdr.org -library user -taxonomy /Maia-SDR -force
set_property name fm_modem [ipx::current_core]
set_property library fm_modem [ipx::current_core]
set_property display_name {{FM Modem}} [ipx::current_core]
set_property description "FM Modem for Maia SDR" [ipx::current_core]
set_property vendor_display_name {{Maia SDR}} [ipx::current_core]
set_property company_url {{https://maia-sdr.org}} [ipx::current_core]
set_property version {version} [ipx::current_core]

# sampling_clk interface
ipx::add_bus_interface sampling_clk [ipx::current_core]
set_property abstraction_type_vlnv xilinx.com:signal:clock_rtl:1.0 \\
    [ipx::get_bus_interfaces sampling_clk -of_objects [ipx::current_core]]
set_property bus_type_vlnv xilinx.com:signal:clock:1.0 \\
    [ipx::get_bus_interfaces sampling_clk -of_objects [ipx::current_core]]
ipx::add_bus_parameter FREQ_HZ [ipx::get_bus_interfaces sampling_clk -of_objects [ipx::current_core]]
ipx::add_port_map CLK [ipx::get_bus_interfaces sampling_clk -of_objects [ipx::current_core]]
set_property physical_name sampling_clk [ipx::get_port_maps CLK \\
    -of_objects [ipx::get_bus_interfaces sampling_clk -of_objects [ipx::current_core]]]

# clk interface (sync domain)
ipx::add_bus_interface clk [ipx::current_core]
set_property abstraction_type_vlnv xilinx.com:signal:clock_rtl:1.0 \\
    [ipx::get_bus_interfaces clk -of_objects [ipx::current_core]]
set_property bus_type_vlnv xilinx.com:signal:clock:1.0 \\
    [ipx::get_bus_interfaces clk -of_objects [ipx::current_core]]
ipx::add_bus_parameter FREQ_HZ [ipx::get_bus_interfaces clk -of_objects [ipx::current_core]]
ipx::add_port_map CLK [ipx::get_bus_interfaces clk -of_objects [ipx::current_core]]
set_property physical_name clk [ipx::get_port_maps CLK \\
    -of_objects [ipx::get_bus_interfaces clk -of_objects [ipx::current_core]]]

# rst output
ipx::add_bus_parameter POLARITY [ipx::get_bus_interfaces rst -of_objects [ipx::current_core]]
set_property value ACTIVE_HIGH \\
    [ipx::get_bus_parameters POLARITY -of_objects \\
         [ipx::get_bus_interfaces rst -of_objects [ipx::current_core]]]

# s_axi_lite_clk interface
ipx::add_bus_interface s_axi_lite_clk [ipx::current_core]
set_property abstraction_type_vlnv xilinx.com:signal:clock_rtl:1.0 \\
    [ipx::get_bus_interfaces s_axi_lite_clk -of_objects [ipx::current_core]]
set_property bus_type_vlnv xilinx.com:signal:clock:1.0 \\
    [ipx::get_bus_interfaces s_axi_lite_clk -of_objects [ipx::current_core]]
ipx::add_bus_parameter FREQ_HZ [ipx::get_bus_interfaces s_axi_lite_clk -of_objects [ipx::current_core]]
ipx::add_port_map CLK [ipx::get_bus_interfaces s_axi_lite_clk -of_objects [ipx::current_core]]
set_property physical_name s_axi_lite_clk [ipx::get_port_maps CLK \\
    -of_objects [ipx::get_bus_interfaces s_axi_lite_clk -of_objects [ipx::current_core]]]

# s_axi_lite_rst interface
ipx::add_bus_interface s_axi_lite_rst [ipx::current_core]
set_property abstraction_type_vlnv xilinx.com:signal:reset_rtl:1.0 \\
    [ipx::get_bus_interfaces s_axi_lite_rst -of_objects [ipx::current_core]]
set_property bus_type_vlnv xilinx.com:signal:reset:1.0 \\
    [ipx::get_bus_interfaces s_axi_lite_rst -of_objects [ipx::current_core]]
ipx::add_bus_parameter POLARITY [ipx::get_bus_interfaces s_axi_lite_rst -of_objects [ipx::current_core]]
set_property value ACTIVE_HIGH [ipx::get_bus_parameters POLARITY -of_objects \\
    [ipx::get_bus_interfaces s_axi_lite_rst -of_objects [ipx::current_core]]]

# associate s_axi_lite and m_axi_audio to s_axi_lite_clk
ipx::associate_bus_interfaces -busif s_axi_lite -clock clk -remove [ipx::current_core]
ipx::associate_bus_interfaces -busif s_axi_lite -clock s_axi_lite_clk [ipx::current_core]
ipx::associate_bus_interfaces -busif m_axi_audio -clock clk -remove [ipx::current_core]
ipx::associate_bus_interfaces -busif m_axi_audio -clock clk [ipx::current_core]

# interrupt
ipx::add_bus_interface interrupt [ipx::current_core]
set_property abstraction_type_vlnv xilinx.com:signal:interrupt_rtl:1.0 \\
    [ipx::get_bus_interfaces interrupt -of_objects [ipx::current_core]]
set_property bus_type_vlnv xilinx.com:signal:interrupt:1.0 \\
    [ipx::get_bus_interfaces interrupt -of_objects [ipx::current_core]]
set_property interface_mode master \\
    [ipx::get_bus_interfaces interrupt -of_objects [ipx::current_core]]
ipx::add_port_map INTERRUPT \\
    [ipx::get_bus_interfaces interrupt -of_objects [ipx::current_core]]
set_property physical_name interrupt_out \\
    [ipx::get_port_maps INTERRUPT \\
         -of_objects [ipx::get_bus_interfaces interrupt -of_objects [ipx::current_core]]]

ipx::create_xgui_files [ipx::current_core]
ipx::save_core [ipx::current_core]
"""
    with open(path, 'w') as f:
        f.write(tcl_script)


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--num-channels', type=int, default=8,
        help='Number of FM channels [default=%(default)r]')
    parser.add_argument(
        '--svd', action='store_true',
        help='Generate SVD file instead of Verilog')
    parser.add_argument(
        '--tcl', action='store_true',
        help='Generate TCL packaging script')
    parser.add_argument(
        'output_file', help='Output file')
    return parser.parse_args()


def main():
    args = parse_args()

    config = FMModemConfig()
    config.num_channels = args.num_channels

    if args.svd:
        write_svd(args.output_file, config)
    elif args.tcl:
        write_tcl(args.output_file)
    else:
        top = FMModem(config)
        platform = PlutoPlatform()
        with open(args.output_file, 'w') as f:
            f.write(amaranth.back.verilog.convert(
                top, platform=platform, ports=top.ports()))


if __name__ == '__main__':
    main()
