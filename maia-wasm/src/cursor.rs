//! Cursor state management for time and frequency domain cursors.
//!
//! This module implements dual cursor functionality (cursor A and cursor B)
//! with SNR meter and measurement capabilities.

use std::cell::RefCell;
use std::rc::Rc;

/// Cursor manager for time and frequency domain cursors.
///
/// Manages two cursors (A and B) that can be placed on the waterfall display.
/// Provides SNR calculation, frequency range, and bandwidth measurements.
pub struct CursorManager {
    cursor_a: Rc<RefCell<Option<CursorPosition>>>,
    cursor_b: Rc<RefCell<Option<CursorPosition>>>,
    hover_cursor: Rc<RefCell<Option<CursorPosition>>>,
    enabled: Rc<RefCell<bool>>,
    snr_display_enabled: Rc<RefCell<bool>>,
}

/// Position of a cursor in the waterfall.
#[derive(Debug, Clone, Copy)]
pub struct CursorPosition {
    /// Frequency position in normalized units [-1, 1]
    pub freq_normalized: f32,
    /// Time position in normalized units [0, 1]
    pub time_normalized: f32,
    /// Actual frequency in Hz
    pub frequency_hz: f64,
    /// Power level at cursor position in dB
    pub power_db: f32,
}

/// SNR measurement result between two cursors.
#[derive(Debug, Clone, Copy)]
pub struct SnrMeasurement {
    /// Signal-to-noise ratio in dB
    pub snr_db: f32,
    /// Mean signal power in dB
    pub signal_power_db: f32,
    /// Mean noise power in dB (reference region)
    pub noise_power_db: f32,
    /// Frequency range start in Hz
    pub freq_start_hz: f64,
    /// Frequency range end in Hz
    pub freq_end_hz: f64,
    /// Bandwidth in Hz
    pub bandwidth_hz: f64,
    /// Number of FFT bins in measurement
    pub num_bins: usize,
}

impl CursorManager {
    /// Creates a new cursor manager.
    pub fn new() -> CursorManager {
        CursorManager {
            cursor_a: Rc::new(RefCell::new(None)),
            cursor_b: Rc::new(RefCell::new(None)),
            hover_cursor: Rc::new(RefCell::new(None)),
            enabled: Rc::new(RefCell::new(true)),
            snr_display_enabled: Rc::new(RefCell::new(true)),
        }
    }

    /// Sets cursor A position.
    pub fn set_cursor_a(&self, position: Option<CursorPosition>) {
        *self.cursor_a.borrow_mut() = position;
    }

    /// Sets cursor B position.
    pub fn set_cursor_b(&self, position: Option<CursorPosition>) {
        *self.cursor_b.borrow_mut() = position;
    }

    /// Sets hover cursor position.
    pub fn set_hover_cursor(&self, position: Option<CursorPosition>) {
        *self.hover_cursor.borrow_mut() = position;
    }

    /// Gets cursor A position.
    pub fn get_cursor_a(&self) -> Option<CursorPosition> {
        *self.cursor_a.borrow()
    }

    /// Gets cursor B position.
    pub fn get_cursor_b(&self) -> Option<CursorPosition> {
        *self.cursor_b.borrow()
    }

    /// Gets hover cursor position.
    pub fn get_hover_cursor(&self) -> Option<CursorPosition> {
        *self.hover_cursor.borrow()
    }

    /// Clears both cursors.
    pub fn clear_cursors(&self) {
        self.set_cursor_a(None);
        self.set_cursor_b(None);
    }

    /// Returns whether cursors are enabled.
    pub fn is_enabled(&self) -> bool {
        *self.enabled.borrow()
    }

    /// Sets whether cursors are enabled.
    pub fn set_enabled(&self, enabled: bool) {
        *self.enabled.borrow_mut() = enabled;
    }

    /// Returns whether SNR display is enabled.
    pub fn is_snr_display_enabled(&self) -> bool {
        *self.snr_display_enabled.borrow()
    }

    /// Sets whether SNR display is enabled.
    pub fn set_snr_display_enabled(&self, enabled: bool) {
        *self.snr_display_enabled.borrow_mut() = enabled;
    }

