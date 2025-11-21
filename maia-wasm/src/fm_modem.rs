//! FM Modem UI components.
//!
//! This module implements a multi-channel FM modem user interface that allows
//! reception and monitoring of multiple FM broadcast channels simultaneously.
//! It provides UI controls for channel configuration, frequency selection, volume,
//! mute controls, and status displays.

use crate::fm_audio::FmAudioSystem;
use crate::ui::input::{CheckboxInput, InputElement, NumberInput, KHzPresentation};
use std::cell::RefCell;
use std::rc::Rc;
use wasm_bindgen::prelude::*;
use wasm_bindgen::JsCast;
use web_sys::{Document, HtmlButtonElement, HtmlDivElement, HtmlInputElement, HtmlSpanElement, Window};

/// Number of FM channels supported.
pub const MAX_FM_CHANNELS: usize = 16;

/// Minimum number of FM channels.
pub const MIN_FM_CHANNELS: usize = 1;

/// Default number of FM channels.
pub const DEFAULT_FM_CHANNELS: usize = 8;

/// FM broadcast band presets (MHz).
const FM_BROADCAST_PRESETS: &[f64] = &[
    88.0, 89.0, 90.0, 91.0, 92.0, 93.0, 94.0, 95.0,
    96.0, 97.0, 98.0, 99.0, 100.0, 101.0, 102.0, 103.0,
    104.0, 105.0, 106.0, 107.0, 108.0,
];

/// FM Modem UI.
///
/// This structure manages the FM modem user interface including channel controls,
/// global settings, and interaction with the FM audio system.
pub struct FmModem {
    window: Rc<Window>,
    document: Rc<Document>,
    audio_system: Rc<RefCell<FmAudioSystem>>,
    channels: Vec<FmChannel>,
    global_controls: GlobalControls,
    status_display: StatusDisplay,
    num_channels: usize,
}

/// Per-channel FM controls.
struct FmChannel {
    channel_id: usize,
    container: Rc<HtmlDivElement>,
    frequency_input: NumberInput<f64, KHzPresentation>,
    volume_input: NumberInput<f32>,
    mute_checkbox: CheckboxInput,
    status_span: Rc<HtmlSpanElement>,
    enabled: bool,
}

/// Global FM modem controls.
struct GlobalControls {
    enable_rx_button: Rc<HtmlButtonElement>,
    num_channels_input: NumberInput<u32>,
    master_volume_input: NumberInput<f32>,
    container: Rc<HtmlDivElement>,
}

/// Status display for FM modem.
struct StatusDisplay {
    audio_enabled_span: Rc<HtmlSpanElement>,
    sample_rate_span: Rc<HtmlSpanElement>,
    active_channels_span: Rc<HtmlSpanElement>,
    container: Rc<HtmlDivElement>,
}

impl FmModem {
    /// Creates a new FM modem UI.
    ///
    /// This function initializes the FM modem UI, creates the audio system,
    /// and sets up all the necessary controls and event handlers.
    pub fn new(
        window: Rc<Window>,
        document: Rc<Document>,
    ) -> Result<FmModem, JsValue> {
        let audio_system = Rc::new(RefCell::new(FmAudioSystem::new(&window)?));

        let global_controls = Self::create_global_controls(&document)?;
        let status_display = Self::create_status_display(&document)?;
        let channels = Self::create_channel_controls(&document, DEFAULT_FM_CHANNELS)?;

        let mut fm_modem = FmModem {
            window,
            document,
            audio_system,
            channels,
            global_controls,
            status_display,
            num_channels: DEFAULT_FM_CHANNELS,
        };

        fm_modem.setup_callbacks()?;
        fm_modem.update_status_display()?;

        Ok(fm_modem)
    }

    /// Creates global control elements.
    fn create_global_controls(document: &Document) -> Result<GlobalControls, JsValue> {
        let container = Rc::new(
            document
                .get_element_by_id("fm_global_controls")
                .ok_or("unable to get #fm_global_controls")?
                .dyn_into::<HtmlDivElement>()?
        );

        let enable_rx_button = Rc::new(
            document
                .get_element_by_id("fm_enable_rx")
                .ok_or("unable to get #fm_enable_rx")?
                .dyn_into::<HtmlButtonElement>()?
        );

        let num_channels_input = NumberInput::from(Rc::new(
            document
                .get_element_by_id("fm_num_channels")
                .ok_or("unable to get #fm_num_channels")?
                .dyn_into::<HtmlInputElement>()?
        ));

        let master_volume_input = NumberInput::from(Rc::new(
            document
                .get_element_by_id("fm_master_volume")
                .ok_or("unable to get #fm_master_volume")?
                .dyn_into::<HtmlInputElement>()?
        ));

        // Set default values
        num_channels_input.set(&(DEFAULT_FM_CHANNELS as u32));
        master_volume_input.set(&0.8_f32);

        Ok(GlobalControls {
            enable_rx_button,
            num_channels_input,
            master_volume_input,
            container,
        })
    }

