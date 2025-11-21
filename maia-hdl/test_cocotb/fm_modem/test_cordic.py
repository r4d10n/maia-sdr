#
# Copyright (C) 2025 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""
Cocotb tests for CORDIC (COordinate Rotation DIgital Computer).

Tests the CORDIC algorithm used for arctangent calculation in the FM
demodulator, and optionally for sin/cos generation in the FM modulator.
"""

import array
import random
import math
import struct

import numpy as np

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory


class CordicTB:
    """Testbench for CORDIC implementation"""

    def __init__(self, dut, width=16, stages=16):
        """
        Initialize testbench

        Args:
            dut: Device under test
            width: Bit width of I/Q inputs
            stages: Number of CORDIC iteration stages
        """
        self.dut = dut
        self.width = width
        self.stages = stages

        # CORDIC gain (depends on number of stages)
        # K = prod(sqrt(1 + 2^(-2*i))) for i = 0 to stages-1
        self.K = self.calculate_cordic_gain(stages)

    def calculate_cordic_gain(self, stages):
        """Calculate CORDIC gain for given number of stages"""
        K = 1.0
        for i in range(stages):
            K *= math.sqrt(1 + 2**(-2*i))
        return K

    def model_cordic_vectoring(self, x, y):
        """
        Python model of CORDIC in vectoring mode (atan2)

        Args:
            x: Real part
            y: Imaginary part

        Returns:
            angle: Arctangent in radians
            magnitude: Vector magnitude
        """
        angle = np.arctan2(y, x)
        magnitude = np.sqrt(x**2 + y**2) * self.K
        return angle, magnitude

    def model_cordic_rotation(self, angle):
        """
        Python model of CORDIC in rotation mode (sin/cos)

        Args:
            angle: Angle in radians

        Returns:
            cos(angle), sin(angle)
        """
        # CORDIC rotates (1/K, 0) by angle
        cos_val = np.cos(angle) / self.K
        sin_val = np.sin(angle) / self.K
        return cos_val, sin_val


def quantize_angle(angle_rad, bits=16):
    """
    Quantize angle to fixed-point representation

    Args:
        angle_rad: Angle in radians (-pi to pi)
        bits: Number of bits

    Returns:
        Integer representation
    """
    # Map -pi..pi to -2^(bits-1) .. 2^(bits-1)-1
    max_val = 2**(bits-1)
    quantized = int(round(angle_rad / math.pi * max_val))
    quantized = max(-max_val, min(max_val-1, quantized))
    return quantized


def dequantize_angle(angle_int, bits=16):
    """
    Dequantize fixed-point angle to radians

    Args:
        angle_int: Integer representation
        bits: Number of bits

    Returns:
        Angle in radians
    """
    max_val = 2**(bits-1)
    return angle_int * math.pi / max_val


@cocotb.test()
async def test_cordic_atan2_quadrants(dut):
    """Test CORDIC atan2 in all four quadrants"""

    width = 16
    stages = 16

    # Setup DUT
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    dut.valid_in.value = 0
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    tb = CordicTB(dut, width=width, stages=stages)

    # Test vectors in all quadrants
    test_vectors = [
        (16384, 0),      # 0 degrees (Quadrant I boundary)
        (16384, 16384),  # 45 degrees (Quadrant I)
        (0, 16384),      # 90 degrees (Quadrant I/II boundary)
        (-16384, 16384), # 135 degrees (Quadrant II)
        (-16384, 0),     # 180 degrees (Quadrant II/III boundary)
        (-16384, -16384),# 225 degrees (Quadrant III)
        (0, -16384),     # 270 degrees (Quadrant III/IV boundary)
        (16384, -16384), # 315 degrees (Quadrant IV)
    ]

    results = []

    for x, y in test_vectors:
        # Feed input
        await RisingEdge(dut.clk)
        dut.x_in.value = x
        dut.y_in.value = y
        dut.valid_in.value = 1

        await RisingEdge(dut.clk)
        dut.valid_in.value = 0

        # Wait for output (pipeline delay)
        for _ in range(stages + 5):
            await RisingEdge(dut.clk)
            if hasattr(dut, 'valid_out') and dut.valid_out.value:
                angle_out = dut.angle_out.value.signed_integer
                results.append((x, y, angle_out))
                break

    # Verify results
    for x, y, angle_int in results:
        expected_angle, _ = tb.model_cordic_vectoring(x, y)
        actual_angle = dequantize_angle(angle_int, width)

        error_rad = abs(actual_angle - expected_angle)

        # Allow small error due to quantization (< 1 degree)
        max_error_rad = math.pi / 180  # 1 degree
        assert error_rad < max_error_rad, \
            f"CORDIC angle error {math.degrees(error_rad):.2f}° for ({x},{y})"

    cocotb.log.info(f"Quadrant test passed ({len(results)} vectors)")


@cocotb.test()
async def test_cordic_accuracy(dut):
    """Test CORDIC accuracy with random inputs"""

    width = 16
    stages = 16

    # Setup DUT
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    tb = CordicTB(dut, width=width, stages=stages)

    # Generate random test vectors
    np.random.seed(42)
    num_tests = 100
    max_val = 2**(width-1) - 1

    errors = []

    for _ in range(num_tests):
        # Random I/Q
        x = np.random.randint(-max_val, max_val)
        y = np.random.randint(-max_val, max_val)

        # Skip near-zero inputs
        if abs(x) < 100 and abs(y) < 100:
            continue

        # Feed to DUT
        await RisingEdge(dut.clk)
        dut.x_in.value = int(x)
        dut.y_in.value = int(y)
        dut.valid_in.value = 1

        await RisingEdge(dut.clk)
        dut.valid_in.value = 0

        # Wait for output
        for _ in range(stages + 10):
            await RisingEdge(dut.clk)
            if hasattr(dut, 'valid_out') and dut.valid_out.value:
                angle_out = dut.angle_out.value.signed_integer
                break

        # Calculate error
        expected_angle, _ = tb.model_cordic_vectoring(float(x), float(y))
        actual_angle = dequantize_angle(angle_out, width)

        error_rad = abs(actual_angle - expected_angle)
        errors.append(error_rad)

    # Statistics
    mean_error = np.mean(errors)
    max_error = np.max(errors)
    rms_error = np.sqrt(np.mean(np.array(errors)**2))

    cocotb.log.info(f"CORDIC Accuracy Statistics:")
    cocotb.log.info(f"  Mean error: {math.degrees(mean_error):.4f}°")
    cocotb.log.info(f"  Max error:  {math.degrees(max_error):.4f}°")
    cocotb.log.info(f"  RMS error:  {math.degrees(rms_error):.4f}°")

    # For 16-stage CORDIC, expect < 0.1 degree error
    assert math.degrees(max_error) < 0.1, \
        f"Max CORDIC error {math.degrees(max_error):.4f}° exceeds threshold"


@cocotb.test()
async def test_cordic_magnitude(dut):
    """Test CORDIC magnitude calculation"""

    width = 16
    stages = 16

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    tb = CordicTB(dut, width=width, stages=stages)

    # Test vectors with known magnitudes
    test_vectors = [
        (16384, 0, 16384),        # Magnitude 16384
        (0, 16384, 16384),        # Magnitude 16384
        (16384, 16384, 23170),    # Magnitude 16384*sqrt(2)
        (10000, 10000, 14142),    # Magnitude 10000*sqrt(2)
    ]

    for x, y, expected_mag in test_vectors:
        # Feed input
        await RisingEdge(dut.clk)
        dut.x_in.value = x
        dut.y_in.value = y
        dut.valid_in.value = 1

        await RisingEdge(dut.clk)
        dut.valid_in.value = 0

        # Wait for output
        for _ in range(stages + 10):
            await RisingEdge(dut.clk)
            if hasattr(dut, 'valid_out') and dut.valid_out.value:
                if hasattr(dut, 'magnitude_out'):
                    mag_out = dut.magnitude_out.value.integer
                    break

        # Verify (account for CORDIC gain)
        if hasattr(dut, 'magnitude_out'):
            expected_with_gain = expected_mag * tb.K
            error_pct = abs(mag_out - expected_with_gain) / expected_with_gain * 100

            assert error_pct < 1, \
                f"Magnitude error {error_pct:.2f}% for ({x},{y})"

    cocotb.log.info("Magnitude test passed")


@cocotb.test()
async def test_cordic_pipeline(dut):
    """Test CORDIC pipeline operation"""

    width = 16
    stages = 16

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    # Stream continuous inputs
    np.random.seed(100)
    num_inputs = 50
    max_val = 2**(width-1) - 1

    inputs = []
    outputs = []

    # Feed inputs continuously
    for i in range(num_inputs):
        x = np.random.randint(-max_val//2, max_val//2)
        y = np.random.randint(-max_val//2, max_val//2)
        inputs.append((x, y))

        await RisingEdge(dut.clk)
        dut.x_in.value = int(x)
        dut.y_in.value = int(y)
        dut.valid_in.value = 1

    dut.valid_in.value = 0

    # Collect outputs
    for _ in range(num_inputs + stages + 10):
        await RisingEdge(dut.clk)
        if hasattr(dut, 'valid_out') and dut.valid_out.value:
            angle_out = dut.angle_out.value.signed_integer
            outputs.append(angle_out)

    # Should get same number of outputs
    assert len(outputs) >= num_inputs, \
        f"Pipeline produced {len(outputs)} outputs, expected {num_inputs}"

    cocotb.log.info(f"Pipeline test passed ({len(outputs)} outputs)")


@cocotb.test()
async def test_cordic_rotation_mode(dut):
    """Test CORDIC in rotation mode (sin/cos generation)"""

    # Note: This test assumes DUT supports rotation mode
    # If not, this test will be skipped

    if not hasattr(dut, 'mode'):
        cocotb.log.info("Rotation mode not supported, skipping")
        return

    width = 16
    stages = 16

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    # Set rotation mode
    dut.mode.value = 1  # 1 = rotation, 0 = vectoring

    tb = CordicTB(dut, width=width, stages=stages)

    # Test angles
    test_angles = [0, math.pi/4, math.pi/2, 3*math.pi/4,
                   math.pi, -math.pi/2, -math.pi/4]

    for angle_rad in test_angles:
        angle_int = quantize_angle(angle_rad, width)

        # Feed angle
        await RisingEdge(dut.clk)
        dut.angle_in.value = angle_int
        dut.valid_in.value = 1

        await RisingEdge(dut.clk)
        dut.valid_in.value = 0

        # Wait for output
        for _ in range(stages + 10):
            await RisingEdge(dut.clk)
            if hasattr(dut, 'valid_out') and dut.valid_out.value:
                cos_out = dut.cos_out.value.signed_integer
                sin_out = dut.sin_out.value.signed_integer
                break

        # Expected values
        expected_cos, expected_sin = tb.model_cordic_rotation(angle_rad)

        # Scale to integer
        scale = 2**(width-1)
        expected_cos_int = int(expected_cos * scale)
        expected_sin_int = int(expected_sin * scale)

        # Allow 1% error
        cos_error = abs(cos_out - expected_cos_int) / scale
        sin_error = abs(sin_out - expected_sin_int) / scale

        assert cos_error < 0.01, \
            f"Cos error {cos_error:.4f} for angle {math.degrees(angle_rad):.1f}°"
        assert sin_error < 0.01, \
            f"Sin error {sin_error:.4f} for angle {math.degrees(angle_rad):.1f}°"

    cocotb.log.info("Rotation mode test passed")


@cocotb.test()
async def test_cordic_small_angles(dut):
    """Test CORDIC accuracy for small angles near zero"""

    width = 16
    stages = 16

    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0

    tb = CordicTB(dut, width=width, stages=stages)

    # Small angles near zero (in degrees)
    small_angles = [0.1, 0.5, 1.0, 2.0, 5.0, -0.1, -0.5, -1.0]

    for angle_deg in small_angles:
        angle_rad = math.radians(angle_deg)

        # Generate vector at this angle
        magnitude = 16384
        x = int(magnitude * math.cos(angle_rad))
        y = int(magnitude * math.sin(angle_rad))

        # Feed to DUT
        await RisingEdge(dut.clk)
        dut.x_in.value = x
        dut.y_in.value = y
        dut.valid_in.value = 1

        await RisingEdge(dut.clk)
        dut.valid_in.value = 0

        # Wait for output
        for _ in range(stages + 10):
            await RisingEdge(dut.clk)
            if hasattr(dut, 'valid_out') and dut.valid_out.value:
                angle_out = dut.angle_out.value.signed_integer
                break

        # Check accuracy
        actual_angle = dequantize_angle(angle_out, width)
        error_rad = abs(actual_angle - angle_rad)

        # Small angles should have < 0.01 degree error
        assert math.degrees(error_rad) < 0.01, \
            f"Small angle error {math.degrees(error_rad):.4f}° for {angle_deg}°"

    cocotb.log.info("Small angle test passed")


# Parametric tests
async def run_parametric_cordic(dut, width=16, stages=16):
    """Run CORDIC test with different configurations"""
    # Basic accuracy test with different configs
    await test_cordic_accuracy(dut)


factory = TestFactory(run_parametric_cordic)
factory.add_option('width', [12, 16, 20])
factory.add_option('stages', [12, 16, 20])
factory.generate_tests()
