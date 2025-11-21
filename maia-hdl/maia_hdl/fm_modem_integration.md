# FM Modem Integration Guide

## Overview

The FM Modem module (`fm_modem.py`) provides a complete top-level integration of FM demodulation capabilities for Maia SDR. It follows the same architectural patterns as the existing `maia_sdr.py` and `spectrometer.py` modules.

## Architecture

### Components

1. **PolyphaseChannelizer**: Splits input IQ stream into M parallel channels
   - Polyphase filter bank with programmable coefficients
   - FFT-based frequency translation
   - Configurable number of channels (must be power of 2)

2. **FMDemodulator** (M instances): One per channel
   - Delay-and-multiply frequency discrimination
   - CORDIC-based phase extraction
   - De-emphasis filtering (configurable tau)
   - Decimation to audio rate
   - Squelch based on signal power

3. **AudioMultiplexer**: Combines audio from all channels
   - Interleaves audio samples from enabled channels
   - Zero-fills disabled channels
   - Packs samples into 64-bit words for DMA

4. **DmaStreamWrite**: Audio DMA engine
   - AXI3 interface for memory access
   - Configurable address range
   - Burst transfers for efficiency

5. **Register Interface**: AXI4-Lite control
   - Product ID and version registers
   - Channel enable/disable control
   - Squelch threshold and status
   - Channelizer coefficient loading
   - DMA control and status

### Clock Domains

- **s_axi_lite**: AXI4-Lite control interface clock
- **sampling**: Input IQ sample clock (e.g., 61.44 MHz)
- **sync**: Main processing clock (typically same as or derived from sampling)

### Clock Domain Crossings

- Input samples: `sampling` → `sync` (FFSynchronizer)
- Registers: `s_axi_lite` ↔ `sync` (RegisterCDC)
- Interrupts: `sync` → `s_axi_lite` (PulseSynchronizer)

## Configuration

### FMModemConfig Class

```python
from maia_hdl.fm_modem import FMModemConfig

config = FMModemConfig()
config.num_channels = 8          # Number of FM channels
config.channelizer_taps = 256    # Polyphase filter taps per phase
config.input_width = 16          # Input IQ sample width
config.demod_width = 16          # Demodulator internal width
config.audio_width = 16          # Output audio sample width
config.deemph_tau = 50e-6        # De-emphasis time constant (50us for WFM)
config.audio_dma_start = 0x0300_0000
config.audio_dma_end = 0x1000_0000
config.input_rate = 61.44e6      # Input sample rate (Hz)
config.channel_rate = 256e3      # Per-channel sample rate (Hz)
config.audio_rate = 48e3         # Audio output rate (Hz)
```

## Register Map

### Control Registers (Base + 0x00)

| Offset | Register | Fields | Access | Description |
|--------|----------|--------|--------|-------------|
| 0x00 | product_id | product_id[31:0] | R | Product ID (0x464D4D44 = "FMMD") |
| 0x04 | version | platform[31:24], major[23:16], minor[15:8], bugfix[7:0] | R | Version information |
| 0x08 | control | enable[1], reset[0] | RW | Global control |
| 0x0C | interrupts | audio_dma[0] | R-sticky | Interrupt status |

### FM Registers (Base + 0x10)

| Offset | Register | Fields | Access | Description |
|--------|----------|--------|--------|-------------|
| 0x10 | channel_enable | channel_mask[7:0] | RW | Enable mask for each channel |
| 0x14 | squelch | ch7_open...ch0_open[15:8], threshold[15:0] | R/RW | Squelch control and status |
| 0x18 | channelizer_coeff_addr | addr[11:0] | RW | Coefficient memory address |
| 0x1C | channelizer_coeff | data[17:0], wren[0] | RW/W-pulse | Coefficient data and write enable |
| 0x20 | audio_dma_control | running[2], stop[1], start[0] | R/W-pulse | DMA control |
| 0x24 | audio_dma_address | next_address[31:0] | R | Next DMA address |
| 0x28 | status | demod_overflow[8:1], channelizer_overflow[0] | R | Status flags |

## Usage Examples

### 1. Generate Verilog

```bash
cd maia-hdl
python3 -m maia_hdl.fm_modem --num-channels 8 fm_modem.v
```

### 2. Generate SVD (System View Description)

```bash
python3 -m maia_hdl.fm_modem --svd fm_modem.svd
```

