//! SNR Meter with independent measurement bar and peak tracking.
//!
//! This module provides real-time SNR measurement using an independent
//! measurement bar (decoupled from DDC settings), with manual noise floor
//! setting and peak tracking.

use std::cell::{Cell, RefCell};
use std::rc::Rc;
use wasm_bindgen::prelude::*;
use wasm_bindgen::JsCast;
use web_sys::{Document, HtmlElement};

/// Default bar half-width in normalized units
/// With 61.44 MHz sample rate, this gives ~1.536 MHz bandwidth
/// Calculation: 1.536 MHz / (61.44 MHz * 0.5) = 0.05 full width, 0.025 half-width
const DEFAULT_BAR_HALF_WIDTH: f32 = 0.025;

/// SNR measurement result.
#[derive(Debug, Clone, Copy, Default)]
pub struct SnrMeasurement {
    /// Signal-to-noise ratio in dB
    pub snr_db: f32,
    /// Mean signal power in dB
    pub signal_power_db: f32,
    /// Mean noise power in dB
    pub noise_power_db: f32,
    /// Bandwidth in Hz
    pub bandwidth_hz: f64,
    /// Number of FFT bins in signal region
    pub num_bins: usize,
    /// Center frequency of measurement in Hz
    pub center_freq_hz: f64,
}

/// Peak tracking state.
#[derive(Debug, Clone, Copy, Default)]
pub struct PeakTracking {
    /// Peak SNR value observed
    pub peak_snr_db: f32,
    /// Peak signal power observed
    pub peak_signal_db: f32,
    /// Whether peak tracking is active
    pub enabled: bool,
}

/// Independent SNR measurement bar state.
#[derive(Debug, Clone, Copy)]
pub struct SnrBar {
    /// Center frequency in normalized units [-1, 1]
    pub center_freq: f32,
    /// Half-width in normalized units
    pub half_width: f32,
    /// Whether the bar is visible/active
    pub visible: bool,
}

impl Default for SnrBar {
    fn default() -> Self {
        SnrBar {
            center_freq: 0.0,
            half_width: DEFAULT_BAR_HALF_WIDTH,
            visible: true,
        }
    }
}

impl SnrBar {
    /// Returns the left edge frequency (normalized)
    pub fn left_edge(&self) -> f32 {
        self.center_freq - self.half_width
    }

    /// Returns the right edge frequency (normalized)
    pub fn right_edge(&self) -> f32 {
        self.center_freq + self.half_width
    }

    /// Returns the full width (normalized)
    pub fn width(&self) -> f32 {
        self.half_width * 2.0
    }

    /// Sets the width from a full width value
    pub fn set_width(&mut self, width: f32) {
        self.half_width = (width / 2.0).max(0.001);
    }

    /// Sets the left edge, keeping right edge fixed
    pub fn set_left_edge(&mut self, left: f32) {
        let right = self.right_edge();
        if left < right {
            self.half_width = (right - left) / 2.0;
            self.center_freq = left + self.half_width;
        }
    }

    /// Sets the right edge, keeping left edge fixed
    pub fn set_right_edge(&mut self, right: f32) {
        let left = self.left_edge();
        if right > left {
            self.half_width = (right - left) / 2.0;
            self.center_freq = left + self.half_width;
        }
    }

    /// Resets to default width while keeping center
    pub fn reset_width(&mut self) {
        self.half_width = DEFAULT_BAR_HALF_WIDTH;
    }
}

/// SNR Meter with independent measurement bar.
pub struct SnrMeter {
    /// Independent measurement bar state
    bar: Rc<RefCell<SnrBar>>,
    /// Current measurement
    current: Rc<RefCell<Option<SnrMeasurement>>>,
    /// Peak tracking state
    peaks: Rc<RefCell<PeakTracking>>,
    /// Noise floor cursor Y position in normalized units [-1, 1]
    noise_floor_cursor_y: Rc<RefCell<Option<f32>>>,
    /// Whether the meter is enabled
    enabled: Rc<RefCell<bool>>,
    /// Sample rate (cached for calculations)
    samp_rate: Rc<Cell<f64>>,
    /// Spectrum length (cached for bin calculations)
    spectrum_len: Rc<Cell<usize>>,
    /// HTML overlay element references
    overlay: Rc<RefCell<Option<SnrOverlay>>>,
}