    /// Creates status display elements.
    fn create_status_display(document: &Document) -> Result<StatusDisplay, JsValue> {
        let container = Rc::new(
            document
                .get_element_by_id("fm_status_display")
                .ok_or("unable to get #fm_status_display")?
                .dyn_into::<HtmlDivElement>()?
        );

        let audio_enabled_span = Rc::new(
            document
                .get_element_by_id("fm_audio_enabled")
                .ok_or("unable to get #fm_audio_enabled")?
                .dyn_into::<HtmlSpanElement>()?
        );

        let sample_rate_span = Rc::new(
            document
                .get_element_by_id("fm_sample_rate")
                .ok_or("unable to get #fm_sample_rate")?
                .dyn_into::<HtmlSpanElement>()?
        );

        let active_channels_span = Rc::new(
            document
                .get_element_by_id("fm_active_channels")
                .ok_or("unable to get #fm_active_channels")?
                .dyn_into::<HtmlSpanElement>()?
        );

        Ok(StatusDisplay {
            audio_enabled_span,
            sample_rate_span,
            active_channels_span,
            container,
        })
    }

    /// Creates channel control elements.
    fn create_channel_controls(
        document: &Document,
        num_channels: usize,
    ) -> Result<Vec<FmChannel>, JsValue> {
        let mut channels = Vec::with_capacity(MAX_FM_CHANNELS);

        for channel_id in 0..MAX_FM_CHANNELS {
            let container = Rc::new(
                document
                    .get_element_by_id(&format!("fm_channel_{}", channel_id))
                    .ok_or(format!("unable to get #fm_channel_{}", channel_id))?
                    .dyn_into::<HtmlDivElement>()?
            );

            let frequency_input = NumberInput::from(Rc::new(
                document
                    .get_element_by_id(&format!("fm_channel_{}_frequency", channel_id))
                    .ok_or(format!("unable to get #fm_channel_{}_frequency", channel_id))?
                    .dyn_into::<HtmlInputElement>()?
            ));

            let volume_input = NumberInput::from(Rc::new(
                document
                    .get_element_by_id(&format!("fm_channel_{}_volume", channel_id))
                    .ok_or(format!("unable to get #fm_channel_{}_volume", channel_id))?
                    .dyn_into::<HtmlInputElement>()?
            ));

            let mute_checkbox = CheckboxInput::from(Rc::new(
                document
                    .get_element_by_id(&format!("fm_channel_{}_mute", channel_id))
                    .ok_or(format!("unable to get #fm_channel_{}_mute", channel_id))?
                    .dyn_into::<HtmlInputElement>()?
            ));

            let status_span = Rc::new(
                document
                    .get_element_by_id(&format!("fm_channel_{}_status", channel_id))
                    .ok_or(format!("unable to get #fm_channel_{}_status", channel_id))?
                    .dyn_into::<HtmlSpanElement>()?
            );

            // Set default values
            let default_freq = FM_BROADCAST_PRESETS
                .get(channel_id)
                .copied()
                .unwrap_or(88.0 + channel_id as f64);
            frequency_input.set(&(default_freq * 1e6)); // Convert MHz to Hz
            volume_input.set(&0.7_f32);
            mute_checkbox.set(&false);

            let enabled = channel_id < num_channels;

            channels.push(FmChannel {
                channel_id,
                container,
                frequency_input,
                volume_input,
                mute_checkbox,
                status_span,
                enabled,
            });
        }

        Ok(channels)
    }

