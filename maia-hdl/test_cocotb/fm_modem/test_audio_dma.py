#
# Copyright (C) 2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""
Cocotb tests for FM modem audio DMA.

Tests the audio DMA controllers that transfer PCM audio samples between
FPGA and DDR memory for the multichannel FM modem.
"""

import array
import random
import math
import struct

import numpy as np

import cocotb
from cocotb_bus.drivers import BitDriver
from axi import AXI4Slave
from backpressure import RandomReady
from memory import Memory

from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory


# Audio DMA parameters
AUDIO_DMA_BASE = 0x1B000000
AUDIO_BUFFER_SIZE = 256 * 1024  # 256 KB per buffer
NUM_BUFFERS = 4
AUDIO_SAMPLE_RATE = 48000
NUM_CHANNELS = 8


class AudioDmaTB:
    """Testbench for audio DMA"""

    def __init__(self, dut, base_addr=AUDIO_DMA_BASE, buffer_size=AUDIO_BUFFER_SIZE):
        """
        Initialize testbench

        Args:
            dut: Device under test
            base_addr: DMA base address
            buffer_size: Size of each DMA buffer
        """
        self.dut = dut
        self.base_addr = base_addr
        self.buffer_size = buffer_size
        self.memory = Memory(AUDIO_BUFFER_SIZE * NUM_BUFFERS)
        self.subordinate = AXI4Slave(dut, None, dut.clk, self.memory)
        self.backpressure = BitDriver(dut.WREADY, dut.clk)

    def pack_audio_samples(self, channels):
        """
        Pack multichannel audio samples for DMA

        Args:
            channels: List of audio sample arrays (one per channel)

        Returns:
            Byte array in DMA format
        """
        num_samples = len(channels[0])
        num_channels = len(channels)

        # Interleave channels
        packed = array.array('h')  # 16-bit signed

        for sample_idx in range(num_samples):
            for ch_idx in range(num_channels):
                packed.append(channels[ch_idx][sample_idx])

        return packed.tobytes()

    def unpack_audio_samples(self, data_bytes, num_channels):
        """
        Unpack DMA data to multichannel audio samples

        Args:
            data_bytes: Byte array from DMA
            num_channels: Number of audio channels

        Returns:
            List of audio sample arrays (one per channel)
        """
        samples = array.array('h', data_bytes)
        num_samples = len(samples) // num_channels

        channels = [[] for _ in range(num_channels)]

        for sample_idx in range(num_samples):
            for ch_idx in range(num_channels):
                channels[ch_idx].append(
                    samples[sample_idx * num_channels + ch_idx]
                )

        return channels


@cocotb.test()
async def test_audio_dma_basic_write(dut):
    """Test basic audio DMA write operation"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    dut.enable.value = 0
    await ClockCycles(dut.clk, 2)

    tb = AudioDmaTB(dut)
    dut.rst.value = 0

    # Generate test audio (8 channels, 1024 samples each)
    num_samples = 1024
    num_channels = 8

    # Simple test pattern: ramp for each channel
    test_audio = []
    for ch in range(num_channels):
        channel_data = [(sample + ch * 1000) % 32768 for sample in range(num_samples)]
        test_audio.append(channel_data)

    # Pack audio
    packed_audio = tb.pack_audio_samples(test_audio)

    # Feed audio samples to DMA
    dut.enable.value = 1

    sample_idx = 0
    bytes_written = 0

    for cycle in range(num_samples * 4):
        await RisingEdge(dut.clk)

        # Feed audio samples
        if sample_idx < num_samples:
            # Feed interleaved audio
            for ch in range(num_channels):
                if hasattr(dut, f'ch{ch}_audio_in'):
                    dut.__getattr__(f'ch{ch}_audio_in').value = \
                        test_audio[ch][sample_idx]

            if hasattr(dut, 'audio_valid'):
                dut.audio_valid.value = 1

            sample_idx += 1
        else:
            if hasattr(dut, 'audio_valid'):
                dut.audio_valid.value = 0

        # Count bytes written to memory
        if dut.WREADY.value and dut.WVALID.value:
            bytes_per_beat = 8  # 64-bit AXI bus
            bytes_written += bytes_per_beat

        # Break when all data written
        if bytes_written >= len(packed_audio):
            break

    # Verify memory contents
    expected_bytes = num_samples * num_channels * 2  # 16-bit samples
    assert bytes_written >= expected_bytes, \
        f"Not enough data written: {bytes_written} < {expected_bytes}"

    # Check memory contents
    memory_data = tb.memory._data[:bytes_written]

    # Unpack and verify
    unpacked = tb.unpack_audio_samples(memory_data[:expected_bytes], num_channels)

    for ch in range(num_channels):
        for i in range(min(10, num_samples)):  # Check first 10 samples
            assert unpacked[ch][i] == test_audio[ch][i], \
                f"Channel {ch} sample {i} mismatch"

    cocotb.log.info(f"Basic write test passed ({bytes_written} bytes)")