/// HTML overlay elements for displaying SNR measurements.
pub struct SnrOverlay {
    container: HtmlElement,
    snr_value: HtmlElement,
    signal_value: HtmlElement,
    noise_value: HtmlElement,
    bandwidth_value: HtmlElement,
    bins_value: HtmlElement,
    peak_snr_value: HtmlElement,
    peak_signal_value: HtmlElement,
    hover_freq_value: HtmlElement,
    hover_level_value: HtmlElement,
}

impl SnrMeter {
    /// Creates a new SNR meter.
    pub fn new() -> Self {
        SnrMeter {
            bar: Rc::new(RefCell::new(SnrBar::default())),
            current: Rc::new(RefCell::new(None)),
            peaks: Rc::new(RefCell::new(PeakTracking {
                peak_snr_db: f32::NEG_INFINITY,
                peak_signal_db: f32::NEG_INFINITY,
                enabled: true,
            })),
            noise_floor_cursor_y: Rc::new(RefCell::new(None)),
            enabled: Rc::new(RefCell::new(true)),
            samp_rate: Rc::new(Cell::new(61.44e6)), // Default sample rate
            spectrum_len: Rc::new(Cell::new(4096)),
            overlay: Rc::new(RefCell::new(None)),
        }
    }

    /// Initializes the HTML overlay elements.
    pub fn init_overlay(&self, document: &Document) -> Result<(), JsValue> {
        let container = document
            .create_element("div")?
            .dyn_into::<HtmlElement>()?;
        container.set_id("snr_meter_overlay");
        container.set_class_name("snr-meter-overlay");

        // Create inner HTML with cursor info, SNR measurements, and editable fields
        container.set_inner_html(
            r#"
            <div class="snr-meter-title">SNR Meter</div>
            <div class="snr-meter-row hover">
                <span class="snr-label">Freq:</span>
                <span id="hover_freq_value" class="snr-value">--</span>
                <span class="snr-unit">MHz</span>
            </div>
            <div class="snr-meter-row hover">
                <span class="snr-label">Level:</span>
                <span id="hover_level_value" class="snr-value">--</span>
                <span class="snr-unit">dB</span>
            </div>
            <div class="snr-meter-separator"></div>
            <div class="snr-meter-row snr-highlight">
                <span class="snr-label">SNR:</span>
                <span id="snr_value" class="snr-value">--</span>
                <span class="snr-unit">dB</span>
            </div>
            <div class="snr-meter-row">
                <span class="snr-label">Signal:</span>
                <span id="signal_value" class="snr-value">--</span>
                <span class="snr-unit">dB</span>
            </div>
            <div class="snr-meter-row">
                <span class="snr-label">Noise:</span>
                <span id="noise_value" class="snr-value">--</span>
                <span class="snr-unit">dB</span>
            </div>
            <div class="snr-meter-row">
                <span class="snr-label">BW:</span>
                <span id="bandwidth_value" class="snr-value">--</span>
                <span class="snr-unit">kHz</span>
            </div>
            <div class="snr-meter-row">
                <span class="snr-label">Bins:</span>
                <span id="bins_value" class="snr-value">--</span>
                <span class="snr-unit"></span>
            </div>
            <div class="snr-meter-separator"></div>
            <div class="snr-meter-row peak">
                <span class="snr-label">Peak SNR:</span>
                <span id="peak_snr_value" class="snr-value">--</span>
                <span class="snr-unit">dB</span>
            </div>
            <div class="snr-meter-row peak">
                <span class="snr-label">Peak Sig:</span>
                <span id="peak_signal_value" class="snr-value">--</span>
                <span class="snr-unit">dB</span>
            </div>
            <button id="snr_reset_btn" class="snr-reset-btn">Reset Peaks</button>
            <div class="snr-meter-hint">N: noise floor | M: toggle | R: reset</div>
            "#,
        );

        document
            .body()
            .ok_or("No body element")?
            .append_child(&container)?;

        let snr_value = document
            .get_element_by_id("snr_value")
            .ok_or("snr_value not found")?
            .dyn_into::<HtmlElement>()?;
        let signal_value = document
            .get_element_by_id("signal_value")
            .ok_or("signal_value not found")?
            .dyn_into::<HtmlElement>()?;
        let noise_value = document
            .get_element_by_id("noise_value")
            .ok_or("noise_value not found")?
            .dyn_into::<HtmlElement>()?;
        let bandwidth_value = document
            .get_element_by_id("bandwidth_value")
            .ok_or("bandwidth_value not found")?
            .dyn_into::<HtmlElement>()?;
        let bins_value = document
            .get_element_by_id("bins_value")
            .ok_or("bins_value not found")?
            .dyn_into::<HtmlElement>()?;
        let peak_snr_value = document
            .get_element_by_id("peak_snr_value")
            .ok_or("peak_snr_value not found")?
            .dyn_into::<HtmlElement>()?;
        let peak_signal_value = document
            .get_element_by_id("peak_signal_value")
            .ok_or("peak_signal_value not found")?
            .dyn_into::<HtmlElement>()?;
        let hover_freq_value = document
            .get_element_by_id("hover_freq_value")
            .ok_or("hover_freq_value not found")?
            .dyn_into::<HtmlElement>()?;
        let hover_level_value = document
            .get_element_by_id("hover_level_value")
            .ok_or("hover_level_value not found")?
            .dyn_into::<HtmlElement>()?;

        *self.overlay.borrow_mut() = Some(SnrOverlay {
            container,
            snr_value,
            signal_value,
            noise_value,
            bandwidth_value,
            bins_value,
            peak_snr_value,
            peak_signal_value,
            hover_freq_value,
            hover_level_value,
        });

        self.setup_callbacks(document)?;
        Ok(())
    }

