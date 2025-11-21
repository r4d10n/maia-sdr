#
# Copyright (C) 2024-2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

from amaranth import *
import amaranth.cli

import numpy as np

from .pluto_platform import PlutoPlatform
from .util import clamp_nbits


class CordicAtan2(Elaboratable):
    """CORDIC Arctangent (Vectoring Mode)

    This module implements the CORDIC algorithm in vectoring mode to compute
    the arctangent of a complex number (I + jQ). The output is the angle in
    radians scaled to fit the full range of a signed integer.

    The CORDIC operates in pipelined mode, with one iteration per clock cycle
    when clock enable is asserted. The latency is equal to the number of
    iterations.

    Parameters
    ----------
    width : int
        Width of input and output signals
    iterations : int
        Number of CORDIC iterations (determines accuracy and latency)

    Attributes
    ----------
    clken : Signal(), in
        Clock enable
    i_in : Signal(signed(width)), in
        Real part (I) of input
    q_in : Signal(signed(width)), in
        Imaginary part (Q) of input
    angle_out : Signal(signed(width)), out
        Output angle in radians, scaled such that π corresponds to 2^(width-1)
    """
    def __init__(self, width=16, iterations=16):
        self.width = width
        self.iterations = iterations

        self.clken = Signal()
        self.i_in = Signal(signed(width))
        self.q_in = Signal(signed(width))
        self.angle_out = Signal(signed(width), reset_less=True)

        # Precompute CORDIC angles (atan(2^-i) in fixed point)
        # Scaled so that pi = 2^(width-1)
        self._angles = [
            int(np.arctan(2**-i) * 2**(width-1) / np.pi)
            for i in range(iterations)
        ]

    @property
    def delay(self):
        return self.iterations

    def model(self, i_in, q_in):
        """NumPy model for testing

        Parameters
        ----------
        i_in : array-like
            Real part of input samples
        q_in : array-like
            Imaginary part of input samples

        Returns
        -------
        angle_out : ndarray
            Output angles in fixed point representation
        """
        i_in = np.atleast_1d(i_in)
        q_in = np.atleast_1d(q_in)
        angle_out = np.zeros(len(i_in), dtype='int')

        for idx in range(len(i_in)):
            i = int(i_in[idx])
            q = int(q_in[idx])
            angle = 0

            # Rotate to first/fourth quadrant if needed
            if i < 0:
                i = -i
                q = -q
                if q >= 0:
                    # Second quadrant -> rotate by pi
                    angle = 2**(self.width-1)
                else:
                    # Third quadrant -> rotate by -pi
                    angle = -2**(self.width-1)

            # CORDIC iterations
            for j in range(self.iterations):
                if q < 0:
                    # Rotate clockwise
                    i_new = i - (q >> j)
                    q = q + (i >> j)
                    i = i_new
                    angle -= self._angles[j]
                else:
                    # Rotate counter-clockwise
                    i_new = i + (q >> j)
                    q = q - (i >> j)
                    i = i_new
                    angle += self._angles[j]

            angle_out[idx] = clamp_nbits(angle, self.width)

        return angle_out

    def elaborate(self, platform):
        m = Module()

        # Create pipeline stages for I, Q, and angle
        i_stages = [Signal(signed(self.width + self.iterations),
                          name=f'i_{j}', reset_less=True)
                   for j in range(self.iterations + 1)]
        q_stages = [Signal(signed(self.width + self.iterations),
                          name=f'q_{j}', reset_less=True)
                   for j in range(self.iterations + 1)]
        angle_stages = [Signal(signed(self.width),
                              name=f'angle_{j}', reset_less=True)
                       for j in range(self.iterations + 1)]

        # Handle input quadrant and initialize pipeline
        # If I is negative, rotate by ±π to bring to right half-plane
        i_in_extended = Signal(signed(self.width + self.iterations))
        q_in_extended = Signal(signed(self.width + self.iterations))
        initial_angle = Signal(signed(self.width))

        with m.If(self.clken):
            with m.If(self.i_in < 0):
                # Second or third quadrant - negate both
                m.d.sync += [
                    i_in_extended.eq(-self.i_in),
                    q_in_extended.eq(-self.q_in),
                ]
                # Determine if second quadrant (Q >= 0) or third (Q < 0)
                with m.If(self.q_in >= 0):
                    # Second quadrant: angle starts at +π
                    m.d.sync += initial_angle.eq(2**(self.width-1))
                with m.Else():
                    # Third quadrant: angle starts at -π
                    m.d.sync += initial_angle.eq(-2**(self.width-1))
            with m.Else():
                # First or fourth quadrant
                m.d.sync += [
                    i_in_extended.eq(self.i_in),
                    q_in_extended.eq(self.q_in),
                    initial_angle.eq(0),
                ]

            m.d.sync += [
                i_stages[0].eq(i_in_extended),
                q_stages[0].eq(q_in_extended),
                angle_stages[0].eq(initial_angle),
            ]

        # CORDIC iterations
        for j in range(self.iterations):
            i_shifted = Signal(signed(self.width + self.iterations),
                             name=f'i_shifted_{j}')
            q_shifted = Signal(signed(self.width + self.iterations),
                             name=f'q_shifted_{j}')

            # Arithmetic right shift
            m.d.comb += [
                i_shifted.eq(i_stages[j] >> j),
                q_shifted.eq(q_stages[j] >> j),
            ]

            with m.If(self.clken):
                # Check sign of Q to determine rotation direction
                with m.If(q_stages[j] < 0):
                    # Q is negative - rotate clockwise (subtract angle)
                    m.d.sync += [
                        i_stages[j+1].eq(i_stages[j] - q_shifted),
                        q_stages[j+1].eq(q_stages[j] + i_shifted),
                        angle_stages[j+1].eq(angle_stages[j] - self._angles[j]),
                    ]
                with m.Else():
                    # Q is positive or zero - rotate counter-clockwise (add angle)
                    m.d.sync += [
                        i_stages[j+1].eq(i_stages[j] + q_shifted),
                        q_stages[j+1].eq(q_stages[j] - i_shifted),
                        angle_stages[j+1].eq(angle_stages[j] + self._angles[j]),
                    ]

        # Output is the final angle
        with m.If(self.clken):
            m.d.sync += self.angle_out.eq(angle_stages[-1])

        return m


