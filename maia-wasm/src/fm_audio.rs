//! FM Audio System with Web Audio API integration.
//!
//! This module implements multi-channel FM audio processing using the Web Audio API.
//! It provides:
//! - AudioContext creation and management
//! - Per-channel GainNodes for volume control
//! - AudioWorklet for multi-channel audio processing
//! - Audio analyzer (VU meters) for level monitoring
//! - WebSocket client for audio streaming

use std::cell::{Cell, RefCell};
use std::rc::Rc;
use wasm_bindgen::prelude::*;
use wasm_bindgen::JsCast;
use wasm_bindgen_futures::JsFuture;
use web_sys::{
    AudioContext, AudioContextState, AudioNode, AudioWorkletNode, GainNode,
    MessageEvent, WebSocket, Window, AnalyserNode,
};

use crate::fm_modem::MAX_FM_CHANNELS;

/// Audio sample rate for FM demodulation.
pub const FM_AUDIO_SAMPLE_RATE: f32 = 48000.0;

/// Audio buffer size for processing.
const AUDIO_BUFFER_SIZE: usize = 1024;

/// VU meter update interval in milliseconds.
const VU_METER_UPDATE_INTERVAL: i32 = 100;

/// FM Audio System.
///
/// This structure manages the Web Audio API components for multi-channel
/// FM audio processing, including AudioContext, GainNodes, AudioWorklet,
/// and audio analyzers.
pub struct FmAudioSystem {
    audio_context: Option<AudioContext>,
    master_gain: Option<GainNode>,
    channel_gains: Vec<Option<GainNode>>,
    channel_analyzers: Vec<Option<AnalyserNode>>,
    worklet_node: Option<AudioWorkletNode>,
    websocket: Option<WebSocket>,
    enabled: Rc<Cell<bool>>,
    window: Rc<Window>,
}

impl FmAudioSystem {
    /// Creates a new FM audio system.
    pub fn new(window: &Rc<Window>) -> Result<FmAudioSystem, JsValue> {
        Ok(FmAudioSystem {
            audio_context: None,
            master_gain: None,
            channel_gains: vec![None; MAX_FM_CHANNELS],
            channel_analyzers: vec![None; MAX_FM_CHANNELS],
            worklet_node: None,
            websocket: None,
            enabled: Rc::new(Cell::new(false)),
            window: Rc::clone(window),
        })
    }

    /// Enables the FM audio system.
    ///
    /// This initializes the AudioContext, creates the audio graph,
    /// loads the AudioWorklet, and starts the WebSocket connection.
    pub fn enable(&mut self) -> Result<(), JsValue> {
        if self.enabled.get() {
            return Ok(());
        }

        // Create AudioContext
        let audio_context = AudioContext::new()?;

        // Resume the context (required for user interaction)
        if audio_context.state() == AudioContextState::Suspended {
            let promise = audio_context.resume()?;
            wasm_bindgen_futures::spawn_local(async move {
                if let Err(e) = JsFuture::from(promise).await {
                    web_sys::console::error_2(&"Failed to resume AudioContext:".into(), &e);
                }
            });
        }

        // Create master gain node
        let master_gain = audio_context.create_gain()?;
        master_gain.gain().set_value(0.8);
        master_gain.connect_with_audio_node(&audio_context.destination())?;

        // Create per-channel gain nodes and analyzers
        let mut channel_gains = Vec::with_capacity(MAX_FM_CHANNELS);
        let mut channel_analyzers = Vec::with_capacity(MAX_FM_CHANNELS);

        for _ in 0..MAX_FM_CHANNELS {
            // Create gain node for this channel
            let gain_node = audio_context.create_gain()?;
            gain_node.gain().set_value(0.7);
            gain_node.connect_with_audio_node(&master_gain)?;

            // Create analyser node for VU meter
            let analyser = audio_context.create_analyser()?;
            analyser.set_fft_size(256);
            analyser.set_smoothing_time_constant(0.8);
            gain_node.connect_with_audio_node(&analyser)?;

            channel_gains.push(Some(gain_node));
            channel_analyzers.push(Some(analyser));
        }

        self.audio_context = Some(audio_context.clone());
        self.master_gain = Some(master_gain);
        self.channel_gains = channel_gains;
        self.channel_analyzers = channel_analyzers;

        // Load AudioWorklet processor
        self.load_audio_worklet()?;

        // Start WebSocket for audio streaming
        self.start_websocket()?;

        self.enabled.set(true);

        Ok(())
    }

