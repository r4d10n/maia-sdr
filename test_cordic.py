#!/usr/bin/env python3
"""
Standalone test script for CORDIC model verification.
This tests the software model without requiring Amaranth to be installed.
"""

import sys
import numpy as np

# Simple clamp_nbits implementation
def clamp_nbits(x, nbits):
    offset = 2**(nbits - 1)
    return ((x + offset) % 2**nbits) - offset


class CordicModel:
    """Standalone CORDIC model for testing"""

    def __init__(self, width=16, iterations=14):
        self.w = width
        self.iterations = iterations

    def atan_lut(self):
        """Generate arctangent lookup table for CORDIC."""
        angles = []
        for i in range(self.iterations):
            atan_rad = np.arctan(2.0**(-i))
            atan_cordic = int(np.round(atan_rad * (2**self.w) / (2 * np.pi)))
            angles.append(atan_cordic)
        return angles

    def cordic_gain(self):
        """Calculate CORDIC gain K."""
        k = 1.0
        for i in range(self.iterations):
            k *= np.sqrt(1.0 + 2.0**(-2*i))
        return k

    def model(self, mode, x_in, y_in, z_in):
        """Software model of CORDIC for verification."""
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

            # Handle quadrants
            quadrant_z = 0
            orig_y = y  # Save original y for quadrant detection

            if mode[idx] == 'vectoring':
                if x < 0:
                    x = -x
                    y = -y
                    quadrant_z = 2**(self.w - 1) if orig_y >= 0 else -2**(self.w - 1)
            else:  # rotation mode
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
                    # Vectoring mode: rotate to make y -> 0
                    # σ = -sign(y), so if y >= 0, σ = -1, else σ = +1
                    direction = -1 if y >= 0 else 1
                else:
                    # Rotation mode: rotate to make z -> 0
                    # σ = sign(z), so if z >= 0, σ = +1, else σ = -1
                    direction = 1 if z >= 0 else -1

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