    /// Creates a cursor position from canvas coordinates.
    ///
    /// # Arguments
    /// * `x` - X coordinate in pixels
    /// * `canvas_width` - Canvas width in pixels
    /// * `center_freq` - Center frequency of waterfall in normalized units [-1, 1]
    /// * `zoom` - Zoom level of waterfall
    /// * `center_freq_hz` - Center frequency in Hz
    /// * `samp_rate` - Sample rate in Hz
    pub fn position_from_canvas(
        x: i32,
        canvas_width: u32,
        center_freq: f32,
        zoom: f32,
        center_freq_hz: f64,
        samp_rate: f64,
    ) -> CursorPosition {
        // Convert from canvas pixels to normalized frequency [-1, 1]
        let units_per_px = 2.0 / (canvas_width as f32 * zoom);
        let freq_normalized = center_freq + x as f32 * units_per_px - 1.0 / zoom;

        // Convert to actual frequency in Hz
        let freq_offset = (freq_normalized * 0.5 * samp_rate as f32) as f64;
        let frequency_hz = center_freq_hz + freq_offset;

        CursorPosition {
            freq_normalized,
            time_normalized: 0.0, // Updated when spectrum data is available
            frequency_hz,
            power_db: 0.0, // Updated from spectrum data
        }
    }

    /// Calculates SNR between cursor A and B.
    ///
    /// # Arguments
    /// * `spectrum` - Spectrum data in linear power units
    /// * `samp_rate` - Sample rate in Hz
    /// * `center_freq_hz` - Center frequency in Hz
    ///
    /// Returns SNR measurement if both cursors are set and valid.
    pub fn calculate_snr(
        &self,
        spectrum: &[f32],
        samp_rate: f64,
        center_freq_hz: f64,
    ) -> Option<SnrMeasurement> {
        let cursor_a = self.get_cursor_a()?;
        let cursor_b = self.get_cursor_b()?;

        // Determine frequency range (ensure A < B)
        let (freq_start, freq_end) = if cursor_a.freq_normalized < cursor_b.freq_normalized {
            (cursor_a.freq_normalized, cursor_b.freq_normalized)
        } else {
            (cursor_b.freq_normalized, cursor_a.freq_normalized)
        };

        // Convert normalized frequencies to bin indices
        let bin_start = self.freq_to_bin(freq_start, spectrum.len());
        let bin_end = self.freq_to_bin(freq_end, spectrum.len());

        if bin_start >= bin_end || bin_end > spectrum.len() {
            return None;
        }

        // Calculate signal power in the region between cursors
        let signal_region = &spectrum[bin_start..bin_end];
        let signal_power_linear = self.mean_power(signal_region);
        let signal_power_db = 10.0 * signal_power_linear.log10();

        // For noise reference, use regions outside the signal
        // Take two regions: before bin_start and after bin_end
        let noise_power_db = self.calculate_noise_power(spectrum, bin_start, bin_end);

        let snr_db = signal_power_db - noise_power_db;

        // Calculate actual frequencies
        let freq_start_hz = center_freq_hz + (freq_start as f64 * 0.5 * samp_rate);
        let freq_end_hz = center_freq_hz + (freq_end as f64 * 0.5 * samp_rate);
        let bandwidth_hz = (freq_end_hz - freq_start_hz).abs();

        Some(SnrMeasurement {
            snr_db,
            signal_power_db,
            noise_power_db,
            freq_start_hz,
            freq_end_hz,
            bandwidth_hz,
            num_bins: bin_end - bin_start,
        })
    }

    /// Updates cursor power from spectrum data.
    pub fn update_cursor_power(&self, cursor: &mut CursorPosition, spectrum: &[f32]) {
        let bin = self.freq_to_bin(cursor.freq_normalized, spectrum.len());
        if bin < spectrum.len() {
            let power_linear = spectrum[bin];
            cursor.power_db = if power_linear > 0.0 {
                10.0 * power_linear.log10()
            } else {
                -100.0 // Very low power floor
            };
        }
    }

    fn freq_to_bin(&self, freq_normalized: f32, spectrum_len: usize) -> usize {
        // freq_normalized is in range [-1, 1]
        // bin index is in range [0, spectrum_len)
        let normalized = (freq_normalized + 1.0) * 0.5; // Convert to [0, 1]
        let bin = (normalized * spectrum_len as f32) as usize;
        bin.min(spectrum_len.saturating_sub(1))
    }

