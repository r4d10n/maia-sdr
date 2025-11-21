#!/usr/bin/env python3
#
# FM Modem Configuration Examples
#
# This demonstrates the configuration parameters without requiring Amaranth HDL
#

class FMModemConfig:
    """FM Modem configuration (standalone example)"""
    def __init__(self):
        self.platform = 1
        self.num_channels = 8
        self.channelizer_taps = 256
        self.input_width = 16
        self.demod_width = 16
        self.audio_width = 16
        self.deemph_tau = 50e-6
        self.audio_dma_start = 0x0300_0000
        self.audio_dma_end = 0x1000_0000
        self.audio_buffer_size = 4096
        self.input_rate = 61.44e6
        self.channel_rate = 256e3
        self.audio_rate = 48e3

    def validate(self):
        assert self.platform >= 0 and self.platform < 256
        assert self.num_channels > 0 and self.num_channels <= 16
        assert self.num_channels.bit_count() == 1
        assert self.channelizer_taps > 0
        assert self.input_width > 0 and self.input_width <= 32
        assert self.audio_width > 0 and self.audio_width <= 32
        assert self.audio_dma_start < self.audio_dma_end


def example_8channel_wfm():
    """8-channel Wideband FM receiver"""
    print("\n=== 8-Channel WFM Receiver ===")
    config = FMModemConfig()
    config.num_channels = 8
    config.channelizer_taps = 256
    config.deemph_tau = 50e-6
    config.input_rate = 61.44e6
    config.channel_rate = 256e3
    config.audio_rate = 48e3
    config.validate()

    print(f"  Channels: {config.num_channels}")
    print(f"  Input rate: {config.input_rate/1e6:.2f} MSPS")
    print(f"  Channel rate: {config.channel_rate/1e3:.1f} kHz")
    print(f"  Audio rate: {config.audio_rate/1e3:.1f} kHz")
    print(f"  De-emphasis: {config.deemph_tau*1e6:.0f} µs")
    print(f"  Decimation: {int(config.channel_rate/config.audio_rate)}:1")
    return config


def example_4channel_nfm():
    """4-channel Narrowband FM receiver"""
    print("\n=== 4-Channel NFM Receiver ===")
    config = FMModemConfig()
    config.num_channels = 4
    config.channelizer_taps = 128
    config.deemph_tau = 75e-6
    config.input_rate = 30.72e6
    config.channel_rate = 48e3
    config.audio_rate = 8e3
    config.validate()

    print(f"  Channels: {config.num_channels}")
    print(f"  Input rate: {config.input_rate/1e6:.2f} MSPS")
    print(f"  Channel rate: {config.channel_rate/1e3:.1f} kHz")
    print(f"  Audio rate: {config.audio_rate/1e3:.1f} kHz")
    print(f"  De-emphasis: {config.deemph_tau*1e6:.0f} µs")
    return config


def print_register_map():
    """Display the register map"""
    print("\n=== Register Map ===")
    print("\nControl Registers (Base + 0x00):")
    print("  0x00: product_id    [R]    Product ID (0x464D4D44 = 'FMMD')")
    print("  0x04: version       [R]    Version info")
    print("  0x08: control       [RW]   Global enable/reset")
    print("  0x0C: interrupts    [R]    Interrupt status")

    print("\nFM Registers (Base + 0x10):")
    print("  0x10: channel_enable         [RW]  Channel enable mask")
    print("  0x14: squelch                [RW]  Squelch threshold and status")
    print("  0x18: channelizer_coeff_addr [RW]  Coefficient address")
    print("  0x1C: channelizer_coeff      [RW]  Coefficient data + write")
    print("  0x20: audio_dma_control      [RW]  DMA start/stop/status")
    print("  0x24: audio_dma_address      [R]   Next DMA address")
    print("  0x28: status                 [R]   Overflow flags")


def main():
    print("=" * 70)
    print("FM Modem Configuration Examples")
    print("=" * 70)

    example_8channel_wfm()
    example_4channel_nfm()
    print_register_map()

    print("\n" + "=" * 70)
    print("Configuration examples completed successfully!")
    print("=" * 70)


if __name__ == '__main__':
    main()
