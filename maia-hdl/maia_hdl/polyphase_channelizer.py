#
# Copyright (C) 2024 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

from amaranth import *
from amaranth.lib.memory import Memory
import amaranth.cli

import numpy as np
import scipy.signal

from .util import clamp_nbits
from .fft import FFT


class PolyphaseFilterBank(Elaboratable):
    """Polyphase Filter Bank for channelization

    This module implements M parallel FIR filters, each processing one
    polyphase branch of the prototype lowpass filter. The input samples
    are demultiplexed (commutated) across the M branches, with each branch
    operating at the reduced rate Fs/M.

    Parameters
    ----------
    M : int
        Number of polyphase branches (8, 16, 32, or 64).
    L : int
        Number of taps per polyphase branch (8-32 typical).
    in_width : int
        Width of input IQ samples.
    coeff_width : int
        Width of filter coefficients.
    out_width : int
        Width of output IQ samples.
    macc_trunc : int
        Truncation for MACC output (for rounding).

    Attributes
    ----------
    delay : int
        Delay (in samples) introduced by this module at the output rate.
    coeffs_waddr : Signal(), in
        Coefficient write address (for all M branches).
    coeffs_wren : Signal(), in
        Coefficient write enable.
    coeffs_wdata : Signal(signed(coeff_width)), in
        Coefficient write data.
    re_in : Signal(signed(in_width)), in
        Input real part.
    im_in : Signal(signed(in_width)), in
        Input imaginary part.
    in_valid : Signal(), in
        Input valid (AXI-Stream handshaking).
    in_ready : Signal(), out
        Input ready (AXI-Stream handshaking).
    re_out : List[Signal(signed(out_width))], out
        Output real parts for M branches.
    im_out : List[Signal(signed(out_width))], out
        Output imaginary parts for M branches.
    strobe_out : Signal(), out
        Output strobe indicating when all M outputs are valid.
    """
    def __init__(self, M, L, *, in_width=16, coeff_width=18,
                 out_width=16, macc_trunc=19):
        if M not in [8, 16, 32, 64]:
            raise ValueError('M must be 8, 16, 32, or 64')
        if L < 4 or L > 64:
            raise ValueError('L must be between 4 and 64')

        self.M = M
        self.L = L
        self.iw = in_width
        self.coeff_width = coeff_width
        self.ow = out_width
        self.macc_trunc = macc_trunc

        # Coefficient interface
        addr_width = (M * L).bit_length()
        self.coeffs_waddr = Signal(addr_width)
        self.coeffs_wren = Signal()
        self.coeffs_wdata = Signal(signed(coeff_width))

        # Input interface
        self.re_in = Signal(signed(self.iw))
        self.im_in = Signal(signed(self.iw))
        self.in_valid = Signal()
        self.in_ready = Signal()

        # Output interface - M parallel outputs
        self.re_out = [Signal(signed(self.ow), name=f're_out{j}')
                       for j in range(M)]
        self.im_out = [Signal(signed(self.ow), name=f'im_out{j}')
                       for j in range(M)]
        self.strobe_out = Signal()

    @property
    def delay(self):
        """Delay in output samples (at rate Fs/M)"""
        # Delay includes: sample buffer latency + computation + output register
        return self.L + 4

    def elaborate(self, platform):
        m = Module()

        # Sample buffer - stores last M*L input samples
        # Using BRAM for efficiency with larger sizes
        sample_depth = self.M * self.L
        m.submodules.sample_mem = sample_mem = Memory(
            shape=2*self.iw, depth=sample_depth, init=[])
        sample_rdport = sample_mem.read_port()
        sample_wrport = sample_mem.write_port()

        # Coefficient memory - stores all M*L coefficients
        m.submodules.coeff_mem = coeff_mem = Memory(
            shape=self.coeff_width, depth=sample_depth, init=[])
        coeff_rdport = coeff_mem.read_port()
        coeff_wrport = coeff_mem.write_port()

        # Connect coefficient write port
        m.d.comb += [
            coeff_wrport.addr.eq(self.coeffs_waddr),
            coeff_wrport.en.eq(self.coeffs_wren),
            coeff_wrport.data.eq(self.coeffs_wdata),
        ]

        # Write pointer for circular sample buffer
        write_ptr = Signal(range(sample_depth))

        # Input counter - counts M samples to fill one cycle
        input_count = Signal(range(self.M))

        # Operation counter - counts L operations per branch
        oper_count = Signal(range(self.L))

        # Branch counter - which polyphase branch (0 to M-1)
        branch_count = Signal(range(self.M))

        # State machine for polyphase operation
        computing = Signal()
        last_operation = Signal()
        last_branch = Signal()

        m.d.comb += [
            last_operation.eq(oper_count == (self.L - 1)),
            last_branch.eq(branch_count == (self.M - 1)),
        ]

        # MACC (multiply-accumulate) for FIR computation
        mult_re = Signal(signed(self.iw + self.coeff_width))
        mult_im = Signal(signed(self.iw + self.coeff_width))
        acc_width = self.iw + self.coeff_width + self.L.bit_length()
        acc_re = Signal(signed(acc_width))
        acc_im = Signal(signed(acc_width))

        # Sample and coefficient read data
        sample_re = Signal(signed(self.iw))
        sample_im = Signal(signed(self.iw))
        coeff = Signal(signed(self.coeff_width))

        m.d.comb += [
            sample_re.eq(sample_rdport.data[:self.iw]),
            sample_im.eq(sample_rdport.data[self.iw:]),
            coeff.eq(coeff_rdport.data),
        ]

        # Sample read address calculation
        # Read samples in reverse order for convolution
        sample_raddr = Signal(range(sample_depth))
        m.d.comb += sample_rdport.addr.eq(sample_raddr)

        # Coefficient read address calculation
        # Coefficient index = branch * L + operation
        coeff_raddr = Signal(range(sample_depth))
        m.d.comb += coeff_rdport.addr.eq(coeff_raddr)

        # Calculate read addresses
        with m.If(computing):
            # Read samples going backwards from write pointer
            # Skip by M samples each time (polyphase structure)
            m.d.comb += sample_raddr.eq(
                (write_ptr - branch_count - oper_count * self.M) % sample_depth)
            m.d.comb += coeff_raddr.eq(branch_count * self.L + oper_count)

        # Pipeline stages for MACC
        mult_re_d = Signal(signed(self.iw + self.coeff_width))
        mult_im_d = Signal(signed(self.iw + self.coeff_width))
        first_acc = Signal()
        first_acc_d = [Signal() for _ in range(3)]

        m.d.sync += [
            mult_re.eq(sample_re * coeff),
            mult_im.eq(sample_im * coeff),
            mult_re_d.eq(mult_re),
            mult_im_d.eq(mult_im),
            first_acc_d[0].eq(first_acc),
            first_acc_d[1].eq(first_acc_d[0]),
            first_acc_d[2].eq(first_acc_d[1]),
        ]

        # Rounding offset for truncation
        round_offset = (2**(self.macc_trunc - 1)
                       if self.macc_trunc >= 1 else 0)

        # Accumulate with rounding
        with m.If(first_acc_d[2]):
            m.d.sync += [
                acc_re.eq(mult_re_d + round_offset),
                acc_im.eq(mult_im_d + round_offset),
            ]
        with m.Else():
            m.d.sync += [
                acc_re.eq(acc_re + mult_re_d),
                acc_im.eq(acc_im + mult_im_d),
            ]

        # Output registers for M branches
        output_valid = Signal(self.M)

        # Store accumulator results when done with each branch
        done_branch = Signal()
        done_branch_delayed = Signal(4)  # Match MACC latency
        m.d.sync += done_branch_delayed.eq(
            Cat(done_branch, done_branch_delayed[:-1]))

        m.d.comb += done_branch.eq(computing & last_operation)

        # Which branch output to write (delayed to match pipeline)
        branch_out_idx = Signal(range(self.M))
        branch_out_pipeline = [Signal(range(self.M)) for _ in range(4)]
        m.d.sync += [
            branch_out_pipeline[0].eq(branch_count),
            branch_out_pipeline[1].eq(branch_out_pipeline[0]),
            branch_out_pipeline[2].eq(branch_out_pipeline[1]),
            branch_out_pipeline[3].eq(branch_out_pipeline[2]),
        ]
        m.d.comb += branch_out_idx.eq(branch_out_pipeline[3])

        # Write to output registers
        with m.If(done_branch_delayed[3]):
            for j in range(self.M):
                with m.If(branch_out_idx == j):
                    m.d.sync += [
                        self.re_out[j].eq((acc_re >> self.macc_trunc)),
                        self.im_out[j].eq((acc_im >> self.macc_trunc)),
                    ]
            m.d.sync += output_valid.eq(
                output_valid | (1 << branch_out_idx))

        # Output strobe when all M branches are ready
        with m.If(output_valid == (2**self.M - 1)):
            m.d.sync += [
                self.strobe_out.eq(1),
                output_valid.eq(0),
            ]
        with m.Else():
            m.d.sync += self.strobe_out.eq(0)

        # Control state machine
        with m.If(~computing):
            # Ready to accept new input sample
            m.d.comb += self.in_ready.eq(1)
            with m.If(self.in_valid):
                # Write input to sample buffer
                m.d.comb += [
                    sample_wrport.addr.eq(write_ptr),
                    sample_wrport.en.eq(1),
                    sample_wrport.data.eq(Cat(self.re_in, self.im_in)),
                ]
                m.d.sync += [
                    write_ptr.eq((write_ptr + 1) % sample_depth),
                    input_count.eq(input_count + 1),
                ]
                # Start computing when we have M samples
                with m.If(input_count == (self.M - 1)):
                    m.d.sync += [
                        computing.eq(1),
                        input_count.eq(0),
                        oper_count.eq(0),
                        branch_count.eq(0),
                        first_acc.eq(1),
                    ]
        with m.Else():
            # Computing - process all M branches
            m.d.comb += [
                self.in_ready.eq(0),
                sample_rdport.en.eq(1),
                coeff_rdport.en.eq(1),
            ]

            m.d.sync += [
                first_acc.eq(0),
                oper_count.eq(oper_count + 1),
            ]

            with m.If(last_operation):
                m.d.sync += [
                    oper_count.eq(0),
                    branch_count.eq(branch_count + 1),
                    first_acc.eq(1),
                ]
                with m.If(last_branch):
                    m.d.sync += [
                        computing.eq(0),
                        branch_count.eq(0),
                    ]

        return m

    def model(self, taps, re_in, im_in):
        """NumPy model for verification

        Parameters
        ----------
        taps : array_like
            Prototype filter coefficients (length M*L).
        re_in : array_like
            Input real part samples.
        im_in : array_like
            Input imaginary part samples.

        Returns
        -------
        re_out : ndarray
            Output real parts (M channels × len(re_in)//M samples each).
        im_out : ndarray
            Output imaginary parts (M channels × len(re_in)//M samples each).
        """
        assert len(taps) == self.M * self.L

        # Reshape taps into polyphase structure
        # taps[n] -> polyphase[m][l] where n = m + l*M
        taps_poly = np.array(taps).reshape(self.L, self.M).T

        # Pad input with history
        history = np.zeros(self.M * self.L - 1, 'int')
        re_in_pad = np.concatenate((history, re_in))
        im_in_pad = np.concatenate((history, im_in))

        # Number of output samples per channel
        n_out = len(re_in) // self.M

        # Initialize output arrays
        re_out = np.zeros((self.M, n_out), 'int')
        im_out = np.zeros((self.M, n_out), 'int')

        # Process each output sample
        for k in range(n_out):
            # For each polyphase branch
            for m in range(self.M):
                # Initial value for rounding
                acc_re = (2**(self.macc_trunc - 1)
                         if self.macc_trunc >= 1 else 0)
                acc_im = acc_re

                # Convolve with polyphase branch
                for l in range(self.L):
                    # Input sample index
                    n = (k * self.M + self.M - 1 - m - l * self.M)
                    acc_re += re_in_pad[n] * taps_poly[m][l]
                    acc_im += im_in_pad[n] * taps_poly[m][l]

                # Truncate and clamp
                re_out[m][k] = clamp_nbits(
                    acc_re >> self.macc_trunc, self.ow)
                im_out[m][k] = clamp_nbits(
                    acc_im >> self.macc_trunc, self.ow)

        return re_out, im_out


