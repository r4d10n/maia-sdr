#
# Copyright (C) 2024 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

from amaranth import *
import amaranth.cli
import numpy as np
from scipy import signal

from .cmult import Cmult
from .cordic import CordicAtan2
from .util import clamp_nbits


class DeemphasisFilter(Elaboratable):
    """First-order IIR de-emphasis filter

    Implements the standard FM de-emphasis filter with time constant τ.
    Transfer function: H(s) = 1/(1 + sτ)

    In discrete time with bilinear transform:
    H(z) = (1 + z^-1) / (1 + z^-1 + 2τFs(1 - z^-1))

    Simplified to: y[n] = α*x[n] + (1-α)*y[n-1]
    where α = 1/(1 + 2*τ*Fs)

    Parameters
    ----------
    width : int
        Width of input and output signals
    tau_us : int
        Time constant in microseconds (50 or 75)
    sample_rate : float
        Sample rate in Hz

    Attributes
    ----------
    clken : Signal(), in
        Clock enable
    x_in : Signal(signed(width)), in
        Input sample
    y_out : Signal(signed(width)), out
        Output sample (de-emphasized)
    """
    def __init__(self, width=16, tau_us=75, sample_rate=150000):
        self.width = width
        self.tau_us = tau_us
        self.sample_rate = sample_rate

        self.clken = Signal()
        self.x_in = Signal(signed(width))
        self.y_out = Signal(signed(width), reset_less=True)

        # Calculate filter coefficient
        # α = 1/(1 + 2*π*τ*Fs) ≈ 1/(1 + τ*Fs) for simplicity
        tau = tau_us * 1e-6
        alpha_float = 1.0 / (1.0 + tau * sample_rate)
        # Fixed point representation: α is in [0, 1), use width-1 bits
        self.alpha = int(alpha_float * 2**(width - 1))

    @property
    def delay(self):
        return 2  # Multiply + accumulate

    def model(self, x_in):
        """NumPy model for testing

        Parameters
        ----------
        x_in : array-like
            Input samples

        Returns
        -------
        y_out : ndarray
            De-emphasized output samples
        """
        x_in = np.atleast_1d(x_in)
        y_out = np.zeros(len(x_in), dtype='int')
        y_prev = 0

        for idx in range(len(x_in)):
            # y[n] = α*x[n] + (1-α)*y[n-1]
            alpha_x = (self.alpha * int(x_in[idx])) >> (self.width - 1)
            one_minus_alpha = (2**(self.width-1) - self.alpha)
            one_minus_alpha_y = (one_minus_alpha * y_prev) >> (self.width - 1)
            y = alpha_x + one_minus_alpha_y
            y_out[idx] = clamp_nbits(y, self.width)
            y_prev = y_out[idx]

        return y_out

    def elaborate(self, platform):
        m = Module()

        y_prev = Signal(signed(self.width), reset_less=True)
        alpha_x = Signal(signed(2 * self.width), reset_less=True)
        one_minus_alpha_y = Signal(signed(2 * self.width), reset_less=True)
        one_minus_alpha = 2**(self.width - 1) - self.alpha

        with m.If(self.clken):
            # Compute α*x[n] and (1-α)*y[n-1]
            m.d.sync += [
                alpha_x.eq(self.alpha * self.x_in),
                one_minus_alpha_y.eq(one_minus_alpha * y_prev),
            ]
            # Compute y[n] = α*x[n] + (1-α)*y[n-1]
            m.d.sync += [
                y_prev.eq((alpha_x + one_minus_alpha_y) >> (self.width - 1)),
                self.y_out.eq(y_prev),
            ]

        return m