    fn mean_power(&self, data: &[f32]) -> f32 {
        if data.is_empty() {
            return 0.0;
        }
        data.iter().sum::<f32>() / data.len() as f32
    }

    fn calculate_noise_power(&self, spectrum: &[f32], signal_start: usize, signal_end: usize) -> f32 {
        // Use regions before and after the signal for noise estimation
        let noise_margin = 10; // bins

        let mut noise_samples = Vec::new();

        // Region before signal
        if signal_start > noise_margin {
            let noise_start = signal_start.saturating_sub(100).max(0);
            let noise_end = signal_start.saturating_sub(noise_margin);
            if noise_end > noise_start {
                noise_samples.extend_from_slice(&spectrum[noise_start..noise_end]);
            }
        }

        // Region after signal
        if signal_end + noise_margin < spectrum.len() {
            let noise_start = signal_end + noise_margin;
            let noise_end = (signal_end + 100).min(spectrum.len());
            if noise_end > noise_start {
                noise_samples.extend_from_slice(&spectrum[noise_start..noise_end]);
            }
        }

        if noise_samples.is_empty() {
            // Fallback: use entire spectrum except signal region
            noise_samples.extend_from_slice(&spectrum[0..signal_start]);
            noise_samples.extend_from_slice(&spectrum[signal_end..spectrum.len()]);
        }

        let noise_power_linear = self.mean_power(&noise_samples);
        if noise_power_linear > 0.0 {
            10.0 * noise_power_linear.log10()
        } else {
            -100.0
        }
    }
}

impl Default for CursorManager {
    fn default() -> Self {
        Self::new()
    }
}

impl CursorPosition {
    /// Creates a new cursor position.
    pub fn new(freq_normalized: f32, frequency_hz: f64) -> Self {
        CursorPosition {
            freq_normalized,
            time_normalized: 0.0,
            frequency_hz,
            power_db: 0.0,
        }
    }
}

impl SnrMeasurement {
    /// Formats the SNR measurement as a human-readable string.
    pub fn format(&self) -> String {
        format!(
            "SNR: {:.1} dB | Signal: {:.1} dB | Noise: {:.1} dB | BW: {:.3} kHz | Bins: {}",
            self.snr_db,
            self.signal_power_db,
            self.noise_power_db,
            self.bandwidth_hz * 1e-3,
            self.num_bins
        )
    }

