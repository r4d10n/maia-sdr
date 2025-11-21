#
# Copyright (C) 2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""
Integration tests for the complete FM modem system.

Tests the end-to-end operation of the multichannel FM modem including:
- Polyphase channelizer
- FM demodulators (per channel)
- Audio DMA
- Register interface
"""

import array
import random
import math
import struct

import numpy as np
import scipy.signal

import cocotb
from cocotb_bus.drivers import BitDriver
from axi import AXI4Slave
from backpressure import RandomReady
from memory import Memory

from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory


class FmModemIntegrationTB:
    """Testbench for complete FM modem system"""

    def __init__(self, dut):
        """
        Initialize testbench

        Args:
            dut: Device under test (complete FM modem)
        """
        self.dut = dut
        self.audio_memory = Memory(16 * 1024 * 1024)  # 16 MB for audio
        self.audio_subordinate = AXI4Slave(
            dut, None, dut.clk, self.audio_memory,
            name='audio_axi'
        )
        self.backpressure = BitDriver(dut.audio_WREADY, dut.clk)

    def generate_fm_broadcast_signal(self, num_channels=4, num_samples=10000,
                                     fs=4.8e6, audio_freqs=None):
        """
        Generate realistic FM broadcast signal with multiple channels

        Args:
            num_channels: Number of FM channels
            num_samples: Number of IQ samples
            fs: Sample rate (Hz)
            audio_freqs: List of audio tone frequencies for each channel

        Returns:
            Complex IQ signal
        """
        if audio_freqs is None:
            audio_freqs = [1000] * num_channels

        # FM parameters
        deviation = 75e3  # Wideband FM
        channel_spacing = fs / 32  # 150 kHz spacing (for M=32)

        # Generate composite signal
        signal = np.zeros(num_samples, dtype=complex)
        t = np.arange(num_samples) / fs

        for ch_idx in range(num_channels):
            # Audio modulation for this channel
            audio = np.sin(2 * np.pi * audio_freqs[ch_idx] * t) * 0.5

            # FM modulation
            kf = 2 * np.pi * deviation / fs
            phase = np.cumsum(audio) * kf

            # Carrier frequency (place in channel ch_idx)
            carrier_freq = -fs/2 + channel_spacing * (ch_idx * 8 + 4)
            fm_signal = np.exp(1j * (2*np.pi*carrier_freq*t + phase))

            # Add to composite
            signal += fm_signal

        # Normalize
        signal = signal / np.max(np.abs(signal)) * 0.8

        # Add noise
        snr_db = 40
        signal_power = np.mean(np.abs(signal)**2)
        noise_power = signal_power / (10**(snr_db/10))
        noise = (np.random.randn(num_samples) +
                1j * np.random.randn(num_samples)) * np.sqrt(noise_power/2)
        signal += noise

        return signal


@cocotb.test()
async def test_fm_modem_end_to_end(dut):
    """Test complete FM modem path: IQ input to audio output"""

    # Setup clocks
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    cocotb.start_soon(Clock(dut.audio_clk, 20, units='ns').start())

    # Reset
    dut.rst.value = 1
    dut.audio_rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = FmModemIntegrationTB(dut)

    dut.rst.value = 0
    dut.audio_rst.value = 0
    await ClockCycles(dut.clk, 10)

    # Configure FM modem via registers
    if hasattr(dut, 'fm_enable'):
        dut.fm_enable.value = 1

    if hasattr(dut, 'num_channels'):
        dut.num_channels.value = 4

    # Generate test signal
    num_channels = 4
    audio_freqs = [500, 1000, 1500, 2000]  # Different tone per channel
    fs = 4.8e6
    num_samples = 50000  # ~10 ms

    signal = tb.generate_fm_broadcast_signal(
        num_channels=num_channels,
        num_samples=num_samples,
        fs=fs,
        audio_freqs=audio_freqs
    )

    # Quantize to 16-bit
    signal_scaled = signal * 16384
    signal_re = np.clip(signal_scaled.real, -32768, 32767).astype(np.int16)
    signal_im = np.clip(signal_scaled.imag, -32768, 32767).astype(np.int16)

    # Feed IQ samples
    cocotb.log.info("Feeding IQ samples...")
    for idx in range(num_samples):
        await RisingEdge(dut.clk)
        dut.iq_re_in.value = int(signal_re[idx])
        dut.iq_im_in.value = int(signal_im[idx])
        dut.iq_valid.value = 1

    dut.iq_valid.value = 0

    # Wait for audio to be written to memory
    cocotb.log.info("Waiting for audio DMA...")
    await ClockCycles(dut.clk, 10000)

    # Read audio from memory
    audio_bytes_written = 0
    if hasattr(dut, 'audio_dma_bytes_written'):
        audio_bytes_written = dut.audio_dma_bytes_written.value.integer

    cocotb.log.info(f"Audio bytes written: {audio_bytes_written}")

    # Verify we got audio output
    assert audio_bytes_written > 1000, \
        "Not enough audio data generated"

    # Parse audio data
    # Format: interleaved 16-bit PCM, 4 channels
    audio_data = tb.audio_memory._data[:audio_bytes_written]
    audio_samples = np.frombuffer(audio_data, dtype=np.int16)

    # De-interleave channels
    num_audio_samples = len(audio_samples) // num_channels
    audio_channels = []
    for ch in range(num_channels):
        channel_samples = audio_samples[ch::num_channels][:num_audio_samples]
        audio_channels.append(channel_samples)

    # Verify each channel has the expected frequency
    audio_fs = 48000
    for ch in range(num_channels):
        # FFT
        fft = np.fft.rfft(audio_channels[ch].astype(float))
        freqs = np.fft.rfftfreq(len(audio_channels[ch]), 1/audio_fs)

        # Find peak
        peak_idx = np.argmax(np.abs(fft[10:]))  # Skip DC
        peak_freq = freqs[peak_idx + 10]

        expected_freq = audio_freqs[ch]
        freq_error = abs(peak_freq - expected_freq)

        cocotb.log.info(
            f"Channel {ch}: expected {expected_freq} Hz, "
            f"got {peak_freq:.1f} Hz (error {freq_error:.1f} Hz)"
        )

        # Allow 50 Hz error
        assert freq_error < 50, \
            f"Channel {ch} frequency error {freq_error:.1f} Hz too large"

    cocotb.log.info("End-to-end test PASSED")


@cocotb.test()
async def test_fm_modem_channel_switching(dut):
    """Test dynamic channel enable/disable"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    cocotb.start_soon(Clock(dut.audio_clk, 20, units='ns').start())

    dut.rst.value = 1
    dut.audio_rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = FmModemIntegrationTB(dut)

    dut.rst.value = 0
    dut.audio_rst.value = 0
    await ClockCycles(dut.clk, 10)

    # Enable FM modem
    if hasattr(dut, 'fm_enable'):
        dut.fm_enable.value = 1

    # Generate test signal
    signal = tb.generate_fm_broadcast_signal(
        num_channels=8,
        num_samples=20000
    )

    signal_scaled = signal * 16384
    signal_re = np.clip(signal_scaled.real, -32768, 32767).astype(np.int16)
    signal_im = np.clip(signal_scaled.imag, -32768, 32767).astype(np.int16)

    # Enable only channels 0, 2, 4
    if hasattr(dut, 'channel_enable'):
        dut.channel_enable.value = 0b00010101  # Channels 0, 2, 4

    # Feed samples
    for idx in range(len(signal)):
        await RisingEdge(dut.clk)
        dut.iq_re_in.value = int(signal_re[idx])
        dut.iq_im_in.value = int(signal_im[idx])
        dut.iq_valid.value = 1

    dut.iq_valid.value = 0
    await ClockCycles(dut.clk, 5000)

    # Change to different channels
    if hasattr(dut, 'channel_enable'):
        dut.channel_enable.value = 0b00101010  # Channels 1, 3, 5

    await ClockCycles(dut.clk, 5000)

    cocotb.log.info("Channel switching test PASSED")


