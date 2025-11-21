#!/usr/bin/env python3
#
# Copyright (C) 2022-2024 Daniel Estevez <daniel@destevez.net>
#
# This file is part of maia-sdr
#
# SPDX-License-Identifier: MIT
#

"""
Audio DMA Example Usage

This example demonstrates how to use the AudioDMARead and AudioDMAWrite
modules for streaming multichannel audio to/from DDR memory.

Example 1: Stereo Audio RX (FPGA -> DDR -> CPU)
------------------------------------------------
"""

from amaranth import *
from maia_hdl.audio_dma import AudioDMARead, AudioDMAWrite


def audio_rx_example():
    """Example: Stereo audio RX DMA with ping-pong buffering"""

    # Create RX DMA with 2 channels (stereo), 4 buffers (ping-pong)
    audio_rx = AudioDMARead(
        base_address=0x1B000000,      # RX base address
        num_buffers=4,                 # 4 buffers for ping-pong
        buffer_size_bytes=256*1024,    # 256 KB per buffer
        num_channels=2,                # Stereo (L+R)
        sample_width=16,               # 16-bit PCM
        axi_width=64,                  # 64-bit DDR interface
        axi_awidth=32,                 # 32-bit address space
        name='audio_rx'
    )

    # Connect to your audio source
    # audio_rx.enable = 1             # Enable DMA
    # audio_rx.audio_data = <stereo samples>  # [L[15:0], R[15:0]]
    # audio_rx.audio_valid = <48kHz strobe>   # 48 kHz sample clock

    # Monitor status
    # current_buf = audio_rx.current_buffer   # Which buffer is being filled
    # irq = audio_rx.buffer_complete          # IRQ when buffer complete
    # error = audio_rx.overflow               # Overflow error flag

    return audio_rx


def audio_tx_example():
    """Example: 5.1 Surround audio TX DMA"""

    # Create TX DMA with 6 channels (5.1 surround), 8 buffers
    audio_tx = AudioDMAWrite(
        base_address=0x1C000000,      # TX base address
        num_buffers=8,                 # 8 buffers for extra buffering
        buffer_size_bytes=256*1024,    # 256 KB per buffer
        num_channels=6,                # 5.1 surround (FL,FR,C,LFE,SL,SR)
        sample_width=16,               # 16-bit PCM
        axi_width=64,                  # 64-bit DDR interface
        axi_awidth=32,                 # 32-bit address space
        name='audio_tx'
    )

    # Connect to your audio sink
    # audio_tx.enable = 1                     # Enable DMA
    # audio_sink.data = audio_tx.audio_data   # 6 channels interleaved
    # audio_sink.valid = audio_tx.audio_valid # Data valid
    # audio_tx.audio_ready = audio_sink.ready # Sink ready

    # Monitor status
    # current_buf = audio_tx.current_buffer   # Which buffer is being read
    # irq = audio_tx.buffer_complete          # IRQ when buffer complete
    # error = audio_tx.underflow              # Underflow error flag

    return audio_tx


def multichannel_routing_example():
    """Example: 16-channel audio routing system"""

    # Create 16-channel RX for multi-track recording
    rx = AudioDMARead(
        base_address=0x1B000000,
        num_buffers=4,
        buffer_size_bytes=256*1024,
        num_channels=16,               # 16 independent channels
        name='audio_rx_16ch'
    )

    # Create 16-channel TX for multi-track playback
    tx = AudioDMAWrite(
        base_address=0x1C000000,
        num_buffers=4,
        buffer_size_bytes=256*1024,
        num_channels=16,
        name='audio_tx_16ch'
    )

    return rx, tx


# Memory Map Information
# ======================
#
# RX Buffer Layout (base 0x1B00_0000):
#   Buffer 0: 0x1B00_0000 - 0x1B03_FFFF (256 KB)
#   Buffer 1: 0x1B04_0000 - 0x1B07_FFFF (256 KB)
#   Buffer 2: 0x1B08_0000 - 0x1B0B_FFFF (256 KB)
#   Buffer 3: 0x1B0C_0000 - 0x1B0F_FFFF (256 KB)
#
# TX Buffer Layout (base 0x1C00_0000):
#   Buffer 0: 0x1C00_0000 - 0x1C03_FFFF (256 KB)
#   Buffer 1: 0x1C04_0000 - 0x1C07_FFFF (256 KB)
#   Buffer 2: 0x1C08_0000 - 0x1C0B_FFFF (256 KB)
#   Buffer 3: 0x1C0C_0000 - 0x1C0F_FFFF (256 KB)
#
# Sample Format (Interleaved):
#   For stereo (2 channels):
#     Word 0: [R[15:0], L[15:0], R[15:0], L[15:0]]  # 2 frames in 64 bits
#   For 5.1 (6 channels):
#     Word 0: [LFE[15:0], C[15:0], FR[15:0], FL[15:0]]
#     Word 1: [LFE[15:0], C[15:0], SR[15:0], SL[15:0]]
#
# Performance Calculations:
# ========================
#
# Stereo (2ch) @ 48 kHz:
#   - Bytes per second: 48000 * 2 * 2 = 192 KB/s
#   - Buffer duration: 256 KB / 192 KB/s = 1.33 seconds
#   - Latency (4 buffers): ~5.3 seconds total buffering
#
# 16-channel @ 48 kHz:
#   - Bytes per second: 48000 * 16 * 2 = 1.536 MB/s
#   - Buffer duration: 256 KB / 1.536 MB/s = 166 ms
#   - Latency (4 buffers): ~666 ms total buffering
#
# AXI3 Bandwidth Requirements:
#   - Peak burst rate: 16 words @ 64 bits = 128 bytes per burst
#   - Burst frequency (stereo): 192 KB/s / 128 B = 1500 bursts/sec
#   - Burst frequency (16ch): 1.536 MB/s / 128 B = 12000 bursts/sec
#
# Interrupt Rate:
#   - Stereo: 1 / 1.33 sec = 0.75 Hz
#   - 16-channel: 1 / 0.166 sec = 6 Hz


if __name__ == '__main__':
    print("Audio DMA Example Usage")
    print("=" * 60)

    print("\n1. Stereo RX DMA:")
    rx = audio_rx_example()
    print(f"   Base: 0x{rx.base_address:08X}")
    print(f"   Channels: {rx.num_channels}")
    print(f"   Buffers: {rx.num_buffers}")
    print(f"   Buffer size: {rx.buffer_size_bytes} bytes")

    print("\n2. 5.1 Surround TX DMA:")
    tx = audio_tx_example()
    print(f"   Base: 0x{tx.base_address:08X}")
    print(f"   Channels: {tx.num_channels}")
    print(f"   Buffers: {tx.num_buffers}")
    print(f"   Buffer size: {tx.buffer_size_bytes} bytes")

    print("\n3. 16-channel Routing:")
    rx16, tx16 = multichannel_routing_example()
    print(f"   RX Base: 0x{rx16.base_address:08X}")
    print(f"   TX Base: 0x{tx16.base_address:08X}")
    print(f"   Channels: {rx16.num_channels}")
