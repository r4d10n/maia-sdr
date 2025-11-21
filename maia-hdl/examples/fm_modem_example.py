#!/usr/bin/env python3
#
# FM Modem Example Usage
#
# This example demonstrates how to instantiate and configure the FM Modem
# module for different use cases.
#

import sys
import os

# Add parent directory to path to import maia_hdl modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

try:
    from amaranth import *
    from amaranth.back import verilog
    from maia_hdl.fm_modem import FMModem, FMModemConfig
    AMARANTH_AVAILABLE = True
except ImportError:
    print("Note: Amaranth not installed. This example shows configuration only.")
    AMARANTH_AVAILABLE = False
    from maia_hdl.fm_modem import FMModemConfig


def example_8channel_wfm():
    """
    8-channel Wideband FM (WFM) receiver configuration
    Suitable for monitoring multiple FM broadcast stations
    """
    print("\n=== 8-Channel WFM Receiver ===")

    config = FMModemConfig()
    config.num_channels = 8
    config.channelizer_taps = 256
    config.input_width = 16
    config.demod_width = 16
    config.audio_width = 16
    config.deemph_tau = 50e-6  # 50 µs (North America)

    # Sample rates
    config.input_rate = 61.44e6    # 61.44 MSPS input
    config.channel_rate = 256e3     # 256 kHz per channel
    config.audio_rate = 48e3        # 48 kHz audio output

    # Memory allocation
    config.audio_dma_start = 0x0300_0000
    config.audio_dma_end = 0x1000_0000
    config.audio_buffer_size = 8192  # samples per channel

    config.validate()

    print(f"  Channels: {config.num_channels}")
    print(f"  Input rate: {config.input_rate/1e6:.2f} MSPS")
    print(f"  Channel rate: {config.channel_rate/1e3:.1f} kHz")
    print(f"  Audio rate: {config.audio_rate/1e3:.1f} kHz")
    print(f"  De-emphasis: {config.deemph_tau*1e6:.0f} µs")
    print(f"  Memory: 0x{config.audio_dma_start:08X} - 0x{config.audio_dma_end:08X}")

    if AMARANTH_AVAILABLE:
        fm = FMModem(config)
        print(f"  Register map size: {fm.register_map.size} bytes")
        print(f"  Ports: {len(fm.ports())}")

    return config


def example_4channel_nfm():
    """
    4-channel Narrowband FM (NFM) receiver configuration
    Suitable for amateur radio, public safety, etc.
    """
    print("\n=== 4-Channel NFM Receiver ===")

    config = FMModemConfig()
    config.num_channels = 4
    config.channelizer_taps = 128
    config.input_width = 16
    config.demod_width = 16
    config.audio_width = 16
    config.deemph_tau = 75e-6  # 75 µs (Europe)

    # Sample rates for narrowband
    config.input_rate = 30.72e6    # 30.72 MSPS input
    config.channel_rate = 48e3      # 48 kHz per channel (narrow)
    config.audio_rate = 8e3         # 8 kHz audio output

    # Smaller buffer for lower data rate
    config.audio_dma_start = 0x0300_0000
    config.audio_dma_end = 0x0500_0000
    config.audio_buffer_size = 2048

    config.validate()

    print(f"  Channels: {config.num_channels}")
    print(f"  Input rate: {config.input_rate/1e6:.2f} MSPS")
    print(f"  Channel rate: {config.channel_rate/1e3:.1f} kHz")
    print(f"  Audio rate: {config.audio_rate/1e3:.1f} kHz")
    print(f"  De-emphasis: {config.deemph_tau*1e6:.0f} µs")

    if AMARANTH_AVAILABLE:
        fm = FMModem(config)
        print(f"  Register map size: {fm.register_map.size} bytes")

    return config


