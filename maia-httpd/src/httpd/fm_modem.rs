//! HTTP API handlers for FM modem.

use super::json_error::JsonError;
use crate::app::AppState;
use axum::{
    extract::{Path, State},
    Json,
};
use maia_json::{FmChannel, FmModem, PatchFmChannel, PatchFmModem};

/// GET /api/fm_modem - Get FM modem status.
pub async fn get_fm_modem(State(state): State<AppState>) -> Result<Json<FmModem>, JsonError> {
    let fm_modem_lock = state.fm_modem().lock().unwrap();
    let fm_modem = fm_modem_lock
        .as_ref()
        .ok_or_else(|| JsonError::server_error(anyhow::anyhow!("FM modem not available")))?;
    let modem_state = fm_modem.get_state();
    Ok(Json(modem_state))
}

/// PATCH /api/fm_modem - Update FM modem configuration.
pub async fn patch_fm_modem(
    State(state): State<AppState>,
    Json(patch): Json<PatchFmModem>,
) -> Result<Json<FmModem>, JsonError> {
    let mut fm_modem_lock = state.fm_modem().lock().unwrap();
    let fm_modem = fm_modem_lock
        .as_mut()
        .ok_or_else(|| JsonError::server_error(anyhow::anyhow!("FM modem not available")))?;

    // Apply RX enable/disable
    if let Some(rx_enabled) = patch.rx_enabled {
        fm_modem
            .set_rx_enabled(rx_enabled)
            .map_err(JsonError::client_error_alert)?;
    }

    // Apply TX enable/disable
    if let Some(tx_enabled) = patch.tx_enabled {
        fm_modem
            .set_tx_enabled(tx_enabled)
            .map_err(JsonError::client_error_alert)?;
    }

    // Apply number of channels
    if let Some(num_channels) = patch.num_channels {
        fm_modem
            .set_num_channels(num_channels)
            .map_err(JsonError::client_error_alert)?;
    }

    // Apply channelizer configuration
    if let Some(ref channelizer) = patch.channelizer {
        fm_modem
            .set_channelizer_config(channelizer)
            .map_err(JsonError::client_error_alert)?;
    }

    // Apply demodulator configuration
    if let Some(ref demod_config) = patch.demod_config {
        fm_modem
            .set_demod_config(demod_config)
            .map_err(JsonError::client_error_alert)?;
    }

    // Apply modulator configuration
    if let Some(ref mod_config) = patch.mod_config {
        fm_modem
            .set_mod_config(mod_config)
            .map_err(JsonError::client_error_alert)?;
    }

    // Return updated state
    let modem_state = fm_modem.get_state();
    Ok(Json(modem_state))
}

/// GET /api/fm_modem/channels - List all channels.
pub async fn get_channels(
    State(state): State<AppState>,
) -> Result<Json<Vec<FmChannel>>, JsonError> {
    let fm_modem_lock = state.fm_modem().lock().unwrap();
    let fm_modem = fm_modem_lock
        .as_ref()
        .ok_or_else(|| JsonError::server_error(anyhow::anyhow!("FM modem not available")))?;
    let channels = fm_modem.get_all_channels();
    Ok(Json(channels))
}

/// GET /api/fm_modem/channels/:id - Get channel info.
pub async fn get_channel(
    State(state): State<AppState>,
    Path(id): Path<usize>,
) -> Result<Json<FmChannel>, JsonError> {
    let fm_modem_lock = state.fm_modem().lock().unwrap();
    let fm_modem = fm_modem_lock
        .as_ref()
        .ok_or_else(|| JsonError::server_error(anyhow::anyhow!("FM modem not available")))?;
    let channel = fm_modem
        .get_channel(id)
        .map_err(JsonError::client_error_alert)?;
    Ok(Json(channel))
}

/// PATCH /api/fm_modem/channels/:id - Update channel configuration.
pub async fn patch_channel(
    State(state): State<AppState>,
    Path(id): Path<usize>,
    Json(patch): Json<PatchFmChannel>,
) -> Result<Json<FmChannel>, JsonError> {
    let mut fm_modem_lock = state.fm_modem().lock().unwrap();
    let fm_modem = fm_modem_lock
        .as_mut()
        .ok_or_else(|| JsonError::server_error(anyhow::anyhow!("FM modem not available")))?;

    fm_modem
        .update_channel(id, &patch)
        .map_err(JsonError::client_error_alert)?;

    let channel = fm_modem
        .get_channel(id)
        .map_err(JsonError::client_error_alert)?;

    Ok(Json(channel))
}
