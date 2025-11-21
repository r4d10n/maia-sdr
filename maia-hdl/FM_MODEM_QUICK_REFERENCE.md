# FM Modem Quick Reference Card

## Files Created

| File | Size | Description |
|------|------|-------------|
| `maia_hdl/fm_modem.py` | 30 KB | Main top-level module |
| `maia_hdl/fm_modem_integration.md` | 7.7 KB | Integration guide |
| `examples/fm_modem_example.py` | 7.6 KB | Full examples |
| `examples/fm_modem_config.py` | 3.7 KB | Simple config examples |
| `FM_MODEM_TOP_LEVEL_SUMMARY.md` | - | Complete documentation |

## Quick Start

```bash
# Test configuration
cd /home/user/maia-sdr/maia-hdl
python3 examples/fm_modem_config.py

# Generate Verilog (requires Amaranth)
python3 -m maia_hdl.fm_modem --num-channels 8 fm_modem.v

# Generate SVD
python3 -m maia_hdl.fm_modem --svd fm_modem.svd

# Generate TCL
python3 -m maia_hdl.fm_modem --tcl package_ip.tcl
```

## Python Usage

```python
from maia_hdl.fm_modem import FMModem, FMModemConfig

# Create configuration
config = FMModemConfig()
config.num_channels = 8
config.input_rate = 61.44e6
config.channel_rate = 256e3
config.audio_rate = 48e3
config.validate()

# Create FM modem
fm = FMModem(config)

# Generate outputs
verilog = verilog.convert(fm, ports=fm.ports())
svd = fm.svd()
```

## Register Map

| Offset | Register | Access | Description |
|--------|----------|--------|-------------|
| **Control Registers (Base + 0x00)** |
| 0x00 | product_id | R | 0x464D4D44 ('FMMD') |
| 0x04 | version | R | Platform, major, minor, bugfix |
| 0x08 | control | RW | enable[1], reset[0] |
| 0x0C | interrupts | R | audio_dma[0] (sticky) |
| **FM Registers (Base + 0x10)** |
| 0x10 | channel_enable | RW | channel_mask[7:0] |
| 0x14 | squelch | RW | ch_open[15:8], threshold[15:0] |
| 0x18 | channelizer_coeff_addr | RW | addr[11:0] |
| 0x1C | channelizer_coeff | RW | data[17:0], wren[0] |
| 0x20 | audio_dma_control | RW | running[2], stop[1], start[0] |
| 0x24 | audio_dma_address | R | next_address[31:0] |
| 0x28 | status | R | demod_ovf[8:1], ch_ovf[0] |

## Interfaces

### AXI4-Lite (Control)
- Address: 16 bits
- Data: 32 bits
- Clock: `s_axi_lite_clk`
- Reset: `s_axi_lite_rst`

### AXI3 (Audio DMA)
- Name: `m_axi_audio`
- Address: 32 bits
- Data: 64 bits
- Bursts: 16-word INCR
- Clock: `clk` (sync domain)

### IQ Input
- `re_in`: signed(16)
- `im_in`: signed(16)
- `strobe_in`: 1-bit
- Clock: `sampling_clk`

### Interrupt
- `interrupt_out`: 1-bit (active high)

## Clock Domains

| Domain | Description | Typical Rate |
|--------|-------------|--------------|
| `sampling` | IQ input samples | 61.44 MHz |
| `sync` | Main processing | 61.44 MHz |
| `s_axi_lite` | Control interface | 100 MHz |

## Configuration Presets

### 8-Channel WFM
```python
config.num_channels = 8
config.input_rate = 61.44e6
config.channel_rate = 256e3
config.audio_rate = 48e3
config.deemph_tau = 50e-6  # North America
```

### 4-Channel NFM
```python
config.num_channels = 4
config.input_rate = 30.72e6
config.channel_rate = 48e3
config.audio_rate = 8e3
config.deemph_tau = 75e-6  # Europe
```

### 16-Channel Scanner
```python
config.num_channels = 16
config.input_rate = 61.44e6
config.channel_rate = 128e3
config.audio_rate = 16e3
config.deemph_tau = 50e-6
```

## Module Hierarchy

```
FMModem
├── PolyphaseChannelizer (1x)
├── FMDemodulator (M×)
├── AudioMultiplexer (1x)
├── DmaStreamWrite (1x)
├── Axi4LiteRegisterBridge (1x)
├── Registers (2x)
│   ├── control_registers
│   └── fm_registers
└── CDC modules
    ├── FFSynchronizer (data)
    ├── PulseSynchronizer (interrupts)
    └── RegisterCDC (registers)
```

## Memory Format

Audio samples in 64-bit words (16-bit audio):
```
[63:48] Channel 3
[47:32] Channel 2
[31:16] Channel 1
[15:0]  Channel 0
```

Channels cycle through in order, disabled channels are zero-filled.

## Resource Estimates (8 channels, Zynq-7000)

| Resource | Estimate | Notes |
|----------|----------|-------|
| LUTs | 40K-65K | Full implementation |
| FFs | 16K-24K | Registers |
| DSP48 | 80-120 | Multipliers, CORDIC |
| BRAM | 32-64 | Coefficients, buffers |

## Next Implementation Steps

1. ✓ Top-level integration ← **COMPLETE**
2. ⬜ PolyphaseChannelizer implementation
3. ⬜ FMDemodulator implementation
4. ⬜ Testing and verification
5. ⬜ Hardware validation

## References

- Main module: `/home/user/maia-sdr/maia-hdl/maia_hdl/fm_modem.py`
- Integration: `/home/user/maia-sdr/maia-hdl/maia_hdl/fm_modem_integration.md`
- Examples: `/home/user/maia-sdr/maia-hdl/examples/fm_modem_*.py`
- Pattern: `/home/user/maia-sdr/maia-hdl/maia_hdl/maia_sdr.py`

---
**Version**: 0.1.0 | **Date**: 2025-11-21
