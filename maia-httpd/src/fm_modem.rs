//! FM Modem driver.
//!
//! This module contains the userspace driver for the FM modem IP core.

use crate::rxbuffer::RxBuffer;
use crate::uio::{Mapping, Uio};
use anyhow::{Context, Result};
use std::sync::Arc;
use tokio::sync::Notify;

/// FM modem register base address (per specification).
const FM_MODEM_BASE_ADDR: usize = 0x7C40_0100;

/// Maximum number of FM channels supported.
const MAX_FM_CHANNELS: usize = 16;

/// FM modem IP core.
///
/// This struct represents the FM modem IP core and provides access to its
/// registers and DMA buffers.
#[derive(Debug)]
pub struct FmModem {
    registers: FmModemRegisters,
    rx_audio_buffer: Option<AudioDmaBuffer>,
    tx_audio_buffer: Option<AudioDmaBuffer>,
    channels: [FmChannelConfig; MAX_FM_CHANNELS],
    num_channels: u8,
}

/// FM modem interrupt waiter.
#[derive(Debug)]
pub struct FmModemInterruptWaiter {
    notify: Arc<Notify>,
}

/// FM modem interrupt handler.
#[derive(Debug)]
pub struct FmModemInterruptHandler {
    uio: Uio,
    registers: FmModemRegisters,
    notify_rx_buffer_ready: Arc<Notify>,
    notify_tx_buffer_empty: Arc<Notify>,
}

#[derive(Debug, Clone)]
struct FmChannelConfig {
    enabled: bool,
    frequency: u64,
    label: String,
    volume: f32,
    squelch: f32,
}

impl Default for FmChannelConfig {
    fn default() -> Self {
        Self {
            enabled: false,
            frequency: 0,
            label: String::new(),
            volume: 1.0,
            squelch: -100.0,
        }
    }
}

#[derive(Debug)]
struct AudioDmaBuffer {
    buffer: RxBuffer,
    last_buffer: Option<usize>,
    num_buffers_mask: usize,
}

#[derive(Debug, Clone)]
struct FmModemRegisters(Mapping);

impl FmModemRegisters {
    /// Read a 32-bit register at the given offset.
    fn read_u32(&self, offset: usize) -> u32 {
        unsafe {
            let ptr = (self.0.addr() as usize + offset) as *const u32;
            std::ptr::read_volatile(ptr)
        }
    }

    /// Write a 32-bit register at the given offset.
    fn write_u32(&self, offset: usize, value: u32) {
        unsafe {
            let ptr = (self.0.addr() as usize + offset) as *mut u32;
            std::ptr::write_volatile(ptr, value);
        }
    }

    /// Modify a 32-bit register using a read-modify-write operation.
    fn modify_u32<F>(&self, offset: usize, f: F)
    where
        F: FnOnce(u32) -> u32,
    {
        let value = self.read_u32(offset);
        self.write_u32(offset, f(value));
    }
}

// Register offsets per FM_MODEM_SPECIFICATION.md
const REG_FM_CONTROL: usize = 0x00;
const REG_FM_STATUS: usize = 0x04;
const REG_CHANNELIZER_CONFIG: usize = 0x08;
const REG_FM_DEMOD_CONFIG: usize = 0x0C;
const REG_FM_MOD_CONFIG: usize = 0x10;
const REG_AUDIO_DMA_RX_ADDR: usize = 0x14;
const REG_AUDIO_DMA_RX_SIZE: usize = 0x18;
const REG_AUDIO_DMA_RX_STATUS: usize = 0x1C;
const REG_AUDIO_DMA_TX_ADDR: usize = 0x20;
const REG_AUDIO_DMA_TX_SIZE: usize = 0x24;
const REG_AUDIO_DMA_TX_STATUS: usize = 0x28;
const REG_CHANNEL_FREQ_BASE: usize = 0x2C;
const REG_CHANNEL_ENABLE: usize = 0x70;
const REG_INTERRUPT_STATUS: usize = 0x74;
const REG_INTERRUPT_ENABLE: usize = 0x78;

