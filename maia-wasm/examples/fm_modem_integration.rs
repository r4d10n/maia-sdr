//! FM Modem Integration Example
//!
//! This example demonstrates how to integrate the FM Modem UI
//! into the main maia-wasm application.

use maia_wasm::fm_audio::{FmAudioSystem, VuMeter};
use maia_wasm::fm_modem::FmModem;
use maia_wasm::{get_window_and_document, new_waterfall, setup_render_loop};
use std::cell::RefCell;
use std::rc::Rc;
use wasm_bindgen::prelude::*;
use wasm_bindgen::JsCast;
use web_sys::{HtmlCanvasElement, Window};

/// Example application entry point with FM Modem integration.
#[wasm_bindgen]
pub fn fm_modem_example_start() -> Result<(), JsValue> {
    // Initialize panic hook for better error messages
    std::panic::set_hook(Box::new(console_error_panic_hook::hook));

    web_sys::console::log_1(&"Starting FM Modem Example...".into());

    // Get window and document
    let (window, document) = get_window_and_document()?;

    // Setup waterfall display (if needed)
    setup_waterfall_optional(&window, &document)?;

    // Create FM Modem UI
    let fm_modem = Rc::new(RefCell::new(FmModem::new(
        Rc::clone(&window),
        Rc::clone(&document),
    )?));

    // Setup VU meters for all channels
    setup_vu_meters(&fm_modem, &window)?;

    // Setup keyboard shortcuts
    setup_keyboard_shortcuts(&fm_modem, &window)?;

    // Setup periodic status updates
    setup_status_updates(&fm_modem, &window)?;

    web_sys::console::log_1(&"FM Modem initialized successfully!".into());

    Ok(())
}

/// Sets up waterfall display (optional, for spectrum visualization).
fn setup_waterfall_optional(
    window: &Rc<Window>,
    document: &Rc<web_sys::Document>,
) -> Result<(), JsValue> {
    // Check if canvas element exists
    if let Some(canvas_element) = document.get_element_by_id("canvas") {
        let canvas = Rc::new(canvas_element.dyn_into::<HtmlCanvasElement>()?);

        let (render_engine, waterfall, _interaction) =
            new_waterfall(window, document, &canvas)?;

        setup_render_loop(render_engine, waterfall);

        web_sys::console::log_1(&"Waterfall display enabled".into());
    } else {
        web_sys::console::log_1(&"No canvas element found, waterfall disabled".into());
    }

    Ok(())
}

/// Sets up VU meters for all FM channels.
fn setup_vu_meters(fm_modem: &Rc<RefCell<FmModem>>, window: &Window) -> Result<(), JsValue> {
    let audio_system = fm_modem.borrow().audio_system().clone();

    for channel_id in 0..maia_wasm::fm_modem::MAX_FM_CHANNELS {
        let vu_meter = VuMeter::new(channel_id, Rc::clone(&audio_system), window)?;

        // Setup periodic UI update for this VU meter
        let fm_modem_clone = Rc::clone(fm_modem);
        let vu_meter_rc = Rc::new(RefCell::new(vu_meter));
        let vu_meter_clone = Rc::clone(&vu_meter_rc);

        let closure = Closure::<dyn Fn()>::new(move || {
            let level = vu_meter_clone.borrow().get_level();
            let peak = vu_meter_clone.borrow().get_peak();

            // Update VU meter UI elements
            if let Ok(document) = web_sys::window().unwrap().document().ok_or("no document") {
                // Update level bar
                if let Some(bar) = document.get_element_by_id(&format!("fm_channel_{}_vu_bar", channel_id)) {
                    if let Ok(html_element) = bar.dyn_into::<web_sys::HtmlElement>() {
                        let width_pct = (level * 100.0).min(100.0);
                        let _ = html_element.style().set_property("width", &format!("{}%", width_pct));
                    }
                }

                // Update peak indicator
                if let Some(peak_elem) = document.get_element_by_id(&format!("fm_channel_{}_vu_peak", channel_id)) {
                    if let Ok(html_element) = peak_elem.dyn_into::<web_sys::HtmlElement>() {
                        let left_pct = (peak * 100.0).min(100.0);
                        let _ = html_element.style().set_property("left", &format!("{}%", left_pct));
                    }
                }
            }
        });

        // Update VU meter every 100ms
        window.set_interval_with_callback_and_timeout_and_arguments_0(
            closure.as_ref().unchecked_ref(),
            100,
        )?;

        closure.forget();
    }

    web_sys::console::log_1(&"VU meters initialized".into());

    Ok(())
}

