# Cursor and SNR Meter Implementation Guide

This document provides technical details about the cursor and SNR meter implementation in maia-wasm.

## Architecture Overview

The cursor system consists of four main components:

1. **cursor.rs**: Core cursor state management and SNR calculation logic
2. **waterfall.rs**: WebGL rendering of cursors and integration with waterfall
3. **waterfall_interaction.rs**: User input handling and cursor placement
4. **UI integration**: Future HTML/JavaScript UI components

## Component Details

### 1. cursor.rs - State Management

#### CursorManager
Central state manager for all cursors.

```rust
pub struct CursorManager {
    cursor_a: Rc<RefCell<Option<CursorPosition>>>,
    cursor_b: Rc<RefCell<Option<CursorPosition>>>,
    hover_cursor: Rc<RefCell<Option<CursorPosition>>>,
    enabled: Rc<RefCell<bool>>,
    snr_display_enabled: Rc<RefCell<bool>>,
}
```

**Key Methods**:
- `set_cursor_a(position)`: Set cursor A position
- `set_cursor_b(position)`: Set cursor B position
- `set_hover_cursor(position)`: Set hover cursor position
- `clear_cursors()`: Remove both cursors
- `calculate_snr()`: Compute SNR between cursors
- `position_from_canvas()`: Convert canvas coordinates to cursor position

#### CursorPosition
Represents a cursor's position in multiple coordinate systems.

```rust
pub struct CursorPosition {
    pub freq_normalized: f32,    // [-1, 1] normalized units
    pub time_normalized: f32,     // [0, 1] time position
    pub frequency_hz: f64,        // Actual frequency in Hz
    pub power_db: f32,            // Power level at position
}
```

#### SnrMeasurement
Contains calculated SNR and related statistics.

```rust
pub struct SnrMeasurement {
    pub snr_db: f32,              // SNR in dB
    pub signal_power_db: f32,     // Mean signal power
    pub noise_power_db: f32,      // Mean noise power
    pub freq_start_hz: f64,       // Start frequency
    pub freq_end_hz: f64,         // End frequency
    pub bandwidth_hz: f64,        // Bandwidth
    pub num_bins: usize,          // Number of FFT bins
}
```

### 2. waterfall.rs - Rendering Integration

#### Waterfall Struct Extensions

Added fields:
```rust
pub struct Waterfall {
    // ... existing fields ...
    cursor_manager: Rc<CursorManager>,
    latest_spectrum: Vec<f32>,
}
```

**Purpose**:
- `cursor_manager`: Manages cursor state
- `latest_spectrum`: Stores latest spectrum data for SNR calculation

#### Enables Struct Extensions

Added cursor visibility controls:
```rust
struct Enables {
    // ... existing fields ...
    cursor_a: Rc<Cell<bool>>,
    cursor_b: Rc<Cell<bool>>,
    hover_cursor: Rc<Cell<bool>>,
}
```

#### Uniforms Struct Extensions

Added cursor position uniforms:
```rust
struct Uniforms {
    // ... existing fields ...
    cursor_a_freq: Rc<Uniform<f32>>,
    cursor_b_freq: Rc<Uniform<f32>>,
    hover_cursor_freq: Rc<Uniform<f32>>,
}
```

#### WebGL Rendering

##### Cursor Shader Program

**Vertex Shader**:
```glsl
#version 300 es
in vec2 aPosition;
uniform float uCenterFreq;
uniform float uZoom;
uniform float uCursorFreq;
void main() {
    gl_Position = vec4(
        uZoom * (uCursorFreq - uCenterFreq),
        aPosition.y, 0.0, 1.0);
}
```

**Fragment Shader**:
```glsl
#version 300 es
precision highp float;
out vec4 color;
void main() {
    color = vec4(1.0, 1.0, 0.0, 0.8);  // Yellow with 80% opacity
}
```

##### Cursor Geometry

Each cursor is rendered as a vertical line:
```rust
let vertices: [f32; 4] = [
    0.0, -1.0, // Bottom
    0.0, 1.0,  // Top
];
```

The cursor's horizontal position is controlled by the `uCursorFreq` uniform.

#### Public API Methods

```rust
impl Waterfall {
    // Get cursor manager reference
    pub fn get_cursor_manager(&self) -> &Rc<CursorManager>;

    // Update cursor uniforms from cursor manager state
    pub fn update_cursors(&mut self);

    // Get latest spectrum for SNR calculation
    pub fn get_latest_spectrum(&self) -> &[f32];

    // Calculate SNR between cursors
    pub fn calculate_snr(&self) -> Option<SnrMeasurement>;
}
```

