//! SNR (Signal-to-Noise Ratio) Meter Module
//!
//! This module provides functionality for calculating and managing SNR measurements
//! in the waterfall display. It handles SNR calculations for various signal scenarios
//! and provides utilities for frequency-dependent SNR analysis.

/// SNR Meter for calculating signal-to-noise ratio
#[derive(Debug, Clone)]
pub struct SnrMeter {
    /// Signal power in dBm
    pub signal_power: f32,
    /// Noise floor in dBm
    pub noise_floor: f32,
    /// Bandwidth in Hz for SNR calculation
    pub bandwidth: f32,
}

impl SnrMeter {
    /// Creates a new SNR meter with specified parameters
    pub fn new(signal_power: f32, noise_floor: f32, bandwidth: f32) -> Self {
        SnrMeter {
            signal_power,
            noise_floor,
            bandwidth,
        }
    }

    /// Calculates SNR in dB
    /// SNR (dB) = Signal Power (dBm) - Noise Floor (dBm)
    pub fn calculate_snr(&self) -> f32 {
        self.signal_power - self.noise_floor
    }

    /// Calculates SNR with noise figure compensation
    /// SNR (dB) = Signal Power (dBm) - Noise Floor (dBm) - Noise Figure (dB)
    pub fn calculate_snr_with_noise_figure(&self, noise_figure: f32) -> f32 {
        self.calculate_snr() - noise_figure
    }

    /// Updates signal power and recalculates SNR
    pub fn set_signal_power(&mut self, signal_power: f32) -> f32 {
        self.signal_power = signal_power;
        self.calculate_snr()
    }

    /// Updates noise floor and recalculates SNR
    pub fn set_noise_floor(&mut self, noise_floor: f32) -> f32 {
        self.noise_floor = noise_floor;
        self.calculate_snr()
    }

    /// Calculates minimum detectable signal based on noise floor and sensitivity
    /// MDS = Noise Floor + Noise Figure + Required SNR
    pub fn calculate_mds(&self, noise_figure: f32, required_snr: f32) -> f32 {
        self.noise_floor + noise_figure + required_snr
    }

    /// Estimates signal quality (0.0 to 1.0)
    /// Based on SNR value and a reference threshold
    pub fn estimate_signal_quality(&self, reference_snr: f32) -> f32 {
        let snr = self.calculate_snr();
        // Clamp quality to 0.0-1.0 range
        ((snr - (reference_snr - 20.0)) / 40.0).clamp(0.0, 1.0)
    }

    /// Detects if a signal is present above noise floor
    /// Uses threshold: signal_power > noise_floor + threshold_offset
    pub fn detect_signal(&self, threshold_offset: f32) -> bool {
        self.signal_power > self.noise_floor + threshold_offset
    }
}

/// Frequency-dependent SNR calculator
#[derive(Debug, Clone)]
pub struct FrequencySnrCalculator {
    /// Reference frequency in Hz
    pub reference_frequency: f64,
    /// Reference SNR in dB
    pub reference_snr: f32,
    /// SNR variation with frequency (dB per MHz)
    pub frequency_sensitivity: f32,
}

impl FrequencySnrCalculator {
    /// Creates a new frequency-dependent SNR calculator
    pub fn new(reference_frequency: f64, reference_snr: f32, frequency_sensitivity: f32) -> Self {
        FrequencySnrCalculator {
            reference_frequency,
            reference_snr,
            frequency_sensitivity,
        }
    }

    /// Calculates SNR at a specific frequency
    /// Accounts for frequency-dependent variations
    pub fn calculate_snr_at_frequency(&self, frequency: f64) -> f32 {
        let freq_offset_mhz = (frequency - self.reference_frequency) / 1e6;
        self.reference_snr + (freq_offset_mhz as f32 * self.frequency_sensitivity)
    }

    /// Calculates the best SNR within a frequency range
    pub fn find_best_snr_in_range(&self, start_freq: f64, end_freq: f64, step: f64) -> (f64, f32) {
        let mut best_snr = f32::NEG_INFINITY;
        let mut best_freq = start_freq;

        let mut current_freq = start_freq;
        while current_freq <= end_freq {
            let snr = self.calculate_snr_at_frequency(current_freq);
            if snr > best_snr {
                best_snr = snr;
                best_freq = current_freq;
            }
            current_freq += step;
        }

        (best_freq, best_snr)
    }

