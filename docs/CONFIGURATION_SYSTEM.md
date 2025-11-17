# Maia SDR Configuration and Register Interface Documentation

## Table of Contents
1. [Overview](#overview)
2. [FPGA Register Map](#fpga-register-map)
3. [Configuration Parameters](#configuration-parameters)
4. [Runtime Reconfiguration](#runtime-reconfiguration)
5. [Frequency Tuning](#frequency-tuning)
6. [Gain Control](#gain-control)
7. [Sample Rate Configuration](#sample-rate-configuration)
8. [Configuration Flow: UI to FPGA](#configuration-flow-ui-to-fpga)

## Overview

The Maia SDR configuration system provides a complete path from user interface controls to FPGA registers, enabling runtime reconfiguration of all receiver parameters. The system is built on several key components:

- **FPGA IP Core**: Hardware registers defined in Amaranth HDL
- **maia-pac**: Peripheral Access Crate (auto-generated from SVD)
- **maia-httpd**: RESTful API server that manages settings
- **maia-wasm**: Web UI that provides user controls
- **maia-json**: Shared JSON schemas for API communication

### Architecture Layers

```
┌─────────────────────────────────────────────────────────────┐
│                    Web Browser (UI)                          │
│              HTML Controls + WebAssembly (Rust)              │
└──────────────────────┬──────────────────────────────────────┘
                       │ HTTP REST API (JSON)
                       ↓
┌─────────────────────────────────────────────────────────────┐
│                   maia-httpd (Rust)                          │
│  • HTTP Server (Axum)                                        │
│  • API Handlers (validation, coordination)                   │
│  • IIO Device Interface (AD9361)                             │
│  • FPGA IP Core Driver (maia-pac)                           │
└──────────────────────┬──────────────────────────────────────┘
                       │
        ┌──────────────┴────────────────┐
        │                               │
        ↓                               ↓
┌──────────────────┐         ┌──────────────────────┐
│  Linux IIO       │         │   UIO (User I/O)     │
│  (AD9361 PHY)    │         │   Memory Mapping     │
└────────┬─────────┘         └──────────┬───────────┘
         │                              │
         ↓                              ↓
┌──────────────────┐         ┌──────────────────────┐
│    AD9361        │         │   FPGA Registers     │
│  RF Transceiver  │         │   (AXI4-Lite)        │
└──────────────────┘         └──────────────────────┘
```

## FPGA Register Map

The FPGA IP core uses memory-mapped registers accessible via AXI4-Lite bus. The register map is defined in `/maia-hdl/maia_hdl/maia_sdr.py` and exported to SVD format for automatic code generation.

### Base Address: 0x00000000

### Control Registers (0x00 - 0x0C)

| Address | Name       | Access | Description                |
|---------|------------|--------|----------------------------|
| 0x00    | product_id | R      | Product ID ('maia' = 0x6169616d) |
| 0x04    | version    | R      | IP core version (major.minor.bugfix.platform) |
| 0x08    | control    | RW     | SDR reset control          |
| 0x0C    | interrupts | R      | Interrupt status (spectrometer, recorder) |

#### Version Register (0x04)
```
Bits [31:24] - platform  (read-only)
Bits [23:16] - major     (read-only)
Bits [15:8]  - minor     (read-only)
Bits [7:0]   - bugfix    (read-only)
```

#### Control Register (0x08)
```
Bit [0] - sdr_reset (RW)
  0: Normal operation
  1: SDR subsystem in reset (DDC, spectrometer, recorder)
```

#### Interrupts Register (0x0C)
```
Bit [0] - spectrometer (R-sticky)
Bit [1] - recorder     (R-sticky)
```

### Recorder Registers (0x10 - 0x14)

| Address | Name                    | Access | Description               |
|---------|------------------------|--------|---------------------------|
| 0x10    | recorder_control       | RW     | Recorder control/status   |
| 0x14    | recorder_next_address  | R      | Next DMA write address    |

#### Recorder Control Register (0x10)
```
Bit [0]    - start           (W-pulse): Start recording
Bit [1]    - stop            (W-pulse): Stop recording
Bits [3:2] - mode            (RW): Recording mode
                              00 = 16-bit IQ
                              01 = 12-bit IQ
                              10 = 8-bit IQ
Bit [4]    - dropped_samples (R): Samples dropped flag
```

### Spectrometer & DDC Registers (0x20 - 0x34)

| Address | Name            | Access | Description                    |
|---------|----------------|--------|--------------------------------|
| 0x20    | spectrometer   | RW     | Spectrometer configuration     |
| 0x24    | ddc_coeff_addr | RW     | DDC coefficient write address  |
| 0x28    | ddc_coeff      | RW     | DDC coefficient write data     |
| 0x2C    | ddc_decimation | RW     | DDC decimation factors         |
| 0x30    | ddc_frequency  | RW     | DDC mixer frequency (NCO)      |
| 0x34    | ddc_control    | RW     | DDC control parameters         |

#### Spectrometer Register (0x20)
```
Bit [0]      - use_ddc_out      (RW): Input source
                                 0 = AD9361 ADC
                                 1 = DDC output
Bits [10:1]  - num_integrations (RW): Number of FFT integrations (1-1024)
Bit [11]     - abort            (W-pulse): Abort current integration
Bits [14:12] - last_buffer      (R): Last written buffer index
Bit [15]     - peak_detect      (RW): Mode
                                 0 = Average power mode
                                 1 = Peak detect mode
```

#### DDC Coefficient Registers (0x24, 0x28)
```
ddc_coeff_addr (0x24):
  Bits [9:0] - coeff_waddr (RW): Write address (0-767)

ddc_coeff (0x28):
  Bit [0]      - coeff_wren  (W-pulse): Write enable
  Bits [18:1]  - coeff_wdata (RW): 18-bit signed coefficient
```

**Coefficient Address Map:**
- 0-255: FIR1 coefficients (4-DSP stage)
- 256-511: FIR2 coefficients (2-DSP stage)
- 512-767: FIR3 coefficients (4-DSP stage)

#### DDC Decimation Register (0x2C)
```
Bits [6:0]   - decimation1 (RW): FIR1 decimation (2-127)
Bits [12:7]  - decimation2 (RW): FIR2 decimation (2-63)
Bits [19:13] - decimation3 (RW): FIR3 decimation (2-127)
```

#### DDC Frequency Register (0x30)
```
Bits [27:0] - frequency (RW): NCO phase increment
  Value = (frequency_Hz / sampling_rate) × 2^28
  Range: ±Fs/2 (with sign-extension for negative frequencies)
```

#### DDC Control Register (0x34)
```
Bits [6:0]   - operations_minus_one1 (RW): FIR1 operations - 1
Bits [12:7]  - operations_minus_one2 (RW): FIR2 operations - 1
Bits [19:13] - operations_minus_one3 (RW): FIR3 operations - 1
Bit [20]     - odd_operations1       (RW): FIR1 odd operations flag
Bit [21]     - odd_operations3       (RW): FIR3 odd operations flag
Bit [22]     - bypass2               (RW): Bypass FIR2 stage
Bit [23]     - bypass3               (RW): Bypass FIR3 stage
Bit [24]     - enable_input          (RW): Enable DDC processing
```

### Register Access via maia-pac

The registers are accessed through a type-safe Rust API auto-generated from the SVD file:

```rust
use maia_pac::MaiaSdr;

// Access FPGA registers
let ip_core = unsafe { MaiaSdr::steal() };

// Read version
let version = ip_core.version().read();
let major = version.major().bits();
let minor = version.minor().bits();

// Set DDC frequency
ip_core.ddc_frequency().modify(|_, w| unsafe {
    w.frequency().bits(nco_value)
});

// Configure spectrometer
ip_core.spectrometer().modify(|_, w| {
    w.use_ddc_out().bit(true)
     .num_integrations().bits(10)
     .peak_detect().bit(false)
});
```

## Configuration Parameters

### AD9361 Configuration Parameters

The AD9361 transceiver is configured via Linux IIO (Industrial I/O) subsystem. Parameters are accessed through sysfs attributes.

#### IIO Attributes (accessed via `/sys/bus/iio/devices/iio:deviceN/`)

| Parameter            | IIO Attribute                           | Type | Range/Values                 |
|----------------------|----------------------------------------|------|------------------------------|
| Sampling Frequency   | `in_voltage_sampling_frequency`        | u32  | 2.083 MHz - 61.44 MHz        |
| RX RF Bandwidth      | `in_voltage_rf_bandwidth`              | u32  | 200 kHz - 56 MHz             |
| TX RF Bandwidth      | `out_voltage_rf_bandwidth`             | u32  | 200 kHz - 56 MHz             |
| RX LO Frequency      | `out_altvoltage0_RX_LO_frequency`      | u64  | 70 MHz - 6 GHz               |
| TX LO Frequency      | `out_altvoltage1_TX_LO_frequency`      | u64  | 47 MHz - 6 GHz               |
| RX Gain              | `in_voltage0_hardwaregain`             | f64  | -4 to 71 dB (manual mode)    |
| RX Gain Mode         | `in_voltage0_gain_control_mode`        | enum | manual, fast_attack, slow_attack, hybrid |
| TX Gain              | `out_voltage0_hardwaregain`            | f64  | -89.75 to 0 dB               |

#### Rust IIO Interface (`maia-httpd/src/iio.rs`)

```rust
pub struct Ad9361 {
    iio_device_path: PathBuf,  // e.g., /sys/bus/iio/devices/iio:device3
}

impl Ad9361 {
    // Async getters/setters for all attributes
    pub async fn get_sampling_frequency(&self) -> Result<u32>;
    pub async fn set_sampling_frequency(&self, value: u32) -> Result<()>;
    
    pub async fn get_rx_lo_frequency(&self) -> Result<u64>;
    pub async fn set_rx_lo_frequency(&self, value: u64) -> Result<()>;
    
    pub async fn get_rx_gain(&self) -> Result<f64>;
    pub async fn set_rx_gain(&self, value: f64) -> Result<()>;
    
    pub async fn get_rx_gain_mode(&self) -> Result<Ad9361GainMode>;
    pub async fn set_rx_gain_mode(&self, value: Ad9361GainMode) -> Result<()>;
}
```

### DDC Configuration Parameters

The Digital Down Converter (DDC) is a 3-stage cascaded FIR filter with complex mixing.

#### DDC Design Parameters

| Parameter                  | Type     | Default | Description                      |
|----------------------------|----------|---------|----------------------------------|
| frequency                  | f64 (Hz) | 0.0     | Mixer frequency offset           |
| decimation                 | u32      | 1       | Total decimation factor          |
| transition_bandwidth       | f64      | 0.05    | Fraction of output BW (0-1)      |
| passband_ripple           | f64      | 0.01    | Passband ripple amplitude        |
| stopband_attenuation_db   | f64      | 60.0    | Stopband attenuation             |
| stopband_one_over_f       | bool     | true    | Use 1/f stopband weighting       |

#### FIR Filter Configuration

Each FIR stage has:
- **coefficients**: Vec<i32> (18-bit signed, scaled)
- **decimation**: u32 (decimation factor for this stage)

The DDC supports up to 3 FIR stages:
- **FIR1**: 4-DSP stage, up to 512 coefficients
- **FIR2**: 2-DSP stage, up to 256 coefficients (can be bypassed)
- **FIR3**: 4-DSP stage, up to 512 coefficients (can be bypassed)

#### Automatic Filter Design

The system uses the Parks-McClellan algorithm (via `pm-remez` crate) to design optimal FIR filters:

```rust
pub fn make_design(
    design: &maia_json::PutDDCDesign,
    input_samp_rate: f64,
) -> Result<maia_json::PutDDCConfig>
```

The design algorithm:
1. Factors the decimation into 1-3 stages (d₁ × d₂ × d₃)
2. Estimates required filter order using Ichige approximation
3. Designs filters using Parks-McClellan remez exchange
4. Quantizes to 18-bit fixed-point coefficients
5. Scales coefficients to prevent overflow

### Spectrometer Configuration Parameters

| Parameter                  | Type                    | Description                      |
|----------------------------|-------------------------|----------------------------------|
| input                      | SpectrometerInput       | AD9361 or DDC                    |
| input_sampling_frequency   | f64 (read-only)         | Calculated from ADC rate         |
| output_sampling_frequency  | f64                     | Spectrum update rate             |
| number_integrations        | u32                     | FFT integrations (1-1024)        |
| fft_size                   | u32 (read-only)         | FFT size (4096)                  |
| mode                       | SpectrometerMode        | Average or PeakDetect            |

The spectrometer computes 4096-point FFTs with configurable integration:
- **Average mode**: Accumulates average power
- **Peak detect mode**: Captures peak power in each bin

## Runtime Reconfiguration

All parameters can be changed at runtime without restarting the system. The configuration system ensures safe parameter changes with validation and rollback.

### Configuration Change Flow

```
User Action → UI Event → HTTP PATCH/PUT → Validation → 
Device Update → Verification → Response
```

### Parameter Dependencies and Coordination

The system manages complex parameter dependencies:

1. **Sampling Rate Changes**
   - Updates AD9361 via IIO
   - Recalculates DDC NCO frequency to maintain target frequency
   - Validates DDC can support new input rate
   - Updates spectrometer integration time calculations

2. **DDC Enable/Disable**
   - Validates configuration can run at current sample rate
   - Updates spectrometer input source
   - Enables/disables DDC input processing

3. **Input Source Switching**
   - Changes between AD9361 ADC and DDC output
   - Applies to both spectrometer and recorder
   - Validates DDC configuration if switching to DDC

### Configuration Rollback

If a configuration change fails mid-way, the system attempts to revert to the previous working configuration:

```rust
pub fn set_ddc_config(
    &mut self,
    config: &maia_json::PutDDCConfig,
    input_samp_rate: f64,
) -> Result<()> {
    if let Err(e) = self.try_set_ddc_config(config, input_samp_rate) {
        // Revert to previous config on failure
        if let Err(err) = self.try_set_ddc_config(&self.ddc_config, input_samp_rate) {
            tracing::error!("error reverting DDC configuration: {err}");
        }
        Err(e)
    } else {
        self.ddc_config.clone_from(config);
        Ok(())
    }
}
```

## Frequency Tuning

Maia SDR provides two methods for frequency tuning:

### 1. AD9361 LO Frequency (Coarse Tuning)

- **Range**: 70 MHz to 6 GHz
- **Control**: Via IIO interface
- **Use**: Primary frequency setting

**API Endpoint**: `PATCH /api/ad9361`
```json
{
  "rx_lo_frequency": 915000000  // 915 MHz in Hz
}
```

**Implementation**:
```rust
// maia-httpd/src/iio.rs
pub async fn set_rx_lo_frequency(&self, value: u64) -> Result<()> {
    fs::write(
        self.iio_device_path.join("out_altvoltage0_RX_LO_frequency"),
        value.to_string().as_bytes(),
    ).await
}
```

### 2. DDC Mixer Frequency (Fine Tuning)

- **Range**: ±Fs/2 (where Fs is ADC sample rate)
- **Resolution**: ~0.036 Hz at 61.44 MHz sample rate (28-bit NCO)
- **Control**: Via FPGA register
- **Use**: Fine frequency adjustment, digital offset

**API Endpoint**: `PATCH /api/ddc/config`
```json
{
  "frequency": 12500.0  // 12.5 kHz offset in Hz
}
```

**Implementation**:
```rust
// maia-httpd/src/fpga.rs
pub fn set_ddc_frequency(&mut self, frequency: f64, input_samp_rate: f64) -> Result<()> {
    if !(-0.5 * input_samp_rate..=0.5 * input_samp_rate).contains(&frequency) {
        anyhow::bail!("frequency out of range");
    }
    
    // Convert Hz to NCO phase increment
    let cycles_per_sample = frequency / input_samp_rate;
    const NCO_WIDTH: usize = 28;
    let scale = (1 << NCO_WIDTH) as f64;
    let nco_freq = (cycles_per_sample * scale).round() as i32;
    
    self.registers.ddc_frequency()
        .modify(|_, w| unsafe { w.frequency().bits(nco_freq as u32) });
    
    self.ddc_config.frequency = frequency;
    Ok(())
}
```

### Combined Frequency Tuning

The UI automatically selects the appropriate tuning method:

```rust
// maia-wasm/src/ui.rs
pub fn set_rx_frequency(&self, freq: u64) -> Result<(), JsValue> {
    let state = self.api_state.borrow();
    
    if state.spectrometer.input == SpectrometerInput::DDC {
        // Try to change DDC frequency if possible
        let samp_rate = state.ad9361.sampling_frequency as f64;
        let mut ddc_freq = freq as f64 - state.ad9361.rx_lo_frequency as f64;
        
        // Clamp to ±Fs/2
        let max_offset = samp_rate / 2.0;
        if ddc_freq.abs() <= max_offset {
            self.set_ddc_frequency(ddc_freq)?;
            return Ok(());
        }
    }
    
    // Change AD9361 LO frequency
    self.elements.ad9361_rx_lo_frequency.set(&freq);
    Ok(())
}
```

## Gain Control

Gain is controlled exclusively through the AD9361 transceiver.

### Gain Modes

#### 1. Manual Gain Control (MGC)
- User sets exact gain value
- Range: -4 to 71 dB (1 dB steps)
- No automatic adjustment

#### 2. Automatic Gain Control (AGC)
Three AGC modes available:
- **Fast Attack**: Quick response to signal level changes
- **Slow Attack**: Gradual response, better for varying signals
- **Hybrid**: Combination of fast and slow modes

### Gain Control API

**Endpoint**: `PATCH /api/ad9361`

**Set Manual Gain**:
```json
{
  "rx_gain_mode": "Manual",
  "rx_gain": 40.0
}
```

**Enable AGC**:
```json
{
  "rx_gain_mode": "FastAttack"
}
```

### Implementation Details

```rust
// maia-httpd/src/httpd/ad9361.rs
async fn ad9361_update(
    state: &AppState,
    iio: &iio::Ad9361,
    json: &PatchAd9361,
) -> Result<(), JsonError> {
    // Important: set gain mode BEFORE setting gain value
    // (AGC modes may reject gain writes)
    try_set_attributes!(
        iio,
        json,
        rx_gain_mode,  // Set mode first
        rx_gain,       // Then set value
        // ...
    );
    Ok(())
}
```

### UI Interaction

The UI automatically disables the gain slider when AGC is active:

```rust
// maia-wasm/src/ui.rs
fn update_rx_gain_disabled_status(&self, json: &maia_json::Ad9361) {
    let disabled = match json.rx_gain_mode {
        maia_json::Ad9361GainMode::Manual => false,
        _ => true,  // Disable for all AGC modes
    };
    self.elements.ad9361_rx_gain.set_disabled(disabled);
}
```

## Sample Rate Configuration

Sample rate changes require coordination between multiple components.

### Sample Rate Hierarchy

```
AD9361 Sampling Frequency
    ↓
DDC Input Frequency
    ↓ (decimation)
DDC Output Frequency
    ↓
Spectrometer Input Frequency
    ↓ (FFT)
Spectrometer Output Rate = Fs_in / (FFT_size × integrations)
```

### Changing Sample Rate

**Endpoint**: `PATCH /api/ad9361`
```json
{
  "sampling_frequency": 61440000  // 61.44 MHz
}
```

**Implementation** (`maia-httpd/src/httpd/ad9361.rs`):

```rust
async fn ad9361_update(
    state: &AppState,
    iio: &iio::Ad9361,
    json: &PatchAd9361,
) -> Result<(), JsonError> {
    if let Some(freq) = json.sampling_frequency {
        // 1. Check if DDC can support new rate
        let ddc_config = state.ip_core().lock().unwrap()
            .ddc_config_summary(0.0);
        
        if ddc_config.enabled && 
           f64::from(freq) > ddc_config.max_input_sampling_frequency {
            return Err(JsonError::client_error_alert(anyhow::anyhow!(
                "DDC maximum input frequency is {} but tried to set {}",
                ddc_config.max_input_sampling_frequency, freq
            )));
        }
        
        // 2. Update AD9361 sample rate
        iio.set_sampling_frequency(freq).await
            .map_err(JsonError::server_error)?;
        
        // 3. Recalculate DDC frequency to maintain target
        state.ip_core().lock().unwrap()
            .set_ddc_frequency(ddc_config.frequency, f64::from(freq))
            .map_err(JsonError::client_error_alert)?;
    }
    Ok(())
}
```

### Sample Rate Constraints

1. **AD9361 Limits**: 2.083 MHz to 61.44 MHz
2. **DDC Input Limit**: Depends on FIR filter complexity
   - Calculated as: `CLOCK_FREQUENCY / operations`
   - Typical max: ~61.44 MHz for simple filters
3. **FIR Operations Limit**: Must complete within clock cycles
   - `operations × input_samp_rate ≤ CLOCK_FREQUENCY`

## Configuration Flow: UI to FPGA

This section traces how a user setting flows from the UI through the entire system to the FPGA.

### Example: Changing DDC Frequency

#### Step 1: User Interaction (Web Browser)

HTML input element in waterfall UI:
```html
<input type="number" id="ddc_frequency" step="0.1">
```

#### Step 2: UI Event Handler (maia-wasm)

```rust
// maia-wasm/src/ui.rs
impl Ui {
    fn ddc_frequency_onchange(&self) -> Closure<dyn Fn() -> JsValue> {
        let ui = self.clone();
        Closure::wrap(Box::new(move || {
            // Get value from input element
            let Some(frequency) = ui.elements.ddc_frequency.get() else {
                return JsValue::from_str("invalid input");
            };
            
            // Create PATCH request
            let json = maia_json::PatchDDCConfig {
                frequency: Some(frequency),
            };
            
            // Send to server
            ui.patch_ddc_config(json);
            JsValue::from_str("ok")
        }) as Box<dyn Fn() -> JsValue>)
    }
    
    fn patch_ddc_config(&self, json: maia_json::PatchDDCConfig) {
        let request = request::patch(DDC_CONFIG_URL, &json);
        // ... handle response, update UI
    }
}
```

#### Step 3: HTTP Request

```http
PATCH /api/ddc/config HTTP/1.1
Content-Type: application/json

{
  "frequency": 12500.0
}
```

#### Step 4: API Handler (maia-httpd)

```rust
// maia-httpd/src/httpd/ddc.rs
pub async fn patch_ddc_config(
    State(state): State<AppState>,
    Json(patch): Json<PatchDDCConfig>,
) -> Result<Json<DDCConfig>, JsonError> {
    if let Some(frequency) = patch.frequency {
        // Get current sample rate
        let samp_rate = state.ad9361_samp_rate().await
            .map_err(JsonError::server_error)?;
        
        // Update DDC frequency
        state.ip_core().lock().unwrap()
            .set_ddc_frequency(frequency, samp_rate)
            .map_err(JsonError::client_error_alert)?;
    }
    
    // Return updated configuration
    ddc_config(&state).await
}
```

#### Step 5: FPGA Driver (maia-pac)

```rust
// maia-httpd/src/fpga.rs
pub fn set_ddc_frequency(
    &mut self, 
    frequency: f64, 
    input_samp_rate: f64
) -> Result<()> {
    // 1. Validate range
    if !(-0.5 * input_samp_rate..=0.5 * input_samp_rate)
        .contains(&frequency) {
        anyhow::bail!("frequency out of range");
    }
    
    // 2. Calculate NCO value
    let cycles_per_sample = frequency / input_samp_rate;
    const NCO_WIDTH: usize = 28;
    let scale = (1 << NCO_WIDTH) as f64;
    let nco_freq = (cycles_per_sample * scale).round() as i32;
    
    // 3. Write to FPGA register
    self.registers.ddc_frequency()
        .modify(|_, w| unsafe { 
            w.frequency().bits(nco_freq as u32) 
        });
    
    // 4. Update cache
    self.ddc_config.frequency = frequency;
    Ok(())
}
```

#### Step 6: Register Write (Hardware)

```rust
// Auto-generated by svd2rust in maia-pac
impl ddc_frequency::FrequencyW<'_, DdcFrequencySpec> {
    pub unsafe fn bits(self, value: u32) -> &'a mut W<REG> {
        self.w.bits &= !(0x0FFFFFFF << 0);  // Clear bits [27:0]
        self.w.bits |= (value & 0x0FFFFFFF) << 0;  // Set new value
        self.w
    }
}
```

The write goes through UIO (Userspace I/O) to memory-mapped registers:
1. Virtual address mapped to physical FPGA register space
2. Write propagates through AXI4-Lite bus
3. FPGA register updated via clock domain crossing

#### Step 7: FPGA Processing (Amaranth HDL)

```python
# maia-hdl/maia_hdl/maia_sdr.py
m.d.comb += [
    # Connect register field to DDC module
    self.ddc.frequency.eq(
        self.sdr_registers['ddc_frequency']['frequency']
    ),
]

# maia-hdl/maia_hdl/ddc.py (simplified)
class DDC(Elaboratable):
    def elaborate(self, platform):
        m = Module()
        
        # NCO (Numerically Controlled Oscillator)
        phase = Signal(28)
        m.d.sync += phase.eq(phase + self.frequency)
        
        # Complex mixer: multiply input by e^(j×phase)
        # IQ_out = IQ_in × e^(j×2π×phase/2^28)
        # ...
```

### Complete Flow Diagram

```
┌──────────────────────────────────────────────────────────────┐
│ 1. USER INPUT                                                 │
│    HTML: <input id="ddc_frequency" value="12500">            │
└────────────────────────┬─────────────────────────────────────┘
                         │ onchange event
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 2. UI HANDLER (maia-wasm/src/ui.rs)                          │
│    - Read input value                                         │
│    - Create JSON: { "frequency": 12500.0 }                   │
│    - Prepare HTTP request                                     │
└────────────────────────┬─────────────────────────────────────┘
                         │ HTTP PATCH
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 3. HTTP SERVER (maia-httpd)                                  │
│    a. Axum deserializes JSON to PatchDDCConfig               │
│    b. Validates against schema                                │
└────────────────────────┬─────────────────────────────────────┘
                         │
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 4. API HANDLER (maia-httpd/src/httpd/ddc.rs)                │
│    - Extract frequency value                                  │
│    - Get AD9361 sample rate for validation                   │
│    - Lock IP core mutex                                       │
└────────────────────────┬─────────────────────────────────────┘
                         │
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 5. FPGA DRIVER (maia-httpd/src/fpga.rs)                     │
│    - Validate: |freq| ≤ Fs/2                                 │
│    - Calculate: nco = (freq/Fs) × 2^28                       │
│    - Call maia-pac register API                               │
└────────────────────────┬─────────────────────────────────────┘
                         │
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 6. PAC (maia-pac - auto-generated)                          │
│    - Type-safe register access                                │
│    - ddc_frequency().modify(|_,w| w.frequency().bits(val))  │
│    - Volatile write to memory-mapped register                │
└────────────────────────┬─────────────────────────────────────┘
                         │ UIO memory write
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 7. UIO SUBSYSTEM (Linux kernel)                             │
│    - Translate virtual → physical address                     │
│    - Write to PCIe/AXI memory space                          │
└────────────────────────┬─────────────────────────────────────┘
                         │ AXI4-Lite transaction
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 8. FPGA AXI4-LITE BRIDGE                                     │
│    - Decode address (0x30 = ddc_frequency)                   │
│    - Generate write strobe                                    │
│    - Clock domain crossing (s_axi_lite → sync)               │
└────────────────────────┬─────────────────────────────────────┘
                         │
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 9. REGISTER BLOCK (Amaranth HDL)                            │
│    - Update register field on clock edge                      │
│    - sdr_registers['ddc_frequency']['frequency'] ← value    │
└────────────────────────┬─────────────────────────────────────┘
                         │ combinational assignment
                         ↓
┌──────────────────────────────────────────────────────────────┐
│ 10. DDC MODULE (maia-hdl/maia_hdl/ddc.py)                   │
│     - NCO phase accumulator += frequency                      │
│     - Generate sin/cos from phase                             │
│     - Complex multiply: out = in × e^(jφ)                    │
│     - Signal now shifted by 12.5 kHz                         │
└──────────────────────────────────────────────────────────────┘
```

### Configuration Update Lifecycle

1. **Validation**: Multiple layers validate parameters
   - UI: HTML5 form validation, range checks
   - API: JSON schema validation
   - Driver: Hardware capability checks

2. **Atomicity**: Complex changes are atomic
   - DDC configuration changes use try/rollback pattern
   - AD9361 changes coordinated with DDC updates

3. **Consistency**: State caches maintained
   - FPGA driver caches DDC config in RAM
   - API responses reflect actual hardware state
   - UI polls `/api` endpoint every second for updates

4. **Error Handling**: Errors propagate with context
   - Hardware errors → Rust `Result` → HTTP 500
   - Validation errors → HTTP 400 with description
   - UI shows alerts for critical errors, logs others

### Concurrent Access Protection

Multiple concurrent users/requests are handled safely:

```rust
// maia-httpd/src/app.rs
pub struct AppState {
    ad9361: Arc<Mutex<iio::Ad9361>>,     // AD9361 IIO device
    ip_core: Arc<Mutex<IpCore>>,         // FPGA registers
    // ...
}
```

- Tokio async mutexes serialize access
- Lock ordering prevents deadlocks
- Short critical sections minimize contention

---

## Summary

The Maia SDR configuration system provides:

1. **Complete Control**: All RF parameters configurable at runtime
2. **Type Safety**: Rust type system prevents invalid configurations
3. **Hardware Abstraction**: Clean separation of concerns (UI ↔ API ↔ Driver ↔ FPGA)
4. **Automatic Coordination**: Dependencies managed transparently
5. **Error Recovery**: Rollback on failure, clear error messages
6. **Performance**: Cached state, efficient register access
7. **Flexibility**: Both manual and automatic configuration modes

Key files for reference:
- FPGA register definitions: `/maia-hdl/maia_hdl/maia_sdr.py`
- Register map (SVD): `/maia-httpd/maia-pac/svd/maia-sdr.svd`
- FPGA driver: `/maia-httpd/src/fpga.rs`
- IIO driver: `/maia-httpd/src/iio.rs`
- API handlers: `/maia-httpd/src/httpd/*.rs`
- UI controls: `/maia-wasm/src/ui.rs`
- JSON schemas: `/maia-httpd/maia-json/src/lib.rs`