impl FmModem {
    /// Opens the FM modem IP core.
    ///
    /// This function attempts to open the FM modem UIO device and map its
    /// registers and DMA buffers.
    pub async fn new() -> Result<(FmModem, FmModemInterruptHandler)> {
        let uio = Uio::from_name("maia-sdr-fm-modem")
            .await
            .context("failed to open FM modem UIO")?;

        let mapping = uio
            .map_mapping(0)
            .await
            .context("failed to map FM modem registers")?;

        let registers = FmModemRegisters(mapping.clone());
        let interrupt_registers = FmModemRegisters(mapping);

        // Try to open DMA buffers (these may not exist yet)
        let rx_audio_buffer = AudioDmaBuffer::new("maia-sdr-fm-audio-rx")
            .await
            .ok();
        let tx_audio_buffer = AudioDmaBuffer::new("maia-sdr-fm-audio-tx")
            .await
            .ok();

        let mut fm_modem = FmModem {
            registers,
            rx_audio_buffer,
            tx_audio_buffer,
            channels: Default::default(),
            num_channels: 8, // Default to 8 channels
        };

        // Initialize from hardware state
        fm_modem.init_from_hardware();

        let interrupt_handler = FmModemInterruptHandler {
            uio,
            registers: interrupt_registers,
            notify_rx_buffer_ready: Arc::new(Notify::new()),
            notify_tx_buffer_empty: Arc::new(Notify::new()),
        };

        tracing::info!("opened FM modem IP core");
        Ok((fm_modem, interrupt_handler))
    }

    fn init_from_hardware(&mut self) {
        // Read current hardware state
        let _control = self.registers.read_u32(REG_FM_CONTROL);
        let _status = self.registers.read_u32(REG_FM_STATUS);

        // Initialize channel states from hardware
        let channel_enable = self.registers.read_u32(REG_CHANNEL_ENABLE);
        for i in 0..MAX_FM_CHANNELS {
            self.channels[i].enabled = (channel_enable & (1 << i)) != 0;
            if self.channels[i].enabled {
                let freq_reg = self.registers.read_u32(REG_CHANNEL_FREQ_BASE + i * 4);
                self.channels[i].frequency = freq_reg as u64;
            }
        }
    }

    /// Returns whether RX is enabled.
    pub fn rx_enabled(&self) -> bool {
        let control = self.registers.read_u32(REG_FM_CONTROL);
        (control & 0x01) != 0
    }

    /// Returns whether TX is enabled.
    pub fn tx_enabled(&self) -> bool {
        let control = self.registers.read_u32(REG_FM_CONTROL);
        (control & 0x02) != 0
    }

    /// Enables or disables RX.
    pub fn set_rx_enabled(&mut self, enabled: bool) -> Result<()> {
        self.registers.modify_u32(REG_FM_CONTROL, |val| {
            if enabled {
                val | 0x01
            } else {
                val & !0x01
            }
        });
        tracing::info!("FM modem RX {}", if enabled { "enabled" } else { "disabled" });
        Ok(())
    }

    /// Enables or disables TX.
    pub fn set_tx_enabled(&mut self, enabled: bool) -> Result<()> {
        self.registers.modify_u32(REG_FM_CONTROL, |val| {
            if enabled {
                val | 0x02
            } else {
                val & !0x02
            }
        });
        tracing::info!("FM modem TX {}", if enabled { "enabled" } else { "disabled" });
        Ok(())
    }

    /// Resets the FM modem.
    pub fn reset(&mut self) {
        self.registers.modify_u32(REG_FM_CONTROL, |val| val | 0x04);
        std::thread::sleep(std::time::Duration::from_micros(10));
        self.registers.modify_u32(REG_FM_CONTROL, |val| val & !0x04);
        tracing::info!("FM modem reset");
    }

    /// Gets the number of channels.
    pub fn num_channels(&self) -> u8 {
        self.num_channels
    }

    /// Sets the number of active channels.
    pub fn set_num_channels(&mut self, num: u8) -> Result<()> {
        if !(1..=16).contains(&num) {
            anyhow::bail!("number of channels must be between 1 and 16");
        }
        self.num_channels = num;
        self.registers.modify_u32(REG_FM_CONTROL, |val| {
            (val & !0xF0) | ((num as u32) << 4)
        });
        tracing::info!("FM modem num_channels set to {}", num);
        Ok(())
    }

    /// Gets channelizer configuration.
    pub fn channelizer_config(&self) -> maia_json::ChannelizerConfig {
        let config = self.registers.read_u32(REG_CHANNELIZER_CONFIG);
        maia_json::ChannelizerConfig {
            num_polyphase_channels: (config & 0xFF) as u8,
            filter_length: ((config >> 8) & 0xFF) as u8,
            bypass: ((config >> 16) & 0x01) != 0,
            input_rate: 4_800_000, // Default sample rate
        }
    }