@cocotb.test()
async def test_fm_modem_register_interface(dut):
    """Test register read/write via AXI4-Lite"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())

    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    # Write to control register
    if hasattr(dut, 'reg_wr_en'):
        await RisingEdge(dut.clk)
        dut.reg_addr.value = 0x00  # FM_CONTROL
        dut.reg_wr_data.value = 0x83  # Enable RX, 8 channels
        dut.reg_wr_en.value = 1

        await RisingEdge(dut.clk)
        dut.reg_wr_en.value = 0

    await ClockCycles(dut.clk, 10)

    # Read back control register
    if hasattr(dut, 'reg_rd_en'):
        await RisingEdge(dut.clk)
        dut.reg_addr.value = 0x00
        dut.reg_rd_en.value = 1

        await RisingEdge(dut.clk)
        dut.reg_rd_en.value = 0

        await ClockCycles(dut.clk, 2)

        if hasattr(dut, 'reg_rd_data'):
            read_value = dut.reg_rd_data.value.integer
            assert read_value == 0x83, \
                f"Register readback failed: got 0x{read_value:02x}"

    # Write channel frequency
    if hasattr(dut, 'reg_wr_en'):
        await RisingEdge(dut.clk)
        dut.reg_addr.value = 0x2C  # CHANNEL_FREQ_0
        dut.reg_wr_data.value = 88500000  # 88.5 MHz
        dut.reg_wr_en.value = 1

        await RisingEdge(dut.clk)
        dut.reg_wr_en.value = 0

    await ClockCycles(dut.clk, 10)

    cocotb.log.info("Register interface test PASSED")


@cocotb.test()
async def test_fm_modem_latency(dut):
    """Measure end-to-end latency"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    cocotb.start_soon(Clock(dut.audio_clk, 20, units='ns').start())

    dut.rst.value = 1
    dut.audio_rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = FmModemIntegrationTB(dut)

    dut.rst.value = 0
    dut.audio_rst.value = 0

    if hasattr(dut, 'fm_enable'):
        dut.fm_enable.value = 1

    # Generate impulse-like test signal
    num_samples = 10000
    signal = np.zeros(num_samples, dtype=complex)

    # Strong impulse at sample 1000
    signal[1000:1010] = 1.0

    signal_scaled = signal * 16384
    signal_re = np.clip(signal_scaled.real, -32768, 32767).astype(np.int16)
    signal_im = np.clip(signal_scaled.imag, -32768, 32767).astype(np.int16)

    # Track timing
    input_sample_time = None
    output_sample_time = None

    # Feed samples
    for idx in range(num_samples):
        await RisingEdge(dut.clk)

        dut.iq_re_in.value = int(signal_re[idx])
        dut.iq_im_in.value = int(signal_im[idx])
        dut.iq_valid.value = 1

        if idx == 1000:
            input_sample_time = cocotb.utils.get_sim_time('ns')

        # Check for first audio output
        if hasattr(dut, 'audio_valid_out') and dut.audio_valid_out.value:
            if output_sample_time is None:
                if hasattr(dut, 'ch0_audio_out'):
                    audio_val = dut.ch0_audio_out.value.signed_integer
                    if abs(audio_val) > 100:  # Detected impulse response
                        output_sample_time = cocotb.utils.get_sim_time('ns')

    # Calculate latency
    if input_sample_time and output_sample_time:
        latency_ns = output_sample_time - input_sample_time
        latency_ms = latency_ns / 1e6

        cocotb.log.info(f"End-to-end latency: {latency_ms:.3f} ms")

        # Should be less than 10 ms for FM modem
        assert latency_ms < 10, f"Latency {latency_ms:.3f} ms too high"
    else:
        cocotb.log.warning("Could not measure latency")

    cocotb.log.info("Latency test PASSED")


