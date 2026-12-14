# FOCI

**Smoother, quieter stepper motion for Klipper and Kalico.** FOCI is firmware
for STM32 boards with TMC4671 field-oriented control chips, bringing encoder-based
closed-loop control to compatible stepper motors.

> **FOCI is alpha software.** Features and setup may change. Read the safety
> information below before connecting FOCI to motion hardware.

## Getting started

New to FOCI? Start with the [FOCI documentation](https://foci.rs/). The guides
currently cover installation on an [Ouroboros board (STM32H723ZG)](https://foci.rs/getting-started/installation/),
then [printer configuration](https://foci.rs/getting-started/configuration/),
[bring-up](https://foci.rs/getting-started/bring-up/), and
[tuning](https://foci.rs/getting-started/tuning/).

FOCI firmware is also provided for the [OpenFFBoard v1.2.4 (STM32F407VG)](https://github.com/foci-rs/foci/releases),
but the published installation guide currently walks through Ouroboros.

### Installation at a glance

1. Install the Katapult bootloader on the board (one-time setup).
2. Download and flash the matching FOCI firmware from [GitHub Releases](https://github.com/foci-rs/foci/releases).
3. Install the `klipper-foci` host module on the Klipper host.
4. Configure the board in `printer.cfg` and follow the [bring-up guide](https://foci.rs/getting-started/bring-up/).

Follow the complete [FOCI installation guide](https://foci.rs/getting-started/installation/)
for prerequisites and board-specific steps. For help after installation, see
[troubleshooting](https://foci.rs/troubleshooting/) and the
[G-code reference](https://foci.rs/gcode-reference/).

## Safety

This software controls real motion hardware. Improper configuration, electrical faults, or software bugs can cause sudden or uncontrolled motion, property damage, or injury.

The authors provide this software as-is, without warranty of any kind, express or implied. In no event shall the authors be liable for any damages, including but not limited to property damage, data loss, or personal injury, arising from the use or inability to use this software.

You are responsible for ensuring your installation is electrically safe, correctly wired, and compliant with local regulations. Keep clear of moving parts, and never leave an energized machine unattended without an independent way to cut motor power, such as an emergency stop.

## Developing FOCI

This repository ties together the per-component repos as submodules, so a single
`cargo build` builds the whole stack from local sources.

### Components

| Path | Repo | Purpose |
|---|---|---|
| `ankyra/` | [foci-rs/ankyra](https://github.com/foci-rs/ankyra) | Klipper protocol library |
| `shared/foci-usb-stm32/` | [foci-rs/foci-usb-stm32](https://github.com/foci-rs/foci-usb-stm32) | STM32 USB OTG CDC-ACM transport |
| `host/klipper-foci/` | [foci-rs/klipper-foci](https://github.com/foci-rs/klipper-foci) | Python Klipper extras module |
| `host/foci-tune/` | [foci-rs/foci-tune](https://github.com/foci-rs/foci-tune) | Browser-based tuning service |
| `shared/foci-tmc4671/` | [foci-rs/foci-tmc4671](https://github.com/foci-rs/foci-tmc4671) | TMC4671 chip driver |
| `shared/foci-klipper/` | [foci-rs/foci-klipper](https://github.com/foci-rs/foci-klipper) | Klipper MCU protocol framework |
| `shared/foci-firmware/` | [foci-rs/foci-firmware](https://github.com/foci-rs/foci-firmware) | Board-agnostic firmware: handlers, commissioning, trace |
| `boards/ouroboros-fw/` | [foci-rs/ouroboros-fw](https://github.com/foci-rs/ouroboros-fw) | Firmware binary for Ouroboros (STM32H723, two stepper channels) |
| `boards/openffboard-fw/` | [foci-rs/openffboard-fw](https://github.com/foci-rs/openffboard-fw) | Firmware binary for OpenFFBoard v1.2.4 (STM32F407VG) |
| `host/foci-trace/` | [foci-rs/foci-trace](https://github.com/foci-rs/foci-trace) | Host-side USB trace capture and analysis tooling |

### Build

```bash
git clone --recurse-submodules git@github.com:foci-rs/foci.git
cd foci

# Host-side workspace (default-members: foci-tmc4671 + foci-klipper + foci-usb-stm32 + foci-firmware)
cargo build --release
cargo test
cargo clippy -- -D warnings

# Embedded board binary
cargo build -p openffboard-fw --target thumbv7em-none-eabi --release

# Ankyra (its own workspace)
cargo check --manifest-path ankyra/Cargo.toml
```

## License

MIT OR Apache-2.0.