    /// Sets channelizer configuration.
    pub fn set_channelizer_config(&mut self, config: &maia_json::ChannelizerConfig) -> Result<()> {
        if ![8, 16, 32, 64].contains(&config.num_polyphase_channels) {
            anyhow::bail!("num_polyphase_channels must be 8, 16, 32, or 64");
        }
        if !(8..=32).contains(&config.filter_length) {
            anyhow::bail!("filter_length must be between 8 and 32");
        }

        let reg_value = (config.num_polyphase_channels as u32)
            | ((config.filter_length as u32) << 8)
            | (if config.bypass { 1 } else { 0 } << 16);

        self.registers.write_u32(REG_CHANNELIZER_CONFIG, reg_value);
        tracing::info!("channelizer config updated: M={}, L={}, bypass={}",
                      config.num_polyphase_channels, config.filter_length, config.bypass);
        Ok(())
    }

    /// Gets demodulator configuration.
    pub fn demod_config(&self) -> maia_json::FmDemodConfig {
        let config = self.registers.read_u32(REG_FM_DEMOD_CONFIG);
        let deviation = (config & 0xFFFF) as u32;
        let deemph_mode = ((config >> 16) & 0x03) as u8;
        let narrowband = ((config >> 18) & 0x01) != 0;

        maia_json::FmDemodConfig {
            deviation,
            deemphasis: match deemph_mode {
                0 => maia_json::DeemphasisMode::None,
                1 => maia_json::DeemphasisMode::Us50,
                2 => maia_json::DeemphasisMode::Us75,
                _ => maia_json::DeemphasisMode::None,
            },
            narrowband,
        }
    }

    /// Sets demodulator configuration.
    pub fn set_demod_config(&mut self, config: &maia_json::FmDemodConfig) -> Result<()> {
        let deemph_bits = match config.deemphasis {
            maia_json::DeemphasisMode::None => 0,
            maia_json::DeemphasisMode::Us50 => 1,
            maia_json::DeemphasisMode::Us75 => 2,
        };

        let reg_value = (config.deviation & 0xFFFF)
            | ((deemph_bits as u32) << 16)
            | (if config.narrowband { 1 } else { 0 } << 18);

        self.registers.write_u32(REG_FM_DEMOD_CONFIG, reg_value);
        tracing::info!("demod config updated: dev={}, deemph={:?}, nb={}",
                      config.deviation, config.deemphasis, config.narrowband);
        Ok(())
    }

    /// Gets modulator configuration.
    pub fn mod_config(&self) -> maia_json::FmModConfig {
        let config = self.registers.read_u32(REG_FM_MOD_CONFIG);
        let deviation = (config & 0xFFFF) as u32;
        let preemph_mode = ((config >> 16) & 0x03) as u8;

        maia_json::FmModConfig {
            deviation,
            preemphasis: match preemph_mode {
                0 => maia_json::DeemphasisMode::None,
                1 => maia_json::DeemphasisMode::Us50,
                2 => maia_json::DeemphasisMode::Us75,
                _ => maia_json::DeemphasisMode::None,
            },
        }
    }

    /// Sets modulator configuration.
    pub fn set_mod_config(&mut self, config: &maia_json::FmModConfig) -> Result<()> {
        let preemph_bits = match config.preemphasis {
            maia_json::DeemphasisMode::None => 0,
            maia_json::DeemphasisMode::Us50 => 1,
            maia_json::DeemphasisMode::Us75 => 2,
        };

        let reg_value = (config.deviation & 0xFFFF)
            | ((preemph_bits as u32) << 16);

        self.registers.write_u32(REG_FM_MOD_CONFIG, reg_value);
        tracing::info!("mod config updated: dev={}, preemph={:?}",
                      config.deviation, config.preemphasis);
        Ok(())
    }

    /// Gets channel configuration.
    pub fn get_channel(&self, id: usize) -> Result<maia_json::FmChannel> {
        if id >= MAX_FM_CHANNELS {
            anyhow::bail!("channel ID must be less than {}", MAX_FM_CHANNELS);
        }

        Ok(maia_json::FmChannel {
            id: id as u8,
            enabled: self.channels[id].enabled,
            frequency: self.channels[id].frequency,
            label: self.channels[id].label.clone(),
            volume: self.channels[id].volume,
            squelch: self.channels[id].squelch,
        })
    }

    /// Gets all channel configurations.
    pub fn get_all_channels(&self) -> Vec<maia_json::FmChannel> {
        (0..self.num_channels as usize)
            .map(|i| self.get_channel(i).unwrap())
            .collect()
    }

