#
# Copyright (C) 2022-2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""FM Modem Register Interface

This module implements the register interface for the wideband multichannel
FM modem system, including control registers, status registers, and DMA
configuration registers.

The register map is based on the FM Modem Specification (section 2.6).
"""

from amaranth import *
import amaranth.back.verilog

from .axi4_lite import Axi4LiteRegisterBridge
from .cdc import RegisterCDC
from .register import Access, Field, Registers, Register, RegisterMap

# FM Modem version
_fm_modem_version = '0.1.0'


class FmModemRegisters(Elaboratable):
    """FM Modem Register Interface

    This elaboratable provides the complete register interface for the FM modem,
    including control registers in the s_axi_lite domain and DSP configuration
    registers in the sync domain with clock domain crossing.

    Parameters
    ----------
    config : FmModemConfig (optional)
        Configuration object for the FM modem. If not provided, defaults are used.

    Attributes
    ----------
    s_axi_lite : ClockDomain
        AXI4-Lite clock domain for register access
    sync : ClockDomain
        Synchronous clock domain for DSP operations
    axi4lite : Axi4LiteRegisterBridge
        AXI4-Lite to register bus bridge
    control_registers : Registers
        Control and status registers (s_axi_lite domain)
    dsp_registers : Registers
        DSP configuration registers (sync domain with CDC)
    interrupt_out : Signal(), out
        Interrupt output signal
    """

    def __init__(self, config=None):
        self.config = config
        self.axi4_awidth = 5  # Address width for register addressing

        # Clock domains
        self.s_axi_lite = ClockDomain()
        self.sync = ClockDomain()

        # AXI4-Lite bridge
        self.axi4lite = Axi4LiteRegisterBridge(
            self.axi4_awidth, name='s_axi_lite')

        # Control registers (s_axi_lite domain)
        self.control_registers = self._create_control_registers()

        # DSP registers (sync domain with CDC)
        self.dsp_registers = self._create_dsp_registers()

        # Interrupt output
        self.interrupt_out = Signal()

        # Create register map for SVD generation
        metadata = {
            'vendor': 'Daniel Estevez',
            'vendorID': 'destevez.net',
            'name': 'Maia SDR FM Modem',
            'series': 'Maia SDR',
            'version': _fm_modem_version,
            'description': 'Wideband Multichannel FM Modem',
            'licenseText': ('SPDX-License-Identifier: MIT '
                            'Copyright (C) Daniel Estevez 2022-2025'),
        }
        self.register_map = RegisterMap({
            0x0: self.control_registers,
            0x80: self.dsp_registers,  # DSP registers at offset 0x80 bytes
        }, metadata)

    def _create_control_registers(self):
        """Create control and status registers (s_axi_lite domain)"""
        return Registers(
            'fm_modem_control',
            {
                # 0x00: FM_CONTROL
                0x00: Register(
                    'fm_control', [
                        Field('rx_enable', Access.RW, 1, 0),
                        Field('tx_enable', Access.RW, 1, 0),
                        Field('reset', Access.RW, 1, 1),
                        Field('_reserved_3', Access.R, 1, 0),
                        Field('num_channels', Access.RW, 4, 8),
                    ]),

                # 0x04: FM_STATUS
                0x01: Register(
                    'fm_status', [
                        Field('rx_active', Access.R, 1, 0),
                        Field('tx_active', Access.R, 1, 0),
                        Field('_reserved_2_7', Access.R, 6, 0),
                        Field('active_channels', Access.R, 8, 0),
                    ]),

                # 0x14: AUDIO_DMA_RX_ADDR
                0x05: Register(
                    'audio_dma_rx_addr', [
                        Field('base_addr', Access.RW, 32, 0x1B000000),
                    ]),

                # 0x18: AUDIO_DMA_RX_SIZE
                0x06: Register(
                    'audio_dma_rx_size', [
                        Field('buffer_size', Access.RW, 32, 0x40000),  # 256 KB default
                    ]),

                # 0x1C: AUDIO_DMA_RX_STATUS
                0x07: Register(
                    'audio_dma_rx_status', [
                        Field('current_buffer', Access.R, 8, 0),
                        Field('overflow', Access.R, 1, 0),
                    ]),

                # 0x20: AUDIO_DMA_TX_ADDR
                0x08: Register(
                    'audio_dma_tx_addr', [
                        Field('base_addr', Access.RW, 32, 0x1C000000),
                    ]),

                # 0x24: AUDIO_DMA_TX_SIZE
                0x09: Register(
                    'audio_dma_tx_size', [
                        Field('buffer_size', Access.RW, 32, 0x40000),  # 256 KB default
                    ]),

                # 0x28: AUDIO_DMA_TX_STATUS
                0x0A: Register(
                    'audio_dma_tx_status', [
                        Field('current_buffer', Access.R, 8, 0),
                        Field('underflow', Access.R, 1, 0),
                    ]),

                # 0x74: INTERRUPT_STATUS (Rsticky)
                0x1D: Register(
                    'interrupt_status', [
                        Field('rx_buffer_ready', Access.Rsticky, 1, 0),
                        Field('tx_buffer_empty', Access.Rsticky, 1, 0),
                        Field('overflow', Access.Rsticky, 1, 0),
                        Field('underflow', Access.Rsticky, 1, 0),
                    ], interrupt=True),

                # 0x78: INTERRUPT_ENABLE
                0x1E: Register(
                    'interrupt_enable', [
                        Field('rx_buffer_ready', Access.RW, 1, 0),
                        Field('tx_buffer_empty', Access.RW, 1, 0),
                        Field('overflow', Access.RW, 1, 1),
                        Field('underflow', Access.RW, 1, 1),
                    ]),
            },
            5)  # 5-bit address width for control registers

    def _create_dsp_registers(self):
        """Create DSP configuration registers (sync domain)"""
        registers = {
            # 0x08: CHANNELIZER_CONFIG (offset from base 0x80 = 0x88)
            0x02: Register(
                'channelizer_config', [
                    Field('M', Access.RW, 8, 32),  # Number of channels
                    Field('L', Access.RW, 8, 16),  # Filter length per branch
                    Field('bypass', Access.RW, 1, 0),
                ]),

            # 0x0C: FM_DEMOD_CONFIG (offset from base 0x80 = 0x8C)
            0x03: Register(
                'fm_demod_config', [
                    Field('deviation', Access.RW, 16, 75000),  # ±75 kHz default
                    Field('deemph_mode', Access.RW, 2, 0),  # 0=off, 1=50us, 2=75us
                    Field('narrowband', Access.RW, 1, 0),
                ]),

            # 0x10: FM_MOD_CONFIG (offset from base 0x80 = 0x90)
            0x04: Register(
                'fm_mod_config', [
                    Field('deviation', Access.RW, 16, 75000),  # ±75 kHz default
                    Field('preemph_mode', Access.RW, 2, 0),  # 0=off, 1=50us, 2=75us
                ]),

            # 0x70: CHANNEL_ENABLE (offset from base 0x80 = 0xF0)
            0x1C: Register(
                'channel_enable', [
                    Field('enable_bitmap', Access.RW, 16, 0x00FF),  # 8 channels enabled by default
                ]),
        }

        # Add CHANNEL_FREQ_0 through CHANNEL_FREQ_15 (0x2C-0x6C)
        # Offset from base 0x80: 0xAC - 0xEC (word addresses 0x0B - 0x1B)
        for ch in range(16):
            word_addr = 0x0B + ch
            registers[word_addr] = Register(
                f'channel_freq_{ch}', [
                    Field('frequency', Access.RW, 32, 0),
                ])

        return Registers('fm_modem_dsp', registers, 5)

    def ports(self):
        """Return list of ports for Verilog generation"""
        return (
            self.axi4lite.axi.ports()
            + [
                self.interrupt_out,
                self.s_axi_lite.clk,
                self.s_axi_lite.rst,
                self.sync.clk,
                self.sync.rst,
            ]
        )

    def svd(self):
        """Generate SVD (System View Description) XML for PAC generation"""
        return self.register_map.svd()

    def elaborate(self, platform):
        m = Module()

        # Add clock domains
        m.domains += [self.s_axi_lite, self.sync]

        # AXI4-Lite bridge (s_axi_lite domain)
        s_axi_lite_renamer = DomainRenamer({'sync': 's_axi_lite'})
        m.submodules.axi4lite = s_axi_lite_renamer(self.axi4lite)

        # Control registers (s_axi_lite domain)
        m.submodules.control_registers = s_axi_lite_renamer(
            self.control_registers)

        # DSP registers (sync domain)
        m.submodules.dsp_registers = self.dsp_registers

        # Clock domain crossing for DSP registers
        m.submodules.dsp_registers_cdc = dsp_registers_cdc = RegisterCDC(
            's_axi_lite', 'sync', self.dsp_registers.aw)

        # Register address decoding
        # Control registers: addresses 0x00-0x7C (word addresses 0x00-0x1F)
        # DSP registers: addresses 0x80-0xFC (word addresses 0x20-0x3F)
        address = Signal(self.axi4_awidth, reset_less=True)
        wdata = Signal(32, reset_less=True)

        # Select signal: bit 5 of word address distinguishes control vs DSP registers
        dsp_regs_select = self.axi4lite.address[4] == 1
        control_regs_select = ~dsp_regs_select

        # AXI4-Lite to register bus connections (s_axi_lite domain)
        m.d.s_axi_lite += [
            # Multiplex read data and done signals
            self.axi4lite.rdata.eq(
                self.control_registers.rdata | dsp_registers_cdc.i_rdata),
            self.axi4lite.rdone.eq(
                self.control_registers.rdone | dsp_registers_cdc.i_rdone),
            self.axi4lite.wdone.eq(
                self.control_registers.wdone | dsp_registers_cdc.i_wdone),

            # Control registers access
            self.control_registers.ren.eq(
                self.axi4lite.ren & control_regs_select),
            self.control_registers.wstrobe.eq(
                Mux(control_regs_select, self.axi4lite.wstrobe, 0)),

            # DSP registers access (through CDC)
            dsp_registers_cdc.i_ren.eq(
                self.axi4lite.ren & dsp_regs_select),
            dsp_registers_cdc.i_wstrobe.eq(
                Mux(dsp_regs_select, self.axi4lite.wstrobe, 0)),

            # Address and data
            address.eq(self.axi4lite.address),
            wdata.eq(self.axi4lite.wdata),
        ]

        m.d.comb += [
            # Control registers
            self.control_registers.address.eq(address),
            self.control_registers.wdata.eq(wdata),

            # DSP registers (through CDC)
            dsp_registers_cdc.i_address.eq(address[:self.dsp_registers.aw]),
            dsp_registers_cdc.i_wdata.eq(wdata),
        ]

        # DSP registers in sync domain
        m.d.comb += [
            self.dsp_registers.ren.eq(dsp_registers_cdc.o_ren),
            self.dsp_registers.wstrobe.eq(dsp_registers_cdc.o_wstrobe),
            self.dsp_registers.address.eq(dsp_registers_cdc.o_address),
            self.dsp_registers.wdata.eq(dsp_registers_cdc.o_wdata),
            dsp_registers_cdc.o_rdone.eq(self.dsp_registers.rdone),
            dsp_registers_cdc.o_wdone.eq(self.dsp_registers.wdone),
            dsp_registers_cdc.o_rdata.eq(self.dsp_registers.rdata),
        ]

        # Interrupt generation (s_axi_lite domain)
        interrupts_reg = self.control_registers['interrupt_status']
        interrupt_enable = self.control_registers['interrupt_enable']

        # Generate interrupt when any enabled interrupt is active
        m.d.comb += [
            self.interrupt_out.eq(
                (interrupts_reg['rx_buffer_ready'] &
                 interrupt_enable['rx_buffer_ready']) |
                (interrupts_reg['tx_buffer_empty'] &
                 interrupt_enable['tx_buffer_empty']) |
                (interrupts_reg['overflow'] &
                 interrupt_enable['overflow']) |
                (interrupts_reg['underflow'] &
                 interrupt_enable['underflow'])
            ),
        ]

        return m


def write_svd(path):
    """Generate SVD file for the FM modem registers

    This function creates an SVD (System View Description) file that can be
    used to generate a Peripheral Access Crate (PAC) for Rust firmware.

    Parameters
    ----------
    path : str
        Output path for the SVD file
    """
    top = FmModemRegisters()
    with open(path, 'wb') as f:
        f.write(top.svd())


def main():
    """Generate Verilog and SVD files"""
    import argparse

    parser = argparse.ArgumentParser(
        description='FM Modem Register Interface Generator')
    parser.add_argument(
        '--verilog',
        help='Output Verilog file path')
    parser.add_argument(
        '--svd',
        help='Output SVD file path')

    args = parser.parse_args()

    top = FmModemRegisters()

    if args.verilog:
        with open(args.verilog, 'w') as f:
            f.write(amaranth.back.verilog.convert(
                top, ports=top.ports()))
        print(f'Generated Verilog: {args.verilog}')

    if args.svd:
        write_svd(args.svd)
        print(f'Generated SVD: {args.svd}')

    # Print register summary
    print('\nFM Modem Register Summary:')
    print('=' * 80)
    print('Control Registers (s_axi_lite domain):')
    for addr, reg in sorted(top.control_registers.registers.items()):
        byte_addr = addr * 4
        print(f'  0x{byte_addr:02X}: {reg.name}')

    print('\nDSP Registers (sync domain with CDC):')
    for addr, reg in sorted(top.dsp_registers.registers.items()):
        byte_addr = 0x80 + (addr * 4)
        print(f'  0x{byte_addr:02X}: {reg.name}')

    print(f'\nTotal register map size: 0x{top.register_map.size:X} bytes')


if __name__ == '__main__':
    main()