### 3. Generate TCL Packaging Script

```bash
python3 -m maia_hdl.fm_modem --tcl package_ip.tcl
```

### 4. Python Integration

```python
from maia_hdl.fm_modem import FMModem, FMModemConfig
from amaranth.back import verilog

# Create configuration
config = FMModemConfig()
config.num_channels = 4  # 4-channel receiver
config.validate()

# Instantiate FM modem
fm = FMModem(config)

# Generate Verilog
verilog_code = verilog.convert(
    fm,
    ports=fm.ports(),
    name='fm_modem'
)

# Generate SVD for software drivers
svd_xml = fm.svd()
```

## Integration with maia_sdr.py

To integrate the FM modem into the main Maia SDR design:

```python
from .fm_modem import FMModem, FMModemConfig

class MaiaSDR(Elaboratable):
    def __init__(self, config=MaiaSDRConfig()):
        # ... existing code ...

        # Add FM modem
        self.fm_modem = FMModem(config.fm_modem)

        # Add FM modem registers to register map
        self.register_map = RegisterMap({
            0x0: self.control_registers,
            0x10: self.recorder_registers,
            0x20: self.sdr_registers,
            0x30: self.fm_modem.control_registers,  # Control registers
            0x40: self.fm_modem.fm_registers,       # FM-specific registers
        }, metadata)

    def elaborate(self, platform):
        m = Module()
        # ... existing code ...

        # Add FM modem submodule
        m.submodules.fm_modem = self.fm_modem

        # Connect FM modem inputs
        m.d.comb += [
            self.fm_modem.re_in.eq(rxiq_cdc.re_out),
            self.fm_modem.im_in.eq(rxiq_cdc.im_out),
            self.fm_modem.strobe_in.eq(rxiq_cdc.strobe_out),
        ]

        # Or connect to DDC output
        # m.d.comb += [
        #     self.fm_modem.re_in.eq(self.ddc.re_out),
        #     self.fm_modem.im_in.eq(self.ddc.im_out),
        #     self.fm_modem.strobe_in.eq(self.ddc.strobe_out),
        # ]

        return m
```

## AXI Interfaces

### AXI4-Lite (Control)
- **Name**: `s_axi_lite`
- **Address Width**: 16 bits (4-bit used internally, 12 for register selection)
- **Data Width**: 32 bits
- **Purpose**: Register access for configuration and status

### AXI3 (Audio DMA)
- **Name**: `m_axi_audio`
- **Address Width**: 32 bits
- **Data Width**: 64 bits
- **Burst Type**: INCR (incrementing)
- **Burst Length**: 16 words
- **Purpose**: Stream audio data to memory

## Interrupt

The module provides a single interrupt output that is asserted when:
- Audio DMA transfer completes

The interrupt is level-sensitive and must be cleared by reading the sticky interrupt register.

## Memory Layout

Audio samples are written to memory in the following format:

```
For 16-bit audio, 4 samples per 64-bit word:
[63:48] Channel 3
[47:32] Channel 2
[31:16] Channel 1
[15:0]  Channel 0

Samples cycle through enabled channels in order.
Disabled channels are zero-filled.
```

## Implementation Status

### Complete
- ✓ Top-level integration and architecture
- ✓ Configuration class with validation
- ✓ Register map definition
- ✓ AXI interface integration
- ✓ Clock domain crossing infrastructure
- ✓ Audio multiplexer and DMA integration
- ✓ TCL script generation for IP packaging
- ✓ SVD generation for software tools

### TODO (Component Implementations)
- ⬜ PolyphaseChannelizer: Full polyphase filter bank + FFT
- ⬜ FMDemodulator: CORDIC, de-emphasis, decimation
- ⬜ Coefficient generation utilities
- ⬜ Simulation testbenches
- ⬜ Hardware verification

## References

- `/home/user/maia-sdr/maia-hdl/maia_hdl/maia_sdr.py` - Top-level integration pattern
- `/home/user/maia-sdr/maia-hdl/maia_hdl/spectrometer.py` - Similar component structure
- `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py` - DMA implementation
- `/home/user/maia-sdr/maia-hdl/maia_hdl/register.py` - Register infrastructure
- `/home/user/maia-sdr/maia-hdl/ip/maia-sdr/package_ip.tcl` - IP packaging pattern