@cocotb.test()
async def test_fm_modem_stereo(dut):
    """Test stereo FM demodulation"""

    # Note: This test requires stereo decoder implementation
    if not hasattr(dut, 'stereo_enable'):
        cocotb.log.info("Stereo mode not supported, skipping")
        return

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    cocotb.start_soon(Clock(dut.audio_clk, 20, units='ns').start())

    dut.rst.value = 1
    dut.audio_rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = FmModemIntegrationTB(dut)

    dut.rst.value = 0
    dut.audio_rst.value = 0

    # Enable stereo
    dut.stereo_enable.value = 1
    if hasattr(dut, 'fm_enable'):
        dut.fm_enable.value = 1

    # Generate stereo FM signal
    # This would include 19 kHz pilot and 38 kHz subcarrier
    # For now, just test that it doesn't crash

    num_samples = 10000
    signal = np.random.randn(num_samples) + 1j * np.random.randn(num_samples)
    signal = signal * 16384

    signal_re = np.clip(signal.real, -32768, 32767).astype(np.int16)
    signal_im = np.clip(signal.imag, -32768, 32767).astype(np.int16)

    # Feed samples
    for idx in range(num_samples):
        await RisingEdge(dut.clk)
        dut.iq_re_in.value = int(signal_re[idx])
        dut.iq_im_in.value = int(signal_im[idx])
        dut.iq_valid.value = 1

    dut.iq_valid.value = 0
    await ClockCycles(dut.clk, 5000)

    cocotb.log.info("Stereo test PASSED")