    /// Disables the FM audio system.
    pub fn disable(&mut self) -> Result<(), JsValue> {
        if !self.enabled.get() {
            return Ok(());
        }

        // Close WebSocket
        if let Some(ws) = &self.websocket {
            ws.close()?;
        }
        self.websocket = None;

        // Disconnect worklet node
        if let Some(worklet) = &self.worklet_node {
            worklet.disconnect()?;
        }
        self.worklet_node = None;

        // Disconnect all gain nodes
        for gain in &self.channel_gains {
            if let Some(g) = gain {
                g.disconnect()?;
            }
        }

        if let Some(master) = &self.master_gain {
            master.disconnect()?;
        }

        // Close AudioContext
        if let Some(ctx) = &self.audio_context {
            let promise = ctx.close()?;
            wasm_bindgen_futures::spawn_local(async move {
                if let Err(e) = JsFuture::from(promise).await {
                    web_sys::console::error_2(&"Failed to close AudioContext:".into(), &e);
                }
            });
        }

        self.audio_context = None;
        self.master_gain = None;
        self.channel_gains = vec![None; MAX_FM_CHANNELS];
        self.channel_analyzers = vec![None; MAX_FM_CHANNELS];

        self.enabled.set(false);

        Ok(())
    }

    /// Loads the AudioWorklet processor.
    fn load_audio_worklet(&mut self) -> Result<(), JsValue> {
        let audio_context = self.audio_context.as_ref()
            .ok_or("AudioContext not initialized")?;

        let worklet_url = "/worklets/fm_processor.js";

        let audio_context_clone = audio_context.clone();
        let master_gain_clone = self.master_gain.clone();
        let worklet_node_ref = Rc::new(RefCell::new(None::<AudioWorkletNode>));
        let worklet_node_ref_clone = Rc::clone(&worklet_node_ref);

        wasm_bindgen_futures::spawn_local(async move {
            match Self::load_worklet_async(
                &audio_context_clone,
                worklet_url,
                &master_gain_clone,
            ).await {
                Ok(node) => {
                    *worklet_node_ref_clone.borrow_mut() = Some(node);
                }
                Err(e) => {
                    web_sys::console::error_2(&"Failed to load AudioWorklet:".into(), &e);
                }
            }
        });

        Ok(())
    }

    /// Async helper to load AudioWorklet.
    async fn load_worklet_async(
        audio_context: &AudioContext,
        url: &str,
        master_gain: &Option<GainNode>,
    ) -> Result<AudioWorkletNode, JsValue> {
        // Add module to AudioWorklet
        let promise = audio_context.audio_worklet()?
            .add_module(url)?;
        JsFuture::from(promise).await?;

        // Create AudioWorkletNode
        let options = web_sys::AudioWorkletNodeOptions::new();
        options.set_number_of_inputs(0);
        options.set_number_of_outputs(1);
        options.set_output_channel_count(&js_sys::Array::of1(&JsValue::from(2)));

        let worklet_node = AudioWorkletNode::new_with_options(
            audio_context,
            "fm-processor",
            &options,
        )?;

        // Connect worklet to master gain
        if let Some(master) = master_gain {
            worklet_node.connect_with_audio_node(master)?;
        }

        Ok(worklet_node)
    }