    /// Sets up button callbacks.
    fn setup_callbacks(&self, document: &Document) -> Result<(), JsValue> {
        // Reset button - resets peaks only (bar width tied to DDC)
        if let Some(reset_btn) = document.get_element_by_id("snr_reset_btn") {
            let peaks = Rc::clone(&self.peaks);
            let overlay = Rc::clone(&self.overlay);
            let closure = Closure::wrap(Box::new(move || {
                // Reset peaks
                {
                    let mut p = peaks.borrow_mut();
                    p.peak_snr_db = f32::NEG_INFINITY;
                    p.peak_signal_db = f32::NEG_INFINITY;
                }
                // Update display
                if let Some(ref o) = *overlay.borrow() {
                    let _ = o.peak_snr_value.set_inner_html("--");
                    let _ = o.peak_signal_value.set_inner_html("--");
                }
            }) as Box<dyn Fn()>);
            reset_btn
                .dyn_ref::<HtmlElement>()
                .unwrap()
                .set_onclick(Some(closure.as_ref().unchecked_ref()));
            closure.forget();
        }

        Ok(())
    }

    /// Returns a reference to the measurement bar.
    pub fn get_bar(&self) -> Rc<RefCell<SnrBar>> {
        Rc::clone(&self.bar)
    }

    /// Gets the bar state (for rendering).
    pub fn get_bar_state(&self) -> SnrBar {
        *self.bar.borrow()
    }

    /// Sets the bar center position.
    pub fn set_bar_center(&self, freq_normalized: f32) {
        self.bar.borrow_mut().center_freq = freq_normalized.clamp(-1.0, 1.0);
    }

    /// Sets the bar left edge (for resize).
    pub fn set_bar_left_edge(&self, freq_normalized: f32) {
        self.bar.borrow_mut().set_left_edge(freq_normalized);
    }

    /// Sets the bar right edge (for resize).
    pub fn set_bar_right_edge(&self, freq_normalized: f32) {
        self.bar.borrow_mut().set_right_edge(freq_normalized);
    }

    /// Checks if a frequency is near the left edge (for cursor change).
    pub fn is_near_left_edge(&self, freq_normalized: f32, threshold: f32) -> bool {
        let bar = self.bar.borrow();
        (freq_normalized - bar.left_edge()).abs() <= threshold
    }

    /// Checks if a frequency is near the right edge (for cursor change).
    pub fn is_near_right_edge(&self, freq_normalized: f32, threshold: f32) -> bool {
        let bar = self.bar.borrow();
        (freq_normalized - bar.right_edge()).abs() <= threshold
    }

    /// Checks if a frequency is inside the bar.
    pub fn is_inside_bar(&self, freq_normalized: f32) -> bool {
        let bar = self.bar.borrow();
        freq_normalized >= bar.left_edge() && freq_normalized <= bar.right_edge()
    }