    /// Updates a channel configuration.
    pub fn update_channel(&mut self, id: usize, patch: &maia_json::PatchFmChannel) -> Result<()> {
        if id >= MAX_FM_CHANNELS {
            anyhow::bail!("channel ID must be less than {}", MAX_FM_CHANNELS);
        }

        if let Some(enabled) = patch.enabled {
            self.channels[id].enabled = enabled;
        }

        if let Some(frequency) = patch.frequency {
            self.channels[id].frequency = frequency;
            // Write frequency to hardware register
            self.registers.write_u32(
                REG_CHANNEL_FREQ_BASE + id * 4,
                (frequency & 0xFFFFFFFF) as u32,
            );
        }

        if let Some(ref label) = patch.label {
            self.channels[id].label = label.clone();
        }

        if let Some(volume) = patch.volume {
            if !(0.0..=1.0).contains(&volume) {
                anyhow::bail!("volume must be between 0.0 and 1.0");
            }
            self.channels[id].volume = volume;
        }

        if let Some(squelch) = patch.squelch {
            self.channels[id].squelch = squelch;
        }

        // Update channel enable register
        let mut enable_mask = self.registers.read_u32(REG_CHANNEL_ENABLE);
        if self.channels[id].enabled {
            enable_mask |= 1 << id;
        } else {
            enable_mask &= !(1 << id);
        }
        self.registers.write_u32(REG_CHANNEL_ENABLE, enable_mask);

        tracing::info!("channel {} updated", id);
        Ok(())
    }

    /// Reads audio data from RX DMA buffer.
    pub fn read_rx_audio(&mut self, buffer_id: usize) -> Result<&[i16]> {
        let audio_buffer = self.rx_audio_buffer.as_ref()
            .context("RX audio buffer not available")?;

        audio_buffer.buffer.cache_invalidate(buffer_id)?;
        let slice = audio_buffer.buffer.buffer_as_slice(buffer_id);

        Ok(unsafe {
            std::slice::from_raw_parts(
                slice.as_ptr() as *const i16,
                slice.len() / std::mem::size_of::<i16>(),
            )
        })
    }

    /// Gets RX audio DMA status.
    pub fn rx_audio_status(&self) -> Option<(usize, bool)> {
        if self.rx_audio_buffer.is_none() {
            return None;
        }

        let status = self.registers.read_u32(REG_AUDIO_DMA_RX_STATUS);
        let current_buffer = (status & 0xFF) as usize;
        let overflow = ((status >> 8) & 0x01) != 0;
        Some((current_buffer, overflow))
    }

    /// Gets full FM modem state.
    pub fn get_state(&self) -> maia_json::FmModem {
        maia_json::FmModem {
            rx_enabled: self.rx_enabled(),
            tx_enabled: self.tx_enabled(),
            num_channels: self.num_channels,
            channelizer: self.channelizer_config(),
            demod_config: self.demod_config(),
            mod_config: self.mod_config(),
            channels: self.get_all_channels(),
        }
    }
}

impl AudioDmaBuffer {
    async fn new(name: &str) -> Result<Self> {
        let buffer = RxBuffer::new(name)
            .await
            .context("failed to open audio DMA buffer")?;

        let num_buffers = buffer.num_buffers();
        if !num_buffers.is_power_of_two() {
            anyhow::bail!("num_buffers is not a power of 2");
        }

        Ok(Self {
            buffer,
            last_buffer: None,
            num_buffers_mask: num_buffers - 1,
        })
    }
}

impl FmModemInterruptHandler {
    /// Returns a waiter for the RX buffer ready interrupt.
    pub fn waiter_rx_buffer_ready(&self) -> FmModemInterruptWaiter {
        FmModemInterruptWaiter {
            notify: Arc::clone(&self.notify_rx_buffer_ready),
        }
    }

    /// Returns a waiter for the TX buffer empty interrupt.
    pub fn waiter_tx_buffer_empty(&self) -> FmModemInterruptWaiter {
        FmModemInterruptWaiter {
            notify: Arc::clone(&self.notify_tx_buffer_empty),
        }
    }

    /// Runs the interrupt handler.
    pub async fn run(mut self) -> Result<()> {
        loop {
            self.uio.irq_enable().await?;
            self.uio.irq_wait().await?;

            let int_status = self.registers.read_u32(REG_INTERRUPT_STATUS);

            if (int_status & 0x01) != 0 {
                self.notify_rx_buffer_ready.notify_one();
            }

            if (int_status & 0x02) != 0 {
                self.notify_tx_buffer_empty.notify_one();
            }
        }
    }
}

impl FmModemInterruptWaiter {
    /// Waits for an interrupt.
    pub fn wait(&self) -> impl std::future::Future<Output = ()> + '_ {
        self.notify.notified()
    }
}

unsafe impl Send for FmModemRegisters {}
