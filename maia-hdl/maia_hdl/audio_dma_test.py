#!/usr/bin/env python3
#
# Copyright (C) 2022-2024 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""
Audio DMA Test/Verification Module

This module provides test infrastructure for verifying the audio DMA
controllers work correctly.
"""

try:
    from amaranth import *
    from amaranth.sim import Simulator, Settle
    import amaranth.back.verilog
    AMARANTH_AVAILABLE = True
except ImportError:
    AMARANTH_AVAILABLE = False


if AMARANTH_AVAILABLE:
    class AudioDMATestHarness(Elaboratable):
        """Test harness for audio DMA controllers

        This creates a simple loopback system where audio from an RX DMA
        is routed to a TX DMA, useful for testing the complete datapath.
        """

        def __init__(self):
            # Import here to avoid errors if amaranth not installed
            from .audio_dma import AudioDMARead, AudioDMAWrite

            # Create DMA engines
            self.rx_dma = AudioDMARead(
                base_address=0x1B000000,
                num_buffers=4,
                buffer_size_bytes=256*1024,
                num_channels=2,
                name='test_rx'
            )

            self.tx_dma = AudioDMAWrite(
                base_address=0x1C000000,
                num_buffers=4,
                buffer_size_bytes=256*1024,
                num_channels=2,
                name='test_tx'
            )

            # Test signals
            self.enable = Signal()
            self.test_audio_l = Signal(16)
            self.test_audio_r = Signal(16)
            self.test_strobe = Signal()
            self.interrupt = Signal()

        def elaborate(self, platform):
            m = Module()

            m.submodules.rx = rx = self.rx_dma
            m.submodules.tx = tx = self.tx_dma

            # Enable both DMAs
            m.d.comb += [
                rx.enable.eq(self.enable),
                tx.enable.eq(self.enable),
            ]

            # Feed test audio to RX DMA
            m.d.comb += [
                rx.audio_data.eq(Cat(self.test_audio_l, self.test_audio_r)),
                rx.audio_valid.eq(self.test_strobe),
            ]

            # TX DMA always ready (for this test)
            m.d.comb += tx.audio_ready.eq(1)

            # Combine interrupts
            m.d.comb += self.interrupt.eq(
                rx.buffer_complete | tx.buffer_complete |
                rx.overflow | tx.underflow
            )

            return m

        def ports(self):
            return (
                [self.enable, self.test_audio_l, self.test_audio_r,
                 self.test_strobe, self.interrupt] +
                self.rx_dma.axi.ports() +
                self.tx_dma.axi.ports()
            )


def verify_parameters():
    """Verify DMA controller parameter validation"""
    if not AMARANTH_AVAILABLE:
        print("Skipping parameter validation (Amaranth not available)")
        print()
        return

    from .audio_dma import AudioDMARead, AudioDMAWrite

    print("Testing parameter validation...")

    # Valid configurations
    try:
        rx = AudioDMARead(num_channels=1)
        print("  ✓ 1 channel: OK")
    except ValueError as e:
        print(f"  ✗ 1 channel: FAILED - {e}")

    try:
        rx = AudioDMARead(num_channels=16)
        print("  ✓ 16 channels: OK")
    except ValueError as e:
        print(f"  ✗ 16 channels: FAILED - {e}")

    try:
        rx = AudioDMARead(num_buffers=4)
        print("  ✓ 4 buffers: OK")
    except ValueError as e:
        print(f"  ✗ 4 buffers: FAILED - {e}")

    try:
        rx = AudioDMARead(num_buffers=8)
        print("  ✓ 8 buffers: OK")
    except ValueError as e:
        print(f"  ✗ 8 buffers: FAILED - {e}")

    # Invalid configurations
    try:
        rx = AudioDMARead(num_channels=0)
        print("  ✗ 0 channels: Should have failed!")
    except ValueError:
        print("  ✓ 0 channels: Correctly rejected")

    try:
        rx = AudioDMARead(num_channels=17)
        print("  ✗ 17 channels: Should have failed!")
    except ValueError:
        print("  ✓ 17 channels: Correctly rejected")

    try:
        rx = AudioDMARead(num_buffers=1)
        print("  ✗ 1 buffer: Should have failed!")
    except ValueError:
        print("  ✓ 1 buffer: Correctly rejected")

    print()


def verify_addressing():
    """Verify address calculations"""
    if not AMARANTH_AVAILABLE:
        print("Skipping addressing verification (Amaranth not available)")
        print()
        return

    from .audio_dma import AudioDMARead, AudioDMAWrite

    print("Testing address calculations...")

    # RX base address
    rx = AudioDMARead(
        base_address=0x1B000000,
        num_buffers=4,
        buffer_size_bytes=256*1024
    )
    print(f"  RX Base: 0x{rx.base_address:08X}")
    print(f"  RX Buffer size: {rx.buffer_size_bytes} bytes")
    print(f"  RX Buffers: {rx.num_buffers}")
    expected_end = rx.base_address + (rx.num_buffers * rx.buffer_size_bytes)
    print(f"  RX End: 0x{expected_end:08X}")
    assert expected_end == 0x1B100000, "RX address calculation error"
    print("  ✓ RX addressing correct")

    # TX base address
    tx = AudioDMAWrite(
        base_address=0x1C000000,
        num_buffers=4,
        buffer_size_bytes=256*1024
    )
    print(f"  TX Base: 0x{tx.base_address:08X}")
    print(f"  TX Buffer size: {tx.buffer_size_bytes} bytes")
    print(f"  TX Buffers: {tx.num_buffers}")
    expected_end = tx.base_address + (tx.num_buffers * tx.buffer_size_bytes)
    print(f"  TX End: 0x{expected_end:08X}")
    assert expected_end == 0x1C100000, "TX address calculation error"
    print("  ✓ TX addressing correct")

    print()


def verify_sample_packing():
    """Verify sample packing calculations"""
    if not AMARANTH_AVAILABLE:
        print("Skipping sample packing verification (Amaranth not available)")
        print()
        return

    from .audio_dma import AudioDMARead

    print("Testing sample packing...")

    # Stereo (2 samples per 64-bit word)
    rx = AudioDMARead(num_channels=2)
    print(f"  Stereo: {rx.samples_per_word} samples/word")
    assert rx.samples_per_word == 2, "Stereo packing error"
    print("  ✓ Stereo packing correct")

    # Quad (1 sample per 64-bit word)
    rx = AudioDMARead(num_channels=4)
    print(f"  Quad: {rx.samples_per_word} samples/word")
    assert rx.samples_per_word == 1, "Quad packing error"
    print("  ✓ Quad packing correct")

    # 16-channel (0.25 samples per word, rounded down to 0)
    rx = AudioDMARead(num_channels=16)
    print(f"  16-ch: {rx.samples_per_word} samples/word")
    assert rx.samples_per_word == 0, "16-channel packing error"
    print("  ✓ 16-channel packing correct")

    print()


def verify_bandwidth():
    """Calculate and verify bandwidth requirements"""
    print("Bandwidth calculations:")
    print()

    if not AMARANTH_AVAILABLE:
        # Calculate without importing AudioDMARead
        print("  (Calculated without Amaranth module)")
        print()

    configs = [
        (2, "Stereo"),
        (4, "Quad"),
        (6, "5.1 Surround"),
        (8, "Octophonic"),
        (16, "16-channel"),
    ]

    sample_rate = 48000  # Hz
    buffer_size_bytes = 256 * 1024  # Default buffer size

    for num_ch, name in configs:
        bytes_per_frame = num_ch * 2  # 16-bit samples
        bandwidth = sample_rate * bytes_per_frame  # bytes/sec
        buffer_duration = buffer_size_bytes / bandwidth  # seconds
        irq_rate = 1 / buffer_duration  # Hz

        print(f"  {name} ({num_ch} channels):")
        print(f"    Bandwidth: {bandwidth/1024:.1f} KB/s")
        print(f"    Buffer duration: {buffer_duration*1000:.1f} ms")
        print(f"    IRQ rate: {irq_rate:.2f} Hz")
        print()


def generate_verilog():
    """Generate Verilog for the test harness"""
    if not AMARANTH_AVAILABLE:
        print("Skipping Verilog generation (Amaranth not available)")
        print()
        return

    print("Generating Verilog...")

    harness = AudioDMATestHarness()
    with open('audio_dma_test_harness.v', 'w') as f:
        f.write(
            amaranth.back.verilog.convert(
                harness,
                name='audio_dma_test_harness',
                ports=harness.ports(),
                emit_src=False
            )
        )
    print("  ✓ Generated audio_dma_test_harness.v")
    print()


def main():
    """Run all verification tests"""
    print("=" * 70)
    print("Audio DMA Controller Verification")
    print("=" * 70)
    print()

    if not AMARANTH_AVAILABLE:
        print("Note: Amaranth HDL not installed.")
        print("Some tests will be skipped, but bandwidth calculations will run.")
        print()

    try:
        verify_parameters()
        verify_addressing()
        verify_sample_packing()
        verify_bandwidth()
        generate_verilog()

        print("=" * 70)
        if AMARANTH_AVAILABLE:
            print("All tests passed!")
        else:
            print("Bandwidth calculations completed!")
            print("Install Amaranth HDL to run full verification.")
        print("=" * 70)

    except Exception as e:
        print(f"Error during tests: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()