class PolyphaseChannelizer(Elaboratable):
    """Polyphase Channelizer

    This module implements a complete polyphase filterbank channelizer that
    efficiently splits a wideband input signal into M parallel frequency
    channels. The architecture consists of:

    1. Polyphase filterbank (PFB) - decimates and filters input
    2. M-point FFT - frequency domain conversion

    The channelizer processes input samples at rate Fs and produces M output
    channels, each at rate Fs/M. This is much more efficient than M independent
    decimating filters.

    Architecture:
        Input (Fs) → PFB → M branches (Fs/M) → FFT → M channels (Fs/M)

    Parameters
    ----------
    M : int
        Number of channels (8, 16, 32, or 64). Must be a power of 2.
    L : int
        Number of taps per polyphase branch (8-32 typical).
    in_width : int
        Width of input IQ samples.
    coeff_width : int
        Width of filter coefficients.
    out_width : int
        Width of output IQ samples.
    fft_truncates : List[int], optional
        Truncation schedule for FFT stages. If None, defaults to
        maintaining constant bit width.
    use_bram_reg : bool
        Enable BRAM output registers in FFT for better timing.

    Attributes
    ----------
    delay : int
        Total delay (in output samples at rate Fs/M).
    coeffs_waddr : Signal(), in
        Coefficient write address.
    coeffs_wren : Signal(), in
        Coefficient write enable.
    coeffs_wdata : Signal(signed(coeff_width)), in
        Coefficient write data.
    re_in : Signal(signed(in_width)), in
        Input real part.
    im_in : Signal(signed(in_width)), in
        Input imaginary part.
    in_valid : Signal(), in
        Input valid (AXI-Stream handshaking).
    in_ready : Signal(), out
        Input ready (AXI-Stream handshaking).
    re_out : List[Signal(signed(out_width))], out
        Output real parts for M channels (channel 0 to M-1).
    im_out : List[Signal(signed(out_width))], out
        Output imaginary parts for M channels.
    strobe_out : Signal(), out
        Output strobe indicating when all M outputs are valid.

    Example
    -------
    Create a 32-channel channelizer with 16 taps per branch:

    >>> channelizer = PolyphaseChannelizer(M=32, L=16)
    >>> # Load coefficients (Parks-McClellan lowpass)
    >>> taps = channelizer.design_filter()
    >>> # ... write taps to coefficient memory via coeffs_w* signals
    """
    def __init__(self, M, L, *, in_width=16, coeff_width=18,
                 out_width=16, fft_truncates=None, use_bram_reg=True):
        if M not in [8, 16, 32, 64]:
            raise ValueError('M must be 8, 16, 32, or 64')
        if M & (M - 1) != 0:
            raise ValueError('M must be a power of 2')
        if L < 4 or L > 64:
            raise ValueError('L must be between 4 and 64')

        self.M = M
        self.L = L
        self.iw = in_width
        self.coeff_width = coeff_width
        self.ow = out_width

        # Determine FFT parameters
        self.order_log2 = (M).bit_length() - 1

        # Default FFT truncates to maintain constant width
        if fft_truncates is None:
            # For radix-2, each stage adds 1 bit
            # Truncate 1 bit per stage to maintain width
            fft_truncates = [1] * self.order_log2
        self.fft_truncates = fft_truncates
        self.use_bram_reg = use_bram_reg

        # Coefficient interface
        addr_width = (M * L).bit_length()
        self.coeffs_waddr = Signal(addr_width)
        self.coeffs_wren = Signal()
        self.coeffs_wdata = Signal(signed(coeff_width))

        # Input interface
        self.re_in = Signal(signed(self.iw))
        self.im_in = Signal(signed(self.iw))
        self.in_valid = Signal()
        self.in_ready = Signal()

        # Output interface - M parallel channels
        self.re_out = [Signal(signed(self.ow), name=f're_out_ch{j}')
                       for j in range(M)]
        self.im_out = [Signal(signed(self.ow), name=f'im_out_ch{j}')
                       for j in range(M)]
        self.strobe_out = Signal()

    @property
    def delay(self):
        """Total delay in output samples (at rate Fs/M)"""
        return self.pfb.delay + self.fft.delay

    @staticmethod
    def design_filter(M, L, sample_rate=1.0, coeff_width=18,
                     transition_width=None):
        """Design Parks-McClellan prototype lowpass filter

        This designs the prototype lowpass filter for the polyphase
        channelizer using the Parks-McClellan (Remez) algorithm. The
        filter has cutoff at Fs/(2M) with a transition band.

        Parameters
        ----------
        M : int
            Number of channels.
        L : int
            Taps per polyphase branch.
        sample_rate : float
            Input sample rate (default 1.0 for normalized frequency).
        coeff_width : int
            Coefficient bit width for quantization.
        transition_width : float, optional
            Transition bandwidth in Hz. If None, defaults to Fs/(4M).

        Returns
        -------
        taps : ndarray
            Prototype filter coefficients (length M*L).
        taps_int : ndarray
            Integer coefficients scaled for coeff_width bits.
        """
        # Nyquist rate for each channel
        f_channel = sample_rate / M

        # Passband and stopband edges
        f_pass = f_channel / 2 * 0.9  # Leave 10% guard band
        if transition_width is None:
            transition_width = f_channel / 4
        f_stop = f_pass + transition_width

        # Design filter using Parks-McClellan
        numtaps = M * L
        taps = scipy.signal.remez(
            numtaps,
            [0, f_pass, f_stop, sample_rate/2],
            [1, 0],
            fs=sample_rate
        )

        # Normalize for unity gain
        taps = taps / np.sum(taps) * M

        # Quantize to integer coefficients
        scale = 2**(coeff_width - 2)  # Leave 2 bits for headroom
        taps_int = np.round(taps * scale).astype(int)

        # Clip to coefficient range
        max_val = 2**(coeff_width - 1) - 1
        min_val = -2**(coeff_width - 1)
        taps_int = np.clip(taps_int, min_val, max_val)

        return taps, taps_int

    def model(self, taps, re_in, im_in):
        """NumPy model for verification

        Parameters
        ----------
        taps : array_like
            Prototype filter coefficients (length M*L).
        re_in : array_like
            Input real part samples.
        im_in : array_like
            Input imaginary part samples.

        Returns
        -------
        re_out : ndarray
            Output real parts (M channels × len(re_in)//M samples each).
        im_out : ndarray
            Output imaginary parts (M channels × len(re_in)//M samples each).
        """
        # First apply polyphase filterbank
        re_pfb, im_pfb = self.pfb.model(taps, re_in, im_in)

        # Then apply FFT to each time sample across channels
        n_out = re_pfb.shape[1]
        re_out = np.zeros_like(re_pfb)
        im_out = np.zeros_like(im_pfb)

        for k in range(n_out):
            # Get M samples (one from each channel)
            re_time = re_pfb[:, k]
            im_time = im_pfb[:, k]

            # Apply FFT (note: we need to apply the FFT model)
            # For simplicity, use NumPy FFT with appropriate scaling
            x = re_time + 1j * im_time
            X = np.fft.fft(x)

            # Reorder output (FFT produces channels in different order)
            # Standard FFT: [0, 1, 2, ..., M/2-1, -M/2, ..., -1]
            # We want: [0, 1, 2, ..., M-1] for channels
            # Apply fftshift equivalent
            X = np.fft.fftshift(X)

            re_out[:, k] = clamp_nbits(X.real.astype(int), self.ow)
            im_out[:, k] = clamp_nbits(X.imag.astype(int), self.ow)

        return re_out, im_out

    def elaborate(self, platform):
        m = Module()

        # Instantiate polyphase filterbank
        m.submodules.pfb = pfb = PolyphaseFilterBank(
            self.M, self.L,
            in_width=self.iw,
            coeff_width=self.coeff_width,
            out_width=self.ow,
        )

        # Store reference for model and delay calculation
        self.pfb = pfb

        # Connect PFB inputs
        m.d.comb += [
            pfb.coeffs_waddr.eq(self.coeffs_waddr),
            pfb.coeffs_wren.eq(self.coeffs_wren),
            pfb.coeffs_wdata.eq(self.coeffs_wdata),
            pfb.re_in.eq(self.re_in),
            pfb.im_in.eq(self.im_in),
            pfb.in_valid.eq(self.in_valid),
            self.in_ready.eq(pfb.in_ready),
        ]

        # Instantiate FFT
        # Use radix-2 for simplicity (all M=2^n are supported)
        m.submodules.fft = fft = FFT(
            width_in=self.ow,
            order_log2=self.order_log2,
            radix=2,
            truncates=self.fft_truncates,
            use_bram_reg=self.use_bram_reg,
        )

        # Store reference for model and delay calculation
        self.fft = fft

        # FFT clock enable - assert when PFB produces output
        m.d.comb += fft.clken.eq(pfb.strobe_out)

        # Counter to feed M samples from PFB to FFT
        fft_sample_count = Signal(range(self.M))
        feeding_fft = Signal()

        # When PFB outputs, start feeding FFT
        with m.If(pfb.strobe_out & ~feeding_fft):
            m.d.sync += [
                feeding_fft.eq(1),
                fft_sample_count.eq(0),
            ]

        # Feed samples to FFT
        with m.If(feeding_fft):
            # Connect current PFB output channel to FFT input
            for j in range(self.M):
                with m.If(fft_sample_count == j):
                    m.d.comb += [
                        fft.re_in.eq(pfb.re_out[j]),
                        fft.im_in.eq(pfb.im_out[j]),
                    ]

            m.d.sync += fft_sample_count.eq(fft_sample_count + 1)

            with m.If(fft_sample_count == (self.M - 1)):
                m.d.sync += feeding_fft.eq(0)

        # Capture FFT outputs
        # The FFT outputs samples sequentially, so we capture them
        fft_out_count = Signal(range(self.M))
        fft_out_valid = Signal(self.M)

        # Track FFT output
        fft_last_q = Signal()
        m.d.sync += fft_last_q.eq(fft.out_last)

        # Increment counter on each FFT output
        with m.If(fft.clken):
            m.d.sync += fft_out_count.eq(fft_out_count + 1)

            # Capture output for current channel
            for j in range(self.M):
                with m.If(fft_out_count == j):
                    m.d.sync += [
                        self.re_out[j].eq(fft.re_out),
                        self.im_out[j].eq(fft.im_out),
                    ]

            # Mark this channel as valid
            m.d.sync += fft_out_valid.eq(
                fft_out_valid | (1 << fft_out_count))

        # Output strobe when all M channels captured
        # This occurs when fft.out_last transitions
        with m.If(fft.out_last & ~fft_last_q):
            m.d.sync += [
                self.strobe_out.eq(1),
                fft_out_valid.eq(0),
                fft_out_count.eq(0),
            ]
        with m.Else():
            m.d.sync += self.strobe_out.eq(0)

        return m


if __name__ == '__main__':
    # Example: Generate Verilog for 32-channel channelizer
    channelizer = PolyphaseChannelizer(M=32, L=16)

    ports = [
        channelizer.coeffs_waddr, channelizer.coeffs_wren,
        channelizer.coeffs_wdata,
        channelizer.re_in, channelizer.im_in,
        channelizer.in_valid, channelizer.in_ready,
        channelizer.strobe_out,
    ]
    # Add all channel outputs
    ports.extend(channelizer.re_out)
    ports.extend(channelizer.im_out)

    amaranth.cli.main(channelizer, ports=ports)