    /// Formats frequency range as a human-readable string.
    pub fn format_freq_range(&self) -> String {
        format!(
            "{:.6} - {:.6} MHz",
            self.freq_start_hz * 1e-6,
            self.freq_end_hz * 1e-6
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // ==================== Cursor Position Tests ====================

    #[test]
    fn test_cursor_position_creation() {
        let cursor = CursorPosition::new(0.5, 2.4e9);
        assert_eq!(cursor.freq_normalized, 0.5);
        assert_eq!(cursor.frequency_hz, 2.4e9);
        assert_eq!(cursor.time_normalized, 0.0);
        assert_eq!(cursor.power_db, 0.0);
    }

    #[test]
    fn test_cursor_position_from_canvas() {
        let cursor = CursorManager::position_from_canvas(
            512,      // x pixel
            1024,     // canvas_width
            0.0,      // center_freq normalized
            1.0,      // zoom
            2.4e9,    // center_freq_hz
            30.72e6,  // samp_rate
        );

        // Center pixel should be at center frequency
        assert!((cursor.frequency_hz - 2.4e9).abs() < 1e6);
        assert_eq!(cursor.power_db, 0.0);
    }

    #[test]
    fn test_cursor_position_left_edge() {
        let cursor = CursorManager::position_from_canvas(
            0,        // x pixel (left edge)
            1024,     // canvas_width
            0.0,      // center_freq normalized
            1.0,      // zoom
            2.4e9,    // center_freq_hz
            30.72e6,  // samp_rate
        );

        // Left edge should be at lower frequency
        assert!(cursor.frequency_hz < 2.4e9);
    }

    #[test]
    fn test_cursor_position_right_edge() {
        let cursor = CursorManager::position_from_canvas(
            1023,     // x pixel (right edge)
            1024,     // canvas_width
            0.0,      // center_freq normalized
            1.0,      // zoom
            2.4e9,    // center_freq_hz
            30.72e6,  // samp_rate
        );

        // Right edge should be at higher frequency
        assert!(cursor.frequency_hz > 2.4e9);
    }

    #[test]
    fn test_cursor_position_zoom_effect() {
        let cursor1 = CursorManager::position_from_canvas(
            256,      // x pixel
            1024,     // canvas_width
            0.0,      // center_freq normalized
            1.0,      // zoom (no zoom)
            2.4e9,    // center_freq_hz
            30.72e6,  // samp_rate
        );

        let cursor2 = CursorManager::position_from_canvas(
            256,      // x pixel
            1024,     // canvas_width
            0.0,      // center_freq normalized
            2.0,      // zoom (2x zoom)
            2.4e9,    // center_freq_hz
            30.72e6,  // samp_rate
        );

        // Same pixel position with different zoom should have different frequencies
        assert_ne!(cursor1.frequency_hz, cursor2.frequency_hz);
    }

    // ==================== Cursor Manager Tests ====================

    #[test]
    fn test_cursor_manager_creation() {
        let manager = CursorManager::new();
        assert!(manager.is_enabled());
        assert!(manager.is_snr_display_enabled());
        assert!(manager.get_cursor_a().is_none());
        assert!(manager.get_cursor_b().is_none());
        assert!(manager.get_hover_cursor().is_none());
    }

    #[test]
    fn test_set_and_get_cursor_a() {
        let manager = CursorManager::new();
        let cursor = CursorPosition::new(0.5, 2.4e9);
        manager.set_cursor_a(Some(cursor));

        let retrieved = manager.get_cursor_a();
        assert!(retrieved.is_some());
        assert_eq!(retrieved.unwrap().frequency_hz, 2.4e9);
    }

    #[test]
    fn test_set_and_get_cursor_b() {
        let manager = CursorManager::new();
        let cursor = CursorPosition::new(-0.5, 2.3e9);
        manager.set_cursor_b(Some(cursor));

        let retrieved = manager.get_cursor_b();
        assert!(retrieved.is_some());
        assert_eq!(retrieved.unwrap().frequency_hz, 2.3e9);
    }

    #[test]
    fn test_set_and_get_hover_cursor() {
        let manager = CursorManager::new();
        let cursor = CursorPosition::new(0.0, 2.4e9);
        manager.set_hover_cursor(Some(cursor));

        let retrieved = manager.get_hover_cursor();
        assert!(retrieved.is_some());
        assert_eq!(retrieved.unwrap().frequency_hz, 2.4e9);
    }

    #[test]
    fn test_clear_cursors() {
        let manager = CursorManager::new();
        manager.set_cursor_a(Some(CursorPosition::new(0.5, 2.4e9)));
        manager.set_cursor_b(Some(CursorPosition::new(-0.5, 2.3e9)));

        assert!(manager.get_cursor_a().is_some());
        assert!(manager.get_cursor_b().is_some());

        manager.clear_cursors();

        assert!(manager.get_cursor_a().is_none());
        assert!(manager.get_cursor_b().is_none());
    }

    #[test]
    fn test_enable_disable_cursors() {
        let manager = CursorManager::new();
        assert!(manager.is_enabled());

        manager.set_enabled(false);
        assert!(!manager.is_enabled());

        manager.set_enabled(true);
        assert!(manager.is_enabled());
    }

    #[test]
    fn test_enable_disable_snr_display() {
        let manager = CursorManager::new();
        assert!(manager.is_snr_display_enabled());

        manager.set_snr_display_enabled(false);
        assert!(!manager.is_snr_display_enabled());

        manager.set_snr_display_enabled(true);
        assert!(manager.is_snr_display_enabled());
    }

    // ==================== Frequency to Bin Conversion Tests ====================

    #[test]
    fn test_freq_to_bin_center() {
        let manager = CursorManager::new();
        let spectrum_len = 1024;

        // Center frequency (0.0 normalized) should map to center bin
        let bin = manager.freq_to_bin(0.0, spectrum_len);
        assert_eq!(bin, 512);
    }

    #[test]
    fn test_freq_to_bin_left_edge() {
        let manager = CursorManager::new();
        let spectrum_len = 1024;

        // Left edge (-1.0 normalized) should map to bin 0
        let bin = manager.freq_to_bin(-1.0, spectrum_len);
        assert_eq!(bin, 0);
    }

    #[test]
    fn test_freq_to_bin_right_edge() {
        let manager = CursorManager::new();
        let spectrum_len = 1024;

        // Right edge (1.0 normalized) should map to last bin
        let bin = manager.freq_to_bin(1.0, spectrum_len);
        assert_eq!(bin, 1023);
    }

    #[test]
    fn test_freq_to_bin_clamping() {
        let manager = CursorManager::new();
        let spectrum_len = 1024;

        // Out of range frequencies should be clamped
        let bin = manager.freq_to_bin(2.0, spectrum_len);
        assert!(bin < spectrum_len);
    }

    // ==================== Power Calculation Tests ====================

    #[test]
    fn test_mean_power_empty() {
        let manager = CursorManager::new();
        let data: Vec<f32> = vec![];
        let mean = manager.mean_power(&data);
        assert_eq!(mean, 0.0);
    }

    #[test]
    fn test_mean_power_single_value() {
        let manager = CursorManager::new();
        let data = vec![1.0];
        let mean = manager.mean_power(&data);
        assert_eq!(mean, 1.0);
    }

    #[test]
    fn test_mean_power_multiple_values() {
        let manager = CursorManager::new();
        let data = vec![1.0, 2.0, 3.0, 4.0];
        let mean = manager.mean_power(&data);
        assert_eq!(mean, 2.5);
    }

    #[test]
    fn test_mean_power_float_precision() {
        let manager = CursorManager::new();
        let data = vec![0.5, 1.5, 2.5];
        let mean = manager.mean_power(&data);
        assert!((mean - 1.5).abs() < 0.0001);
    }

    // ==================== SNR Calculation Tests ====================

    #[test]
    fn test_calculate_snr_both_cursors_required() {
        let manager = CursorManager::new();
        let spectrum = vec![1.0; 1024];

        // Without both cursors set, should return None
        let snr = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);
        assert!(snr.is_none());
    }

    #[test]
    fn test_calculate_snr_with_both_cursors() {
        let manager = CursorManager::new();

        // Create spectrum with a signal peak
        let mut spectrum = vec![0.1; 1024];
        spectrum[400..600].fill(1.0); // Signal region

        let cursor_a = CursorPosition::new(-0.2, 2.3e9);
        let cursor_b = CursorPosition::new(0.2, 2.5e9);

        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));