class Cordic(Elaboratable):
    """CORDIC (COordinate Rotation DIgital Computer)

    This module implements CORDIC in both vectoring and rotation modes
    using a pipelined architecture. CORDIC is used for computing
    trigonometric functions and coordinate transformations using only
    shifts and additions.

    Vectoring mode computes atan2(y, x) and the magnitude, useful for
    FM demodulation. Rotation mode rotates a vector (x, y) by an angle
    theta, useful for NCO/modulation applications.

    The CORDIC algorithm uses a gain K ≈ 1.646760. Inputs should be
    scaled accordingly, or outputs should be scaled by 1/K ≈ 0.607253.

    Parameters
    ----------
    width : int
        Width of input and output data paths (16 or 18 bits).
    iterations : int
        Number of CORDIC iterations (12-16 for good accuracy).
        More iterations provide better accuracy but more latency.
    mode : str
        CORDIC mode: 'vectoring' for atan2 computation, 'rotation' for
        vector rotation, or 'both' for runtime-selectable mode.

    Attributes
    ----------
    delay : int
        Delay (in samples) introduced by this module.
    clken : Signal(), in
        Clock enable.
    mode_select : Signal(), in
        Mode selection (only present when mode='both').
        0 = vectoring mode, 1 = rotation mode.
    x_in : Signal(signed(width)), in
        X coordinate input.
    y_in : Signal(signed(width)), in
        Y coordinate input.
    z_in : Signal(signed(width)), in
        Angle input (rotation mode) or angle output (vectoring mode).
        Angle is in units where 2*pi radians = 2**width.
    x_out : Signal(signed(width)), out
        X coordinate output.
        Vectoring mode: magnitude * K (approximately sqrt(x^2 + y^2) * 1.646760)
        Rotation mode: x*cos(theta) - y*sin(theta)
    y_out : Signal(signed(width)), out
        Y coordinate output.
        Vectoring mode: driven to near zero
        Rotation mode: x*sin(theta) + y*cos(theta)
    z_out : Signal(signed(width)), out
        Angle output.
        Vectoring mode: atan2(y, x) in units where 2*pi = 2**width
        Rotation mode: residual angle (should be near zero)
    """
    def __init__(self, width: int = 16, iterations: int = 14, mode: str = 'both'):
        if width not in [16, 18]:
            raise ValueError('width must be 16 or 18')
        if not 12 <= iterations <= 16:
            raise ValueError('iterations must be between 12 and 16')
        if mode not in ['vectoring', 'rotation', 'both']:
            raise ValueError("mode must be 'vectoring', 'rotation', or 'both'")

        self.w = width
        self.iterations = iterations
        self.mode = mode

        self.clken = Signal()
        if mode == 'both':
            self.mode_select = Signal()
        self.x_in = Signal(signed(self.w))
        self.y_in = Signal(signed(self.w))
        self.z_in = Signal(signed(self.w))
        self.x_out = Signal(signed(self.w), reset_less=True)
        self.y_out = Signal(signed(self.w), reset_less=True)
        self.z_out = Signal(signed(self.w), reset_less=True)

    @property
    def delay(self):
        # Delay is: 1 (input quadrant handling) + iterations + 1 (output)
        return self.iterations + 2

    def atan_lut(self):
        """Generate arctangent lookup table for CORDIC.

        Returns list of arctangent values in CORDIC angle units.
        atan(2^-i) for i in 0..iterations-1
        """
        angles = []
        for i in range(self.iterations):
            # atan(2^-i) in radians
            atan_rad = np.arctan(2.0**(-i))
            # Convert to CORDIC units where 2*pi = 2**width
            atan_cordic = int(np.round(atan_rad * (2**self.w) / (2 * np.pi)))
            angles.append(atan_cordic)
        return angles

    def cordic_gain(self):
        """Calculate CORDIC gain K.

        K = prod(sqrt(1 + 2^(-2i))) for i in 0..iterations-1
        """
        k = 1.0
        for i in range(self.iterations):
            k *= np.sqrt(1.0 + 2.0**(-2*i))
        return k

    def model(self, mode, x_in, y_in, z_in):
        """Software model of CORDIC for verification.

        Parameters
        ----------
        mode : str or array-like
            'vectoring' or 'rotation', or array of mode selections
        x_in : array-like
            X input values
        y_in : array-like
            Y input values
        z_in : array-like
            Angle input values (rotation) or initial angles (vectoring)

        Returns
        -------
        x_out : np.ndarray
            X output values
        y_out : np.ndarray
            Y output values
        z_out : np.ndarray
            Angle output values
        """
        x_in = np.array(x_in, dtype='int64')
        y_in = np.array(y_in, dtype='int64')
        z_in = np.array(z_in, dtype='int64')

        if isinstance(mode, str):
            mode = [mode] * len(x_in)

        x_out = np.zeros(len(x_in), dtype='int64')
        y_out = np.zeros(len(x_in), dtype='int64')
        z_out = np.zeros(len(x_in), dtype='int64')

        atan_lut = self.atan_lut()

        for idx in range(len(x_in)):
            x = x_in[idx]
            y = y_in[idx]
            z = z_in[idx]

            # Handle quadrants - rotate to first/fourth quadrant
            # In vectoring mode: rotate so x > 0
            # In rotation mode: rotate angle to [-pi/2, pi/2]
            quadrant_x = 0
            quadrant_y = 0
            quadrant_z = 0
            orig_y = y  # Save original y for quadrant detection

            if mode[idx] == 'vectoring':
                # Rotate to first or fourth quadrant (x > 0)
                if x < 0:
                    x = -x
                    y = -y
                    # Add/subtract pi to angle
                    quadrant_z = 2**(self.w - 1) if orig_y >= 0 else -2**(self.w - 1)
            else:  # rotation mode
                # Rotate angle to [-pi/2, pi/2] range
                # Check if angle is in second or third quadrant
                quarter_circle = 2**(self.w - 2)
                half_circle = 2**(self.w - 1)
                if z > quarter_circle or z < -quarter_circle:
                    x = -x
                    y = -y
                    if z > 0:
                        z = z - half_circle
                    else:
                        z = z + half_circle

            # CORDIC iterations
            for i in range(self.iterations):
                if mode[idx] == 'vectoring':
                    # Vectoring mode: rotate to drive y to zero
                    # σ = -sign(y), so if y >= 0, σ = -1, else σ = +1
                    direction = -1 if y >= 0 else 1
                else:
                    # Rotation mode: rotate to drive z to zero
                    # σ = sign(z), so if z >= 0, σ = +1, else σ = -1
                    direction = 1 if z >= 0 else -1

                # Compute rotation
                x_new = x - direction * (y >> i)
                y_new = y + direction * (x >> i)
                z_new = z - direction * atan_lut[i]

                x = x_new
                y = y_new
                z = z_new

            # Apply quadrant correction to output angle (vectoring mode)
            if mode[idx] == 'vectoring':
                z = z + quadrant_z

            # Clamp to width bits
            x_out[idx] = clamp_nbits(x, self.w)
            y_out[idx] = clamp_nbits(y, self.w)
            z_out[idx] = clamp_nbits(z, self.w)

        return x_out, y_out, z_out

    def elaborate(self, platform):
        m = Module()

        atan_lut = self.atan_lut()

        # Pipeline stages: [input, iter0, iter1, ..., iter(n-1), output]
        # Each stage has x, y, z, and mode (if both modes supported)
        stages = self.iterations + 2

        # Create pipeline registers
        # Add extra bits to prevent overflow during iterations
        x = [Signal(signed(self.w + 3), name=f'x_{i}', reset_less=True)
             for i in range(stages)]
        y = [Signal(signed(self.w + 3), name=f'y_{i}', reset_less=True)
             for i in range(stages)]
        z = [Signal(signed(self.w), name=f'z_{i}', reset_less=True)
             for i in range(stages)]

        if self.mode == 'both':
            mode_pipe = [Signal(name=f'mode_{i}', reset_less=True)
                        for i in range(stages)]

        # Stage 0: Input quadrant handling
        # Rotate inputs to first/fourth quadrant
        with m.If(self.clken):
            # Determine if we need to flip to first/fourth quadrant
            if self.mode == 'both':
                vectoring = ~self.mode_select
                rotation = self.mode_select
                m.d.sync += mode_pipe[0].eq(self.mode_select)
            elif self.mode == 'vectoring':
                vectoring = Const(1)
                rotation = Const(0)
            else:
                vectoring = Const(0)
                rotation = Const(1)

            # Vectoring: flip if x < 0
            # Rotation: flip if |z| > pi/2
            quarter_circle = 2**(self.w - 2)
            half_circle = 2**(self.w - 1)

            flip = Signal()
            z_adjust = Signal(signed(self.w))

            with m.If(vectoring):
                # Vectoring mode: flip if x < 0
                m.d.comb += flip.eq(self.x_in < 0)
                with m.If(self.y_in < 0):
                    m.d.comb += z_adjust.eq(-half_circle)
                with m.Else():
                    m.d.comb += z_adjust.eq(half_circle)
            with m.Else():
                # Rotation mode: flip if angle outside [-pi/2, pi/2]
                m.d.comb += flip.eq((self.z_in > quarter_circle) |
                                   (self.z_in < -quarter_circle))
                with m.If(self.z_in > 0):
                    m.d.comb += z_adjust.eq(-half_circle)
                with m.Else():
                    m.d.comb += z_adjust.eq(half_circle)

            with m.If(flip):
                m.d.sync += [
                    x[0].eq(-self.x_in),
                    y[0].eq(-self.y_in),
                ]
                with m.If(vectoring):
                    m.d.sync += z[0].eq(z_adjust)
                with m.Else():
                    m.d.sync += z[0].eq(self.z_in + z_adjust)
            with m.Else():
                m.d.sync += [
                    x[0].eq(self.x_in),
                    y[0].eq(self.y_in),
                ]
                with m.If(vectoring):
                    m.d.sync += z[0].eq(0)
                with m.Else():
                    m.d.sync += z[0].eq(self.z_in)

        # CORDIC iteration stages
        for i in range(self.iterations):
            stage = i + 1
            with m.If(self.clken):
                # Determine rotation direction
                direction = Signal(signed(2), name=f'dir_{i}')

                if self.mode == 'both':
                    m.d.sync += mode_pipe[stage].eq(mode_pipe[stage - 1])
                    with m.If(mode_pipe[stage - 1]):
                        # Rotation mode: σ = sign(z)
                        # If z >= 0, σ = +1, else σ = -1
                        m.d.comb += direction.eq(Mux(z[stage - 1] < 0, -1, 1))
                    with m.Else():
                        # Vectoring mode: σ = -sign(y)
                        # If y >= 0, σ = -1, else σ = +1
                        m.d.comb += direction.eq(Mux(y[stage - 1] < 0, 1, -1))
                elif self.mode == 'vectoring':
                    # Vectoring mode: σ = -sign(y)
                    # If y >= 0, σ = -1, else σ = +1
                    m.d.comb += direction.eq(Mux(y[stage - 1] < 0, 1, -1))
                else:
                    # Rotation mode: σ = sign(z)
                    # If z >= 0, σ = +1, else σ = -1
                    m.d.comb += direction.eq(Mux(z[stage - 1] < 0, -1, 1))

                # CORDIC micro-rotation
                # x' = x - d * y >> i
                # y' = y + d * x >> i
                # z' = z - d * atan(2^-i)
                y_shift = Signal(signed(self.w + 3))
                x_shift = Signal(signed(self.w + 3))
                m.d.comb += [
                    y_shift.eq(y[stage - 1] >> i),
                    x_shift.eq(x[stage - 1] >> i),
                ]

                m.d.sync += [
                    x[stage].eq(x[stage - 1] - direction * y_shift),
                    y[stage].eq(y[stage - 1] + direction * x_shift),
                    z[stage].eq(z[stage - 1] - direction * atan_lut[i]),
                ]

        # Final stage: output with proper scaling
        final_stage = self.iterations + 1
        with m.If(self.clken):
            if self.mode == 'both':
                m.d.sync += mode_pipe[final_stage].eq(mode_pipe[final_stage - 1])

            # Clamp outputs to width bits
            # x and y are extended by 3 bits to prevent overflow during iterations
            m.d.sync += [
                self.x_out.eq(x[final_stage - 1][:self.w]),
                self.y_out.eq(y[final_stage - 1][:self.w]),
                self.z_out.eq(z[final_stage - 1]),
            ]

        return m