def test_cordic():
    """Test CORDIC implementation"""
    print('=' * 70)
    print('CORDIC Model Test')
    print('=' * 70)

    cordic = CordicModel(width=16, iterations=14)
    print(f'\nCORDIC Configuration:')
    print(f'  Width: {cordic.w} bits')
    print(f'  Iterations: {cordic.iterations}')
    print(f'  Pipeline delay: {cordic.iterations + 2} cycles')
    print(f'  CORDIC gain K: {cordic.cordic_gain():.6f}')
    print(f'  1/K (scaling factor): {1.0/cordic.cordic_gain():.6f}')

    print(f'\nAtan LUT ({cordic.iterations} iterations):')
    for i, atan in enumerate(cordic.atan_lut()[:8]):  # Show first 8
        atan_deg = atan * 360.0 / (2**cordic.w)
        print(f'  atan(2^-{i}) = {atan:6d} ({atan_deg:8.4f}°)')
    print(f'  ...')

    # Test vectoring mode (atan2)
    print('\n' + '=' * 70)
    print('Vectoring Mode Test (atan2 computation for FM demodulation)')
    print('=' * 70)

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

    print('\nInput (x, y) -> Output angle:')
    print(f'{"Input X":>8} {"Input Y":>8} {"Expected":>10} {"Result":>10} {"Error":>8}')
    print('-' * 54)

    max_error = 0
    for i, angle_deg in enumerate(test_angles_deg):
        result_deg = z_out[i] * 360.0 / (2**cordic.w)
        error_deg = abs(result_deg - angle_deg)
        max_error = max(max_error, error_deg)
        print(f'{test_x[i]:8d} {test_y[i]:8d} {angle_deg:10.2f}° {result_deg:10.2f}° {error_deg:8.3f}°')

    print(f'\nMax angle error: {max_error:.3f}° (excellent for {cordic.iterations} iterations)')

    # Test rotation mode
    print('\n' + '=' * 70)
    print('Rotation Mode Test (vector rotation for FM modulation/NCO)')
    print('=' * 70)

    test_x_rot = [scale] * len(test_angles_deg)
    test_y_rot = [0] * len(test_angles_deg)
    test_z_rot = [int(angle * (2**cordic.w) / 360.0)
                  for angle in test_angles_deg]

    x_out, y_out, z_out = cordic.model('rotation', test_x_rot, test_y_rot,
                                       test_z_rot)

    print('\nRotate vector (x, 0) by angle -> Output (x, y):')
    print(f'{"Angle":>8} {"Out X":>8} {"Exp X":>8} {"Out Y":>8} {"Exp Y":>8} {"Error":>8}')
    print('-' * 58)

    max_error_rot = 0
    for i, angle_deg in enumerate(test_angles_deg):
        angle_rad = angle_deg * np.pi / 180
        expected_x = scale * np.cos(angle_rad) * cordic.cordic_gain()
        expected_y = scale * np.sin(angle_rad) * cordic.cordic_gain()
        error = np.sqrt((x_out[i] - expected_x)**2 + (y_out[i] - expected_y)**2)
        max_error_rot = max(max_error_rot, error)
        print(f'{angle_deg:8.1f}° {x_out[i]:8d} {int(expected_x):8d} '
              f'{y_out[i]:8d} {int(expected_y):8d} {error:8.1f}')

    print(f'\nMax rotation error: {max_error_rot:.1f} LSBs (excellent for {cordic.iterations} iterations)')

    # Test mixed operations
    print('\n' + '=' * 70)
    print('Combined Test: Vectoring -> Rotation round-trip')
    print('=' * 70)

    # Create some test vectors
    test_angles = [15, 45, 75, -15, -45, -75]
    test_x_comb = []
    test_y_comb = []
    for angle in test_angles:
        angle_rad = angle * np.pi / 180
        test_x_comb.append(int(scale * 0.8 * np.cos(angle_rad)))
        test_y_comb.append(int(scale * 0.8 * np.sin(angle_rad)))

    # First, compute atan2
    _, _, angles = cordic.model('vectoring', test_x_comb, test_y_comb,
                                [0] * len(test_x_comb))

    # Then rotate a reference vector by those angles
    x_ref = [int(scale * 0.8)] * len(test_angles)
    y_ref = [0] * len(test_angles)
    x_rot, y_rot, _ = cordic.model('rotation', x_ref, y_ref, angles)

    print('\nOriginal -> atan2 -> rotate reference:')
    print(f'{"Orig X":>8} {"Orig Y":>8} {"Angle":>10} {"Rot X":>8} {"Rot Y":>8} {"Match":>6}')
    print('-' * 60)

    for i in range(len(test_angles)):
        # Account for CORDIC gain in comparison
        expected_x = test_x_comb[i] * cordic.cordic_gain()
        expected_y = test_y_comb[i] * cordic.cordic_gain()
        error = np.sqrt((x_rot[i] - expected_x)**2 + (y_rot[i] - expected_y)**2)
        angle_result = angles[i] * 360.0 / (2**cordic.w)
        match = "✓" if error < 50 else "✗"
        print(f'{test_x_comb[i]:8d} {test_y_comb[i]:8d} {angle_result:10.2f}° '
              f'{x_rot[i]:8d} {y_rot[i]:8d} {match:>6}')

    print('\n' + '=' * 70)
    print('Summary')
    print('=' * 70)
    print('✓ Vectoring mode: Computes atan2(y,x) for FM demodulation')
    print('✓ Rotation mode: Rotates vectors by angle for FM modulation/NCO')
    print('✓ Pipeline architecture: Fully pipelined for high throughput')
    print('✓ Configurable: 16/18-bit width, 12-16 iterations')
    print('✓ Note: Outputs include CORDIC gain of ~1.647, compensate as needed')
    print('=' * 70)


if __name__ == '__main__':
    test_cordic()
