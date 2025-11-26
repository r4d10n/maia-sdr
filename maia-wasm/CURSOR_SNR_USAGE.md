# Cursor and SNR Meter Usage Guide

This document describes how to use the time and frequency domain cursors with SNR meter functionality in the maia-wasm waterfall display.

## Features

- **Dual Cursor Functionality**: Place two independent cursors (A and B) on the waterfall display
- **Hover Cursor**: Real-time cursor showing frequency at mouse position
- **SNR Measurement**: Calculate Signal-to-Noise Ratio between cursor A and B
- **Frequency Range**: Display frequency range and bandwidth between cursors
- **Signal Statistics**: Show mean signal power, noise power, and number of FFT bins

## Keyboard Shortcuts

### Cursor Placement

- **A** or **a**: Toggle Cursor A placement mode
  - Press once to enter placement mode
  - Click on the waterfall to place Cursor A
  - Press again to cancel placement mode

- **B** or **b**: Toggle Cursor B placement mode
  - Press once to enter placement mode
  - Click on the waterfall to place Cursor B
  - Press again to cancel placement mode

### Cursor Management

- **C** or **c**: Clear both cursors A and B

### SNR Calculation

- **S** or **s**: Calculate and display SNR
  - Requires both Cursor A and B to be placed
  - Results are displayed in the browser console
  - Shows:
    - SNR in dB
    - Mean signal power in dB
    - Mean noise power in dB
    - Frequency range (start - end)
    - Bandwidth in kHz
    - Number of FFT bins measured

## Usage Workflow

### Basic SNR Measurement

1. **Place Cursor A**:
   - Press **A** key
   - Console shows: "Cursor A placement mode on - click to place"
   - Click on the waterfall at the start of your signal of interest
   - Console shows: "Cursor A placed at X.XXXXXX MHz"

2. **Place Cursor B**:
   - Press **B** key
   - Console shows: "Cursor B placement mode on - click to place"
   - Click on the waterfall at the end of your signal of interest
   - Console shows: "Cursor B placed at X.XXXXXX MHz"

3. **Calculate SNR**:
   - Press **S** key
   - Console displays:
     ```
     SNR: XX.X dB | Signal: XX.X dB | Noise: XX.X dB | BW: X.XXX kHz | Bins: XXX
     Freq range: XXXX.XXXXXX - XXXX.XXXXXX MHz
     ```

4. **Clear Cursors** (optional):
   - Press **C** key
   - Console shows: "Cursors cleared"

### Hover Cursor

The hover cursor is always active and shows:
- A yellow vertical line at the mouse cursor position
- Automatically updates as you move the mouse over the waterfall
- Helps you identify the exact frequency before placing cursors A or B

## Visual Indicators

- **Cursor A**: Yellow vertical line (when placed)
- **Cursor B**: Yellow vertical line (when placed)
- **Hover Cursor**: Semi-transparent yellow vertical line (always visible when hovering)

All cursors are drawn from the bottom to the top of the waterfall display.

## SNR Calculation Method

### Signal Region
- The region between Cursor A and Cursor B is considered the signal region
- Mean power is calculated across all FFT bins in this region

### Noise Region
- Noise is estimated from regions outside the signal:
  - Region before Cursor A (up to 100 bins)
  - Region after Cursor B (up to 100 bins)
- A 10-bin margin is maintained between signal and noise regions

### SNR Formula
```
SNR (dB) = Signal Power (dB) - Noise Power (dB)
```

Where:
- Signal Power = 10 * log10(mean(signal_region_linear_power))
- Noise Power = 10 * log10(mean(noise_region_linear_power))

## Tips and Best Practices

1. **Cursor Placement**:
   - Place cursors to bracket your signal of interest
   - Ensure there's clear noise floor on either side for accurate SNR

2. **Zoom for Precision**:
   - Use the mousewheel to zoom in for more precise cursor placement
   - Higher zoom levels provide better frequency resolution

3. **Multiple Measurements**:
   - You can reposition cursors by pressing A or B again and clicking
   - Each new placement overwrites the previous position

4. **Console Monitoring**:
   - Open your browser's developer console (F12) to see:
     - Cursor placement confirmations
     - SNR measurement results
     - Frequency ranges and statistics

## Browser Console Output Examples

### Cursor Placement
```
Cursor A placement mode on - click to place
Cursor A placed at 2400.123456 MHz
Cursor B placement mode on - click to place
Cursor B placed at 2400.223456 MHz
```

### SNR Measurement
```
SNR: 25.3 dB | Signal: -45.2 dB | Noise: -70.5 dB | BW: 100.000 kHz | Bins: 410
Freq range: 2400.123456 - 2400.223456 MHz
```

### Error Messages
```
Cannot calculate SNR - place both cursors A and B
```

## Technical Details

### Coordinate Systems
- Normalized frequency: Range [-1, 1] representing the full sample rate
- Actual frequency: In Hz, relative to the center frequency
- Canvas coordinates: Pixel positions on the waterfall display

### Cursor Persistence
- Cursors remain visible when zooming or panning
- Cursor positions are recalculated when center frequency changes
- Hover cursor updates in real-time with mouse movement

### Performance
- Cursor rendering uses WebGL2 for efficient drawing
- SNR calculations are performed on the latest spectrum line
- Minimal performance impact on waterfall display

## Troubleshooting

### Cursors Not Visible
- Ensure you've clicked to place the cursor after pressing A or B
- Check that cursors are within the visible frequency range
- Try pressing C to clear and restart

### SNR Calculation Fails
- Verify both Cursor A and B are placed
- Ensure cursors are not at the same position
- Check that there's valid spectrum data

### Placement Mode Stuck
- Press the same key (A or B) again to cancel placement mode
- Press C to clear all cursors and reset

## Integration with UI

The cursor system is fully integrated with the waterfall interaction:
- Cursors respect zoom and pan operations
- Hover cursor provides real-time frequency feedback
- Keyboard shortcuts work globally when the page has focus

## Future Enhancements

Planned features:
- UI panel showing cursor positions and SNR without console
- Cursor labels (A, B) on the display
- Peak hold and averaging modes
- Export SNR measurements
- Cursor snapping to signal peaks
- Multiple cursor pairs