### 3. waterfall_interaction.rs - User Input

#### WaterfallInteraction Extensions

Added fields:
```rust
pub struct WaterfallInteraction {
    // ... existing fields ...
    cursor_mode: Rc<Cell<CursorMode>>,
}

enum CursorMode {
    None,
    PlacingA,
    PlacingB,
}
```

#### Event Handlers

##### Keyboard Events
```rust
fn onkeydown(&self) -> Closure<dyn Fn(KeyboardEvent)>
```

Handles:
- **A/a**: Toggle Cursor A placement mode
- **B/b**: Toggle Cursor B placement mode
- **C/c**: Clear all cursors
- **S/s**: Calculate and display SNR

##### Pointer Events

Modified `onpointerdown`:
```rust
fn onpointerdown(&self) -> Closure<dyn Fn(PointerEvent)>
```
- Checks if in cursor placement mode
- Places cursor if mode is active
- Otherwise processes normal drag/zoom gestures

Modified `onpointermove`:
```rust
fn onpointermove(&self) -> Closure<dyn Fn(PointerEvent)>
```
- Updates hover cursor position continuously
- Processes normal pointer gestures

#### Helper Methods

```rust
// Update hover cursor based on mouse position
fn update_hover_cursor(&self, event: &PointerEvent);

// Place cursor A or B at clicked position
fn place_cursor(&self, event: &PointerEvent, mode: CursorMode);
```

### 4. Coordinate Transformation

The system uses three coordinate systems:

#### Canvas Coordinates
- Origin: Top-left of canvas
- Units: Pixels
- X range: [0, canvas_width]

#### Normalized Frequency
- Origin: Center frequency
- Range: [-1, 1]
- -1 = -Nyquist, +1 = +Nyquist

#### Actual Frequency
- Units: Hz
- Relative to waterfall center frequency

**Transformation Pipeline**:
```
Canvas X → Normalized Frequency → Actual Frequency
```

Implemented in `CursorManager::position_from_canvas()`:
```rust
pub fn position_from_canvas(
    x: i32,                    // Canvas pixel coordinate
    canvas_width: u32,         // Canvas width in pixels
    center_freq: f32,          // Normalized center frequency
    zoom: f32,                 // Zoom level
    center_freq_hz: f64,       // Actual center frequency
    samp_rate: f64,            // Sample rate
) -> CursorPosition
```

## SNR Calculation Algorithm

### Signal Region
1. Determine frequency range between cursors A and B
2. Convert to FFT bin indices
3. Extract spectrum data for these bins
4. Calculate mean linear power
5. Convert to dB: `10 * log10(mean_power)`

### Noise Region
1. Define regions outside signal:
   - Before signal: `[signal_start - 100, signal_start - 10]` bins
   - After signal: `[signal_end + 10, signal_end + 100]` bins
2. Extract spectrum data from noise regions
3. Calculate mean linear power
4. Convert to dB

### SNR Computation
```
SNR (dB) = Signal Power (dB) - Noise Power (dB)
```

### Edge Cases
- If cursors are too close: Returns None
- If insufficient noise samples: Uses entire spectrum except signal region
- If power is zero: Uses -100 dB floor

## Rendering Pipeline

### Initialization (Waterfall::new)
1. Create CursorManager
2. Initialize cursor uniforms
3. Create cursor shader programs
4. Create cursor VAOs (Vertex Array Objects)
5. Create cursor render objects
6. Add render objects to engine

### Per-Frame Update (Waterfall::update_cursors)
1. Check if Cursor A exists → Set uniform and enable rendering
2. Check if Cursor B exists → Set uniform and enable rendering
3. Check if hover cursor exists → Set uniform and enable rendering
4. Update uniforms with current positions

### Rendering (RenderEngine::render)
1. Bind cursor shader program
2. Set center frequency and zoom uniforms
3. For each enabled cursor:
   - Set cursor frequency uniform
   - Bind cursor VAO
   - Draw lines (2 vertices)

## Performance Considerations

### Minimal Overhead
- Cursor rendering: ~3 additional draw calls per frame
- SNR calculation: Only on demand (key press)
- Hover cursor update: ~60 Hz, very lightweight