    /// Starts WebSocket connection for audio streaming.
    fn start_websocket(&mut self) -> Result<(), JsValue> {
        let location = self.window.location();
        let protocol = if location.protocol()? == "https:" {
            "wss"
        } else {
            "ws"
        };
        let hostname = location.hostname()?;
        let port = location.port()?;
        let url = format!("{protocol}://{hostname}:{port}/fm_audio");

        let ws = WebSocket::new(&url)?;
        ws.set_binary_type(web_sys::BinaryType::Arraybuffer);

        // Setup onmessage handler
        let worklet_node = self.worklet_node.clone();
        let onmessage = Closure::<dyn Fn(MessageEvent)>::new(move |event: MessageEvent| {
            let data = match event.data().dyn_into::<js_sys::ArrayBuffer>() {
                Ok(x) => x,
                Err(e) => {
                    web_sys::console::error_1(&e);
                    return;
                }
            };

            // Forward audio data to AudioWorklet
            if let Some(worklet) = &worklet_node {
                let audio_data = js_sys::Float32Array::new(&data);
                if let Err(e) = Self::send_to_worklet(worklet, &audio_data) {
                    web_sys::console::error_2(&"Failed to send to worklet:".into(), &e);
                }
            }
        });

        ws.set_onmessage(Some(onmessage.into_js_value().unchecked_ref()));

        // Setup onclose handler for reconnection
        let ws_clone = ws.clone();
        let onclose = Closure::<dyn Fn()>::new(move || {
            web_sys::console::log_1(&"WebSocket closed, attempting reconnect...".into());
            // Reconnection logic would go here
        });

        ws.set_onclose(Some(onclose.into_js_value().unchecked_ref()));

        self.websocket = Some(ws);

        Ok(())
    }

    /// Sends audio data to the AudioWorklet processor.
    fn send_to_worklet(worklet: &AudioWorkletNode, data: &js_sys::Float32Array) -> Result<(), JsValue> {
        let message = js_sys::Object::new();
        js_sys::Reflect::set(&message, &"type".into(), &"audioData".into())?;
        js_sys::Reflect::set(&message, &"data".into(), data)?;

        worklet.port()?.post_message(&message)?;

        Ok(())
    }

    /// Sets the master volume.
    pub fn set_master_volume(&mut self, volume: f32) -> Result<(), JsValue> {
        if let Some(master) = &self.master_gain {
            master.gain().set_value(volume.clamp(0.0, 1.0));
        }
        Ok(())
    }

    /// Sets the volume for a specific channel.
    pub fn set_channel_volume(&mut self, channel_id: usize, volume: f32) -> Result<(), JsValue> {
        if let Some(Some(gain)) = self.channel_gains.get(channel_id) {
            gain.gain().set_value(volume.clamp(0.0, 1.0));
        }
        Ok(())
    }

    /// Sets the mute state for a specific channel.
    pub fn set_channel_mute(&mut self, channel_id: usize, muted: bool) -> Result<(), JsValue> {
        if let Some(Some(gain)) = self.channel_gains.get(channel_id) {
            gain.gain().set_value(if muted { 0.0 } else { 0.7 });
        }
        Ok(())
    }

    /// Sets the frequency for a specific channel.
    ///
    /// This sends a message to the AudioWorklet processor to update
    /// the FM demodulator frequency.
    pub fn set_channel_frequency(&mut self, channel_id: usize, frequency: f64) -> Result<(), JsValue> {
        if let Some(worklet) = &self.worklet_node {
            let message = js_sys::Object::new();
            js_sys::Reflect::set(&message, &"type".into(), &"setFrequency".into())?;
            js_sys::Reflect::set(&message, &"channel".into(), &JsValue::from(channel_id))?;
            js_sys::Reflect::set(&message, &"frequency".into(), &JsValue::from(frequency))?;

            worklet.port()?.post_message(&message)?;
        }
        Ok(())
    }