    /// Updates the SNR measurement using the DDC bar position with fixed measurement bandwidth.
    ///
    /// The measurement uses the DDC bar's center position but with a fixed bandwidth
    /// (1.536 MHz default) independent of DDC decimation settings.
    pub fn update_from_ddc(
        &self,
        spectrum: &[f32],
        ddc_freq_normalized: f32,
        _ddc_width_normalized: f32, // Ignored - we use fixed bandwidth
        samp_rate: f64,
        center_freq_hz: f64,
        waterfall_min: f32,
        waterfall_max: f32,
    ) {
        if !*self.enabled.borrow() {
            return;
        }

        // Cache values
        self.samp_rate.set(samp_rate);
        self.spectrum_len.set(spectrum.len());

        // Use DDC bar position but with FIXED bandwidth (independent of decimation)
        // half_width = 0.025 normalized corresponds to ~1.536 MHz at 61.44 MHz sample rate
        let half_width = DEFAULT_BAR_HALF_WIDTH;
        let left_edge = ddc_freq_normalized - half_width;
        let right_edge = ddc_freq_normalized + half_width;

        let bin_start = self.freq_to_bin(left_edge, spectrum.len());
        let bin_end = self.freq_to_bin(right_edge, spectrum.len());

        if bin_start >= bin_end || bin_end > spectrum.len() {
            return;
        }

        // Calculate signal power
        let signal_region = &spectrum[bin_start..bin_end];
        let signal_power_linear = self.mean_power(signal_region);
        let signal_power_db = if signal_power_linear > 0.0 {
            10.0 * signal_power_linear.log10()
        } else {
            -100.0
        };

        // Calculate noise power
        let noise_power_db = if let Some(cursor_y) = *self.noise_floor_cursor_y.borrow() {
            // Manual noise floor from cursor Y position
            let normalized = (cursor_y + 1.0) * 0.5;
            waterfall_min + normalized * (waterfall_max - waterfall_min)
        } else {
            // Auto noise floor from adjacent spectrum
            self.calculate_auto_noise_power(spectrum, bin_start, bin_end)
        };

        let snr_db = signal_power_db - noise_power_db;
        let bandwidth_hz = (half_width * 2.0) as f64 * 0.5 * samp_rate;
        let bar_center_hz = center_freq_hz + (ddc_freq_normalized as f64 * 0.5 * samp_rate);

        let measurement = SnrMeasurement {
            snr_db,
            signal_power_db,
            noise_power_db,
            bandwidth_hz,
            num_bins: bin_end - bin_start,
            center_freq_hz: bar_center_hz,
        };

        *self.current.borrow_mut() = Some(measurement);

        // Update peaks
        {
            let mut peaks = self.peaks.borrow_mut();
            if peaks.enabled {
                if snr_db > peaks.peak_snr_db && snr_db.is_finite() {
                    peaks.peak_snr_db = snr_db;
                }
                if signal_power_db > peaks.peak_signal_db && signal_power_db.is_finite() {
                    peaks.peak_signal_db = signal_power_db;
                }
            }
        }

        self.update_overlay_display();
    }

    /// Sets the noise floor cursor Y position.
    pub fn set_noise_floor_cursor(&self, y_normalized: Option<f32>) {
        *self.noise_floor_cursor_y.borrow_mut() = y_normalized;
    }

    /// Gets the noise floor cursor Y position.
    pub fn get_noise_floor_cursor(&self) -> Option<f32> {
        *self.noise_floor_cursor_y.borrow()
    }

    /// Resets peak tracking values.
    pub fn reset_peaks(&self) {
        {
            let mut peaks = self.peaks.borrow_mut();
            peaks.peak_snr_db = f32::NEG_INFINITY;
            peaks.peak_signal_db = f32::NEG_INFINITY;
        }
        self.update_overlay_display();
    }

    /// Returns the current measurement.
    pub fn get_current(&self) -> Option<SnrMeasurement> {
        *self.current.borrow()
    }

    /// Returns peak tracking state.
    pub fn get_peaks(&self) -> PeakTracking {
        *self.peaks.borrow()
    }

    /// Sets whether the meter is enabled.
    pub fn set_enabled(&self, enabled: bool) {
        *self.enabled.borrow_mut() = enabled;
        self.bar.borrow_mut().visible = enabled;
        if let Some(ref overlay) = *self.overlay.borrow() {
            let _ = overlay
                .container
                .style()
                .set_property("display", if enabled { "block" } else { "none" });
        }
    }

    /// Returns whether the meter is enabled.
    pub fn is_enabled(&self) -> bool {
        *self.enabled.borrow()
    }