        let snr = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);
        assert!(snr.is_some());

        let measurement = snr.unwrap();
        assert!(measurement.snr_db > 0.0);
        assert!(measurement.num_bins > 0);
    }

    #[test]
    fn test_calculate_snr_cursor_order_independent() {
        let manager = CursorManager::new();
        let mut spectrum = vec![0.1; 1024];
        spectrum[400..600].fill(1.0);

        // Test with cursor A < cursor B
        let cursor_a = CursorPosition::new(-0.2, 2.3e9);
        let cursor_b = CursorPosition::new(0.2, 2.5e9);
        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));
        let snr1 = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);

        // Clear and test with cursor A > cursor B
        manager.clear_cursors();
        let cursor_a = CursorPosition::new(0.2, 2.5e9);
        let cursor_b = CursorPosition::new(-0.2, 2.3e9);
        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));
        let snr2 = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);

        assert!(snr1.is_some());
        assert!(snr2.is_some());
        assert!((snr1.unwrap().snr_db - snr2.unwrap().snr_db).abs() < 0.1);
    }

    #[test]
    fn test_snr_with_uniform_noise() {
        let manager = CursorManager::new();
        let spectrum = vec![1.0; 1024]; // Uniform spectrum

        let cursor_a = CursorPosition::new(-0.1, 2.35e9);
        let cursor_b = CursorPosition::new(0.1, 2.45e9);

        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));

        let snr = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);
        assert!(snr.is_some());

        let measurement = snr.unwrap();
        // With uniform spectrum, SNR should be close to 0 dB
        assert!(measurement.snr_db.abs() < 5.0);
    }

    #[test]
    fn test_snr_with_strong_signal() {
        let manager = CursorManager::new();

        let mut spectrum = vec![0.01; 1024]; // Low noise floor
        spectrum[450..550].fill(10.0); // Strong signal

        let cursor_a = CursorPosition::new(-0.1, 2.35e9);
        let cursor_b = CursorPosition::new(0.1, 2.45e9);

        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));

        let snr = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);
        assert!(snr.is_some());

        let measurement = snr.unwrap();
        // SNR should be significantly positive
        assert!(measurement.snr_db > 10.0);
    }

    // ==================== SNR Measurement Formatting Tests ====================

    #[test]
    fn test_snr_measurement_format() {
        let measurement = SnrMeasurement {
            snr_db: 20.5,
            signal_power_db: 10.0,
            noise_power_db: -10.5,
            freq_start_hz: 2.3e9,
            freq_end_hz: 2.5e9,
            bandwidth_hz: 200e6,
            num_bins: 100,
        };

        let formatted = measurement.format();
        assert!(formatted.contains("20.5"));
        assert!(formatted.contains("dB"));
    }

    #[test]
    fn test_snr_measurement_freq_range_format() {
        let measurement = SnrMeasurement {
            snr_db: 20.5,
            signal_power_db: 10.0,
            noise_power_db: -10.5,
            freq_start_hz: 2300e6,
            freq_end_hz: 2500e6,
            bandwidth_hz: 200e6,
            num_bins: 100,
        };

        let formatted = measurement.format_freq_range();
        assert!(formatted.contains("MHz"));
        assert!(formatted.contains("-"));
    }

    // ==================== Cursor Power Update Tests ====================

    #[test]
    fn test_update_cursor_power() {
        let manager = CursorManager::new();
        let spectrum = vec![0.1; 1024];
        let mut cursor = CursorPosition::new(0.0, 2.4e9);

        manager.update_cursor_power(&mut cursor, &spectrum);
        assert!(cursor.power_db < 0.0); // Should be negative dB for 0.1 linear
    }

    #[test]
    fn test_update_cursor_power_strong_signal() {
        let manager = CursorManager::new();
        let mut spectrum = vec![0.1; 1024];
        spectrum[512] = 10.0; // Strong signal at center

        let mut cursor = CursorPosition::new(0.0, 2.4e9);
        manager.update_cursor_power(&mut cursor, &spectrum);

        assert!(cursor.power_db > 0.0); // Should be positive dB for 10.0 linear
    }

    #[test]
    fn test_update_cursor_power_zero_floor() {
        let manager = CursorManager::new();
        let spectrum = vec![0.0; 1024]; // Zero spectrum

        let mut cursor = CursorPosition::new(0.0, 2.4e9);
        manager.update_cursor_power(&mut cursor, &spectrum);

        assert_eq!(cursor.power_db, -100.0); // Should use floor value
    }

    // ==================== Edge Cases and Bounds Tests ====================

    #[test]
    fn test_cursor_position_normalized_range() {
        let cursor1 = CursorPosition::new(-1.0, 2.0e9);
        let cursor2 = CursorPosition::new(0.0, 2.4e9);
        let cursor3 = CursorPosition::new(1.0, 2.8e9);

        assert_eq!(cursor1.freq_normalized, -1.0);
        assert_eq!(cursor2.freq_normalized, 0.0);
        assert_eq!(cursor3.freq_normalized, 1.0);
    }

    #[test]
    fn test_large_spectrum_size() {
        let manager = CursorManager::new();
        let spectrum = vec![1.0; 8192]; // Large spectrum

        let cursor_a = CursorPosition::new(-0.1, 2.35e9);
        let cursor_b = CursorPosition::new(0.1, 2.45e9);

        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));

        let snr = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);
        assert!(snr.is_some());
    }

    #[test]
    fn test_small_spectrum_size() {
        let manager = CursorManager::new();
        let spectrum = vec![1.0; 64]; // Small spectrum

        let cursor_a = CursorPosition::new(-0.1, 2.35e9);
        let cursor_b = CursorPosition::new(0.1, 2.45e9);

        manager.set_cursor_a(Some(cursor_a));
        manager.set_cursor_b(Some(cursor_b));

        let snr = manager.calculate_snr(&spectrum, 30.72e6, 2.4e9);
        assert!(snr.is_some());
    }

    #[test]
    fn test_cursor_manager_default() {
        let manager1 = CursorManager::new();
        let manager2 = CursorManager::default();

        assert_eq!(manager1.is_enabled(), manager2.is_enabled());
        assert_eq!(
            manager1.is_snr_display_enabled(),
            manager2.is_snr_display_enabled()
        );
    }
}
