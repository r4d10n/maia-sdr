# IP Cores and Xilinx IP Integration

## Overview

The Maia SDR FPGA design integrates custom IP cores written in Amaranth HDL with Xilinx IP cores and ADI (Analog Devices) HDL IP cores to create a complete software-defined radio system. This document details the IP cores used, their configuration, and integration methods.

## Table of Contents

1. [Custom IP Cores](#custom-ip-cores)
2. [Xilinx IP Integration](#xilinx-ip-integration)
3. [ADI HDL IP Cores](#adi-hdl-ip-cores)
4. [IP Configuration and Parameterization](#ip-configuration-and-parameterization)
5. [Interface Protocols](#interface-protocols)
6. [Xilinx Primitives](#xilinx-primitives)

---

## Custom IP Cores

### Maia SDR IP Core

**Location:** `maia-hdl/ip/maia-sdr/`

The main custom IP core is the Maia SDR IP core, which is packaged as a Vivado IP and integrates all the SDR processing functionality.

#### IP Core Configurations

Two configurations are supported:

1. **default** - Standalone Maia SDR configuration
2. **maia_iio** - Configuration with IIO (Industrial I/O) support for integration with Linux IIO framework

Configuration differences:
- **Spectrometer address range:**
  - default: `0x1a00_0000`
  - maia_iio: `0x1600_0000`
- **Recorder address range:**
  - default: `0x0100_0000 - 0x1a00_0000`
  - maia_iio: `0x0600_0000 - 0x1600_0000`

#### IP Core Generation

The IP core is generated using a Python-based workflow:

```bash
# From maia-hdl/ip/maia-sdr/
PYTHONPATH="../../:${PYTHONPATH}" python3 -m maia_hdl.maia_sdr --config <config> <output>.v
```

The generated Verilog is then packaged into a Vivado IP using the `package_ip.tcl` script.

#### IP Core Interfaces

**Clock and Reset Interfaces:**
- `sampling_clk` - Clock input from ADC/DAC (e.g., 61.44 MHz for AD9361)
- `clk` - Main processing clock (62.5 MHz)
- `clk2x_clk` - 2x clock for DSP operations (125 MHz)
- `clk3x_clk` - 3x clock for complex multiplication (187.5 MHz)
- `s_axi_lite_clk` - AXI4-Lite control interface clock (100 MHz)
- `s_axi_lite_rst` - AXI4-Lite reset (active high)
- `rst` - Output reset signal (active high)

**Data Interfaces:**
- `re_in[11:0]` - IQ input real part (12-bit)
- `im_in[11:0]` - IQ input imaginary part (12-bit)

**Control/Status Interfaces:**
- `s_axi_lite` - AXI4-Lite subordinate interface for register access
- `m_axi_spectrometer` - AXI3 manager interface for spectrometer DMA
- `m_axi_recorder` - AXI3 manager interface for recorder DMA
- `interrupt_out` - Interrupt output signal

#### Internal Architecture

The Maia SDR IP core contains:

1. **DDC (Digital Down Converter)** - 3-stage decimating filter chain with NCO
2. **Spectrometer** - FFT-based spectrum analyzer with integration
3. **Recorder** - IQ sample recorder with multiple bit depth modes (8/12/16-bit)
4. **Clock Domain Crossing** - CDC logic for RX IQ samples
5. **Register Map** - Memory-mapped control/status registers

---

## Xilinx IP Integration

### Processing System 7 (PS7)

**Instance:** `sys_ps7`  
**IP Core:** `processing_system7` (Zynq-7000 ARM processor)

**Configuration:**
- **Clocks:**
  - FCLK_CLK0: 100 MHz (system CPU clock)
  - FCLK_CLK1: 200 MHz (for delay calibration)
- **Memory:**
  - DDR controller enabled
  - DDR Part: MT41K256M16 RE-125 (256M x 16-bit)
  - Bus width: 16-bit
- **Peripherals:**
  - USB0: Enabled
  - UART1: Enabled (MIO 12-13)
  - QSPI: Enabled
  - SPI0: EMIO mode
  - Ethernet (Pluto+ only): MIO 16-27
  - SD card (Pluto+ only): MIO 40-45
- **AXI Ports:**
  - S_AXI_HP1: Spectrometer DMA
  - S_AXI_HP2: Recorder and ADC/DAC DMA
- **GPIO:**
  - 17 EMIO GPIO pins
  - MIO GPIO enabled
- **Interrupts:**
  - 16 fabric-to-PS interrupts (F2P)

### Clock Wizard (MMCM)

**Instance:** `maia_sdr_clk`  
**IP Core:** `xilinx.com:ip:clk_wiz:6.0`

**Configuration:**
- **Input:** 100 MHz (sys_cpu_clk)
- **Output Clocks:**
  - clk_out1: 62.5 MHz (main processing clock)
  - clk_out2: 125 MHz (2x clock)
  - clk_out3: 187.5 MHz (3x clock)
- **MMCM Parameters:**
  - DIVCLK_DIVIDE: 1
  - CLKFBOUT_MULT_F: 11.250
  - CLKOUT0_DIVIDE_F: 18.000
  - CLKOUT1_DIVIDE: 9
  - CLKOUT3_DIVIDE: 6

### Processor System Reset

**Instance:** `sys_rstgen`  
**IP Core:** `proc_sys_reset`

Generates synchronized reset signals for the system.

### Concat

**Instance:** `sys_concat_intc`  
**IP Core:** `xlconcat`

**Configuration:**
- NUM_PORTS: 16
- Concatenates fabric interrupts for the PS7

### Slice (xlslice)

Multiple instances used for:
- **ADC data slicing:** Extract 12 MSBs from 16-bit ADC data
  - `adc_i_slice` - I channel
  - `adc_q_slice` - Q channel
- **IIO mode bit manipulation:** 8-bit CS (complex sampling) mode support
  - `shiftslicei`, `shiftsliceq` - RX path
  - `shiftsliceitx`, `shiftsliceqtx` - TX path

---

## ADI HDL IP Cores

### AXI AD9361

**Instance:** `axi_ad9361`  
**IP Core:** `axi_ad9361` (from ADI HDL library)

Interface to the AD9361 RF transceiver IC.

**Configuration:**
- **Mode:** 1R1T (1 RX, 1 TX)
- **Interface:** CMOS (not LVDS)
- **ADC_INIT_DELAY:** 21
- **Disabled features (to reduce size):**
  - TDD mode
  - DAC DDS
  - ADC DC filter (default config only)
  - ADC IQ correction (default config only)
  - DAC IQ correction (default config only)

**Interfaces:**
- Physical AD9361 interface (RX/TX data, clocks, control)
- AXI4-Lite subordinate for register access
- ADC/DAC data streaming interfaces

### AXI DMAC

**Instances (IIO mode only):**
- `axi_ad9361_adc_dma` - ADC to memory DMA
- `axi_ad9361_dac_dma` - Memory to DAC DMA

**IP Core:** `axi_dmac` (from ADI HDL library)

**ADC DMA Configuration:**
- DMA_TYPE_SRC: 2 (streaming AXI)
- DMA_TYPE_DEST: 0 (memory-mapped AXI)
- CYCLIC: 0
- DMA_DATA_WIDTH_SRC: 64

**DAC DMA Configuration:**
- DMA_TYPE_SRC: 0 (memory-mapped AXI)
- DMA_TYPE_DEST: 1 (streaming AXI)
- CYCLIC: 1
- DMA_DATA_WIDTH_DEST: 64

### Utility Pack/Unpack

**Instances (IIO mode only):**
- `cpack` (util_cpack2) - Packs ADC samples for DMA
- `tx_upack` (util_upack2) - Unpacks DAC samples from DMA

### Utility Modules

**Vector Logic:**
- `logic_or` - OR gate for DAC valid signals
- `logic_no_q0`, `logic_no_q0_tx` - NOT gates for CS8 mode selection

**Bus Mux:**
- Multiple `ad_bus_mux` instances for CS8/CS16 mode switching

---

## IP Configuration and Parameterization

### Custom IP Parameterization

The Maia SDR IP core is parameterized through Python configuration:

```python
class MaiaSDRConfig:
    def __init__(self):
        # Platform identifier
        self.platform = 0
        
        # Spectrometer configuration
        self.spectrometer_address = 0x1a00_0000
        self.spectrometer_buffers = 8
        
        # IQ recorder configuration
        self.recorder_address_range = (0x0100_0000, 0x1a00_0000)
```

### IP Packaging

The `package_ip.tcl` script configures IP metadata:

```tcl
set_property name maia_sdr [ipx::current_core]
set_property library maia_sdr_$::env(MAIA_SDR_CONFIG) [ipx::current_core]
set_property display_name {Maia SDR} [ipx::current_core]
set_property vendor maia-sdr.org [ipx::current_core]
set_property version $::env(IP_CORE_VERSION) [ipx::current_core]
```

### Address Map

**AXI4-Lite Register Address Map:**

| Base Address | IP Core              | Size    |
|-------------|----------------------|---------|
| 0x79020000  | axi_ad9361          | -       |
| 0x7C400000  | maia_sdr (default)  | -       |
| 0x7C460000  | maia_sdr (iio)      | -       |
| 0x7C400000  | axi_ad9361_adc_dma  | -       |
| 0x7C420000  | axi_ad9361_dac_dma  | -       |

**AXI3 Memory Map:**

| Address Range        | Function           | HP Port |
|---------------------|-------------------|---------|
| 0x0100_0000 - 0x1a00_0000 | Recorder (default) | HP2 |
| 0x0600_0000 - 0x1600_0000 | Recorder (iio)     | HP2 |
| 0x1a00_0000 +       | Spectrometer (default) | HP1 |
| 0x1600_0000 +       | Spectrometer (iio)     | HP1 |

---

## Interface Protocols

### AXI4-Lite (Control/Status)

**Implementation:** `maia_hdl/axi4_lite.py`

The custom AXI4-Lite subordinate interface bridges to an internal register bus.

**Features:**
- 32-bit data width
- Word addressing internally (byte addressing externally)
- Support for read/write strobes
- Full handshaking with VALID/READY signals
- Response signals (OKAY, SLVERR, etc.)

**Usage:**
```python
from maia_hdl.axi4_lite import Axi4LiteRegisterBridge

axi4lite = Axi4LiteRegisterBridge(address_width=4, name='s_axi_lite')
```

**Internal Register Bus Signals:**
- `ren` - Read enable
- `rdone` - Read done
- `wstrobe[3:0]` - Write byte strobes
- `wdone` - Write done
- `address` - Word address
- `rdata[31:0]` - Read data
- `wdata[31:0]` - Write data

### AXI3 (DMA Memory Access)

**Implementation:** `maia_hdl/axi.py`, `maia_hdl/dma.py`

Two DMA modules are implemented:

#### DmaBRAMWrite

**Purpose:** Cyclic DMA from BRAM to memory (used by spectrometer)

**Features:**
- AXI3 manager interface
- Burst transfers (16-word bursts)
- Ring buffer with configurable number of buffers
- Fixed base address, configurable at synthesis
- Burst type: INCR
- Cache attributes: Normal non-cacheable bufferable (0b0011)

**Configuration:**
```python
DmaBRAMWrite(
    base_address=0x1a00_0000,
    num_buffers_log2=3,  # 8 buffers
    bram_awidth=12,      # 4K BRAM
    axi_width=64,
    axi_awidth=32
)
```

#### DmaStreamWrite

**Purpose:** Streaming DMA for continuous IQ recording

**Features:**
- AXI3 manager interface
- Configurable start and end addresses
- Support for manual stop before end address
- 16-word burst transfers
- Maintains next write address

**Configuration:**
```python
DmaStreamWrite(
    start_address=0x0100_0000,
    end_address=0x1a00_0000,
    axi_width=64,
    axi_awidth=32
)
```

### AXI4-Stream (Implicit via DMA)

While not explicitly using AXI4-Stream protocol in the custom IP, the ADI IP cores use it:

- **ADC Path:** ADC data → util_cpack2 → AXI4-Stream → axi_dmac → Memory
- **DAC Path:** Memory → axi_dmac → AXI4-Stream → util_upack2 → DAC data

### Clock Domain Crossing

**Implementation:** `maia_hdl/cdc.py`

Multiple CDC mechanisms are used:

1. **FFSynchronizer** - For control signals
2. **PulseSynchronizer** - For pulse signals (interrupts)
3. **RegisterCDC** - For register bus crossing
4. **RxIQCDC** - For IQ data from sampling clock to processing clock

**RxIQCDC Features:**
- Uses Xilinx FIFO18E1 primitive
- Asynchronous FIFO for clock domain crossing
- 36-bit wide (18 bits each for I and Q)
- Handles backpressure and flow control

---

## Xilinx Primitives

### DSP48E1 (DSP Slices)

**Location:** Used in `cmult.py`, `cpwr.py`, `mult2x.py`

The design uses Xilinx DSP48E1 primitives for efficient arithmetic operations.

#### Complex Multiplier (Cmult)

**Implementation:** 3 DSP48E1 slices per complex multiplication

**Algorithm:**
```
(a + jb) * (c + jd) = (ac - bd) + j(ad + bc)
                    = (ac - bd) + j((a+b)(c+d) - ac - bd)
```

**DSP48E1 Configuration Example:**
```python
Instance(
    'DSP48E1',
    p_A_INPUT='DIRECT',
    p_B_INPUT='DIRECT',
    p_USE_DPORT='FALSE',
    p_USE_MULT='MULTIPLY',
    p_USE_SIMD='ONE48',
    p_AUTORESET_PATDET='NO_RESET',
    p_MASK=0x3fffffffffff,
    p_PATTERN=0x000000000000,
    p_SEL_MASK='MASK',
    p_SEL_PATTERN='PATTERN',
    p_USE_PATTERN_DETECT='NO_PATDET',
    p_ACASCREG=1,
    p_ADREG=1,
    p_ALUMODEREG=1,
    # ... additional parameters
)
```

**Features:**
- 6 cycle latency
- Pipelined operation (1 sample/cycle)
- Optimized for 18x18 or 25x18 multiplications

#### Complex Power (Cpwr)

**Implementation:** 2 DSP48E1 slices

**Operation:** `|x|² = re² + im²`

**Features:**
- 4 cycle latency
- Optional addition input for accumulation
- Configurable truncation

### FIFO18E1 (Block RAM FIFO)

**Location:** `maia_hdl/fifo.py`

**Implementation:** `AsyncFifo18_36`

**Configuration:**
```python
Instance(
    'FIFO18E1',
    p_DATA_WIDTH=36,
    p_FIFO_MODE="FIFO18_36",
    i_DI=data_in[31:0],
    i_DIP=data_in[35:32],
    i_RDCLK=ClockSignal(r_domain),
    i_WRCLK=ClockSignal(w_domain),
    # ... control signals
)
```

**Features:**
- Asynchronous clock domain crossing
- 36-bit data width (32 data + 4 parity)
- Independent read and write clocks
- Full/Empty flags
- Error flags for overflow/underflow

**Usage:**
- RX IQ CDC (sampling clock → processing clock)
- Recorder data buffering (processing → DMA clock)

### Block RAM (Memory)

**Location:** Throughout design (FFT butterflies, spectrum integrator, etc.)

**Implementation:** Amaranth `Memory` primitive (inferred as BRAM)

**Usage Examples:**

1. **FFT Shift Registers:**
   - R2SDF butterflies use BRAM for delay lines
   - Configurable based on butterfly order
   - Optional output register (2-cycle latency)

2. **Spectrum Integrator:**
   - Ping-pong BRAM buffers
   - Stores floating-point format (mantissa + exponent)
   - One buffer for accumulation, one for readout

**Configuration:**
```python
Memory(
    width=data_width,
    depth=2**address_width,
    init=initial_values  # Optional
)
```

### MMCM (Mixed-Mode Clock Manager)

**Location:** Block design (`system_bd.tcl`)

**Instance:** `maia_sdr_clk` (clk_wiz IP)

**Configuration:**
- Input: 100 MHz
- PLL multiplication: 11.250x → 1125 MHz VCO
- Division:
  - /18 → 62.5 MHz (clk)
  - /9 → 125 MHz (clk2x)
  - /6 → 187.5 MHz (clk3x)

**Capabilities:**
- Phase alignment disabled (independent clocks)
- Clock monitor disabled
- Low jitter outputs

---

## IP Integration Workflow

### 1. Custom IP Generation

```bash
cd maia-hdl/ip/maia-sdr
make                    # Build all configurations
make default           # Build default configuration only
make maia_iio          # Build IIO configuration only
```

**Process:**
1. Python generates Verilog from Amaranth HDL
2. Vivado packages the Verilog as IP core
3. IP stored in configuration-specific directory

### 2. IP Repository Configuration

In `system_bd.tcl`:
```tcl
set_property ip_repo_paths {../../ip ../../adi-hdl/library} [current_fileset]
update_ip_catalog
```

This adds both custom IP and ADI IP to the repository.

### 3. IP Instantiation

**Custom IP:**
```tcl
ad_ip_instance maia_sdr_default maia_sdr
# or
ad_ip_instance maia_sdr_maia_iio maia_sdr
```

**Xilinx IP:**
```tcl
ad_ip_instance processing_system7 sys_ps7
ad_ip_parameter sys_ps7 CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 100.0
```

**Direct cell creation:**
```tcl
create_bd_cell -type ip -vlnv xilinx.com:ip:clk_wiz:6.0 maia_sdr_clk
set_property -dict [list CONFIG.CLKOUT1_REQUESTED_OUT_FREQ {62.500}] [get_bd_cells maia_sdr_clk]
```

### 4. Connections

**AXI Interconnects:**
```tcl
ad_cpu_interconnect 0x7C400000 maia_sdr
ad_mem_hp2_interconnect sys_cpu_clk maia_sdr/m_axi_recorder
```

**Direct connections:**
```tcl
ad_connect maia_sdr/clk maia_sdr_clk/clk_out1
ad_connect axi_ad9361/adc_data_i0 adc_i_slice/Din
```

### 5. Address Segments

```tcl
create_bd_addr_seg -range 0x20000000 -offset 0x00000000 \
    [get_bd_addr_spaces maia_sdr/m_axi_spectrometer] \
    [get_bd_addr_segs sys_ps7/S_AXI_HP1/HP1_DDR_LOWOCM] \
    SEG_sys_ps7_HP1_DDR_LOWOCM
```

---

## Timing Constraints

**File:** `maia-hdl/ip/maia-sdr/maia_sdr.xdc`

```tcl
# False path for Amaranth generated attributes
set_false_path -to [get_cells -hier -filter {amaranth.vivado.false_path == "TRUE"}]

# CDC request/response data paths
set_false_path -to [get_pins -hierarchical "*cdc_request_data_dest_reg*/D"]
set_false_path -to [get_pins -hierarchical "*cdc_response_data_dest_reg*/D"]

# FIFO resets
set_false_path -to [get_pins recorder/fifo/fifo18e1/RST]
set_false_path -to [get_pins rxiq_cdc/fifo/fifo18e1/RST]
```

These constraints are automatically applied when the IP is instantiated in Vivado.

---

## Performance Characteristics

### Resource Utilization (Pluto - XC7Z010)

Typical resource usage for complete design:

- **LUTs:** ~15,000-20,000
- **FFs:** ~20,000-25,000
- **DSP48E1:** ~20-30 (complex multipliers, power calculations)
- **BRAM:** ~50-70 (FFT buffers, spectrum integrator, FIFOs)

### Throughput

- **ADC/DAC:** Up to 61.44 MSPS (AD9361 dependent)
- **Spectrometer:** 4096-point FFT, configurable integration
- **Recorder:** Sustained write up to 61.44 MSPS in 16-bit mode

### Clock Domains

| Domain | Frequency | Purpose |
|--------|-----------|---------|
| sampling | 61.44 MHz | AD9361 interface |
| clk (sync) | 62.5 MHz | Main DSP processing |
| clk2x | 125 MHz | DSP operations |
| clk3x | 187.5 MHz | Complex multiplication |
| s_axi_lite | 100 MHz | Control/status registers |

---

## References

- **Maia SDR Documentation:** https://maia-sdr.org/
- **Xilinx 7 Series DSP48E1:** UG479
- **Xilinx 7 Series Memory Resources:** UG473
- **Xilinx 7 Series Clocking Resources:** UG472
- **ADI HDL Reference:** https://github.com/analogdevicesinc/hdl
- **Amaranth HDL:** https://amaranth-lang.org/

---

## Version Information

- **Maia SDR IP Version:** 0.6.2 (defined in `maia_sdr.py`)
- **Supported Platforms:** ADALM-Pluto, Pluto+
- **Target Device:** XC7Z010-CLG225 (Pluto), XC7Z020 (Pluto+)
