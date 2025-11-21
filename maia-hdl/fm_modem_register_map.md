# FM Modem Register Map

This document describes the register interface implemented in `maia_hdl/fm_modem_registers.py`.

## Overview

The FM Modem register interface provides control and configuration for the wideband multichannel FM modem system. It includes:

- **Control registers** in the `s_axi_lite` clock domain for system-level control
- **DSP registers** in the `sync` clock domain for signal processing configuration
- **Clock Domain Crossing (CDC)** between AXI4-Lite and DSP domains
- **Interrupt generation** for DMA buffer events

## Base Address

The FM Modem registers are located at base address: **0x7C40_0100** (as specified in FM_MODEM_SPECIFICATION.md)

## Register Map

### Control Registers (s_axi_lite domain)

| Offset | Name                  | Access | Description                              |
|--------|-----------------------|--------|------------------------------------------|
| 0x00   | FM_CONTROL            | RW     | Enable/disable, reset, channel count     |
| 0x04   | FM_STATUS             | R      | Status flags                             |
| 0x14   | AUDIO_DMA_RX_ADDR     | RW     | RX DMA base address                      |
| 0x18   | AUDIO_DMA_RX_SIZE     | RW     | RX buffer size                           |
| 0x1C   | AUDIO_DMA_RX_STATUS   | R      | RX DMA status                            |
| 0x20   | AUDIO_DMA_TX_ADDR     | RW     | TX DMA base address                      |
| 0x24   | AUDIO_DMA_TX_SIZE     | RW     | TX buffer size                           |
| 0x28   | AUDIO_DMA_TX_STATUS   | R      | TX DMA status                            |
| 0x74   | INTERRUPT_STATUS      | Rsticky| Interrupt flags (sticky read)            |
| 0x78   | INTERRUPT_ENABLE      | RW     | Interrupt enable mask                    |

### DSP Registers (sync domain with CDC)

| Offset | Name                  | Access | Description                              |
|--------|-----------------------|--------|------------------------------------------|
| 0x88   | CHANNELIZER_CONFIG    | RW     | Channelizer parameters (M, L, bypass)    |
| 0x8C   | FM_DEMOD_CONFIG       | RW     | Demodulator configuration                |
| 0x90   | FM_MOD_CONFIG         | RW     | Modulator configuration                  |
| 0xAC   | CHANNEL_FREQ_0        | RW     | Channel 0 center frequency               |
| 0xB0   | CHANNEL_FREQ_1        | RW     | Channel 1 center frequency               |
| ...    | ...                   | ...    | ...                                      |
| 0xE8   | CHANNEL_FREQ_15       | RW     | Channel 15 center frequency              |
| 0xF0   | CHANNEL_ENABLE        | RW     | Channel enable bitmap                    |

## Register Details

### FM_CONTROL (0x00)

Control register for FM modem operation.

| Bits  | Field        | Access | Reset | Description                              |
|-------|--------------|--------|-------|------------------------------------------|
| [0]   | rx_enable    | RW     | 0     | Enable RX path                           |
| [1]   | tx_enable    | RW     | 0     | Enable TX path                           |
| [2]   | reset        | RW     | 1     | Reset FM modem (active high)             |
| [3]   | (reserved)   | R      | 0     | Reserved                                 |
| [7:4] | num_channels | RW     | 8     | Number of active channels (1-16)         |

### FM_STATUS (0x04)

Status register for FM modem operation.

| Bits   | Field           | Access | Description                              |
|--------|-----------------|--------|------------------------------------------|
| [0]    | rx_active       | R      | RX path is active                        |
| [1]    | tx_active       | R      | TX path is active                        |
| [7:2]  | (reserved)      | R      | Reserved                                 |
| [15:8] | active_channels | R      | Number of currently active channels      |

### CHANNELIZER_CONFIG (0x88)

Polyphase channelizer configuration.

