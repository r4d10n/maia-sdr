# Audio DMA Controller

Comprehensive audio DMA controller implementation for streaming multichannel audio between FPGA and CPU via DDR memory.

## Overview

This module provides two DMA engines for audio streaming:

- **AudioDMARead**: RX path (FPGA → DDR → CPU) for audio capture
- **AudioDMAWrite**: TX path (CPU → DDR → FPGA) for audio playback

Both engines support:
- 1-16 channels of audio
- 16-bit PCM samples at 48 kHz
- Interleaved channel format
- AXI3 64-bit DDR interface
- Ring buffer with ping-pong buffering
- Interrupt generation on buffer completion
- Overflow/underflow detection

## Architecture

```
AudioDMARead (RX):
    Audio Source (48kHz) → Sample Buffer → FIFO → AXI3 Manager → DDR Ring Buffer → CPU

AudioDMAWrite (TX):
    CPU → DDR Ring Buffer → AXI3 Manager → FIFO → Sample Unpacker → Audio Sink (48kHz)
```

### Key Features

1. **Ring Buffer Management**
   - Configurable 2-16 buffers per ring
   - Default: 4 buffers for double/triple buffering
   - 256 KB per buffer (configurable)
   - Automatic buffer rotation

2. **Sample Packing**
   - Efficient packing of samples into 64-bit AXI words
   - Stereo: 2 frames per 64-bit word
   - Quad: 1 frame per 64-bit word
   - Automatic interleaving by channel

3. **Flow Control**
   - Internal 64-entry FIFO for burst buffering
   - Overflow detection (RX) when FIFO full
   - Underflow detection (TX) when FIFO empty
   - Up to 4 outstanding AXI bursts

4. **Performance**
   - 16-word (128 byte) AXI bursts for optimal DDR efficiency
   - Typical bandwidth: 192 KB/s (stereo) to 1.5 MB/s (16-channel)
   - Low interrupt rate: 0.75 Hz (stereo) to 6 Hz (16-channel)

## Memory Map

### Default Addresses

| Component | Base Address | Size | Description |
|-----------|--------------|------|-------------|
| RX Buffer | 0x1B00_0000 | 1 MB | Audio capture ring buffer |
| TX Buffer | 0x1C00_0000 | 1 MB | Audio playback ring buffer |

### Buffer Layout Example (4 buffers × 256 KB)

**RX Buffers (0x1B00_0000):**
```
Buffer 0: 0x1B00_0000 - 0x1B03_FFFF (256 KB)
Buffer 1: 0x1B04_0000 - 0x1B07_FFFF (256 KB)
Buffer 2: 0x1B08_0000 - 0x1B0B_FFFF (256 KB)
Buffer 3: 0x1B0C_0000 - 0x1B0F_FFFF (256 KB)
```

**TX Buffers (0x1C00_0000):**
```
Buffer 0: 0x1C00_0000 - 0x1C03_FFFF (256 KB)
Buffer 1: 0x1C04_0000 - 0x1C07_FFFF (256 KB)
Buffer 2: 0x1C08_0000 - 0x1C0B_FFFF (256 KB)
Buffer 3: 0x1C0C_0000 - 0x1C0F_FFFF (256 KB)
```

## Sample Format

Samples are interleaved by channel in little-endian format:

### Stereo (2 channels)
```
64-bit Word: [Sample1_R, Sample1_L, Sample0_R, Sample0_L]
             [  15:0       15:0        15:0       15:0   ]

Example:
Word 0: [R1, L1, R0, L0]  (2 stereo frames)
Word 1: [R3, L3, R2, L2]
...
```

### Quad (4 channels)
```
64-bit Word: [Ch3, Ch2, Ch1, Ch0]
             [15:0  15:0  15:0  15:0]

Example:
Word 0: [FL, FR, C, LFE]  (1 quad frame)
Word 1: [FL, FR, C, LFE]
...
```

### 5.1 Surround (6 channels)
```
Frame: FL, FR, C, LFE, SL, SR (Front L/R, Center, LFE, Surround L/R)

Word 0: [FR, FL, -, -]     (partial frame)
Word 1: [SL, LFE, C, -]    (partial frame)
Word 2: [-, -, SR, -]      (partial frame)
```

