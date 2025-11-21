# Audio DMA Quick Reference

## Import

```python
from maia_hdl.audio_dma import AudioDMARead, AudioDMAWrite
```

## Basic Usage

### Stereo RX

```python
# Create
rx = AudioDMARead(
    base_address=0x1B000000,
    num_buffers=4,
    num_channels=2,
)

# Connect
m.d.comb += [
    rx.enable.eq(1),
    rx.audio_data.eq(Cat(left, right)),
    rx.audio_valid.eq(sample_clk),
]

# Monitor
irq = rx.buffer_complete
error = rx.overflow
buf = rx.current_buffer
```

### Stereo TX

```python
# Create
tx = AudioDMAWrite(
    base_address=0x1C000000,
    num_buffers=4,
    num_channels=2,
)

# Connect
m.d.comb += [
    tx.enable.eq(1),
    tx.audio_ready.eq(dac_ready),
    left.eq(tx.audio_data[:16]),
    right.eq(tx.audio_data[16:32]),
]

# Monitor
irq = tx.buffer_complete
error = tx.underflow
buf = tx.current_buffer
```

## Memory Map

| Buffer | RX Address | TX Address | Size |
|--------|------------|------------|------|
| 0 | 0x1B00_0000 | 0x1C00_0000 | 256KB |
| 1 | 0x1B04_0000 | 0x1C04_0000 | 256KB |
| 2 | 0x1B08_0000 | 0x1C08_0000 | 256KB |
| 3 | 0x1B0C_0000 | 0x1C0C_0000 | 256KB |

## Parameters

| Parameter | Range | Default | Notes |
|-----------|-------|---------|-------|
| base_address | any | 0x1B00/1C00_0000 | Must be aligned |
| num_buffers | 2-16 | 4 | Ping-pong buffering |
| buffer_size_bytes | any | 256KB | Must be word-aligned |
| num_channels | 1-16 | 2 | Audio channels |
| sample_width | 16 only | 16 | 16-bit PCM |
| axi_width | 64 only | 64 | AXI bus width |
| axi_awidth | any | 32 | Address width |

## Signals

### Inputs (both RX/TX)
- `enable` (1) - Enable DMA

### RX-specific Inputs
- `audio_data` (N×16) - Audio samples
- `audio_valid` (1) - Sample strobe

### TX-specific Inputs
- `audio_ready` (1) - Sink ready

### RX Outputs
- `current_buffer` (log2(N)) - Buffer index
- `buffer_complete` (1) - IRQ
- `overflow` (1) - Error

### TX Outputs
- `audio_data` (N×16) - Audio samples
- `audio_valid` (1) - Sample strobe
- `current_buffer` (log2(N)) - Buffer index
- `buffer_complete` (1) - IRQ
- `underflow` (1) - Error

## Sample Format

Interleaved by channel, little-endian:

**Stereo:** `[R, L, R, L, ...]`
**Quad:** `[Ch3, Ch2, Ch1, Ch0, ...]`
**N-channel:** `[ChN-1, ..., Ch1, Ch0, ...]`

## Bandwidth (48 kHz)

| Channels | Bandwidth | Buffer Time | IRQ Rate |
|----------|-----------|-------------|----------|
| 2 | 188 KB/s | 1.37 s | 0.73 Hz |
| 4 | 375 KB/s | 683 ms | 1.5 Hz |
| 8 | 750 KB/s | 341 ms | 2.9 Hz |
| 16 | 1.5 MB/s | 171 ms | 5.9 Hz |

## Error Handling

### Overflow (RX)
```python
with m.If(rx.overflow):
    m.d.sync += rx.enable.eq(0)  # Stop
    # Clear buffers, then restart
```

### Underflow (TX)
```python
with m.If(tx.underflow):
    m.d.sync += tx.enable.eq(0)  # Stop
    # Refill buffers, then restart
```

## AXI Configuration

- **Type:** AXI3
- **Width:** 64-bit
- **Burst:** INCR, 16 words
- **Outstanding:** Up to 4 bursts
- **Cache:** 0b0011 (normal, non-cacheable, bufferable)

## Files

- **Core:** `maia_hdl/audio_dma.py`
- **Examples:** `maia_hdl/audio_dma_example.py`
- **Tests:** `maia_hdl/audio_dma_test.py`
- **Docs:** `maia_hdl/AUDIO_DMA_README.md`

## Testing

```bash
# Run verification
python3 -m maia_hdl.audio_dma_test

# Generate Verilog
python3 -m maia_hdl.audio_dma
```