| Bits   | Field   | Access | Reset | Description                              |
|--------|---------|--------|-------|------------------------------------------|
| [7:0]  | M       | RW     | 32    | Number of channels (8, 16, 32, 64)       |
| [15:8] | L       | RW     | 16    | Filter length per polyphase branch       |
| [16]   | bypass  | RW     | 0     | Bypass channelizer (direct connection)   |

### FM_DEMOD_CONFIG (0x8C)

FM demodulator configuration.

| Bits    | Field       | Access | Reset | Description                              |
|---------|-------------|--------|-------|------------------------------------------|
| [15:0]  | deviation   | RW     | 75000 | Frequency deviation in Hz (±75 kHz)      |
| [17:16] | deemph_mode | RW     | 0     | 0=off, 1=50μs, 2=75μs                    |
| [18]    | narrowband  | RW     | 0     | Narrowband mode (±5 kHz deviation)       |

### FM_MOD_CONFIG (0x90)

FM modulator configuration.

| Bits    | Field        | Access | Reset | Description                              |
|---------|--------------|--------|-------|------------------------------------------|
| [15:0]  | deviation    | RW     | 75000 | Frequency deviation in Hz (±75 kHz)      |
| [17:16] | preemph_mode | RW     | 0     | 0=off, 1=50μs, 2=75μs                    |

### AUDIO_DMA_RX_ADDR (0x14)

RX audio DMA base address.

| Bits   | Field     | Access | Reset      | Description                              |
|--------|-----------|--------|------------|------------------------------------------|
| [31:0] | base_addr | RW     | 0x1B000000 | DDR3 base address for RX audio buffers   |

### AUDIO_DMA_RX_SIZE (0x18)

RX audio DMA buffer size.

| Bits   | Field       | Access | Reset   | Description                              |
|--------|-------------|--------|---------|------------------------------------------|
| [31:0] | buffer_size | RW     | 0x40000 | Buffer size in bytes (256 KB default)    |

### AUDIO_DMA_RX_STATUS (0x1C)

RX audio DMA status.

| Bits  | Field          | Access | Description                              |
|-------|----------------|--------|------------------------------------------|
| [7:0] | current_buffer | R      | Index of current buffer being filled     |
| [8]   | overflow       | R      | Buffer overflow detected                 |

### AUDIO_DMA_TX_ADDR (0x20)

TX audio DMA base address.

| Bits   | Field     | Access | Reset      | Description                              |
|--------|-----------|--------|------------|------------------------------------------|
| [31:0] | base_addr | RW     | 0x1C000000 | DDR3 base address for TX audio buffers   |

### AUDIO_DMA_TX_SIZE (0x24)

TX audio DMA buffer size.

| Bits   | Field       | Access | Reset   | Description                              |
|--------|-------------|--------|---------|------------------------------------------|
| [31:0] | buffer_size | RW     | 0x40000 | Buffer size in bytes (256 KB default)    |

### AUDIO_DMA_TX_STATUS (0x28)

TX audio DMA status.

| Bits  | Field          | Access | Description                              |
|-------|----------------|--------|------------------------------------------|
| [7:0] | current_buffer | R      | Index of current buffer being consumed   |
| [8]   | underflow      | R      | Buffer underflow detected                |

### CHANNEL_FREQ_n (0xAC + n×4)

Channel center frequency for channel n (n = 0..15).

| Bits   | Field     | Access | Reset | Description                              |
|--------|-----------|--------|-------|------------------------------------------|
| [31:0] | frequency | RW     | 0     | Channel center frequency (relative, Hz)  |

### CHANNEL_ENABLE (0xF0)

Channel enable bitmap.

| Bits   | Field         | Access | Reset | Description                              |
|--------|---------------|--------|-------|------------------------------------------|
| [15:0] | enable_bitmap | RW     | 0x00FF| Bitmap of enabled channels (bit n = ch n)|

### INTERRUPT_STATUS (0x74)