### 16 Channels
```
Frame: Ch0-Ch15

Word 0: [Ch3, Ch2, Ch1, Ch0]
Word 1: [Ch7, Ch6, Ch5, Ch4]
Word 2: [Ch11, Ch10, Ch9, Ch8]
Word 3: [Ch15, Ch14, Ch13, Ch12]
```

## Usage

### Basic Stereo RX

```python
from amaranth import *
from maia_hdl.audio_dma import AudioDMARead

# Create stereo RX DMA
audio_rx = AudioDMARead(
    base_address=0x1B000000,
    num_buffers=4,
    buffer_size_bytes=256*1024,
    num_channels=2,
    name='audio_rx'
)

# In your elaboratable:
m.submodules.audio_rx = audio_rx

# Connect audio source
m.d.comb += [
    audio_rx.enable.eq(1),
    audio_rx.audio_data.eq(Cat(left_sample, right_sample)),
    audio_rx.audio_valid.eq(sample_strobe_48khz),
]

# Connect interrupt
m.d.comb += interrupt_out.eq(audio_rx.buffer_complete)
```

### Basic Stereo TX

```python
from maia_hdl.audio_dma import AudioDMAWrite

# Create stereo TX DMA
audio_tx = AudioDMAWrite(
    base_address=0x1C000000,
    num_buffers=4,
    buffer_size_bytes=256*1024,
    num_channels=2,
    name='audio_tx'
)

# In your elaboratable:
m.submodules.audio_tx = audio_tx

# Connect audio sink
m.d.comb += [
    audio_tx.enable.eq(1),
    audio_tx.audio_ready.eq(dac_ready),
    left_sample.eq(audio_tx.audio_data[:16]),
    right_sample.eq(audio_tx.audio_data[16:32]),
    dac_valid.eq(audio_tx.audio_valid),
]
```

### Multichannel Example

```python
# 8-channel audio system
audio_rx = AudioDMARead(
    base_address=0x1B000000,
    num_buffers=8,
    buffer_size_bytes=256*1024,
    num_channels=8,
)

# Connect all 8 channels
channel_data = Cat(*[channel[i] for i in range(8)])
m.d.comb += audio_rx.audio_data.eq(channel_data)
```

## Signal Interface

### AudioDMARead (RX)

| Signal | Direction | Width | Description |
|--------|-----------|-------|-------------|
| `enable` | Input | 1 | Enable DMA transfers |
| `audio_data` | Input | N×16 | Interleaved audio samples (N channels) |
| `audio_valid` | Input | 1 | Sample valid strobe (48 kHz) |
| `current_buffer` | Output | log2(buffers) | Current buffer index |
| `buffer_complete` | Output | 1 | Buffer complete interrupt |
| `overflow` | Output | 1 | FIFO overflow error |

### AudioDMAWrite (TX)

| Signal | Direction | Width | Description |
|--------|-----------|-------|-------------|
| `enable` | Input | 1 | Enable DMA transfers |
| `audio_data` | Output | N×16 | Interleaved audio samples (N channels) |
| `audio_valid` | Output | 1 | Sample valid output |
| `audio_ready` | Input | 1 | Sink ready for data |
| `current_buffer` | Output | log2(buffers) | Current buffer index |
| `buffer_complete` | Output | 1 | Buffer complete interrupt |
| `underflow` | Output | 1 | FIFO underflow error |

## Performance Analysis

### Bandwidth Requirements

| Channels | Sample Rate | Bandwidth | Buffer Duration | IRQ Rate |
|----------|-------------|-----------|-----------------|----------|
| 2 (Stereo) | 48 kHz | 192 KB/s | 1.33 s | 0.75 Hz |
| 4 (Quad) | 48 kHz | 384 KB/s | 666 ms | 1.5 Hz |
| 6 (5.1) | 48 kHz | 576 KB/s | 444 ms | 2.25 Hz |
| 8 | 48 kHz | 768 KB/s | 333 ms | 3 Hz |
| 16 | 48 kHz | 1.536 MB/s | 166 ms | 6 Hz |