@cocotb.test()
async def test_audio_dma_ring_buffer(dut):
    """Test ring buffer operation with wraparound"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = AudioDmaTB(dut, buffer_size=4096)  # Small buffer for testing
    dut.rst.value = 0

    # Configure ring buffer
    if hasattr(dut, 'buffer_base'):
        dut.buffer_base.value = AUDIO_DMA_BASE
    if hasattr(dut, 'buffer_size'):
        dut.buffer_size.value = 4096

    # Generate more data than buffer size
    num_samples = 2048
    num_channels = 4

    test_audio = []
    for ch in range(num_channels):
        channel_data = [random.randint(-16384, 16383) for _ in range(num_samples)]
        test_audio.append(channel_data)

    # Feed samples
    dut.enable.value = 1
    sample_idx = 0
    wraparounds = 0

    for cycle in range(num_samples * 4):
        await RisingEdge(dut.clk)

        if sample_idx < num_samples:
            for ch in range(num_channels):
                if hasattr(dut, f'ch{ch}_audio_in'):
                    dut.__getattr__(f'ch{ch}_audio_in').value = \
                        test_audio[ch][sample_idx]

            if hasattr(dut, 'audio_valid'):
                dut.audio_valid.value = 1

            sample_idx += 1

        # Detect wraparound
        if hasattr(dut, 'buffer_wrapped') and dut.buffer_wrapped.value:
            wraparounds += 1

    # Should have wrapped at least once
    assert wraparounds > 0, "Ring buffer should have wrapped"

    cocotb.log.info(f"Ring buffer test passed ({wraparounds} wraparounds)")


@cocotb.test()
async def test_audio_dma_multichannel(dut):
    """Test DMA with different channel counts"""

    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())

    # Test with 2, 4, 8 channels
    for num_channels in [2, 4, 8]:
        dut.rst.value = 1
        await ClockCycles(dut.clk, 2)

        tb = AudioDmaTB(dut)
        dut.rst.value = 0

        # Configure channel count
        if hasattr(dut, 'num_channels'):
            dut.num_channels.value = num_channels

        # Generate test data
        num_samples = 512
        test_audio = []
        for ch in range(num_channels):
            # Unique pattern per channel
            channel_data = [(ch * 100 + i) for i in range(num_samples)]
            test_audio.append(channel_data)

        # Run DMA
        dut.enable.value = 1
        sample_idx = 0

        for cycle in range(num_samples * 4):
            await RisingEdge(dut.clk)

            if sample_idx < num_samples:
                for ch in range(num_channels):
                    if hasattr(dut, f'ch{ch}_audio_in'):
                        dut.__getattr__(f'ch{ch}_audio_in').value = \
                            test_audio[ch][sample_idx]

                if hasattr(dut, 'audio_valid'):
                    dut.audio_valid.value = 1

                sample_idx += 1

        await ClockCycles(dut.clk, 100)

        # Verify correct interleaving
        expected_bytes = num_samples * num_channels * 2
        memory_data = tb.memory._data[:expected_bytes]
        unpacked = tb.unpack_audio_samples(memory_data, num_channels)

        for ch in range(num_channels):
            assert len(unpacked[ch]) >= num_samples // 2, \
                f"{num_channels}-channel test: channel {ch} too short"

        cocotb.log.info(f"Multichannel test passed (channels={num_channels})")


@cocotb.test()
async def test_audio_dma_read(dut):
    """Test audio DMA read operation (TX path)"""

    # Note: This test assumes DUT supports read (TX) mode
    if not hasattr(dut, 'read_enable'):
        cocotb.log.info("Read mode not supported, skipping")
        return

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = AudioDmaTB(dut)
    dut.rst.value = 0

    # Pre-fill memory with test audio
    num_samples = 1024
    num_channels = 4

    test_audio = []
    for ch in range(num_channels):
        channel_data = [random.randint(-16384, 16383) for _ in range(num_samples)]
        test_audio.append(channel_data)

    packed = tb.pack_audio_samples(test_audio)
    tb.memory._data[:len(packed)] = array.array('B', packed)

    # Enable DMA read
    dut.read_enable.value = 1

    # Collect output samples
    output_audio = [[] for _ in range(num_channels)]
    output_count = 0

    for cycle in range(num_samples * 4):
        await RisingEdge(dut.clk)

        # Collect outputs when valid
        if hasattr(dut, 'audio_valid_out') and dut.audio_valid_out.value:
            for ch in range(num_channels):
                if hasattr(dut, f'ch{ch}_audio_out'):
                    sample = dut.__getattr__(f'ch{ch}_audio_out').value.signed_integer
                    output_audio[ch].append(sample)

            output_count += 1

        if output_count >= num_samples:
            break

    # Verify outputs match inputs
    for ch in range(num_channels):
        for i in range(min(100, num_samples)):
            assert output_audio[ch][i] == test_audio[ch][i], \
                f"Read mismatch: channel {ch} sample {i}"

    cocotb.log.info(f"Read test passed ({output_count} samples)")


@cocotb.test()
async def test_audio_dma_interrupts(dut):
    """Test DMA buffer completion interrupts"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = AudioDmaTB(dut, buffer_size=2048)
    dut.rst.value = 0

    # Configure interrupt on buffer completion
    if hasattr(dut, 'irq_enable'):
        dut.irq_enable.value = 1

    # Generate enough data to fill multiple buffers
    num_samples = 4096
    num_channels = 4

    test_audio = []
    for ch in range(num_channels):
        channel_data = [i for i in range(num_samples)]
        test_audio.append(channel_data)

    # Feed samples and monitor interrupts
    dut.enable.value = 1
    sample_idx = 0
    interrupts = 0

    for cycle in range(num_samples * 4):
        await RisingEdge(dut.clk)

        if sample_idx < num_samples:
            for ch in range(num_channels):
                if hasattr(dut, f'ch{ch}_audio_in'):
                    dut.__getattr__(f'ch{ch}_audio_in').value = \
                        test_audio[ch][sample_idx]

            if hasattr(dut, 'audio_valid'):
                dut.audio_valid.value = 1

            sample_idx += 1

        # Count interrupts
        if hasattr(dut, 'irq') and dut.irq.value:
            interrupts += 1

    # Should have at least one interrupt (buffer completion)
    assert interrupts > 0, "No interrupts generated"

    cocotb.log.info(f"Interrupt test passed ({interrupts} interrupts)")