def example_16channel_scanner():
    """
    16-channel scanning receiver configuration
    Maximum channels for wide-area monitoring
    """
    print("\n=== 16-Channel Scanner ===")

    config = FMModemConfig()
    config.num_channels = 16
    config.channelizer_taps = 128
    config.input_width = 16
    config.demod_width = 16
    config.audio_width = 16
    config.deemph_tau = 50e-6

    # Sample rates
    config.input_rate = 61.44e6
    config.channel_rate = 128e3
    config.audio_rate = 16e3

    # Larger DMA buffer for more channels
    config.audio_dma_start = 0x0300_0000
    config.audio_dma_end = 0x2000_0000
    config.audio_buffer_size = 16384

    config.validate()

    print(f"  Channels: {config.num_channels}")
    print(f"  Input rate: {config.input_rate/1e6:.2f} MSPS")
    print(f"  Channel rate: {config.channel_rate/1e3:.1f} kHz")
    print(f"  Audio rate: {config.audio_rate/1e3:.1f} kHz")
    print(f"  Total audio bandwidth: {config.num_channels * config.audio_rate/1e3:.0f} kHz")

    if AMARANTH_AVAILABLE:
        fm = FMModem(config)
        print(f"  Register map size: {fm.register_map.size} bytes")

    return config


def generate_verilog(config, output_file='fm_modem.v'):
    """Generate Verilog output for a configuration"""
    if not AMARANTH_AVAILABLE:
        print("\nVerilog generation requires Amaranth HDL")
        return

    print(f"\nGenerating Verilog to {output_file}...")

    from maia_hdl.pluto_platform import PlutoPlatform

    fm = FMModem(config)
    platform = PlutoPlatform()

    with open(output_file, 'w') as f:
        f.write(verilog.convert(
            fm,
            platform=platform,
            ports=fm.ports(),
            name='fm_modem'
        ))

    print(f"  Generated {os.path.getsize(output_file):,} bytes")


def generate_svd(config, output_file='fm_modem.svd'):
    """Generate SVD (System View Description) for software tools"""
    print(f"\nGenerating SVD to {output_file}...")

    if AMARANTH_AVAILABLE:
        from maia_hdl.fm_modem import write_svd
        write_svd(output_file, config)
        print(f"  Generated {os.path.getsize(output_file):,} bytes")
    else:
        print("  SVD generation requires Amaranth HDL")


def generate_tcl(output_file='package_fm_modem.tcl'):
    """Generate TCL script for Vivado IP packaging"""
    print(f"\nGenerating TCL to {output_file}...")

    if AMARANTH_AVAILABLE:
        from maia_hdl.fm_modem import write_tcl
        write_tcl(output_file)
        print(f"  Generated {os.path.getsize(output_file):,} bytes")
    else:
        print("  TCL generation requires Amaranth HDL")


def print_register_map():
    """Display the register map"""
    print("\n=== Register Map ===")
    print("\nControl Registers (Base + 0x00):")
    print("  0x00: product_id    [R]    Product ID (0x464D4D44)")
    print("  0x04: version       [R]    Version info")
    print("  0x08: control       [RW]   Global enable/reset")
    print("  0x0C: interrupts    [R]    Interrupt status")

    print("\nFM Registers (Base + 0x10):")
    print("  0x10: channel_enable         [RW]  Channel enable mask")
    print("  0x14: squelch                [RW]  Squelch threshold and status")
    print("  0x18: channelizer_coeff_addr [RW]  Coefficient address")
    print("  0x1C: channelizer_coeff      [RW]  Coefficient data + write enable")
    print("  0x20: audio_dma_control      [RW]  DMA start/stop/status")
    print("  0x24: audio_dma_address      [R]   Next DMA address")
    print("  0x28: status                 [R]   Overflow flags")


def main():
    print("=" * 70)
    print("FM Modem Configuration Examples")
    print("=" * 70)

    # Show different configurations
    config1 = example_8channel_wfm()
    config2 = example_4channel_nfm()
    config3 = example_16channel_scanner()

    # Display register map
    print_register_map()

    # Generate outputs if Amaranth is available
    if AMARANTH_AVAILABLE:
        print("\n" + "=" * 70)
        print("File Generation")
        print("=" * 70)

        # Use 8-channel config for generation
        # Uncomment to actually generate files:
        # generate_verilog(config1)
        # generate_svd(config1)
        # generate_tcl()

        print("\nTo generate files, uncomment the generation calls in this script.")

    print("\n" + "=" * 70)
    print("Example Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