class CICDecimator(Elaboratable):
    """CIC (Cascaded Integrator-Comb) Decimator

    A simple and efficient decimator for audio rate conversion.
    Uses N cascaded integrators followed by N cascaded combs.

    Parameters
    ----------
    width : int
        Width of input signal
    decimation : int
        Decimation factor
    order : int
        Number of integrator-comb stages
    gain_compensation : int
        Bit shift for gain compensation (output = acc >> gain_compensation)

    Attributes
    ----------
    clken : Signal(), in
        Input clock enable
    x_in : Signal(signed(width)), in
        Input sample
    strobe_out : Signal(), out
        Output strobe (asserted when output is valid)
    y_out : Signal(signed(width)), out
        Decimated output sample
    """
    def __init__(self, width=16, decimation=3, order=3, gain_compensation=5):
        self.width = width
        self.decimation = decimation
        self.order = order
        self.gain_compensation = gain_compensation
        # Accumulator needs extra bits to prevent overflow
        # Bit growth = order * log2(decimation)
        self.acc_width = width + order * int(np.ceil(np.log2(decimation)))

        self.clken = Signal()
        self.x_in = Signal(signed(width))
        self.strobe_out = Signal()
        self.y_out = Signal(signed(width), reset_less=True)

    @property
    def delay(self):
        return self.order + 1

    def model(self, x_in, decimation):
        """NumPy model for testing

        Parameters
        ----------
        x_in : array-like
            Input samples
        decimation : int
            Decimation factor

        Returns
        -------
        y_out : ndarray
            Decimated output samples
        """
        x_in = np.atleast_1d(x_in)
        # Use scipy.signal CIC filter
        # Create integrator stages
        y = x_in.copy().astype('int64')

        # Integrator stages
        integrators = [np.zeros(1, dtype='int64') for _ in range(self.order)]
        for idx in range(len(x_in)):
            val = int(x_in[idx])
            for stage in range(self.order):
                val = integrators[stage][0] + val
                integrators[stage][0] = val

        # Decimate
        decimated = [integrators[self.order-1][0] if i % decimation == 0
                     else 0 for i in range(len(x_in))]
        decimated_idx = [i for i in range(len(x_in)) if i % decimation == 0]

        # Comb stages (differentiation)
        combs = [np.zeros(1, dtype='int64') for _ in range(self.order)]
        y_out = []

        for idx in decimated_idx:
            # Recompute for each valid output
            val = x_in[idx]
            temp_int = [0] * self.order
            for j in range(idx + 1):
                v = int(x_in[j])
                for stage in range(self.order):
                    v = temp_int[stage] + v
                    temp_int[stage] = v

            # Apply combs at decimated rate
            val = temp_int[-1]
            for stage in range(self.order):
                val_new = val - combs[stage][0]
                combs[stage][0] = val
                val = val_new

            # Compensate gain and clamp
            val = val >> self.gain_compensation
            y_out.append(clamp_nbits(val, self.width))

        return np.array(y_out, dtype='int')

    def elaborate(self, platform):
        m = Module()

        # Integrator stages (run at input rate)
        integrators = [Signal(signed(self.acc_width), name=f'int_{i}',
                             reset_less=True)
                      for i in range(self.order)]

        with m.If(self.clken):
            # First integrator
            m.d.sync += integrators[0].eq(integrators[0] + self.x_in)
            # Remaining integrators
            for i in range(1, self.order):
                m.d.sync += integrators[i].eq(integrators[i] + integrators[i-1])

        # Decimation counter
        dec_counter = Signal(range(self.decimation), init=self.decimation - 1)
        dec_stb = Signal()

        with m.If(self.clken):
            with m.If(dec_counter == 0):
                m.d.sync += [
                    dec_counter.eq(self.decimation - 1),
                    dec_stb.eq(1),
                ]
            with m.Else():
                m.d.sync += [
                    dec_counter.eq(dec_counter - 1),
                    dec_stb.eq(0),
                ]

        # Comb stages (run at decimated rate)
        combs = [Signal(signed(self.acc_width), name=f'comb_{i}',
                       reset_less=True)
                for i in range(self.order)]
        comb_dly = [Signal(signed(self.acc_width), name=f'comb_dly_{i}',
                          reset_less=True)
                   for i in range(self.order)]

        comb_in = Signal(signed(self.acc_width))
        m.d.comb += comb_in.eq(integrators[-1])

        with m.If(dec_stb):
            # First comb
            m.d.sync += [
                combs[0].eq(comb_in - comb_dly[0]),
                comb_dly[0].eq(comb_in),
            ]
            # Remaining combs
            for i in range(1, self.order):
                m.d.sync += [
                    combs[i].eq(combs[i-1] - comb_dly[i]),
                    comb_dly[i].eq(combs[i-1]),
                ]

        # Output with gain compensation
        m.d.sync += self.strobe_out.eq(dec_stb)
        with m.If(dec_stb):
            m.d.sync += self.y_out.eq(combs[-1] >> self.gain_compensation)

        return m