    /// Gets the audio level for a specific channel (for VU meter).
    pub fn get_channel_level(&self, channel_id: usize) -> Result<f32, JsValue> {
        if let Some(Some(analyser)) = self.channel_analyzers.get(channel_id) {
            let mut buffer = vec![0u8; analyser.frequency_bin_count() as usize];
            let array = js_sys::Uint8Array::from(&buffer[..]);
            analyser.get_byte_time_domain_data(&array);

            // Calculate RMS level
            let mut sum = 0.0;
            for i in 0..buffer.len() {
                let sample = (buffer[i] as f32 - 128.0) / 128.0;
                sum += sample * sample;
            }
            let rms = (sum / buffer.len() as f32).sqrt();

            Ok(rms)
        } else {
            Ok(0.0)
        }
    }

    /// Gets the spectrum data for a specific channel.
    pub fn get_channel_spectrum(&self, channel_id: usize) -> Result<Vec<u8>, JsValue> {
        if let Some(Some(analyser)) = self.channel_analyzers.get(channel_id) {
            let mut buffer = vec![0u8; analyser.frequency_bin_count() as usize];
            let array = js_sys::Uint8Array::from(&buffer[..]);
            analyser.get_byte_frequency_data(&array);

            array.copy_to(&mut buffer[..]);
            Ok(buffer)
        } else {
            Ok(Vec::new())
        }
    }

    /// Checks if the audio system is enabled.
    pub fn is_enabled(&self) -> bool {
        self.enabled.get()
    }

    /// Gets the current sample rate.
    pub fn get_sample_rate(&self) -> Option<f32> {
        self.audio_context.as_ref().map(|ctx| ctx.sample_rate())
    }

    /// Gets the audio context state.
    pub fn get_state(&self) -> Option<AudioContextState> {
        self.audio_context.as_ref().map(|ctx| ctx.state())
    }
}

/// VU Meter for audio level monitoring.
pub struct VuMeter {
    channel_id: usize,
    audio_system: Rc<RefCell<FmAudioSystem>>,
    level: Rc<Cell<f32>>,
    peak: Rc<Cell<f32>>,
    update_interval_id: Rc<Cell<Option<i32>>>,
}

impl VuMeter {
    /// Creates a new VU meter for a channel.
    pub fn new(
        channel_id: usize,
        audio_system: Rc<RefCell<FmAudioSystem>>,
        window: &Window,
    ) -> Result<VuMeter, JsValue> {
        let level = Rc::new(Cell::new(0.0));
        let peak = Rc::new(Cell::new(0.0));

        let vu_meter = VuMeter {
            channel_id,
            audio_system: Rc::clone(&audio_system),
            level,
            peak,
            update_interval_id: Rc::new(Cell::new(None)),
        };

        vu_meter.start_updates(window)?;

        Ok(vu_meter)
    }

    /// Starts periodic updates of the VU meter.
    fn start_updates(&self, window: &Window) -> Result<(), JsValue> {
        let audio_system = Rc::clone(&self.audio_system);
        let channel_id = self.channel_id;
        let level = Rc::clone(&self.level);
        let peak = Rc::clone(&self.peak);

        let closure = Closure::<dyn Fn()>::new(move || {
            if let Ok(current_level) = audio_system.borrow().get_channel_level(channel_id) {
                level.set(current_level);

                // Update peak hold
                let current_peak = peak.get();
                if current_level > current_peak {
                    peak.set(current_level);
                } else {
                    // Peak decay
                    peak.set(current_peak * 0.95);
                }
            }
        });

        let interval_id = window.set_interval_with_callback_and_timeout_and_arguments_0(
            closure.as_ref().unchecked_ref(),
            VU_METER_UPDATE_INTERVAL,
        )?;

        self.update_interval_id.set(Some(interval_id));

        // Keep closure alive
        closure.forget();

        Ok(())
    }