    /// Updates the hover display with current mouse position frequency and level.
    pub fn update_hover_display(&self, freq_hz: f64, level_db: f32) {
        if let Some(ref overlay) = *self.overlay.borrow() {
            // Display frequency in MHz
            let freq_mhz = freq_hz / 1e6;
            let _ = overlay.hover_freq_value.set_inner_html(&format!("{:.6}", freq_mhz));
            let _ = overlay.hover_level_value.set_inner_html(&format!("{:.1}", level_db));
        }
    }

    /// Clears the hover display (when mouse leaves waterfall).
    pub fn clear_hover_display(&self) {
        if let Some(ref overlay) = *self.overlay.borrow() {
            let _ = overlay.hover_freq_value.set_inner_html("--");
            let _ = overlay.hover_level_value.set_inner_html("--");
        }
    }

    fn freq_to_bin(&self, freq_normalized: f32, spectrum_len: usize) -> usize {
        let normalized = (freq_normalized + 1.0) * 0.5;
        let bin = (normalized * spectrum_len as f32) as usize;
        bin.min(spectrum_len.saturating_sub(1))
    }

    fn mean_power(&self, data: &[f32]) -> f32 {
        if data.is_empty() {
            return 0.0;
        }
        data.iter().sum::<f32>() / data.len() as f32
    }

    fn calculate_auto_noise_power(
        &self,
        spectrum: &[f32],
        signal_start: usize,
        signal_end: usize,
    ) -> f32 {
        let noise_margin = 10;
        let mut noise_samples = Vec::new();

        if signal_start > noise_margin {
            let noise_start = signal_start.saturating_sub(100).max(0);
            let noise_end = signal_start.saturating_sub(noise_margin);
            if noise_end > noise_start {
                noise_samples.extend_from_slice(&spectrum[noise_start..noise_end]);
            }
        }

        if signal_end + noise_margin < spectrum.len() {
            let noise_start = signal_end + noise_margin;
            let noise_end = (signal_end + 100).min(spectrum.len());
            if noise_end > noise_start {
                noise_samples.extend_from_slice(&spectrum[noise_start..noise_end]);
            }
        }

        if noise_samples.is_empty() {
            noise_samples.extend_from_slice(&spectrum[0..signal_start.min(spectrum.len())]);
            noise_samples
                .extend_from_slice(&spectrum[signal_end.min(spectrum.len())..spectrum.len()]);
        }

        let noise_power_linear = self.mean_power(&noise_samples);
        if noise_power_linear > 0.0 {
            10.0 * noise_power_linear.log10()
        } else {
            -100.0
        }
    }

    fn update_overlay_display(&self) {
        if let Some(ref overlay) = *self.overlay.borrow() {
            if let Some(m) = *self.current.borrow() {
                let _ = overlay.snr_value.set_inner_html(&format!("{:.1}", m.snr_db));
                let _ = overlay
                    .signal_value
                    .set_inner_html(&format!("{:.1}", m.signal_power_db));
                let _ = overlay
                    .noise_value
                    .set_inner_html(&format!("{:.1}", m.noise_power_db));
                let _ = overlay
                    .bandwidth_value
                    .set_inner_html(&format!("{:.1}", m.bandwidth_hz * 1e-3));
                let _ = overlay
                    .bins_value
                    .set_inner_html(&format!("{}", m.num_bins));
            }

            let peaks = self.peaks.borrow();
            if peaks.peak_snr_db > f32::NEG_INFINITY {
                let _ = overlay
                    .peak_snr_value
                    .set_inner_html(&format!("{:.1}", peaks.peak_snr_db));
            } else {
                let _ = overlay.peak_snr_value.set_inner_html("--");
            }
            if peaks.peak_signal_db > f32::NEG_INFINITY {
                let _ = overlay
                    .peak_signal_value
                    .set_inner_html(&format!("{:.1}", peaks.peak_signal_db));
            } else {
                let _ = overlay.peak_signal_value.set_inner_html("--");
            }
        }
    }
}

impl Default for SnrMeter {
    fn default() -> Self {
        Self::new()
    }
}

impl Clone for SnrMeter {
    fn clone(&self) -> Self {
        SnrMeter {
            bar: Rc::clone(&self.bar),
            current: Rc::clone(&self.current),
            peaks: Rc::clone(&self.peaks),
            noise_floor_cursor_y: Rc::clone(&self.noise_floor_cursor_y),
            enabled: Rc::clone(&self.enabled),
            samp_rate: Rc::clone(&self.samp_rate),
            spectrum_len: Rc::clone(&self.spectrum_len),
            overlay: Rc::clone(&self.overlay),
        }
    }
}