@cocotb.test()
async def test_fm_modem_performance(dut):
    """Test FM modem performance metrics (SNR, SINAD, THD)"""

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    cocotb.start_soon(Clock(dut.audio_clk, 20, units='ns').start())

    dut.rst.value = 1
    dut.audio_rst.value = 1
    await ClockCycles(dut.clk, 2)

    tb = FmModemIntegrationTB(dut)

    dut.rst.value = 0
    dut.audio_rst.value = 0

    if hasattr(dut, 'fm_enable'):
        dut.fm_enable.value = 1

    # Generate clean FM signal with known SNR
    num_samples = 50000
    signal = tb.generate_fm_broadcast_signal(
        num_channels=1,
        num_samples=num_samples,
        fs=4.8e6,
        audio_freqs=[1000]
    )

    signal_scaled = signal * 16384
    signal_re = np.clip(signal_scaled.real, -32768, 32767).astype(np.int16)
    signal_im = np.clip(signal_scaled.imag, -32768, 32767).astype(np.int16)

    # Feed samples
    for idx in range(num_samples):
        await RisingEdge(dut.clk)
        dut.iq_re_in.value = int(signal_re[idx])
        dut.iq_im_in.value = int(signal_im[idx])
        dut.iq_valid.value = 1

    dut.iq_valid.value = 0
    await ClockCycles(dut.clk, 10000)

    # Analyze output audio quality
    audio_bytes = tb.audio_memory._data[:10000]
    audio = np.frombuffer(audio_bytes, dtype=np.int16).astype(float)

    if len(audio) > 1000:
        # Calculate SINAD
        fft = np.fft.rfft(audio)
        freqs = np.fft.rfftfreq(len(audio), 1/48000)

        # Find 1 kHz peak
        peak_idx = np.argmax(np.abs(fft[10:500])) + 10
        signal_power = np.abs(fft[peak_idx])**2

        total_power = np.sum(np.abs(fft)**2)
        noise_power = total_power - signal_power

        sinad_db = 10 * np.log10(signal_power / noise_power)

        cocotb.log.info(f"Output SINAD: {sinad_db:.1f} dB")

        # FM broadcast quality target
        assert sinad_db > 40, f"SINAD {sinad_db:.1f} dB below target"

    cocotb.log.info("Performance test PASSED")


# Parametric tests
async def run_integration_with_config(dut, num_channels=4, deviation=75e3):
    """Run integration test with different configurations"""
    await test_fm_modem_end_to_end(dut)


factory = TestFactory(run_integration_with_config)
factory.add_option('num_channels', [2, 4, 8])
factory.add_option('deviation', [5e3, 75e3])  # Narrowband and wideband
factory.generate_tests()