    /// Gets the current level (0.0 to 1.0).
    pub fn get_level(&self) -> f32 {
        self.level.get()
    }

    /// Gets the peak level (0.0 to 1.0).
    pub fn get_peak(&self) -> f32 {
        self.peak.get()
    }

    /// Converts level to dB.
    pub fn level_to_db(level: f32) -> f32 {
        if level > 0.0 {
            20.0 * level.log10()
        } else {
            -100.0 // Negative infinity
        }
    }
}

impl Drop for VuMeter {
    fn drop(&mut self) {
        if let Some(interval_id) = self.update_interval_id.get() {
            if let Some(window) = web_sys::window() {
                window.clear_interval_with_handle(interval_id);
            }
        }
    }
}

/// FM audio processor worklet script content.
///
/// This script should be saved as `/worklets/fm_processor.js` and served
/// by the web server.
pub const FM_PROCESSOR_WORKLET_SCRIPT: &str = r#"
// FM Audio Processor AudioWorklet
// Multi-channel FM demodulator for Web Audio API

class FmProcessor extends AudioWorkletProcessor {
    constructor(options) {
        super();

        // Number of FM channels
        this.numChannels = 16;

        // FM demodulator state for each channel
        this.channels = [];
        for (let i = 0; i < this.numChannels; i++) {
            this.channels.push({
                frequency: 100e6, // Default 100 MHz
                lastPhase: 0,
                dcBlock: { x1: 0, y1: 0 },
                deemphasis: { y1: 0 },
                enabled: false,
            });
        }

        // Audio buffer for incoming data
        this.audioBuffer = [];

        // Setup message port
        this.port.onmessage = (event) => {
            this.handleMessage(event.data);
        };
    }

    handleMessage(message) {
        if (message.type === 'audioData') {
            // Receive FM audio samples from WebSocket
            const data = new Float32Array(message.data);
            this.audioBuffer.push(...data);
        } else if (message.type === 'setFrequency') {
            // Update channel frequency
            const channel = message.channel;
            const frequency = message.frequency;
            if (channel < this.numChannels) {
                this.channels[channel].frequency = frequency;
                this.channels[channel].enabled = true;
            }
        }
    }

    process(inputs, outputs, parameters) {
        const output = outputs[0];
        const blockSize = output[0].length;

        // Process each channel
        for (let ch = 0; ch < this.numChannels; ch++) {
            const channelState = this.channels[ch];

            if (!channelState.enabled || this.audioBuffer.length < blockSize * 2) {
                continue;
            }

            // FM demodulation
            const channelOutput = output[ch % output.length];

            for (let i = 0; i < blockSize; i++) {
                // Get I/Q samples
                const I = this.audioBuffer.shift();
                const Q = this.audioBuffer.shift();

                // Calculate phase
                const phase = Math.atan2(Q, I);

                // Phase difference (FM demodulation)
                let phaseDiff = phase - channelState.lastPhase;
                channelState.lastPhase = phase;

                // Unwrap phase
                if (phaseDiff > Math.PI) phaseDiff -= 2 * Math.PI;
                if (phaseDiff < -Math.PI) phaseDiff += 2 * Math.PI;

                // DC blocking filter
                const dc = channelState.dcBlock;
                const dcOut = phaseDiff - dc.x1 + 0.95 * dc.y1;
                dc.x1 = phaseDiff;
                dc.y1 = dcOut;

                // De-emphasis filter (75 μs time constant for FM broadcast)
                const deemph = channelState.deemphasis;
                const alpha = 1.0 / (1.0 + sampleRate * 75e-6);
                const deemphOut = alpha * dcOut + (1 - alpha) * deemph.y1;
                deemph.y1 = deemphOut;

                // Output audio sample
                channelOutput[i] = deemphOut * 0.5; // Scale to prevent clipping
            }
        }

        return true;
    }
}

registerProcessor('fm-processor', FmProcessor);
"#;