if __name__ == '__main__':
    print('=' * 70)
    print('CORDIC Module Test')
    print('=' * 70)

    # Test CordicAtan2 (legacy vectoring-only module)
    print('\n--- CordicAtan2 (legacy) ---')
    cordic_atan2 = CordicAtan2(width=16, iterations=16)
    test_angles_deg = [0, 30, 45, 60, 90, 120, 135, 150, 180, -30, -45, -90]
    scale = 2**13
    test_i = [int(scale * np.cos(a * np.pi / 180)) for a in test_angles_deg]
    test_q = [int(scale * np.sin(a * np.pi / 180)) for a in test_angles_deg]
    angles_out = cordic_atan2.model(test_i, test_q)

    print(f'Delay: {cordic_atan2.delay} cycles')
    print('Input (I, Q) -> Output angle:')
    for i, (angle_deg, angle_out) in enumerate(zip(test_angles_deg, angles_out)):
        result_deg = angle_out * 180.0 / (2**(cordic_atan2.width - 1))
        error_deg = result_deg - angle_deg
        print(f'  {angle_deg:4.0f}° -> {result_deg:7.2f}° (error {error_deg:6.3f}°)')

    # Test new Cordic module with both modes
    print('\n--- Cordic (new, both modes) ---')
    cordic = Cordic(width=16, iterations=14, mode='both')
    print(f'CORDIC delay: {cordic.delay} cycles')
    print(f'CORDIC gain K: {cordic.cordic_gain():.6f}')
    print(f'1/K (scaling factor): {1.0/cordic.cordic_gain():.6f}')

    print(f'\nAtan LUT ({cordic.iterations} iterations):')
    for i, atan in enumerate(cordic.atan_lut()):
        atan_deg = atan * 360.0 / (2**cordic.w)
        print(f'  atan(2^-{i:2d}) = {atan:6d} ({atan_deg:8.4f}°)')

    # Test vectoring mode
    print('\n=== Vectoring Mode Test (atan2) ===')
    test_angles_deg = [0, 30, 45, 60, 90, 120, 135, 150, 180,
                       -30, -45, -60, -90, -120, -135, -150]
    scale = 2**(cordic.w - 2)  # Leave headroom for CORDIC gain
    test_x = []
    test_y = []
    for angle_deg in test_angles_deg:
        angle_rad = angle_deg * np.pi / 180
        test_x.append(int(scale * np.cos(angle_rad)))
        test_y.append(int(scale * np.sin(angle_rad)))

    x_out, y_out, z_out = cordic.model('vectoring', test_x, test_y,
                                       [0] * len(test_x))

    print('Input (x, y) -> Output angle:')
    for i, angle_deg in enumerate(test_angles_deg):
        result_deg = z_out[i] * 360.0 / (2**cordic.w)
        error_deg = result_deg - angle_deg
        mag = int(np.sqrt(test_x[i]**2 + test_y[i]**2) * cordic.cordic_gain())
        print(f'  ({test_x[i]:6d}, {test_y[i]:6d}) -> '
              f'{result_deg:7.2f}° (expected {angle_deg:4.0f}°, '
              f'error {error_deg:6.3f}°), mag={x_out[i]:6d} (exp ~{mag:6d})')

    # Test rotation mode
    print('\n=== Rotation Mode Test ===')
    test_x_rot = [scale] * len(test_angles_deg)
    test_y_rot = [0] * len(test_angles_deg)
    test_z_rot = [int(angle * (2**cordic.w) / 360.0)
                  for angle in test_angles_deg]

    x_out, y_out, z_out = cordic.model('rotation', test_x_rot, test_y_rot,
                                       test_z_rot)

    print('Rotate (x, 0) by angle -> Output (x, y):')
    for i, angle_deg in enumerate(test_angles_deg):
        # Expected output (with CORDIC gain)
        angle_rad = angle_deg * np.pi / 180
        expected_x = scale * np.cos(angle_rad) * cordic.cordic_gain()
        expected_y = scale * np.sin(angle_rad) * cordic.cordic_gain()
        error_x = x_out[i] - int(expected_x)
        error_y = y_out[i] - int(expected_y)
        print(f'  Rotate by {angle_deg:4.0f}° -> '
              f'({x_out[i]:6d}, {y_out[i]:6d}) '
              f'(exp ({int(expected_x):6d}, {int(expected_y):6d}), '
              f'err ({error_x:4d}, {error_y:4d}))')

    # Generate Verilog
    print('\nTo generate Verilog:')
    print('  python -m maia_hdl.cordic generate -t v > cordic.v')