### AXI Burst Characteristics

- **Burst Length**: 16 words (128 bytes)
- **Burst Type**: INCR (incrementing)
- **Burst Size**: 64 bits (8 bytes per word)
- **Cache**: 0b0011 (normal non-cacheable bufferable)
- **Outstanding Bursts**: Up to 4

**Burst Frequency:**
- Stereo: ~1,500 bursts/second
- 16-channel: ~12,000 bursts/second

## Error Handling

### Overflow (RX)

Occurs when audio samples arrive faster than they can be written to DDR.

**Causes:**
- DDR bandwidth saturation
- AXI stalls
- Too many outstanding DMA requests

**Detection:**
- `overflow` signal asserted
- Sticky until DMA disabled

**Recovery:**
- Stop DMA (`enable = 0`)
- Clear buffers
- Restart DMA

### Underflow (TX)

Occurs when audio sink requests samples but none are available.

**Causes:**
- CPU not filling buffers fast enough
- DDR read latency too high
- Insufficient prefetching

**Detection:**
- `underflow` signal asserted
- Sticky until DMA disabled

**Recovery:**
- Stop DMA
- Refill buffers
- Restart with more prefetch buffers

## Implementation Notes

### Buffer Management

The DMA engines maintain a circular buffer index that automatically wraps:
```python
buffer_index = (buffer_index + 1) % num_buffers
```

Software should track the last completed buffer via the `current_buffer` output and the `buffer_complete` interrupt.

### Synchronization

- No clock domain crossing in this module
- All signals assumed to be in the same clock domain
- For multi-domain systems, add appropriate CDC (Clock Domain Crossing) logic

### AXI3 Compliance

The implementation follows AXI3 specification:
- Supports write (RX) and read (TX) channels
- Fixed 16-word bursts for predictable latency
- Proper handshaking on all channels
- Response handling for error detection

### FIFO Sizing

The 64-entry FIFO provides:
- 4 complete bursts buffering
- ~1 ms buffering for stereo
- ~250 μs buffering for 16-channel

This is sufficient for typical DDR latency variations.

## Integration Example

Complete system integration with control registers:

```python
from amaranth import *
from maia_hdl.audio_dma import AudioDMARead, AudioDMAWrite

class AudioSystem(Elaboratable):
    def __init__(self):
        # Create DMA engines
        self.rx_dma = AudioDMARead(
            base_address=0x1B000000,
            num_buffers=4,
            num_channels=2,
        )
        self.tx_dma = AudioDMAWrite(
            base_address=0x1C000000,
            num_buffers=4,
            num_channels=2,
        )

        # Control/status interface
        self.enable = Signal()
        self.interrupt = Signal()
        self.status = Signal(8)

    def elaborate(self, platform):
        m = Module()

        m.submodules.rx = rx = self.rx_dma
        m.submodules.tx = tx = self.tx_dma

        # Enable control
        m.d.comb += [
            rx.enable.eq(self.enable),
            tx.enable.eq(self.enable),
        ]

        # Interrupt generation
        m.d.comb += self.interrupt.eq(
            rx.buffer_complete | tx.buffer_complete |
            rx.overflow | tx.underflow
        )

        # Status register
        m.d.comb += self.status.eq(Cat(
            rx.overflow,          # bit 0
            tx.underflow,         # bit 1
            rx.buffer_complete,   # bit 2
            tx.buffer_complete,   # bit 3
            rx.current_buffer,    # bits 4-5
            tx.current_buffer,    # bits 6-7
        ))

        return m
```

## Testing

To generate Verilog for simulation:

```bash
cd maia-hdl
python3 -m maia_hdl.audio_dma
```

This generates:
- `audio_dma_read.v` - RX DMA Verilog
- `audio_dma_write.v` - TX DMA Verilog

## References

- **DMA Reference**: `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py`
- **AXI Interface**: `/home/user/maia-sdr/maia-hdl/maia_hdl/axi.py`
- **Recorder Example**: `/home/user/maia-sdr/maia-hdl/maia_hdl/recorder.py`

## License

MIT License - Copyright (C) 2022-2024 Daniel Estevez
