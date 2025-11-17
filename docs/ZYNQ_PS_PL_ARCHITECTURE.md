# Zynq PS-PL Architecture and Integration

## Overview

This document provides a comprehensive guide to the Zynq Processing System (PS) and Programmable Logic (PL) integration in Maia SDR. The design leverages the Zynq-7000 SoC architecture to create a complete software-defined radio system where the ARM Cortex-A9 processor (PS) coordinates with custom FPGA logic (PL) through well-defined AXI interfaces.

## Table of Contents

1. [PS-PL Architecture Overview](#ps-pl-architecture-overview)
2. [AXI Interconnect Architecture](#axi-interconnect-architecture)
3. [Clock and Reset Topology](#clock-and-reset-topology)
4. [Interrupt Handling](#interrupt-handling)
5. [Why Amaranth Fits Well with Zynq/Vivado](#why-amaranth-fits-well-with-zynqvivado)
6. [Leveraging Zynq Features](#leveraging-zynq-features)
7. [Design Patterns and Best Practices](#design-patterns-and-best-practices)

---

## PS-PL Architecture Overview

### Processing System (PS) Configuration

The Zynq PS7 is configured as the central processing unit managing:

**Target Device:**
- ADALM Pluto: XC7Z010-CLG225
- Pluto+: XC7Z020

**PS Instance:** `sys_ps7` (`processing_system7` IP)

**Key PS Features Enabled:**
```tcl
# Clocking
- FCLK_CLK0: 100 MHz (system CPU clock)
- FCLK_CLK1: 200 MHz (delay calibration for AD9361)

# Memory Interface
- DDR3 Controller: MT41K256M16 RE-125 (256M x 16-bit, 512 MB total)
- Bus Width: 16-bit
- Training: Write leveling, Read gate, Data eye enabled

# Peripherals (MIO)
- UART1: MIO 12-13 (console)
- QSPI: Boot flash
- USB0: Device mode (USB gadget)
- SPI0: EMIO mode (AD9361 control)
- Ethernet: MIO 16-27 (Pluto+ only)
- SD Card: MIO 40-45 (Pluto+ only)

# GPIO
- 17 EMIO GPIO pins
- MIO GPIO enabled

# AXI Interfaces
- M_AXI_GP0: AXI4-Lite master for PL register access
- S_AXI_HP1: AXI3 High Performance slave (Spectrometer DMA)
- S_AXI_HP2: AXI3 High Performance slave (Recorder + ADC/DAC DMA)

# Interrupts
- 16 Fabric-to-PS (F2P) interrupt lines
```

### Programmable Logic (PL) Components

The PL contains:

1. **Maia SDR IP Core** - Custom Amaranth-generated IP
2. **AXI AD9361** - Analog Devices transceiver interface
3. **AXI Interconnects** - For PS-PL communication
4. **Clock Infrastructure** - MMCM for multi-clock generation
5. **DMA Controllers** - For IIO mode (optional)

### PS-PL Connection Points

```
┌─────────────────────────────────────────────────────────────┐
│                    Processing System (PS)                    │
│  ┌────────────┐  ┌──────────┐  ┌────────┐  ┌─────────────┐ │
│  │ Cortex-A9  │  │   DDR3   │  │  MIO   │  │   Clocks    │ │
│  │ Dual Core  │  │ 512 MB   │  │ Periph │  │ FCLK_CLK0/1 │ │
│  └────────────┘  └──────────┘  └────────┘  └─────────────┘ │
│         │              │             │              │        │
│    ┌────┴──────────────┴─────────────┴──────────────┴────┐  │
│    │              AXI Crossbar Switch                     │  │
│    └────┬─────────────┬─────────────┬────────────────────┘  │
│         │             │             │                        │
│    M_AXI_GP0     S_AXI_HP1     S_AXI_HP2                    │
│    (Master)      (Slave)       (Slave)                      │
└─────────┼─────────────┼─────────────┼────────────────────────┘
          │             │             │
    AXI4-Lite      AXI3 (64b)    AXI3 (64b)
  Control/Status   Spectrometer   Recorder
  100 MHz          62.5 MHz       100 MHz
          │             │             │
┌─────────┼─────────────┼─────────────┼────────────────────────┐
│         │             │             │    Programmable Logic  │
│         ↓             ↑             ↑                        │
│  ┌─────────────┐ ┌─────────┐  ┌─────────┐                  │
│  │ AXI Interc. │ │  Maia   │  │  Maia   │                  │
│  │  (GP0)      │ │  SDR    │  │  SDR    │                  │
│  └──────┬──────┘ │Spectrom.│  │Recorder │                  │
│         │        │  DMA    │  │  DMA    │                  │
│    ┌────┴─────┐  └─────────┘  └─────────┘                  │
│    │   Maia   │       ↑             ↑                       │
│    │   SDR    │       │             │                       │
│    │ AXI-Lite │  ┌────┴─────────────┴─────┐                │
│    │  Regs    │  │   Maia SDR Core        │                │
│    └──────────┘  │  - DDC                 │                │
│    ┌──────────┐  │  - Spectrometer        │                │
│    │ AXI9361  │  │  - Recorder            │                │
│    │ AXI-Lite │  │  - Register Map        │                │
│    │  Regs    │  └────────────────────────┘                │
│    └──────────┘         ↑                                   │
│                         │ IQ Data (12-bit)                  │
│                    ┌────┴─────┐                             │
│                    │ AXI9361  │                             │
│                    │ RX Path  │                             │
│                    └──────────┘                             │
│                         ↑                                   │
└─────────────────────────┼───────────────────────────────────┘
                          │
                     AD9361 RFIC
                     (Physical pins)
```

---

## AXI Interconnect Architecture

### AXI Interface Types Used

Maia SDR uses three AXI protocols for different purposes:

#### 1. AXI4-Lite (Control Plane)

**Purpose:** Register access and configuration  
**Direction:** PS (Master) → PL (Subordinate)  
**Data Width:** 32-bit  
**Address Width:** Variable (4-bit word addressing in Maia core)  
**Clock Domain:** `s_axi_lite` (100 MHz from PS)

**Key Characteristics:**
- Single outstanding transaction
- No burst support
- Simplified protocol for register access
- Byte addressing (converted to word addressing internally)

**Implementation in Amaranth:**

```python
# From maia_hdl/axi4_lite.py
class Axi4LiteRegisterBridge(Elaboratable):
    """AXI4-Lite to register bus bridge"""
    def __init__(self, address_width: int, name: Optional[str] = None):
        self.axi = axi.AxiInterface(
            axi.AxiDevice.SUBORDINATE,
            [axi.AxiChannel(axi.AxiDirection.READ, self.aw + 2, 32),
             axi.AxiChannel(axi.AxiDirection.WRITE, self.aw + 2, 32)],
            axi.AxiVersion.AXI4LITE,
            name=name)
```

**Address Map:**

| Base Address | IP Core              | Purpose                    |
|-------------|----------------------|----------------------------|
| 0x79020000  | axi_ad9361          | AD9361 configuration       |
| 0x7C400000  | maia_sdr (default)  | Maia SDR control/status    |
| 0x7C460000  | maia_sdr (iio)      | Maia SDR control (IIO mode)|
| 0x7C400000  | axi_ad9361_adc_dma  | ADC DMA (IIO mode)        |
| 0x7C420000  | axi_ad9361_dac_dma  | DAC DMA (IIO mode)        |

**AXI4-Lite Register Bus Conversion:**

The bridge converts external byte-addressed AXI4-Lite to an internal word-addressed register bus:

```python
# Address conversion (byte to word)
self.address.eq(Mux(start_write,
                    self.axi.awaddr >> 2,  # Byte to word address
                    self.axi.araddr >> 2))

# Write strobes for byte-level access
self.wstrobe.eq(Mux(start_write, self.axi.wstrb, 0))
```

**Arbitration:** Round-robin between read and write using `write_preference` flip-flop.

#### 2. AXI3 (Data Plane - High Performance Ports)

**Purpose:** High-bandwidth DMA transfers  
**Direction:** PL (Manager) → PS (Subordinate)  
**Data Width:** 64-bit  
**Address Width:** 32-bit  
**Burst Length:** 16 words (configurable)

**HP Port Assignment:**

```
HP1 (S_AXI_HP1):
  - Maia SDR Spectrometer DMA (m_axi_spectrometer)
  - Clock: 62.5 MHz (maia_sdr clk_out1)
  
HP2 (S_AXI_HP2):
  - Maia SDR Recorder DMA (m_axi_recorder)
  - ADC DMA (IIO mode only)
  - DAC DMA (IIO mode only)
  - Clock: 100 MHz (sys_cpu_clk)
```

**Why HP Ports?**
- Dedicated 64-bit paths to DDR
- Independent from general-purpose AXI (GP) ports
- Lower latency, higher bandwidth
- Support for out-of-order transactions
- Optimized for streaming data

#### 3. AXI3 DMA Implementation

##### DmaBRAMWrite (Spectrometer)

**Purpose:** Cyclic buffer DMA for spectrum data

```python
# From maia_hdl/dma.py
class DmaBRAMWrite(Elaboratable):
    """Cyclic DMA BRAM -> AXI3
    
    Ring-buffer implementation for continuous spectrum output.
    """
    def __init__(self, base_address, num_buffers_log2,
                 bram_awidth, bram_latency=2,
                 axi_width=64, axi_awidth=32):
```

**Key Features:**
- Fixed base address (compile-time)
- Ring buffer with 8 buffers (2^3)
- 16-word bursts (INCR burst type)
- Cache attributes: `0b0011` (Normal non-cacheable bufferable)
- Automatic buffer rotation via `last_buffer` signal

**Memory Layout:**
```
Base: 0x1A000000 (default) or 0x16000000 (IIO mode)

Buffer 0: [base + 0x0000] - [base + 0x0FFF]   4KB
Buffer 1: [base + 0x1000] - [base + 0x1FFF]   4KB
Buffer 2: [base + 0x2000] - [base + 0x2FFF]   4KB
...
Buffer 7: [base + 0x7000] - [base + 0x7FFF]   4KB
```

**Burst Generation:**
```python
# 16-word burst
burst_len_log2 = 4
self.axi.awlen.eq(2**burst_len_log2 - 1)  # AWLEN = 15
self.axi.awburst.eq(axi.AxiBurst.INCR)    # Incrementing
```

##### DmaStreamWrite (Recorder)

**Purpose:** Streaming DMA for IQ recording

```python
class DmaStreamWrite(Elaboratable):
    """DMA stream -> AXI3
    
    Continuous streaming recorder with configurable address range.
    """
    def __init__(self, start_address, end_address, 
                 width=64, axi_awidth=32):
```

**Key Features:**
- Configurable start/end addresses (runtime)
- Backpressure support via AXI4-Stream interface
- Up to 2 outstanding bursts
- Graceful stop support
- Next address tracking

**Address Range:**
```
Default:   0x01000000 - 0x1A000000 (400 MB)
IIO mode:  0x06000000 - 0x16000000 (256 MB)
```

**Outstanding Transaction Control:**
```python
# Track outstanding bursts (max 2)
one_outstanding_burst = Signal()
two_outstanding_bursts = Signal()

# Prevent overflow
self.axi.awvalid.eq(
    running & ~two_outstanding_bursts & ~addr_counter_end)
```

### AXI Interconnect Generation

Vivado automatically generates AXI interconnects using ADI scripts:

```tcl
# GP0 interconnect for register access
ad_cpu_interconnect 0x7C400000 maia_sdr
ad_cpu_interconnect 0x79020000 axi_ad9361

# HP2 interconnect for recorder
ad_mem_hp2_interconnect sys_cpu_clk maia_sdr/m_axi_recorder
```

**Interconnect Features:**
- Automatic address decoding
- Protocol conversion (if needed)
- Width matching
- Clock domain crossing (via async FIFOs)
- Arbitration for multiple masters

---

## Clock and Reset Topology

### Clock Architecture

The design uses a sophisticated multi-clock domain architecture:

```
                    ┌─────────────────────────────┐
                    │   Processing System (PS)    │
                    │                             │
                    │  ┌───────────────────────┐  │
                    │  │  PLL Configuration    │  │
                    │  │  PS_CLK: 33.333 MHz   │  │
                    │  └───────────────────────┘  │
                    │           │                 │
                    │           ↓                 │
                    │  ┌───────────────────────┐  │
                    │  │   Clock Generation    │  │
                    │  ├───────────────────────┤  │
FCLK_CLK0 ──────────┤──│ 100 MHz (CPU/System)  │──┼─→ sys_cpu_clk
                    │  │                       │  │
FCLK_CLK1 ──────────┤──│ 200 MHz (Delay Cal)   │──┼─→ sys_200m_clk
                    │  └───────────────────────┘  │
                    └──────────────┬──────────────┘
                                   │
                    ┌──────────────┴──────────────┐
                    │   Programmable Logic (PL)   │
                    │                             │
                    │  ┌───────────────────────┐  │
                    │  │  MMCM (maia_sdr_clk)  │  │
                    │  │  Input: 100 MHz       │  │
                    │  │  VCO: 1125 MHz        │  │
                    │  │  (MULT: 11.25)        │  │
                    │  └───────────────────────┘  │
                    │           │                 │
                    │  ┌────────┴────────┐        │
                    │  │  ÷18   ÷9   ÷6  │        │
                    │  ↓     ↓     ↓     │        │
clk (sync)    ←─────┤─ 62.5 MHz          │        │
clk2x         ←─────┤────── 125 MHz      │        │
clk3x         ←─────┤─────────── 187.5 MHz       │
                    │                             │
                    │  ┌───────────────────────┐  │
AD9361 l_clk  ←─────┤──│ 61.44 MHz (sampling)  │  │
                    │  │ (from AD9361 RFIC)    │  │
                    │  └───────────────────────┘  │
                    │                             │
s_axi_lite_clk ←────┤─ 100 MHz (from sys_cpu_clk)│
                    │                             │
                    └─────────────────────────────┘
```

### Clock Domain Definitions

#### 1. **s_axi_lite** - AXI4-Lite Control Clock
- **Source:** PS FCLK_CLK0 via `sys_cpu_clk`
- **Frequency:** 100 MHz
- **Purpose:** Register access, control interfaces
- **Components:** AXI4-Lite bridge, control registers, recorder registers

#### 2. **sampling** - ADC/DAC Sampling Clock
- **Source:** AD9361 `l_clk` output
- **Frequency:** 61.44 MHz (or configured sample rate)
- **Purpose:** Interface to AD9361 ADC/DAC
- **Components:** RX IQ CDC (write side)

#### 3. **sync** - Main Processing Clock
- **Source:** MMCM `clk_out1`
- **Frequency:** 62.5 MHz
- **Purpose:** Main DSP processing
- **Components:** DDC, Spectrometer, Recorder, most Maia SDR logic
- **Note:** Called 'sync' but is actually a custom clock domain

#### 4. **clk2x** - 2x Processing Clock
- **Source:** MMCM `clk_out2`
- **Frequency:** 125 MHz
- **Purpose:** High-speed DSP operations
- **Components:** Parts of DDC requiring 2x oversampling

#### 5. **clk3x** - 3x Processing Clock
- **Source:** MMCM `clk_out3`
- **Frequency:** 187.5 MHz
- **Purpose:** Complex multiplication operations
- **Components:** Complex multipliers in DDC (Cmult)

### MMCM Configuration

The Clock Wizard is configured in `system_bd.tcl`:

```tcl
create_bd_cell -type ip -vlnv xilinx.com:ip:clk_wiz:6.0 maia_sdr_clk

set_property -dict [list \
    CONFIG.USE_PHASE_ALIGNMENT {false} \
    CONFIG.ENABLE_CLOCK_MONITOR {false} \
    CONFIG.PRIM_SOURCE {Global_buffer} \
    CONFIG.PRIMITIVE {MMCM} \
    CONFIG.MMCM_DIVCLK_DIVIDE {1} \
    CONFIG.MMCM_CLKFBOUT_MULT_F {11.250} \
    CONFIG.MMCM_CLKOUT0_DIVIDE_F {18.000} \
    CONFIG.MMCM_CLKOUT1_DIVIDE {9} \
    CONFIG.MMCM_CLKOUT3_DIVIDE {6} \
    CONFIG.CLKOUT1_REQUESTED_OUT_FREQ {62.500} \
    CONFIG.CLKOUT2_REQUESTED_OUT_FREQ {125.000} \
    CONFIG.CLKOUT3_REQUESTED_OUT_FREQ {187.5} \
] [get_bd_cells maia_sdr_clk]
```

**MMCM Math:**
```
Input Freq: 100 MHz
VCO Freq = Input × MULT_F = 100 × 11.25 = 1125 MHz

clk_out1 = VCO / CLKOUT0_DIVIDE_F = 1125 / 18 = 62.5 MHz
clk_out2 = VCO / CLKOUT1_DIVIDE = 1125 / 9 = 125 MHz
clk_out3 = VCO / CLKOUT3_DIVIDE = 1125 / 6 = 187.5 MHz
```

**Why These Frequencies?**
- **62.5 MHz:** Close to ADC rate (61.44 MHz) for minimal CDC overhead
- **125 MHz (2×):** Nyquist frequency for 62.5 MHz processing
- **187.5 MHz (3×):** Allows single-cycle complex multiplication with DSP48E1

### Clock Synchronization

The design uses `ClkNxCommonEdge` to ensure clock edges align:

```python
# From maia_sdr.py
m.submodules.common_edge_2x = ClkNxCommonEdge('sync', 'clk2x', 2)
m.submodules.common_edge_3x = ClkNxCommonEdge('sync', 'clk3x', 3)
```

This creates a `common_edge` signal that pulses when all clocks are aligned, critical for multi-rate processing.

### Reset Topology

```
                    PS Reset Source
                    FCLK_RESET0_N
                         │
                         ↓
               ┌─────────────────────┐
               │  proc_sys_reset     │
               │  (sys_rstgen)       │
               │                     │
               │  Input: PS reset    │
               │  Clock: 100 MHz     │
               └─────────────────────┘
                         │
          ┌──────────────┼──────────────┐
          │              │              │
          ↓              ↓              ↓
    sys_cpu_reset  sys_cpu_resetn  interconnect
                                    resets
                         │
                         ├─→ s_axi_lite_rst (active high)
                         │   (to Maia SDR)
                         │
                         ├─→ maia_sdr_clk reset
                         │   (MMCM reset)
                         │
                         └─→ AXI interconnect resets

    Internal Maia SDR Reset Generation
    ───────────────────────────────────
    
    s_axi_lite domain:
      - External reset: s_axi_lite_rst
      - Software reset: control_registers['sdr_reset']
    
    sync domain:
      - Generated from sdr_reset field
      - Controls main processing logic
      - CDC synchronized from s_axi_lite
    
    sampling domain:
      - RX IQ CDC reset (from sync domain)
      - Asynchronous assertion, synchronous deassertion
```

**Reset Strategy:**

1. **PS-Level Reset:** Processor System Reset IP (`sys_rstgen`)
   - Synchronizes PS reset to system clock
   - Generates both active-high and active-low resets
   - Provides reset for AXI interconnects

2. **PL-Level Reset:** Software-controlled via register
   - `control_registers['sdr_reset']` field (default: 1 = held in reset)
   - Allows CPU to control FPGA logic independently
   - Synchronized across clock domains via CDC

3. **Clock Domain Crossing:** Reset synchronizers
   - `FFSynchronizer` for control signals
   - Asynchronous assertion, synchronous deassertion
   - Prevents metastability

**Reset Constraints:**

```tcl
# From maia_sdr.xdc
# False path for FIFO resets (async)
set_false_path -to [get_pins recorder/fifo/fifo18e1/RST]
set_false_path -to [get_pins rxiq_cdc/fifo/fifo18e1/RST]
```

### Clock Domain Crossing (CDC)

#### 1. Register Bus CDC

```python
# From cdc.py
class RegisterCDC(Elaboratable):
    """Clock domain crossing for register bus
    
    Crosses between s_axi_lite (100 MHz) and sync (62.5 MHz)
    """
    def __init__(self, i_domain: str, o_domain: str, 
                 address_width: int, width: int = 32, stages: int = 2):
```

**Mechanism:**
- Request/response handshake via `PulseSynchronizer`
- Data capture on handshake
- False path constraints on data paths

**Timing Constraints:**
```tcl
# CDC data paths marked as false paths
set_false_path -to [get_pins -hierarchical "*cdc_request_data_dest_reg*/D"]
set_false_path -to [get_pins -hierarchical "*cdc_response_data_dest_reg*/D"]
```

#### 2. RX IQ Data CDC

```python
class RxIQCDC(Elaboratable):
    """CDC for RX IQ data using FIFO18_36 primitive
    
    Crosses from sampling (61.44 MHz) to sync (62.5 MHz)
    """
    def __init__(self, i_domain: str, o_domain: str, width: int):
        m.submodules.fifo = AsyncFifo18_36(
            r_domain=o_domain, w_domain=i_domain)
```

**Features:**
- Uses Xilinx FIFO18E1 primitive (asynchronous FIFO)
- 36-bit width (18-bit I + 18-bit Q)
- Independent read/write clocks
- Automatic gray-code pointer synchronization
- Overflow/underflow protection

**Data Path:**
```
sampling (61.44 MHz)         sync (62.5 MHz)
─────────────────────        ───────────────
re_in[11:0] ──┐              ┌──→ re_out[11:0]
              ├─→ FIFO18E1 ──┤
im_in[11:0] ──┘              └──→ im_out[11:0]
                               strobe_out
```

#### 3. Control Signal CDC

```python
# Single-bit control signals
m.submodules.sync = FFSynchronizer(
    signal_in, signal_out, o_domain=target_domain, stages=2)

# Pulse synchronization
m.submodules.pulse_sync = PulseSynchronizer(
    i_domain=source, o_domain=dest, stages=2)
```

**Amaranth CDC Primitives:**
- `FFSynchronizer`: Multi-stage flip-flop chain (default 2 stages)
- `PulseSynchronizer`: Edge detector + FFSynchronizer
- Automatic false-path attribute generation for Vivado

---

## Interrupt Handling

### Interrupt Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                  Programmable Logic (PL)                     │
│                                                              │
│  ┌─────────────────────┐      ┌──────────────────────────┐  │
│  │   Maia SDR Core     │      │   ADI DMA (IIO mode)    │  │
│  │                     │      │                          │  │
│  │  Spectrometer ──────┼──┐   │  ADC DMA ────────────────┼──┤ IRQ[13]
│  │  (sync domain)      │  │   │  (sys_cpu_clk domain)   │  │
│  │                     │  │   │                          │  │
│  │  Recorder ──────────┼──┤   │  DAC DMA ────────────────┼──┤ IRQ[12]
│  │  (sync domain)      │  │   │  (sys_cpu_clk domain)   │  │
│  └─────────────────────┘  │   └──────────────────────────┘  │
│                           │                                  │
│           ┌───────────────┴──────────────┐                  │
│           │  PulseSynchronizer           │                  │
│           │  sync → s_axi_lite           │                  │
│           │  (interrupt CDC)             │                  │
│           └───────────────┬──────────────┘                  │
│                           │                                  │
│                      interrupt_out ──────────────────────────┼──┤ IRQ[11] (iio)
│                       (Maia OR of both) ──────────────────────┼──┤ IRQ[13] (default)
│                                                              │  │
└──────────────────────────────────────────────────────────────┘  │
                                                                  │
┌─────────────────────────────────────────────────────────────────┤
│                 xlconcat (sys_concat_intc)                      │
│                 NUM_PORTS = 16                                  │
│                                                                 │
│  In[15:14] ──── GND                                            │
│  In[13] ───────────────────────────────────────────────────────┤
│  In[12] ───────────────────────────────────────────────────────┤
│  In[11] ───────────────────────────────────────────────────────┤
│  In[10:0] ──── GND                                             │
│                                                                 │
│  dout[15:0] ─────────────────────────┐                         │
└──────────────────────────────────────┼─────────────────────────┘
                                        │
                                        ↓
┌─────────────────────────────────────────────────────────────────┐
│                   Processing System (PS)                        │
│                                                                 │
│  IRQ_F2P[15:0] ←───────────────────────────────────────────────┤
│                                                                 │
│  ┌────────────────────────────────────────────────────────┐    │
│  │  Generic Interrupt Controller (GIC)                    │    │
│  │                                                         │    │
│  │  Maps IRQ_F2P to Linux interrupt numbers               │    │
│  │  IRQ_F2P[13] → /proc/interrupts line                   │    │
│  │  IRQ_F2P[12] → /proc/interrupts line                   │    │
│  │  IRQ_F2P[11] → /proc/interrupts line                   │    │
│  └────────────────────────────────────────────────────────┘    │
│                           │                                     │
│                           ↓                                     │
│  ┌────────────────────────────────────────────────────────┐    │
│  │  Linux Kernel                                          │    │
│  │  - UIO (Userspace I/O) driver                          │    │
│  │  - Character device /dev/uioX                          │    │
│  │  - maia-httpd polls for interrupts                     │    │
│  └────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
```

### Interrupt Sources

#### 1. Spectrometer Interrupt

**Purpose:** Signals completion of spectrum integration

**Generation:**
```python
# In spectrometer.py
with m.If(self.dma.busy & ~self.dma_busy_q):
    # Rising edge of busy = start of DMA
    m.d.sync += self.interrupt.eq(1)
with m.Elif(self.interrupt & self.interrupt_clear):
    m.d.sync += self.interrupt.eq(0)
```

**Flow:**
1. Spectrum integration completes
2. DMA starts transferring data to DDR
3. Interrupt asserted (sticky bit)
4. CPU reads interrupt status register
5. CPU reads spectrum data from DDR
6. CPU writes to interrupt register to clear (Rsticky)

#### 2. Recorder Interrupt

**Purpose:** Signals recorder has finished or stopped

**Generation:**
```python
# In recorder.py
m.d.comb += self.interrupt.eq(self.dma.finished)
```

**Flow:**
1. Recorder reaches end address or is stopped
2. DMA completes outstanding bursts
3. `finished` signal pulses for one cycle
4. Interrupt registered and synchronized
5. CPU reads next_address register
6. CPU retrieves recorded data from DDR

### Interrupt Synchronization

Interrupts cross from `sync` (62.5 MHz) to `s_axi_lite` (100 MHz):

```python
# From maia_sdr.py
m.submodules.sync_spectrometer_interrupt = \
    sync_spectrometer_interrupt = PulseSynchronizer(
        i_domain='sync', o_domain='s_axi_lite')

m.d.comb += [
    sync_spectrometer_interrupt.i.eq(
        self.spectrometer.interrupt),
    self.control_registers['interrupts']['spectrometer'].eq(
        sync_spectrometer_interrupt.o),
]
```

**Why Synchronization is Needed:**
- Interrupt register is in `s_axi_lite` domain
- Prevents metastability
- Ensures clean interrupt edges

### Interrupt Register

```python
Register('interrupts', [
    Field('spectrometer', Access.Rsticky, 1, 0),
    Field('recorder', Access.Rsticky, 1, 0),
], interrupt=True)
```

**Access Type: Rsticky**
- Read: Returns current interrupt status
- Write 1: Clears the interrupt
- Write 0: No effect
- Sticky: Remains set until explicitly cleared

### Linux Integration

**Device Tree:**
```dts
interrupts = <0 13 4>;  /* F2P IRQ[13], active high, edge */
```

**UIO Driver:**
```c
// Userspace I/O framework
fd = open("/dev/uio0", O_RDWR);
read(fd, &pending, sizeof(pending));  // Blocks until interrupt
```

**maia-httpd:**
```rust
// Async interrupt handling
let uio = Uio::open()?;
loop {
    uio.wait_for_interrupt().await?;
    // Handle spectrometer or recorder completion
}
```

### Interrupt Concatenation

The `xlconcat` IP core combines individual interrupts:

```tcl
ad_ip_instance xlconcat sys_concat_intc
ad_ip_parameter sys_concat_intc CONFIG.NUM_PORTS 16

ad_connect sys_concat_intc/dout sys_ps7/IRQ_F2P

# Connect interrupt sources
if {[info exists maia_iio]} {
    ad_cpu_interrupt ps-13 mb-13 axi_ad9361_adc_dma/irq
    ad_cpu_interrupt ps-12 mb-12 axi_ad9361_dac_dma/irq
    ad_cpu_interrupt ps-11 mb-11 maia_sdr/interrupt_out
} else {
    ad_cpu_interrupt ps-13 mb-13 maia_sdr/interrupt_out
}
```

**`ad_cpu_interrupt` macro:**
- `ps-13`: Connects to IRQ_F2P[13] on PS side
- `mb-13`: Would connect to MicroBlaze (not used here)
- Automatically wires to `sys_concat_intc`

---

## Why Amaranth Fits Well with Zynq/Vivado

### 1. Clean Abstraction Over Vendor Primitives

Amaranth provides Pythonic wrappers around Xilinx primitives while maintaining full control:

#### Direct Primitive Instantiation

```python
# From cmult.py - DSP48E1 complex multiplier
from amaranth.hdl import Instance

Instance(
    'DSP48E1',
    p_A_INPUT='DIRECT',
    p_B_INPUT='DIRECT',
    p_USE_MULT='MULTIPLY',
    p_AUTORESET_PATDET='NO_RESET',
    p_ACASCREG=1,
    p_AREG=1,
    # ... full control over all DSP48E1 parameters
    i_CLK=ClockSignal('clk3x'),
    i_A=a_in,
    i_B=b_in,
    o_P=result,
)
```

**Advantages:**
- Direct access to all primitive parameters
- Type-safe signal connections
- Python expressions for parameter calculations
- No "black box" vendor IP

#### Inference with Control

```python
# From memory blocks - BRAM inference
from amaranth import Memory

mem = Memory(width=32, depth=4096, init=initial_data)
rport = mem.read_port(domain='sync')
wport = mem.write_port(domain='sync')
```

**Vivado Synthesis Result:**
- Automatically infers RAMB18E1 or RAMB36E1
- Optimal primitive selection based on size
- Proper timing constraints
- Can override with explicit Instance if needed

### 2. Platform Integration

```python
# From pluto_platform.py
from amaranth.vendor import XilinxPlatform

class PlutoPlatform(XilinxPlatform):
    device = "xc7z010"
    package = "clg400"
    speed = "1"
    resources = []
    connectors = []
```

**What This Provides:**
- Automatic toolchain selection (Vivado)
- Correct part number in generated scripts
- Vendor-specific backend configuration
- Integration with Amaranth build system

### 3. Vivado Constraint Generation

Amaranth automatically generates Vivado-compatible XDC constraints:

```python
# In Amaranth HDL
signal.attrs['amaranth.vivado.false_path'] = 'TRUE'

# Generated XDC
set_false_path -to [get_cells -hier -filter {amaranth.vivado.false_path == "TRUE"}]
```

**CDC Constraints:**
```python
# PulseSynchronizer automatically generates constraints
# for the synchronizer chain
m.submodules.pulse_sync = PulseSynchronizer(
    i_domain='sync', o_domain='s_axi_lite', stages=2)

# Vivado sees proper timing exceptions for CDC paths
```

### 4. IP Core Packaging

The build flow integrates with Vivado IP packaging:

```bash
# From maia-hdl/ip/maia-sdr/Makefile
generate:
    PYTHONPATH="../..:${PYTHONPATH}" python3 -m maia_hdl.maia_sdr \
        --config $(CONFIG) maia_sdr.v

package: generate
    vivado -mode batch -source package_ip.tcl \
        -tclargs $(CONFIG) $(IP_CORE_VERSION)
```

**Generated IP:**
- Proper AXI interface definitions
- Clock/reset associations
- Address space configuration
- Compatible with Vivado IP Integrator
- Usable in block designs via `ad_ip_instance`

### 5. Parameterization and Configuration

```python
# From config.py
class MaiaSDRConfig:
    def __init__(self):
        self.platform = 0
        self.spectrometer_address = 0x1a00_0000
        self.spectrometer_buffers = 8
        self.recorder_address_range = (0x0100_0000, 0x1a00_0000)
```

**Python-based Configuration:**
- Type-safe parameter passing
- Complex validation logic
- Different configurations for different platforms
- Generate multiple IP core variants from same source

**Example:**
```bash
# Generate default configuration
python3 -m maia_hdl.maia_sdr --config default maia_sdr_default.v

# Generate IIO configuration
python3 -m maia_hdl.maia_sdr --config maia_iio maia_sdr_iio.v
```

### 6. Simulation and Testing

Amaranth integrates with cocotb for verification:

```python
# test_cocotb/axi4_lite/test_axi4_lite.py
@cocotb.test()
async def test_write_read(dut):
    # Test AXI4-Lite bridge
    await axi_write(dut, addr=0x0, data=0xDEADBEEF)
    result = await axi_read(dut, addr=0x0)
    assert result == 0xDEADBEEF
```

**Testing Infrastructure:**
- Cocotb for Python-based testbenches
- Amaranth simulator for fast iteration
- Verilator/iverilog support
- Same codebase for simulation and synthesis

### 7. Version Control and Collaboration

**Advantages over Schematic Entry:**
- Git-friendly: No binary files
- Diffable: See exact logic changes
- Reviewable: Code review on pull requests
- Reusable: Library of components

**Example:**
```python
# Reusable DDC with different configurations
ddc1 = DDC('clk3x', decimation1=8, decimation2=8, decimation3=1)
ddc2 = DDC('clk3x', decimation1=4, decimation2=4, decimation3=2)
```

### 8. Multi-Clock Domain Design

Amaranth's native multi-domain support is ideal for Zynq:

```python
# Domain definitions
m.domains += [
    self.s_axi_lite,   # 100 MHz - PS interface
    self.sampling,     # 61.44 MHz - AD9361
    self.sync,         # 62.5 MHz - Processing
    self.clk2x,        # 125 MHz - Fast DSP
    self.clk3x,        # 187.5 MHz - Complex mult
]

# Domain-specific logic
m.d.s_axi_lite += register.eq(new_value)
m.d.sync += processing_data.eq(processed)
m.d.clk3x += mult_result.eq(a * b)
```

**Vivado Integration:**
- Automatic clock group constraints
- CDC path identification
- Clock crossing warnings
- Timing closure per domain

### 9. Maintainability

**Before (Verilog/VHDL):**
```verilog
// Manual instantiation of 50+ signals
axi_ad9361 #(
    .ID(0),
    .CMOS_OR_LVDS_N(1),
    .MODE_1R1T(1),
    // ... 30 more parameters
) i_axi_ad9361 (
    .rx_clk_in(rx_clk_in),
    .rx_frame_in(rx_frame_in),
    // ... 100+ port connections
);
```

**With Amaranth:**
```python
# High-level interface
m.submodules.rxiq_cdc = rxiq_cdc = RxIQCDC(
    'sampling', 'sync', self.iq_in_width)
m.d.comb += [
    rxiq_cdc.re_in.eq(self.re_in),
    rxiq_cdc.im_in.eq(self.im_in)
]
```

### 10. Integration with Vivado Block Design

The generated Verilog is designed to work seamlessly with Vivado's block design:

```tcl
# From system_bd.tcl
ad_ip_instance maia_sdr_default maia_sdr

# Standard connections
ad_connect maia_sdr/clk maia_sdr_clk/clk_out1
ad_connect maia_sdr/s_axi_lite_clk sys_cpu_clk
ad_connect maia_sdr/m_axi_spectrometer sys_ps7/S_AXI_HP1

# Address assignment
create_bd_addr_seg -range 0x20000000 -offset 0x00000000 \
    [get_bd_addr_spaces maia_sdr/m_axi_spectrometer] \
    [get_bd_addr_segs sys_ps7/S_AXI_HP1/HP1_DDR_LOWOCM] \
    SEG_sys_ps7_HP1_DDR_LOWOCM
```

**Result:**
- Visual block diagram in Vivado
- Automatic connection validation
- Integration with Xilinx IP
- Standard Vivado workflows

---

## Leveraging Zynq Features

### 1. High-Performance Ports (HP)

**Utilization in Maia SDR:**

```
HP1 Port:
├─ Width: 64-bit
├─ Clock: 62.5 MHz
├─ Bandwidth: ~500 MB/s theoretical
├─ Purpose: Spectrometer DMA
└─ Characteristics:
   ├─ Burst length: 16 words
   ├─ Cyclic buffer (8 buffers × 4KB)
   └─ Latency: ~10 cycles

HP2 Port:
├─ Width: 64-bit
├─ Clock: 100 MHz (or sys_cpu_clk)
├─ Bandwidth: ~800 MB/s theoretical
├─ Purpose: Recorder + ADC/DAC DMA (IIO)
└─ Characteristics:
   ├─ Burst length: 16 words
   ├─ Streaming (up to 400 MB range)
   └─ Multiple masters via interconnect
```

**Why HP Ports?**

```
DDR Access Comparison:

GP Port (M_AXI_GP0):
├─ Width: 32-bit
├─ Shared with all register access
├─ Through AXI interconnect
├─ Priority: Low
└─ Typical use: Control plane

HP Port (S_AXI_HP1/2):
├─ Width: 64-bit
├─ Dedicated path to DDR
├─ Direct to memory controller
├─ Priority: High (configurable)
├─ QoS support
└─ Typical use: Data plane
```

**Configuration:**

```tcl
# Enable HP ports
ad_ip_parameter sys_ps7 CONFIG.PCW_USE_S_AXI_HP1 {1}
ad_ip_parameter sys_ps7 CONFIG.PCW_USE_S_AXI_HP2 {1}

# Clock associations
ad_connect maia_sdr_clk/clk_out1 sys_ps7/S_AXI_HP1_ACLK
ad_connect sys_cpu_clk sys_ps7/S_AXI_HP2_ACLK
```

**Performance Optimization:**

1. **Burst Alignment:** All addresses aligned to burst boundaries
2. **Burst Length:** 16 words = 128 bytes (cache line size)
3. **Outstanding Transactions:** Up to 2 for recorder DMA
4. **Cache Attributes:** `0b0011` = Normal non-cacheable bufferable

### 2. Fabric Clocks (FCLK)

**Clock Distribution from PS:**

```
PS PLL (Input: 33.333 MHz from crystal)
├─ CPU: 666 MHz (dual-core Cortex-A9)
├─ DDR: 533 MHz (DDR3-1066)
└─ Fabric Clocks:
   ├─ FCLK_CLK0: 100 MHz
   │  ├─ sys_cpu_clk (global)
   │  ├─ AXI interconnects
   │  ├─ s_axi_lite domain
   │  ├─ HP2 clock
   │  └─ MMCM input
   │
   └─ FCLK_CLK1: 200 MHz
      ├─ sys_200m_clk
      └─ AD9361 delay calibration
```

**Advantages:**
- Single clock source for entire system
- No external oscillator needed on PL side
- Phase-locked to PS operation
- Configurable frequency (via PS7 configuration)

**System Clock Tree:**

```
PS FCLK_CLK0 (100 MHz)
├─→ sys_cpu_clk
│   ├─→ AXI interconnect
│   ├─→ HP2_ACLK
│   ├─→ s_axi_lite_clk
│   └─→ MMCM input
│       └─→ maia_sdr_clk
│           ├─→ clk (62.5 MHz)
│           ├─→ clk2x (125 MHz)
│           └─→ clk3x (187.5 MHz)
│
PS FCLK_CLK1 (200 MHz)
└─→ sys_200m_clk
    └─→ axi_ad9361/delay_clk
        └─→ IDELAY calibration
```

### 3. EMIO (Extended MIO)

**SPI0 via EMIO:**

```tcl
# Configure SPI0 in EMIO mode (not MIO)
ad_ip_parameter sys_ps7 CONFIG.PCW_SPI0_PERIPHERAL_ENABLE 1
ad_ip_parameter sys_ps7 CONFIG.PCW_SPI0_SPI0_IO EMIO

# Connect to top-level ports
ad_connect spi0_csn_2_o sys_ps7/SPI0_SS2_O
ad_connect spi0_csn_1_o sys_ps7/SPI0_SS1_O
ad_connect spi0_csn_0_o sys_ps7/SPI0_SS_O
ad_connect spi0_clk_o sys_ps7/SPI0_SCLK_O
ad_connect spi0_sdo_o sys_ps7/SPI0_MOSI_O
ad_connect spi0_sdi_i sys_ps7/SPI0_MISO_I
```

**Why EMIO for SPI?**
- AD9361 SPI needs specific pin locations
- MIO pins are fixed by package
- EMIO allows flexible routing through PL
- Still controlled by PS SPI controller (Linux driver)

**GPIO via EMIO:**

```tcl
ad_ip_parameter sys_ps7 CONFIG.PCW_GPIO_EMIO_GPIO_ENABLE 1
ad_ip_parameter sys_ps7 CONFIG.PCW_GPIO_EMIO_GPIO_IO 17

create_bd_port -dir I -from 16 -to 0 gpio_i
create_bd_port -dir O -from 16 -to 0 gpio_o
create_bd_port -dir O -from 16 -to 0 gpio_t  # Tristate control

ad_connect gpio_i sys_ps7/GPIO_I
ad_connect gpio_o sys_ps7/GPIO_O
ad_connect gpio_t sys_ps7/GPIO_T
```

**Usage:**
- AD9361 control signals (enable, txnrx)
- Status monitoring
- Controlled via Linux `/sys/class/gpio/`

### 4. DDR Memory Sharing

**Memory Map:**

```
ARM CPU Virtual Address Space:
┌──────────────────────────────┐ 0xFFFFFFFF
│   Peripherals, I/O           │
├──────────────────────────────┤ 0x40000000
│   Reserved                   │
├──────────────────────────────┤ 0x3FFFFFFF
│   DDR3 (512 MB)              │
│                              │
│   ┌──────────────────────┐   │ High
│   │  Linux Kernel        │   │
│   ├──────────────────────┤   │
│   │  User space          │   │
│   ├──────────────────────┤   │
│   │  DMA Buffers         │   │ ← Shared region
│   │  (CMA)               │   │
│   │  ┌────────────────┐  │   │
│   │  │  Spectrometer  │  │   │ 0x1A000000 (default)
│   │  │  Buffers       │  │   │ 0x16000000 (IIO)
│   │  ├────────────────┤  │   │
│   │  │  Recorder      │  │   │ 0x01000000 - 0x1A000000
│   │  │  Buffer        │  │   │ (400 MB max)
│   │  └────────────────┘  │   │
│   └──────────────────────┘   │
│                              │
└──────────────────────────────┘ 0x00000000 Low
```

**CMA (Contiguous Memory Allocator):**

```dts
// In device tree
reserved-memory {
    maia_spectrometer: maia-spectrometer@1a000000 {
        compatible = "shared-dma-pool";
        reg = <0x1a000000 0x00800000>;  // 8 MB
        no-map;
    };
    
    maia_recorder: maia-recorder@1000000 {
        compatible = "shared-dma-pool";
        reg = <0x01000000 0x19000000>;  // 400 MB
        no-map;
    };
};
```

**Access Pattern:**

```
FPGA DMA Write:
1. Spectrometer completes integration
2. DMA transfers to 0x1A000000 + (buffer_idx × 4KB)
3. Interrupt to CPU
4. CPU reads from physical address via mmap()

CPU DMA Read (Recorder):
1. CPU configures recorder start/stop addresses
2. Recorder streams to 0x01000000++
3. DMA completes, interrupt to CPU
4. CPU reads recorded data from physical address
```

**Zero-Copy Design:**
- FPGA writes directly to CPU-accessible memory
- No intermediate buffers
- CPU reads via `mmap()` of physical address
- Minimal latency, maximum throughput

### 5. PS-PL Bandwidth Optimization

**Bandwidth Calculation:**

```
HP1 (Spectrometer):
├─ Clock: 62.5 MHz
├─ Width: 64-bit
├─ Efficiency: ~80% (burst overhead)
└─ Bandwidth: 62.5 × 8 × 0.8 = 400 MB/s

Actual Usage:
├─ 4096-point FFT
├─ 4 bytes/bin (float mantissa+exponent)
├─ ~10 Hz update rate
└─ Required: 4096 × 4 × 10 = 164 KB/s (<<< available)

HP2 (Recorder):
├─ Clock: 100 MHz
├─ Width: 64-bit
├─ Efficiency: ~80%
└─ Bandwidth: 100 × 8 × 0.8 = 640 MB/s

Maximum Sample Rate:
├─ 16-bit I/Q = 4 bytes/sample
├─ 61.44 Msps × 4 = 245.76 MB/s
└─ Margin: 640 / 245.76 = 2.6× (sufficient)
```

**Optimization Techniques:**

1. **Burst Alignment:**
```python
# Address must be aligned to burst size
burst_len_log2 = 4  # 16 words
bytes_per_word_log2 = 3  # 8 bytes (64-bit)
addr_shift = burst_len_log2 + bytes_per_word_log2  # 7 bits

# Check alignment
if base_address != (base_address >> addr_shift) << addr_shift:
    raise ValueError('address is not aligned correctly')
```

2. **Outstanding Transactions:**
```python
# Allow 2 outstanding bursts
one_outstanding_burst = Signal()
two_outstanding_bursts = Signal()

# Prevent overwhelming the interface
self.axi.awvalid.eq(
    running & ~two_outstanding_bursts & ~addr_counter_end)
```

3. **Write Response Tracking:**
```python
# Don't overflow write response FIFO
outstanding_b = Signal(max_outstanding_b_log2 + 2, init=-1)
full_outstanding_b = ~outstanding_b[-1] & outstanding_b[-2]

enable_w = (one_outstanding_burst | two_outstanding_bursts) \
           & ~full_outstanding_b
```

### 6. Zynq Boot and Configuration Flow

**Boot Sequence:**

```
1. Boot ROM (in PS)
   ↓
2. FSBL (First Stage Boot Loader)
   ├─ Initializes PS
   ├─ Configures DDR
   ├─ Programs PL from BOOT.BIN
   └─ Loads bitstream
   ↓
3. U-Boot (Optional, typically yes)
   ├─ Loads Linux kernel
   └─ Passes device tree
   ↓
4. Linux Kernel
   ├─ Initializes drivers
   ├─ Mounts root filesystem
   └─ Starts init
   ↓
5. maia-httpd
   ├─ Loads kernel module (maia-kmod)
   ├─ Opens /dev/uio0 (interrupts)
   ├─ Maps DMA buffers
   └─ Starts web server
```

**PL Programming:**
- FPGA bitstream in BOOT.BIN
- Loaded by FSBL before Linux
- PL ready before drivers initialize
- Can be reconfigured via `/dev/xdevcfg` (not typically used)

---

## Design Patterns and Best Practices

### 1. AXI Interface Pattern

**Consistent AXI Manager Implementation:**

```python
# Pattern for all AXI managers
class MyDmaModule(Elaboratable):
    def __init__(self, base_address, axi_width=64, name=None):
        # Create AXI interface
        self.axi = axi.AxiInterface(
            axi.AxiDevice.MANAGER,
            [axi.AxiChannel(axi.AxiDirection.WRITE, 
                           axi_awidth, axi_width)],
            axi.AxiVersion.AXI3,
            name=name)
        
        # Control signals
        self.start = Signal()
        self.busy = Signal()
        
    def elaborate(self, platform):
        m = Module()
        
        # Always accept write responses
        m.d.sync += self.axi.bready.eq(1)
        
        # Set constant AXI parameters
        m.d.comb += [
            self.axi.awburst.eq(axi.AxiBurst.INCR),
            self.axi.awcache.eq(0b0011),  # Non-cacheable bufferable
            self.axi.awprot.eq(0b0000),
            self.axi.awlock.eq(0),
            self.axi.wstrb.eq(-1),  # All bytes valid
        ]
        
        return m
```

**Benefits:**
- Consistent parameter settings
- Predictable behavior
- Easy to verify
- Vivado optimization-friendly

### 2. Clock Domain Crossing Pattern

**Standard CDC Structure:**

```python
# Request-response CDC
class MyCDC(Elaboratable):
    def __init__(self, src_domain, dst_domain):
        # Signals in source domain
        self.src_req = Signal()
        self.src_ack = Signal()
        self.src_data = Signal(32)
        
        # Signals in dest domain
        self.dst_req = Signal()
        self.dst_ack = Signal()
        self.dst_data = Signal(32)
        
    def elaborate(self, platform):
        m = Module()
        
        # Pulse synchronizers for handshake
        m.submodules.req_sync = req_sync = PulseSynchronizer(
            src_domain, dst_domain)
        m.submodules.ack_sync = ack_sync = PulseSynchronizer(
            dst_domain, src_domain)
        
        # Data capture
        data_reg = Signal(32)
        m.d[src_domain] += [
            When(self.src_req, data_reg.eq(self.src_data))
        ]
        
        # Synchronized data transfer
        m.d.comb += [
            req_sync.i.eq(self.src_req),
            self.dst_req.eq(req_sync.o),
            ack_sync.i.eq(self.dst_ack),
            self.src_ack.eq(ack_sync.o),
        ]
        
        return m
```

### 3. Register Interface Pattern

**Standardized Register Access:**

```python
# Define register map
registers = Registers('my_module', {
    0x0: Register('control', [
        Field('enable', Access.RW, 1, 0),
        Field('reset', Access.Wpulse, 1, 0),
        Field('status', Access.R, 8, 0),
    ]),
    0x1: Register('data', [
        Field('value', Access.RW, 32, 0),
    ]),
})

# Connect to AXI4-Lite bridge
axi_bridge = Axi4LiteRegisterBridge(
    address_width=registers.aw,
    name='s_axi_lite')

# In elaborate()
m.d.comb += [
    registers.ren.eq(axi_bridge.ren),
    registers.address.eq(axi_bridge.address),
    registers.wdata.eq(axi_bridge.wdata),
    registers.wstrobe.eq(axi_bridge.wstrobe),
    axi_bridge.rdata.eq(registers.rdata),
    axi_bridge.rdone.eq(registers.rdone),
    axi_bridge.wdone.eq(registers.wdone),
]

# Access fields directly
m.d.sync += [
    When(registers['control']['enable'],
         # Do something
    )
]
```

**Advantages:**
- Type-safe field access
- Automatic SVD generation
- Self-documenting
- Validation at elaboration time

### 4. Memory Interface Pattern

**Consistent BRAM Usage:**

```python
from amaranth import Memory

# Create memory
mem = Memory(width=32, depth=1024, init=initial_values)
rport = mem.read_port(domain='sync', transparent=False)
wport = mem.write_port(domain='sync')

m.submodules.mem = mem

# Use with 2-cycle latency
m.d.sync += [
    rport.addr.eq(read_address),
    rport.en.eq(read_enable),
]
# Data available 2 cycles later in rport.data

# Write port
m.d.sync += [
    wport.addr.eq(write_address),
    wport.data.eq(write_data),
    wport.en.eq(write_enable),
]
```

### 5. Testing Pattern

**Consistent Test Structure:**

```python
# test_my_module.py
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles

@cocotb.test()
async def test_basic_operation(dut):
    # Setup
    clock = Clock(dut.clk, 10, units="ns")
    cocotb.start_soon(clock.start())
    
    # Reset
    dut.rst.value = 1
    await ClockCycles(dut.clk, 5)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 1)
    
    # Test
    dut.input_data.value = 0x1234
    dut.input_valid.value = 1
    await RisingEdge(dut.clk)
    dut.input_valid.value = 0
    
    # Wait for completion
    while dut.output_valid.value == 0:
        await RisingEdge(dut.clk)
    
    # Check
    assert dut.output_data.value == expected_value
```

### 6. Resource Optimization

**DSP48E1 Utilization:**

```python
# Use DSP slices for multiplications
# Amaranth can infer or use explicit Instance

# Inferred (Vivado decides)
result = Signal(48)
m.d.clk3x += result.eq(a * b)

# Explicit (full control)
m.submodules.mult = Instance(
    'DSP48E1',
    # ... explicit configuration
    p_USE_MULT='MULTIPLY',
    # Ensures DSP48E1 usage
)
```

**BRAM vs LUTRAM:**

```python
# BRAM: depth > 64 typically
mem_bram = Memory(width=32, depth=1024)

# LUTRAM: small, distributed
mem_lut = Memory(width=8, depth=16)

# Force LUTRAM (if needed)
mem_lut.attrs['ram_style'] = 'distributed'

# Force BRAM
mem_bram.attrs['ram_style'] = 'block'
```

### 7. Timing Closure

**Multi-Rate Clock Relationships:**

```python
# Common edge detection for related clocks
m.submodules.common_edge = ClkNxCommonEdge(
    'sync',   # Base clock (62.5 MHz)
    'clk3x',  # Fast clock (187.5 MHz = 3×)
    3         # Ratio
)

# Use common_edge for safe transfers
with m.If(common_edge.common):
    m.d.sync += slow_data.eq(fast_data)
```

**Pipelining:**

```python
# Add pipeline stages for long paths
pipeline_stage1 = Signal(32)
pipeline_stage2 = Signal(32)
pipeline_stage3 = Signal(32)

m.d.sync += [
    pipeline_stage1.eq(input_data),
    pipeline_stage2.eq(pipeline_stage1 + offset),
    pipeline_stage3.eq(pipeline_stage2 << 2),
    output_data.eq(pipeline_stage3),
]
# Total latency: 4 cycles
```

---

## Summary

### Key Takeaways

1. **PS-PL Integration:**
   - PS provides clocking, DDR access, peripherals
   - PL provides custom DSP processing
   - AXI is the glue: AXI4-Lite for control, AXI3 for data

2. **AXI Architecture:**
   - GP0: Register access (32-bit, 100 MHz)
   - HP1: Spectrometer DMA (64-bit, 62.5 MHz)
   - HP2: Recorder DMA (64-bit, 100 MHz)

3. **Clocking:**
   - FCLK from PS: 100 MHz and 200 MHz
   - MMCM generates: 62.5, 125, 187.5 MHz
   - Proper CDC for all domain crossings

4. **Interrupts:**
   - Fabric-to-PS via IRQ_F2P
   - PulseSynchronizer for CDC
   - UIO framework in Linux

5. **Amaranth Advantages:**
   - Clean primitive access
   - Python parameterization
   - Vivado integration
   - Maintainable codebase

6. **Zynq Features:**
   - HP ports for high bandwidth
   - EMIO for flexible I/O
   - Shared DDR (zero-copy DMA)
   - Fabric clocks (no external oscillator)

### Reference Documentation

- **Maia SDR:** https://maia-sdr.org/
- **Amaranth HDL:** https://amaranth-lang.org/
- **Xilinx Zynq-7000:** UG585 (Technical Reference Manual)
- **AXI Protocol:** ARM IHI0022E (AXI and ACE Protocol Specification)
- **This project:** https://github.com/maia-sdr/maia-sdr

---

**Document Version:** 1.0  
**Last Updated:** 2025  
**Author:** Generated from Maia SDR codebase analysis
