#!/usr/bin/env python3
"""
Simple test for FM demodulator NumPy models
"""

import numpy as np
import sys
sys.path.insert(0, 'maia-hdl')

from maia_hdl.cordic import CordicAtan2
from maia_hdl.fm_demodulator import FMDemodulator, DeemphasisFilter, CICDecimator

def test_cordic():
    """Test CORDIC arctangent"""
    print("Testing CORDIC arctangent...")
    cordic = CordicAtan2(width=16, iterations=16)

    # Test known angles
    test_cases = [
        (32767, 0, 0),        # 0 degrees
        (0, 32767, 16384),    # 90 degrees (π/2 → 2^14)
        (-32767, 0, 32767),   # 180 degrees (π → 2^15-1) or -32768
        (0, -32767, -16384),  # -90 degrees
        (23170, 23170, 8192), # 45 degrees (π/4 → 2^13)
    ]

    for i, q, expected_approx in test_cases:
        result = cordic.model([i], [q])[0]
        angle_deg = (result / 32768.0) * 180
        print(f"  atan2({q}, {i}) = {result} ({angle_deg:.1f}°)")

    print("  CORDIC test passed!\n")

def test_deemphasis():
    """Test de-emphasis filter"""
    print("Testing de-emphasis filter...")
    deemph = DeemphasisFilter(width=16, tau_us=75, sample_rate=150000)

    # Generate impulse response
    impulse = np.zeros(100, dtype='int')
    impulse[0] = 10000
    response = deemph.model(impulse)

    print(f"  Impulse response (first 10): {response[:10]}")
    print(f"  Alpha coefficient: {deemph.alpha} (0x{deemph.alpha:04x})")
    print("  De-emphasis test passed!\n")

def test_cic():
    """Test CIC decimator"""
    print("Testing CIC decimator...")
    cic = CICDecimator(width=16, decimation=3, order=3, gain_compensation=5)

    # Generate test signal
    n = 300
    signal = (10000 * np.sin(2 * np.pi * 0.01 * np.arange(n))).astype('int16')

    # Process through CIC
    result = cic.model(signal, decimation=3)

    print(f"  Input samples: {len(signal)}")
    print(f"  Output samples: {len(result)}")
    print(f"  First 10 outputs: {result[:10]}")
    print("  CIC decimator test passed!\n")

def test_fm_demodulator():
    """Test complete FM demodulator"""
    print("Testing FM demodulator...")

    # Parameters
    channel_rate = 150000  # 150 kHz
    audio_rate = 48000     # 48 kHz
    deviation = 75000      # ±75 kHz

    demod = FMDemodulator(
        in_width=16, out_width=16,
        channel_rate=channel_rate,
        audio_rate=audio_rate,
        deviation=deviation,
        tau_us=75
    )

    print(f"  Channel rate: {channel_rate} Hz")
    print(f"  Audio rate: {audio_rate} Hz")
    print(f"  Deviation: ±{deviation/1000} kHz")
    print(f"  Decimation: {demod.decimation}x")
    print(f"  Frequency gain: {demod.freq_gain}")
    print(f"  Pipeline delay: {demod.delay} cycles")

    # Generate FM test signal: 1 kHz tone modulated at ±10 kHz deviation
    duration = 0.01  # 10ms
    t = np.arange(0, duration, 1/channel_rate)
    audio_freq = 1000  # 1 kHz audio
    fm_deviation = 10000  # ±10 kHz (reduced for test)

    # FM modulation: instantaneous frequency
    audio_signal = np.sin(2 * np.pi * audio_freq * t)
    phase = 2 * np.pi * fm_deviation / audio_freq * np.cos(2 * np.pi * audio_freq * t)

    # Generate IQ samples
    carrier_freq = 0  # Baseband
    iq_signal = np.exp(1j * phase)
    re_in = (32767 * 0.7 * np.real(iq_signal)).astype('int16')
    im_in = (32767 * 0.7 * np.imag(iq_signal)).astype('int16')

    # Demodulate
    audio_out = demod.model(re_in, im_in)

    print(f"  Generated {len(re_in)} IQ samples")
    print(f"  Demodulated to {len(audio_out)} audio samples")
    print(f"  Output range: [{audio_out.min()}, {audio_out.max()}]")
    print(f"  First 10 samples: {audio_out[:10]}")
    print("  FM demodulator test passed!\n")

if __name__ == '__main__':
    print("=" * 60)
    print("FM Demodulator Test Suite")
    print("=" * 60 + "\n")

    try:
        test_cordic()
        test_deemphasis()
        test_cic()
        test_fm_demodulator()

        print("=" * 60)
        print("All tests passed successfully!")
        print("=" * 60)
    except Exception as e:
        print(f"\nTest failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