    /// Estimates noise floor based on reference SNR and signal power
    pub fn estimate_noise_floor(&self, signal_power: f32, frequency: f64) -> f32 {
        let snr = self.calculate_snr_at_frequency(frequency);
        signal_power - snr
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_snr_meter_creation() {
        let snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        assert_eq!(snr_meter.signal_power, -20.0);
        assert_eq!(snr_meter.noise_floor, -100.0);
        assert_eq!(snr_meter.bandwidth, 1e6);
    }

    #[test]
    fn test_basic_snr_calculation() {
        let snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        let snr = snr_meter.calculate_snr();
        assert_eq!(snr, 80.0);
    }

    #[test]
    fn test_snr_with_noise_figure() {
        let snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        let snr = snr_meter.calculate_snr_with_noise_figure(5.0);
        assert_eq!(snr, 75.0);
    }

    #[test]
    fn test_weak_signal_snr() {
        let snr_meter = SnrMeter::new(-95.0, -100.0, 1e6);
        let snr = snr_meter.calculate_snr();
        assert_eq!(snr, 5.0);
    }

    #[test]
    fn test_strong_signal_snr() {
        let snr_meter = SnrMeter::new(10.0, -100.0, 1e6);
        let snr = snr_meter.calculate_snr();
        assert_eq!(snr, 110.0);
    }

    #[test]
    fn test_set_signal_power() {
        let mut snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        let new_snr = snr_meter.set_signal_power(-10.0);
        assert_eq!(new_snr, 90.0);
        assert_eq!(snr_meter.signal_power, -10.0);
    }

    #[test]
    fn test_set_noise_floor() {
        let mut snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        let new_snr = snr_meter.set_noise_floor(-110.0);
        assert_eq!(new_snr, 90.0);
        assert_eq!(snr_meter.noise_floor, -110.0);
    }

    #[test]
    fn test_mds_calculation() {
        let snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        let mds = snr_meter.calculate_mds(5.0, 10.0);
        // MDS = -100 + 5 + 10 = -85
        assert_eq!(mds, -85.0);
    }

    #[test]
    fn test_signal_quality_excellent() {
        let snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        // SNR = 80, reference = 30, quality = (80 - 10) / 40 = 1.75, clamped to 1.0
        let quality = snr_meter.estimate_signal_quality(30.0);
        assert_eq!(quality, 1.0);
    }

    #[test]
    fn test_signal_quality_poor() {
        let snr_meter = SnrMeter::new(-90.0, -100.0, 1e6);
        // SNR = 10, reference = 30, quality = (10 - 10) / 40 = 0.0
        let quality = snr_meter.estimate_signal_quality(30.0);
        assert!(quality >= 0.0 && quality <= 0.5);
    }

    #[test]
    fn test_signal_detection_above_threshold() {
        let snr_meter = SnrMeter::new(-20.0, -100.0, 1e6);
        let detected = snr_meter.detect_signal(3.0);
        // Signal power (-20) > noise floor (-100) + 3 = -97
        assert!(detected);
    }

    #[test]
    fn test_signal_detection_below_threshold() {
        let snr_meter = SnrMeter::new(-105.0, -100.0, 1e6);
        let detected = snr_meter.detect_signal(3.0);
        // Signal power (-105) < noise floor (-100) + 3 = -97
        assert!(!detected);
    }

    #[test]
    fn test_frequency_snr_calculator_creation() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1);
        assert_eq!(calc.reference_frequency, 2.4e9);
        assert_eq!(calc.reference_snr, 30.0);
        assert_eq!(calc.frequency_sensitivity, 0.1);
    }

    #[test]
    fn test_snr_at_reference_frequency() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1);
        let snr = calc.calculate_snr_at_frequency(2.4e9);
        assert_eq!(snr, 30.0);
    }

    #[test]
    fn test_snr_at_offset_frequency() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1);
        // At 2.4e9 + 10MHz: SNR = 30 + (10 * 0.1) = 31.0
        let snr = calc.calculate_snr_at_frequency(2.4e9 + 10e6);
        assert_eq!(snr, 31.0);
    }

    #[test]
    fn test_snr_at_negative_offset_frequency() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1);
        // At 2.4e9 - 20MHz: SNR = 30 + (-20 * 0.1) = 28.0
        let snr = calc.calculate_snr_at_frequency(2.4e9 - 20e6);
        assert_eq!(snr, 28.0);
    }

    #[test]
    fn test_find_best_snr_in_range() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, -0.1); // Decreasing SNR
        let (freq, snr) = calc.find_best_snr_in_range(2.4e9 - 100e6, 2.4e9 + 100e6, 10e6);
        // Best SNR should be at reference frequency (2.4e9)
        assert_eq!(freq, 2.4e9);
        assert_eq!(snr, 30.0);
    }

    #[test]
    fn test_find_best_snr_positive_slope() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1); // Increasing SNR
        let (freq, snr) = calc.find_best_snr_in_range(2.4e9, 2.4e9 + 100e6, 10e6);
        // Best SNR should be at highest frequency in range
        assert_eq!(freq, 2.4e9 + 100e6);
        assert!(snr >= 30.0);
    }

    #[test]
    fn test_estimate_noise_floor() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1);
        let signal_power = -20.0;
        let noise_floor = calc.estimate_noise_floor(signal_power, 2.4e9);
        // SNR = Signal - NoiseFloor => NoiseFloor = Signal - SNR
        // NoiseFloor = -20 - 30 = -50
        assert_eq!(noise_floor, -50.0);
    }

    #[test]
    fn test_estimate_noise_floor_with_offset() {
        let calc = FrequencySnrCalculator::new(2.4e9, 30.0, 0.1);
        let signal_power = -20.0;
        // At 2.4e9 + 10MHz: SNR = 31.0
        let noise_floor = calc.estimate_noise_floor(signal_power, 2.4e9 + 10e6);
        assert_eq!(noise_floor, -51.0);
    }
}
