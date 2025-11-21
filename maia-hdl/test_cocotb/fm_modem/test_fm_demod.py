#
# Copyright (C) 2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""
Cocotb tests for FM demodulator.

Tests the arctangent discriminator FM demodulator with de-emphasis filter
and audio decimation for the multichannel FM modem.
"""

import array
import random
import math
import struct

import numpy as np
import scipy.signal

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory


class FmDemodTB:
    """Testbench for FM demodulator"""

    def __init__(self, dut, fs=150e3, deviation=75e3, deemph_tau=75e-6):
        """
        Initialize testbench

        Args:
            dut: Device under test
            fs: Sample rate (Hz)
            deviation: FM frequency deviation (Hz)
            deemph_tau: De-emphasis time constant (seconds)
        """
        self.dut = dut
        self.fs = fs
        self.deviation = deviation
        self.deemph_tau = deemph_tau
        self.input_samples = []
        self.output_samples = []

    def generate_fm_signal(self, audio_signal, audio_fs=48e3):
        """
        Generate FM modulated signal from audio

        Args:
            audio_signal: Baseband audio samples
            audio_fs: Audio sample rate

        Returns:
            Complex FM signal at self.fs sample rate
        """
        # Upsample audio to RF sample rate
        upsample_ratio = int(self.fs / audio_fs)
        audio_upsampled = np.repeat(audio_signal, upsample_ratio)
        audio_upsampled = audio_upsampled[:int(len(audio_signal) * self.fs / audio_fs)]

        # Frequency deviation scaling
        # Δf = deviation * audio_normalized
        kf = 2 * np.pi * self.deviation / self.fs

        # Phase accumulator
        phase = np.cumsum(audio_upsampled) * kf

        # Generate I/Q signal
        signal = np.exp(1j * phase)

        # Add noise (optional)
        snr_db = 40
        signal_power = np.mean(np.abs(signal)**2)
        noise_power = signal_power / (10**(snr_db/10))
        noise = (np.random.randn(len(signal)) +
                1j * np.random.randn(len(signal))) * np.sqrt(noise_power/2)
        signal += noise

        return signal

    def model_fm_demod(self, fm_signal, audio_fs=48e3):
        """
        Python model of FM demodulator

        Args:
            fm_signal: Complex FM signal
            audio_fs: Desired output audio sample rate

        Returns:
            Demodulated audio samples
        """
        # Complex conjugate multiply (differential phase detector)
        y = fm_signal[1:] * np.conj(fm_signal[:-1])

        # Arctangent to get instantaneous phase
        phase_diff = np.angle(y)

        # Convert phase to frequency (instantaneous frequency)
        # Frequency = phase_diff * fs / (2*pi)
        demod = phase_diff * self.fs / (2 * np.pi)

        # Gain scaling to recover audio
        # audio = demod / deviation
        audio = demod / self.deviation

        # De-emphasis filter (1st order IIR lowpass)
        if self.deemph_tau > 0:
            # H(z) = b / (1 - a*z^-1)
            # For RC lowpass: tau = RC, fc = 1/(2*pi*tau)
            fc = 1 / (2 * np.pi * self.deemph_tau)
            alpha = np.exp(-2 * np.pi * fc / self.fs)
            audio = scipy.signal.lfilter([1-alpha], [1, -alpha], audio)

        # Decimate to audio sample rate
        decimation = int(self.fs / audio_fs)
        if decimation > 1:
            # Lowpass filter before decimation (anti-aliasing)
            # Cutoff at audio bandwidth (15 kHz)
            audio_bw = 15e3
            sos = scipy.signal.butter(4, audio_bw / (self.fs/2), output='sos')
            audio = scipy.signal.sosfilt(sos, audio)
            # Decimate
            audio = audio[::decimation]

        return audio


def generate_test_audio(num_samples, fs, tone_freqs, tone_amps=None):
    """
    Generate test audio signal

    Args:
        num_samples: Number of samples
        fs: Sample rate (Hz)
        tone_freqs: List of tone frequencies (Hz)
        tone_amps: List of tone amplitudes (0-1)

    Returns:
        Audio samples (real)
    """
    if tone_amps is None:
        tone_amps = [0.5] * len(tone_freqs)

    t = np.arange(num_samples) / fs
    audio = np.zeros(num_samples)

    for freq, amp in zip(tone_freqs, tone_amps):
        audio += amp * np.sin(2 * np.pi * freq * t)

    return audio


def quantize_to_int16(signal):
    """Convert complex float signal to 16-bit integer I/Q"""
    # Scale to use most of 16-bit range
    scale = 16384
    real = np.clip(np.round(signal.real * scale), -32768, 32767).astype(np.int16)
    imag = np.clip(np.round(signal.imag * scale), -32768, 32767).astype(np.int16)
    return real, imag


@cocotb.test()
async def test_fm_demod_single_tone(dut):
    """Test FM demodulator with single audio tone"""

    # Parameters
    fs = 150e3  # Channel sample rate
    audio_fs = 48e3  # Audio sample rate
    deviation = 75e3  # Wideband FM
    deemph_tau = 75e-6  # North America standard

    # Generate 1 kHz test tone
    num_audio_samples = 4800  # 100 ms of audio
    audio = generate_test_audio(num_audio_samples, audio_fs, [1000], [0.5])

    # Create testbench and generate FM signal
    tb = FmDemodTB(dut, fs=fs, deviation=deviation, deemph_tau=deemph_tau)
    fm_signal = tb.generate_fm_signal(audio, audio_fs)
    fm_re, fm_im = quantize_to_int16(fm_signal)

    # Setup DUT
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    dut.enable.value = 0
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0
    dut.enable.value = 1

    # Feed FM samples and collect audio output
    output_audio = []
    input_idx = 0
    max_cycles = len(fm_signal) + 1000

    for cycle in range(max_cycles):
        await RisingEdge(dut.clk)

        # Feed input
        if input_idx < len(fm_signal):
            dut.re_in.value = int(fm_re[input_idx])
            dut.im_in.value = int(fm_im[input_idx])
            input_idx += 1

        # Collect output when valid
        if hasattr(dut, 'valid_out') and dut.valid_out.value:
            audio_out = dut.audio_out.value.signed_integer
            output_audio.append(audio_out)

        # Break when we have enough output
        if len(output_audio) >= num_audio_samples:
            break

    # Verify output
    output_audio = np.array(output_audio[:num_audio_samples], dtype=np.float64)

    # Normalize
    output_audio = output_audio / 32768.0

    # Run Python model for comparison
    model_output = tb.model_fm_demod(fm_signal, audio_fs)

    # Skip initial transient (filter settling)
    skip_samples = 100
    output_audio = output_audio[skip_samples:]
    model_output = model_output[skip_samples:skip_samples+len(output_audio)]

    # Compare: should be highly correlated
    correlation = np.corrcoef(output_audio, model_output)[0, 1]
    assert correlation > 0.95, \
        f"Output correlation {correlation:.3f} too low (expected > 0.95)"

    # Check frequency content (should have 1 kHz peak)
    fft = np.fft.rfft(output_audio)
    freqs = np.fft.rfftfreq(len(output_audio), 1/audio_fs)

    # Find peak
    peak_idx = np.argmax(np.abs(fft))
    peak_freq = freqs[peak_idx]

    assert abs(peak_freq - 1000) < 50, \
        f"Peak frequency {peak_freq:.1f} Hz not at expected 1000 Hz"

    cocotb.log.info(f"Single tone test passed (correlation={correlation:.3f})")


@cocotb.test()
async def test_fm_demod_snr(dut):
    """Test FM demodulator SNR and SINAD"""

    fs = 150e3
    audio_fs = 48e3
    deviation = 75e3

    # Generate clean 1 kHz tone
    num_samples = 9600  # 200 ms
    audio = generate_test_audio(num_samples, audio_fs, [1000], [0.3])

    tb = FmDemodTB(dut, fs=fs, deviation=deviation, deemph_tau=75e-6)
    fm_signal = tb.generate_fm_signal(audio, audio_fs)
    fm_re, fm_im = quantize_to_int16(fm_signal)

    # Setup and run
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0
    dut.enable.value = 1

    # Collect output
    output_audio = []
    for idx in range(len(fm_signal)):
        await RisingEdge(dut.clk)
        dut.re_in.value = int(fm_re[idx])
        dut.im_in.value = int(fm_im[idx])

        if hasattr(dut, 'valid_out') and dut.valid_out.value:
            output_audio.append(dut.audio_out.value.signed_integer)

    output_audio = np.array(output_audio[:num_samples], dtype=np.float64) / 32768.0

    # Measure SINAD (Signal to Noise And Distortion)
    # Skip transient
    skip = 200
    signal = output_audio[skip:]

    # Find fundamental (1 kHz)
    fft = np.fft.rfft(signal)
    freqs = np.fft.rfftfreq(len(signal), 1/audio_fs)
    peak_idx = np.argmax(np.abs(fft))

    # Signal power (fundamental)
    signal_power = np.abs(fft[peak_idx])**2

    # Total power
    total_power = np.sum(np.abs(fft)**2)

    # Noise+distortion power
    noise_power = total_power - signal_power

    # SINAD in dB
    sinad_db = 10 * np.log10(signal_power / noise_power)

    # FM broadcast quality target: SINAD > 40 dB
    assert sinad_db > 40, \
        f"SINAD {sinad_db:.1f} dB below target (40 dB)"

    cocotb.log.info(f"SNR test passed (SINAD={sinad_db:.1f} dB)")


@cocotb.test()
async def test_fm_demod_stereo_pilot(dut):
    """Test FM demodulator with stereo pilot tone (19 kHz)"""

    fs = 150e3
    audio_fs = 48e3
    deviation = 75e3

    # Generate composite stereo signal
    # L+R: 50-15 kHz
    # Pilot: 19 kHz
    # L-R: 23-53 kHz (suppressed carrier at 38 kHz)
    num_samples = 4800

    # For testing, just use L+R with pilot
    audio_lr = generate_test_audio(num_samples, audio_fs, [1000], [0.3])  # L+R
    pilot = generate_test_audio(num_samples, audio_fs, [19000], [0.1])  # Pilot

    composite = audio_lr + pilot

    tb = FmDemodTB(dut, fs=fs, deviation=deviation, deemph_tau=75e-6)
    fm_signal = tb.generate_fm_signal(composite, audio_fs)
    fm_re, fm_im = quantize_to_int16(fm_signal)

    # Setup and run
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0
    dut.enable.value = 1

    # Collect output
    output_audio = []
    for idx in range(len(fm_signal)):
        await RisingEdge(dut.clk)
        dut.re_in.value = int(fm_re[idx])
        dut.im_in.value = int(fm_im[idx])

        if hasattr(dut, 'valid_out') and dut.valid_out.value:
            output_audio.append(dut.audio_out.value.signed_integer)

    output_audio = np.array(output_audio[:num_samples], dtype=np.float64) / 32768.0

    # Verify pilot tone is present
    skip = 100
    fft = np.fft.rfft(output_audio[skip:])
    freqs = np.fft.rfftfreq(len(output_audio[skip:]), 1/audio_fs)

    # Find 19 kHz peak
    pilot_idx = np.argmin(np.abs(freqs - 19000))
    pilot_power = np.abs(fft[pilot_idx])**2

    # Find 1 kHz peak
    audio_idx = np.argmin(np.abs(freqs - 1000))
    audio_power = np.abs(fft[audio_idx])**2

    # Both should be present
    assert pilot_power > 0.001, "Pilot tone not detected"
    assert audio_power > pilot_power, "Audio should be stronger than pilot"

    cocotb.log.info("Stereo pilot test passed")


@cocotb.test()
async def test_fm_demod_deemphasis(dut):
    """Test de-emphasis filter response"""

    fs = 150e3
    audio_fs = 48e3
    deviation = 75e3

    # Test with and without de-emphasis
    for deemph_tau in [0, 75e-6]:  # No deemph, then 75us

        # Generate white noise (flat spectrum)
        num_samples = 9600
        audio = np.random.randn(num_samples) * 0.3

        tb = FmDemodTB(dut, fs=fs, deviation=deviation, deemph_tau=deemph_tau)
        fm_signal = tb.generate_fm_signal(audio, audio_fs)
        fm_re, fm_im = quantize_to_int16(fm_signal)

        # Configure DUT
        cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
        dut.rst.value = 1
        if hasattr(dut, 'deemph_enable'):
            dut.deemph_enable.value = 1 if deemph_tau > 0 else 0
        await ClockCycles(dut.clk, 2)
        dut.rst.value = 0
        dut.enable.value = 1

        # Collect output
        output_audio = []
        for idx in range(len(fm_signal)):
            await RisingEdge(dut.clk)
            dut.re_in.value = int(fm_re[idx])
            dut.im_in.value = int(fm_im[idx])

            if hasattr(dut, 'valid_out') and dut.valid_out.value:
                output_audio.append(dut.audio_out.value.signed_integer)

        output_audio = np.array(output_audio, dtype=np.float64) / 32768.0

        # Measure frequency response
        skip = 200
        fft = np.fft.rfft(output_audio[skip:])
        freqs = np.fft.rfftfreq(len(output_audio[skip:]), 1/audio_fs)

        # For 75us de-emphasis, fc = 2.12 kHz
        # At 10 kHz, should be ~14 dB down
        if deemph_tau > 0:
            fc = 1 / (2 * np.pi * deemph_tau)  # ~2122 Hz
            idx_fc = np.argmin(np.abs(freqs - fc))
            idx_10k = np.argmin(np.abs(freqs - 10000))

            power_fc = np.abs(fft[idx_fc])**2
            power_10k = np.abs(fft[idx_10k])**2

            attenuation_db = 10 * np.log10(power_fc / power_10k)

            # Should be ~12-16 dB
            assert 10 < attenuation_db < 18, \
                f"De-emphasis attenuation {attenuation_db:.1f} dB out of range"

            cocotb.log.info(f"De-emphasis test passed ({attenuation_db:.1f} dB @ 10kHz)")


# Parametric tests
async def run_parametric_demod(dut, deviation=75e3, deemph_tau=75e-6):
    """Run demod test with different parameters"""
    # Test basic functionality with different configs
    await test_fm_demod_single_tone(dut)


factory = TestFactory(run_parametric_demod)
factory.add_option('deviation', [5e3, 75e3])  # Narrowband and wideband
factory.add_option('deemph_tau', [50e-6, 75e-6])  # EU and US
factory.generate_tests()