/// Sets up keyboard shortcuts for FM Modem control.
fn setup_keyboard_shortcuts(fm_modem: &Rc<RefCell<FmModem>>, window: &Window) -> Result<(), JsValue> {
    let fm_modem_clone = Rc::clone(fm_modem);

    let closure = Closure::<dyn Fn(web_sys::KeyboardEvent)>::new(move |event: web_sys::KeyboardEvent| {
        let key = event.key();

        match key.as_str() {
            // Number keys 1-9: Quick select channels
            "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" => {
                if let Ok(channel_id) = key.parse::<usize>() {
                    let channel_id = channel_id - 1; // Convert to 0-indexed

                    if channel_id < maia_wasm::fm_modem::MAX_FM_CHANNELS {
                        web_sys::console::log_1(&format!("Selected channel {}", channel_id + 1).into());

                        // Toggle mute for selected channel
                        let mut fm = fm_modem_clone.borrow_mut();
                        if let Some(is_muted) = fm.is_channel_muted(channel_id) {
                            let _ = fm.set_channel_mute(channel_id, !is_muted);
                        }
                    }
                }
            }

            // M: Mute all channels
            "m" | "M" => {
                let mut fm = fm_modem_clone.borrow_mut();
                for i in 0..fm.num_active_channels() {
                    let _ = fm.set_channel_mute(i, true);
                }
                web_sys::console::log_1(&"All channels muted".into());
            }

            // U: Unmute all channels
            "u" | "U" => {
                let mut fm = fm_modem_clone.borrow_mut();
                for i in 0..fm.num_active_channels() {
                    let _ = fm.set_channel_mute(i, false);
                }
                web_sys::console::log_1(&"All channels unmuted".into());
            }

            // Space: Quick scan (cycle through presets)
            " " => {
                event.prevent_default();
                web_sys::console::log_1(&"Quick scan not implemented yet".into());
            }

            _ => {}
        }
    });

    window.add_event_listener_with_callback("keydown", closure.as_ref().unchecked_ref())?;
    closure.forget();

    web_sys::console::log_1(&"Keyboard shortcuts enabled".into());

    Ok(())
}

/// Sets up periodic status updates.
fn setup_status_updates(fm_modem: &Rc<RefCell<FmModem>>, window: &Window) -> Result<(), JsValue> {
    let fm_modem_clone = Rc::clone(fm_modem);

    let closure = Closure::<dyn Fn()>::new(move || {
        let fm = fm_modem_clone.borrow();
        let audio = fm.audio_system().borrow();

        // Log statistics
        if audio.is_enabled() {
            if let Some(sample_rate) = audio.get_sample_rate() {
                web_sys::console::log_1(
                    &format!(
                        "FM Modem Status: {} channels active, {} Hz",
                        fm.num_active_channels(),
                        sample_rate
                    )
                    .into(),
                );
            }
        }
    });

    // Update status every 5 seconds
    window.set_interval_with_callback_and_timeout_and_arguments_0(
        closure.as_ref().unchecked_ref(),
        5000,
    )?;

    closure.forget();

    Ok(())
}

/// Example: Programmatically configure FM channels.
#[allow(dead_code)]
fn configure_example_channels(fm_modem: &mut FmModem) -> Result<(), JsValue> {
    // Configure 4 popular FM stations
    let stations = [
        (0, 88.5e6, "Station 1"),
        (1, 95.3e6, "Station 2"),
        (2, 101.1e6, "Station 3"),
        (3, 107.7e6, "Station 4"),
    ];

    for (channel_id, frequency, name) in &stations {
        fm_modem.set_channel_frequency(*channel_id, *frequency)?;
        fm_modem.set_channel_volume(*channel_id, 0.7)?;
        fm_modem.update_channel_status(*channel_id, name)?;

        web_sys::console::log_1(&format!("Configured channel {}: {} at {} MHz",
            channel_id, name, frequency / 1e6).into());
    }

    Ok(())
}

/// Example: Monitor channel levels and implement auto-squelch.
#[allow(dead_code)]
fn auto_squelch_example(fm_modem: &mut FmModem) -> Result<(), JsValue> {
    const SQUELCH_THRESHOLD: f32 = 0.05; // 5% level threshold

    for channel_id in 0..fm_modem.num_active_channels() {
        let audio = fm_modem.audio_system().borrow();

        if let Ok(level) = audio.get_channel_level(channel_id) {
            if level < SQUELCH_THRESHOLD {
                // Signal too weak, mute channel
                drop(audio); // Release borrow
                fm_modem.set_channel_mute(channel_id, true)?;
                fm_modem.update_channel_status(channel_id, "No Signal")?;
            } else {
                // Signal strong enough, unmute
                drop(audio); // Release borrow
                fm_modem.set_channel_mute(channel_id, false)?;
                fm_modem.update_channel_status(channel_id, "Active")?;
            }
        }
    }

    Ok(())
}

/// Example: Implement auto-scan to find active FM stations.
#[allow(dead_code)]
async fn auto_scan_example(fm_modem: &Rc<RefCell<FmModem>>) -> Result<(), JsValue> {
    use wasm_bindgen_futures::JsFuture;

    const FM_MIN: f64 = 87.5e6; // 87.5 MHz
    const FM_MAX: f64 = 108.0e6; // 108.0 MHz
    const STEP: f64 = 0.1e6; // 100 kHz

    let mut frequency = FM_MIN;
    let mut channel_id = 0;

    while frequency <= FM_MAX && channel_id < fm_modem.borrow().num_active_channels() {
        // Set frequency
        fm_modem.borrow_mut().set_channel_frequency(channel_id, frequency)?;

        // Wait 200ms for signal to stabilize
        let promise = js_sys::Promise::new(&mut |resolve, _reject| {
            web_sys::window()
                .unwrap()
                .set_timeout_with_callback_and_timeout_and_arguments_0(&resolve, 200)
                .unwrap();
        });
        JsFuture::from(promise).await?;

        // Check signal level
        let level = fm_modem
            .borrow()
            .audio_system()
            .borrow()
            .get_channel_level(channel_id)?;

        if level > 0.1 {
            // Found active station!
            web_sys::console::log_1(
                &format!("Found station at {} MHz", frequency / 1e6).into()
            );
            channel_id += 1;
        }

        frequency += STEP;
    }

    web_sys::console::log_1(&format!("Auto-scan complete. Found {} stations", channel_id).into());

    Ok(())
}