Interrupt status flags (sticky read - cleared on read).

| Bits | Field           | Access  | Description                              |
|------|-----------------|---------|------------------------------------------|
| [0]  | rx_buffer_ready | Rsticky | RX buffer ready for reading              |
| [1]  | tx_buffer_empty | Rsticky | TX buffer consumed, needs refill         |
| [2]  | overflow        | Rsticky | RX buffer overflow occurred              |
| [3]  | underflow       | Rsticky | TX buffer underflow occurred             |

### INTERRUPT_ENABLE (0x78)

Interrupt enable mask.

| Bits | Field           | Access | Reset | Description                              |
|------|-----------------|--------|-------|------------------------------------------|
| [0]  | rx_buffer_ready | RW     | 0     | Enable rx_buffer_ready interrupt         |
| [1]  | tx_buffer_empty | RW     | 0     | Enable tx_buffer_empty interrupt         |
| [2]  | overflow        | RW     | 1     | Enable overflow interrupt                |
| [3]  | underflow       | RW     | 1     | Enable underflow interrupt               |

## Clock Domain Crossing

The register interface implements clock domain crossing (CDC) between:

- **s_axi_lite domain**: AXI4-Lite bus interface for CPU access
- **sync domain**: DSP processing domain

### Control Registers (s_axi_lite domain)

These registers are directly accessible from the AXI4-Lite bus without CDC:
- FM_CONTROL, FM_STATUS
- AUDIO_DMA_* registers
- INTERRUPT_STATUS, INTERRUPT_ENABLE

### DSP Registers (sync domain)

These registers require CDC and are accessed through `RegisterCDC`:
- CHANNELIZER_CONFIG
- FM_DEMOD_CONFIG, FM_MOD_CONFIG
- CHANNEL_FREQ_* registers
- CHANNEL_ENABLE

The CDC implementation uses:
- `PulseSynchronizer` for control signals
- Multi-cycle data path with handshaking
- Proper metastability handling

## Usage

### Verilog Generation

```bash
python -m maia_hdl.fm_modem_registers --verilog fm_modem_registers.v
```

### SVD Generation (for Rust PAC)

```bash
python -m maia_hdl.fm_modem_registers --svd fm_modem_registers.svd
```

### Integration Example

```python
from maia_hdl.fm_modem_registers import FmModemRegisters
from amaranth import *

class FmModemTop(Elaboratable):
    def __init__(self):
        self.registers = FmModemRegisters()

    def elaborate(self, platform):
        m = Module()
        m.submodules.registers = self.registers

        # Access register fields
        rx_enable = self.registers.control_registers['fm_control']['rx_enable']
        num_channels = self.registers.control_registers['fm_control']['num_channels']

        # DSP register access (sync domain)
        M = self.registers.dsp_registers['channelizer_config']['M']
        L = self.registers.dsp_registers['channelizer_config']['L']

        # ... connect to FM modem logic ...

        return m
```

## PAC Generation

After generating the SVD file, use `svd2rust` to create a Peripheral Access Crate:

```bash
# Generate SVD
python -m maia_hdl.fm_modem_registers --svd fm_modem.svd

# Generate Rust PAC (requires svd2rust)
cd maia-httpd
cargo install svd2rust
svd2rust -i ../maia-hdl/fm_modem.svd
```

## Implementation Notes

1. **Address Alignment**: All registers are 32-bit (4-byte) aligned
2. **Word Addressing**: The register bank uses word addresses (divide byte offset by 4)
3. **Reserved Fields**: Reserved fields read as zero and writes are ignored
4. **Sticky Interrupts**: Rsticky fields are automatically cleared on read
5. **Reset Values**: All registers have sensible default values on reset
6. **CDC Latency**: DSP register access incurs 2-3 clock cycle latency due to CDC

## Reference

See `docs/FM_MODEM_SPECIFICATION.md` section 2.6 for complete specification.