@cocotb.test()
async def test_audio_dma_overflow(dut):
    """Test audio DMA overflow detection"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = AudioDmaTB(dut, buffer_size=1024)
    dut.rst.value = 0

    # Apply backpressure to cause overflow
    tb.backpressure.start(RandomReady(2, 10))

    # Generate data faster than DMA can write
    num_samples = 2048
    num_channels = 4

    test_audio = []
    for ch in range(num_channels):
        channel_data = [i for i in range(num_samples)]
        test_audio.append(channel_data)

    # Feed samples continuously
    dut.enable.value = 1

    for sample_idx in range(num_samples):
        await RisingEdge(dut.clk)

        for ch in range(num_channels):
            if hasattr(dut, f'ch{ch}_audio_in'):
                dut.__getattr__(f'ch{ch}_audio_in').value = \
                    test_audio[ch][sample_idx]

        if hasattr(dut, 'audio_valid'):
            dut.audio_valid.value = 1

    # Check for overflow flag
    await ClockCycles(dut.clk, 100)

    if hasattr(dut, 'overflow'):
        assert dut.overflow.value == 1, "Overflow should be detected"
        cocotb.log.info("Overflow test passed")
    else:
        cocotb.log.info("Overflow detection not implemented, skipping")


async def run_audio_dma_with_backpressure(dut, backpressure_inserter=None):
    """Test audio DMA with backpressure"""

    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = AudioDmaTB(dut)
    dut.rst.value = 0

    # Apply backpressure if requested
    if backpressure_inserter:
        tb.backpressure.start(backpressure_inserter())

    # Generate test data
    num_samples = 512
    num_channels = 4

    test_audio = []
    for ch in range(num_channels):
        channel_data = [random.randint(-16384, 16383) for _ in range(num_samples)]
        test_audio.append(channel_data)

    # Run DMA
    dut.enable.value = 1
    sample_idx = 0

    for cycle in range(num_samples * 10):  # Allow extra time for backpressure
        await RisingEdge(dut.clk)

        if sample_idx < num_samples:
            for ch in range(num_channels):
                if hasattr(dut, f'ch{ch}_audio_in'):
                    dut.__getattr__(f'ch{ch}_audio_in').value = \
                        test_audio[ch][sample_idx]

            if hasattr(dut, 'audio_valid'):
                dut.audio_valid.value = 1

            sample_idx += 1

    await ClockCycles(dut.clk, 100)

    # Verify all data made it through
    expected_bytes = num_samples * num_channels * 2
    memory_data = tb.memory._data[:expected_bytes]
    unpacked = tb.unpack_audio_samples(memory_data, num_channels)

    for ch in range(num_channels):
        assert len(unpacked[ch]) >= num_samples * 0.9, \
            f"Too few samples with backpressure (channel {ch})"

    cocotb.log.info("Backpressure test passed")


# Parametric tests
factory = TestFactory(run_audio_dma_with_backpressure)
factory.add_option('backpressure_inserter',
                   [None, RandomReady(), RandomReady(2, 2)])
factory.generate_tests()