### Memory Usage
- CursorManager: ~200 bytes
- Latest spectrum: 4096 * 4 = 16 KB
- Cursor uniforms: ~48 bytes

### Optimization Opportunities
1. **Caching**: Cache SNR results until cursors move
2. **Throttling**: Limit hover cursor update rate
3. **Batching**: Combine cursor draws into single call

## Testing

### Manual Testing Checklist
- [ ] Cursor A placement and visibility
- [ ] Cursor B placement and visibility
- [ ] Hover cursor tracking
- [ ] SNR calculation with valid cursors
- [ ] SNR calculation with missing cursors
- [ ] Clear cursors functionality
- [ ] Cursor persistence during zoom
- [ ] Cursor persistence during pan
- [ ] Multiple cursor placements (override)
- [ ] Console output formatting

### Automated Testing (Future)
- Unit tests for coordinate transformations
- Unit tests for SNR calculation algorithm
- Integration tests for cursor rendering
- Property-based tests for edge cases

## Debugging

### Console Logging
All cursor operations log to browser console:
- Cursor placement confirmations
- SNR measurements
- Mode changes
- Error conditions

### Visual Debugging
- Cursors are yellow for high visibility
- 80% opacity prevents obscuring waterfall
- Full-height lines for easy identification

### Common Issues

#### Cursors Not Rendering
- Check `enables.cursor_*` flags
- Verify uniform values are within [-1, 1]
- Confirm shader compilation succeeded

#### SNR Calculation Incorrect
- Verify latest spectrum is being updated
- Check bin index calculations
- Ensure linear power (not dB) in spectrum array

#### Click Events Not Working
- Check keyboard event listener is registered
- Verify cursor_mode state transitions
- Confirm canvas bounding rect calculation

## Future Enhancements

### Planned Features
1. **UI Panel**:
   - Real-time cursor position display
   - SNR meter with graphical indicator
   - Cursor controls (buttons for A, B, Clear)

2. **Advanced Measurements**:
   - Peak power tracking
   - Occupied bandwidth calculation
   - Channel power vs adjacent channel power

3. **Cursor Snapping**:
   - Snap to signal peaks
   - Snap to channel edges
   - Magnetic cursor behavior

4. **Multiple Cursor Pairs**:
   - Support for C, D, E cursors
   - Delta measurements between pairs
   - Color-coded cursor sets

5. **Export Functionality**:
   - CSV export of measurements
   - Screenshot with cursor annotations
   - Measurement history log

### API Extensions

Potential new methods:
```rust
// In CursorManager
pub fn calculate_occupied_bandwidth(&self, threshold_db: f32) -> Option<f64>;
pub fn find_peak_in_range(&self, spectrum: &[f32]) -> Option<CursorPosition>;
pub fn snap_to_peak(&self, cursor: CursorType, search_range_hz: f64);

// In Waterfall
pub fn export_cursor_measurements(&self) -> String;  // JSON format
pub fn get_cursor_history(&self) -> Vec<SnrMeasurement>;
```

## Code Structure

### File Organization
```
maia-wasm/src/
├── cursor.rs                    # Cursor state and SNR logic
├── waterfall.rs                 # Waterfall display with cursor rendering
├── waterfall_interaction.rs     # User input handling
├── lib.rs                       # Module registration
└── ui/
    └── active.rs               # Future: Cursor UI controls
```

### Dependencies
- `web-sys`: Browser APIs and WebGL
- `wasm-bindgen`: Rust↔JavaScript interop
- `js-sys`: JavaScript standard library

### Build Process
Standard wasm-pack build:
```bash
wasm-pack build --target web
```

## Maintenance Notes

### Breaking Changes
- Cursor API is stable, but internal implementation may change
- SNR algorithm may be refined in future versions
- Rendering pipeline may switch to instanced drawing

### Backward Compatibility
- Cursor features are additive - no existing functionality removed
- Keyboard shortcuts follow standard conventions
- Console output format is informational only

## Contributing

When modifying cursor functionality:
1. Update both this document and CURSOR_SNR_USAGE.md
2. Add console logging for user-facing operations
3. Test with various zoom levels and frequencies
4. Verify cursor visibility at extreme positions
5. Check performance with continuous hover updates

## References

- WebGL2 Specification: https://www.khronos.org/registry/webgl/specs/latest/2.0/
- SNR Measurement Standards: ITU-R SM.1681
- Rust WASM Book: https://rustwasm.github.io/docs/book/