    /// Sets up event callbacks for all controls.
    fn setup_callbacks(&mut self) -> Result<(), JsValue> {
        // Enable RX button
        {
            let audio_system = Rc::clone(&self.audio_system);
            let enable_rx_button = Rc::clone(&self.global_controls.enable_rx_button);
            let status_display = self.status_display.audio_enabled_span.clone();

            let closure = Closure::<dyn Fn()>::new(move || {
                let mut audio = audio_system.borrow_mut();
                let is_enabled = audio.is_enabled();

                if is_enabled {
                    if let Err(e) = audio.disable() {
                        web_sys::console::error_2(&"Failed to disable audio:".into(), &e);
                    }
                    enable_rx_button.set_text_content(Some("Enable RX"));
                    status_display.set_text_content(Some("Disabled"));
                } else {
                    if let Err(e) = audio.enable() {
                        web_sys::console::error_2(&"Failed to enable audio:".into(), &e);
                    }
                    enable_rx_button.set_text_content(Some("Disable RX"));
                    status_display.set_text_content(Some("Enabled"));
                }
            });

            self.global_controls.enable_rx_button
                .set_onclick(Some(closure.into_js_value().unchecked_ref()));
        }

        // Number of channels input
        {
            let fm_modem_weak = Rc::downgrade(&Rc::new(RefCell::new(self as *mut _)));

            let closure = Closure::<dyn Fn()>::new(move || {
                if let Some(fm_modem_rc) = fm_modem_weak.upgrade() {
                    unsafe {
                        let fm_modem_ptr = *fm_modem_rc.borrow();
                        if let Some(fm_modem) = fm_modem_ptr.as_mut() {
                            if let Err(e) = fm_modem.update_num_channels() {
                                web_sys::console::error_2(&"Failed to update num channels:".into(), &e);
                            }
                        }
                    }
                }
            });

            self.global_controls.num_channels_input
                .set_onchange(Some(closure.into_js_value().unchecked_ref()));
        }

        // Master volume input
        {
            let audio_system = Rc::clone(&self.audio_system);
            let master_volume_input = self.global_controls.master_volume_input.clone();

            let closure = Closure::<dyn Fn()>::new(move || {
                if let Some(volume) = master_volume_input.get() {
                    if let Err(e) = audio_system.borrow_mut().set_master_volume(volume) {
                        web_sys::console::error_2(&"Failed to set master volume:".into(), &e);
                    }
                }
            });

            self.global_controls.master_volume_input
                .set_onchange(Some(closure.into_js_value().unchecked_ref()));
        }

        // Per-channel callbacks
        for channel in &self.channels {
            self.setup_channel_callbacks(channel)?;
        }

        Ok(())
    }

    /// Sets up callbacks for a single channel.
    fn setup_channel_callbacks(&self, channel: &FmChannel) -> Result<(), JsValue> {
        let channel_id = channel.channel_id;

        // Frequency input
        {
            let audio_system = Rc::clone(&self.audio_system);
            let frequency_input = channel.frequency_input.clone();

            let closure = Closure::<dyn Fn()>::new(move || {
                if let Some(freq) = frequency_input.get() {
                    if let Err(e) = audio_system.borrow_mut().set_channel_frequency(channel_id, freq) {
                        web_sys::console::error_2(&"Failed to set channel frequency:".into(), &e);
                    }
                }
            });

            channel.frequency_input
                .set_onchange(Some(closure.into_js_value().unchecked_ref()));
        }

        // Volume input
        {
            let audio_system = Rc::clone(&self.audio_system);
            let volume_input = channel.volume_input.clone();

            let closure = Closure::<dyn Fn()>::new(move || {
                if let Some(volume) = volume_input.get() {
                    if let Err(e) = audio_system.borrow_mut().set_channel_volume(channel_id, volume) {
                        web_sys::console::error_2(&"Failed to set channel volume:".into(), &e);
                    }
                }
            });

            channel.volume_input
                .set_onchange(Some(closure.into_js_value().unchecked_ref()));
        }

        // Mute checkbox
        {
            let audio_system = Rc::clone(&self.audio_system);
            let mute_checkbox = channel.mute_checkbox.clone();

            let closure = Closure::<dyn Fn()>::new(move || {
                if let Some(muted) = mute_checkbox.get() {
                    if let Err(e) = audio_system.borrow_mut().set_channel_mute(channel_id, muted) {
                        web_sys::console::error_2(&"Failed to set channel mute:".into(), &e);
                    }
                }
            });

            channel.mute_checkbox
                .set_onchange(Some(closure.into_js_value().unchecked_ref()));
        }

        Ok(())
    }

    /// Updates the number of active channels.
    fn update_num_channels(&mut self) -> Result<(), JsValue> {
        let num_channels = self.global_controls.num_channels_input
            .get()
            .ok_or("invalid number of channels")?
            .min(MAX_FM_CHANNELS as u32)
            .max(MIN_FM_CHANNELS as u32) as usize;

        self.num_channels = num_channels;

        // Update channel visibility and enabled state
        for (idx, channel) in self.channels.iter_mut().enumerate() {
            let enabled = idx < num_channels;
            channel.enabled = enabled;

            if enabled {
                channel.container.style().set_property("display", "block")?;
            } else {
                channel.container.style().set_property("display", "none")?;
            }
        }

        self.update_status_display()?;

        Ok(())
    }