class FMDemodulator(Elaboratable):
    """FM Demodulator using arctangent discriminator

    This module demodulates FM signals using the arctangent discriminator
    algorithm:
    1. Complex conjugate multiply with delayed sample (differential phase)
    2. CORDIC arctangent to extract instantaneous phase
    3. Gain scaling to convert phase to frequency deviation
    4. De-emphasis filter (optional)
    5. Decimation to audio sample rate

    Parameters
    ----------
    in_width : int
        Width of input IQ samples
    out_width : int
        Width of output audio samples
    channel_rate : float
        Input sample rate in Hz (e.g., 150000 for 150 kHz)
    audio_rate : float
        Output audio sample rate in Hz (48000 for 48 kHz)
    deviation : float
        Frequency deviation in Hz (75000 for ±75 kHz wideband FM)
    tau_us : int
        De-emphasis time constant in microseconds (50 or 75, 0 to disable)
    cordic_iterations : int
        Number of CORDIC iterations for arctangent

    Attributes
    ----------
    clken : Signal(), in
        Clock enable for input samples
    re_in : Signal(signed(in_width)), in
        Input real part
    im_in : Signal(signed(in_width)), in
        Input imaginary part
    audio_out : Signal(signed(out_width)), out
        Output audio sample
    strobe_out : Signal(), out
        Output strobe (asserted when audio output is valid)
    """
    def __init__(self, in_width=16, out_width=16,
                 channel_rate=150000, audio_rate=48000,
                 deviation=75000, tau_us=75, cordic_iterations=16):
        self.iw = in_width
        self.ow = out_width
        self.channel_rate = channel_rate
        self.audio_rate = audio_rate
        self.deviation = deviation
        self.tau_us = tau_us
        self.cordic_iterations = cordic_iterations

        # Calculate decimation factor (must be integer)
        self.decimation = int(channel_rate / audio_rate)
        if abs(channel_rate / audio_rate - self.decimation) > 0.01:
            raise ValueError(
                f'Channel rate {channel_rate} must be integer multiple '
                f'of audio rate {audio_rate}')

        # Calculate gain for frequency scaling
        # Output of atan2 is in range [-π, π] mapped to [-2^15, 2^15]
        # We want to map deviation to full scale audio
        # gain = (2^15) / (2π * deviation / Fs) = (2^14 * Fs) / deviation
        self.freq_gain = int((2**(self.ow - 2) * channel_rate) / deviation)

        self.clken = Signal()
        self.re_in = Signal(signed(self.iw))
        self.im_in = Signal(signed(self.iw))
        self.audio_out = Signal(signed(self.ow), reset_less=True)
        self.strobe_out = Signal()

    @property
    def delay(self):
        # Delay from input to output
        cmult_delay = 6
        cordic_delay = self.cordic_iterations
        deemph_delay = 2 if self.tau_us > 0 else 0
        cic_delay = 4  # Approximate
        return cmult_delay + cordic_delay + deemph_delay + cic_delay

    def model(self, re_in, im_in):
        """NumPy model for testing

        Parameters
        ----------
        re_in : array-like
            Input real part samples
        im_in : array-like
            Input imaginary part samples

        Returns
        -------
        audio_out : ndarray
            Demodulated audio samples (decimated to audio rate)
        """
        re_in = np.atleast_1d(re_in).astype('int')
        im_in = np.atleast_1d(im_in).astype('int')

        # Differential phase detector (complex conjugate multiply)
        # y[n] = x[n] * conj(x[n-1])
        phase_i = np.zeros(len(re_in), dtype='int')
        phase_q = np.zeros(len(re_in), dtype='int')

        for idx in range(1, len(re_in)):
            # Complex multiply: (a+jb) * (c-jd) = (ac+bd) + j(bc-ad)
            # x[n] = re_in[idx] + j*im_in[idx]
            # conj(x[n-1]) = re_in[idx-1] - j*im_in[idx-1]
            phase_i[idx] = re_in[idx] * re_in[idx-1] + im_in[idx] * im_in[idx-1]
            phase_q[idx] = im_in[idx] * re_in[idx-1] - re_in[idx] * im_in[idx-1]

        # Arctangent to get phase
        angles = np.arctan2(phase_q, phase_i)
        # Scale to fixed point: π -> 2^(width-1)
        angles_fixed = (angles * 2**(self.ow-1) / np.pi).astype('int')

        # Apply frequency gain
        audio = angles_fixed * self.freq_gain
        audio = np.array([clamp_nbits(x >> (self.ow - 2), self.ow)
                         for x in audio])

        # De-emphasis filter
        if self.tau_us > 0:
            tau = self.tau_us * 1e-6
            # Calculate using scipy
            # First-order lowpass: H(s) = 1/(1 + sτ)
            # Convert to discrete time
            # Using bilinear transform approximation
            alpha = 1.0 / (1.0 + tau * self.channel_rate)
            audio_deemph = np.zeros_like(audio)
            y_prev = 0
            for idx in range(len(audio)):
                y = alpha * audio[idx] + (1 - alpha) * y_prev
                audio_deemph[idx] = clamp_nbits(int(y), self.ow)
                y_prev = audio_deemph[idx]
            audio = audio_deemph

        # Decimate to audio rate
        audio_decimated = audio[::self.decimation]

        return audio_decimated

    def elaborate(self, platform):
        m = Module()

        # Delay line for complex conjugate multiply
        re_delayed = Signal(signed(self.iw), reset_less=True)
        im_delayed = Signal(signed(self.iw), reset_less=True)

        with m.If(self.clken):
            m.d.sync += [
                re_delayed.eq(self.re_in),
                im_delayed.eq(self.im_in),
            ]

        # Complex conjugate multiply: x[n] * conj(x[n-1])
        # = (re[n]*re[n-1] + im[n]*im[n-1]) + j(im[n]*re[n-1] - re[n]*im[n-1])
        # We can reuse the Cmult module by negating the imaginary part
        m.submodules.cmult = cmult = Cmult(
            a_width=self.iw, b_width=self.iw, truncate=self.iw)

        m.d.comb += [
            cmult.clken.eq(self.clken),
            cmult.re_a.eq(self.re_in),
            cmult.im_a.eq(self.im_in),
            cmult.re_b.eq(re_delayed),
            cmult.im_b.eq(-im_delayed),  # Conjugate
        ]

        # Delay strobe to match cmult delay
        clken_delayed = Signal(cmult.delay)
        m.d.sync += clken_delayed.eq(Cat(self.clken, clken_delayed[:-1]))

        # CORDIC arctangent
        m.submodules.cordic = cordic = CordicAtan2(
            width=self.ow, iterations=self.cordic_iterations)

        m.d.comb += [
            cordic.clken.eq(clken_delayed[-1]),
            cordic.i_in.eq(cmult.re_out),
            cordic.q_in.eq(cmult.im_out),
        ]

        # Delay strobe to match cordic delay
        cordic_clken_delayed = Signal(cordic.delay)
        m.d.sync += cordic_clken_delayed.eq(
            Cat(clken_delayed[-1], cordic_clken_delayed[:-1]))

        # Frequency scaling
        freq_scaled = Signal(signed(2 * self.ow), reset_less=True)
        freq_out = Signal(signed(self.ow), reset_less=True)
        freq_strobe = Signal()

        with m.If(cordic_clken_delayed[-1]):
            m.d.sync += [
                freq_scaled.eq(cordic.angle_out * self.freq_gain),
                freq_out.eq(freq_scaled >> (self.ow - 2)),
                freq_strobe.eq(1),
            ]
        with m.Else():
            m.d.sync += freq_strobe.eq(0)

        # De-emphasis filter (optional)
        if self.tau_us > 0:
            m.submodules.deemph = deemph = DeemphasisFilter(
                width=self.ow, tau_us=self.tau_us,
                sample_rate=self.channel_rate)

            m.d.comb += [
                deemph.clken.eq(freq_strobe),
                deemph.x_in.eq(freq_out),
            ]

            # Delay strobe
            deemph_strobe = Signal(deemph.delay)
            m.d.sync += deemph_strobe.eq(
                Cat(freq_strobe, deemph_strobe[:-1]))

            decimator_in = deemph.y_out
            decimator_strobe = deemph_strobe[-1]
        else:
            decimator_in = freq_out
            decimator_strobe = freq_strobe

        # CIC decimator to audio rate
        m.submodules.decimator = decimator = CICDecimator(
            width=self.ow, decimation=self.decimation,
            order=3, gain_compensation=5)

        m.d.comb += [
            decimator.clken.eq(decimator_strobe),
            decimator.x_in.eq(decimator_in),
        ]

        # Output
        m.d.comb += [
            self.audio_out.eq(decimator.y_out),
            self.strobe_out.eq(decimator.strobe_out),
        ]

        return m


if __name__ == '__main__':
    # Example: 150 kHz channel to 48 kHz audio, ±75 kHz deviation
    demod = FMDemodulator(
        in_width=16, out_width=16,
        channel_rate=150000, audio_rate=48000,
        deviation=75000, tau_us=75)
    amaranth.cli.main(
        demod,
        ports=[demod.clken, demod.re_in, demod.im_in,
               demod.audio_out, demod.strobe_out])