    /// Updates the status display.
    fn update_status_display(&self) -> Result<(), JsValue> {
        let audio = self.audio_system.borrow();

        // Audio enabled status
        self.status_display.audio_enabled_span.set_text_content(Some(
            if audio.is_enabled() { "Enabled" } else { "Disabled" }
        ));

        // Sample rate
        if let Some(sample_rate) = audio.get_sample_rate() {
            self.status_display.sample_rate_span.set_text_content(Some(
                &format!("{} Hz", sample_rate)
            ));
        } else {
            self.status_display.sample_rate_span.set_text_content(Some("N/A"));
        }

        // Active channels
        let active = self.channels.iter().filter(|c| c.enabled).count();
        self.status_display.active_channels_span.set_text_content(Some(
            &format!("{} / {}", active, MAX_FM_CHANNELS)
        ));

        Ok(())
    }

    /// Gets the frequency for a specific channel.
    pub fn get_channel_frequency(&self, channel_id: usize) -> Option<f64> {
        self.channels.get(channel_id)?.frequency_input.get()
    }

    /// Sets the frequency for a specific channel.
    pub fn set_channel_frequency(&mut self, channel_id: usize, frequency: f64) -> Result<(), JsValue> {
        let channel = self.channels.get(channel_id)
            .ok_or("invalid channel ID")?;

        channel.frequency_input.set(&frequency);
        self.audio_system.borrow_mut().set_channel_frequency(channel_id, frequency)?;

        Ok(())
    }

    /// Gets the volume for a specific channel.
    pub fn get_channel_volume(&self, channel_id: usize) -> Option<f32> {
        self.channels.get(channel_id)?.volume_input.get()
    }

    /// Sets the volume for a specific channel.
    pub fn set_channel_volume(&mut self, channel_id: usize, volume: f32) -> Result<(), JsValue> {
        let channel = self.channels.get(channel_id)
            .ok_or("invalid channel ID")?;

        channel.volume_input.set(&volume);
        self.audio_system.borrow_mut().set_channel_volume(channel_id, volume)?;

        Ok(())
    }

    /// Checks if a channel is muted.
    pub fn is_channel_muted(&self, channel_id: usize) -> Option<bool> {
        self.channels.get(channel_id)?.mute_checkbox.get()
    }

    /// Sets the mute state for a specific channel.
    pub fn set_channel_mute(&mut self, channel_id: usize, muted: bool) -> Result<(), JsValue> {
        let channel = self.channels.get(channel_id)
            .ok_or("invalid channel ID")?;

        channel.mute_checkbox.set(&muted);
        self.audio_system.borrow_mut().set_channel_mute(channel_id, muted)?;

        Ok(())
    }

    /// Gets the number of active channels.
    pub fn num_active_channels(&self) -> usize {
        self.num_channels
    }

    /// Sets a frequency preset for a channel.
    pub fn set_channel_preset(&mut self, channel_id: usize, preset_idx: usize) -> Result<(), JsValue> {
        let frequency = FM_BROADCAST_PRESETS.get(preset_idx)
            .ok_or("invalid preset index")?;

        self.set_channel_frequency(channel_id, frequency * 1e6)
    }

    /// Updates channel status display.
    pub fn update_channel_status(&self, channel_id: usize, status: &str) -> Result<(), JsValue> {
        let channel = self.channels.get(channel_id)
            .ok_or("invalid channel ID")?;

        channel.status_span.set_text_content(Some(status));

        Ok(())
    }

    /// Returns a reference to the audio system.
    pub fn audio_system(&self) -> &Rc<RefCell<FmAudioSystem>> {
        &self.audio_system
    }
}

/// Channel configuration.
#[derive(Debug, Clone, Copy)]
pub struct ChannelConfig {
    /// Channel frequency in Hz.
    pub frequency: f64,
    /// Channel volume (0.0 to 1.0).
    pub volume: f32,
    /// Whether the channel is muted.
    pub muted: bool,
    /// Whether the channel is enabled.
    pub enabled: bool,
}

impl Default for ChannelConfig {
    fn default() -> Self {
        ChannelConfig {
            frequency: 100.0e6, // 100 MHz
            volume: 0.7,
            muted: false,
            enabled: true,
        }
    }
}
