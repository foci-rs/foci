---
title: Installation
description: Install FOCI firmware on an Ouroboros board.
---

This page covers a from-scratch install of FOCI on an Ouroboros
(STM32H723ZG) board wired to a Klipper host running on a Raspberry Pi. Four
steps:

1. Flash the [Katapult](https://github.com/Arksine/katapult) bootloader onto
   the board (one-time, over USB DFU).
2. Download and flash the FOCI firmware through Katapult.
3. Install the foci-tune tuning service.
4. Install the `klipper-foci` host module.

## Prerequisites

- The Ouroboros board's USB port connected to the Pi.
- SSH access to the Pi.
- `dfu-util`, `git`, and a `gcc-arm-none-eabi` toolchain on the Pi (Klipper's
  own setup already installs the ARM toolchain; if you built Klipper's MCU
  firmware on this Pi before, you have it):

  ```sh
  # Install the DFU flashing tool and build dependencies
  sudo apt update
  sudo apt install -y dfu-util git build-essential
  ```

## 1. Installing Katapult on the Ouroboros

Katapult is the USB bootloader FOCI's flashing tooling talks to. It's flashed
once, directly to the STM32H723 over its ROM DFU bootloader; after that,
updating FOCI itself never needs DFU again.

### Build Katapult

On the Pi:

```sh
# Fetch Katapult and open its build configuration menu
git clone https://github.com/Arksine/katapult ~/katapult
cd ~/katapult
make menuconfig
```

Configure the menu with the settings below. This is the exact configuration
validated against Ouroboros hardware:

![Katapult menuconfig screen showing the Ouroboros configuration](../../../assets/docs/katapult-menuconfig.png)

`USB ids` and `Build Optimization Override` are left at their stock defaults;
nothing to change there.

| Setting | Value |
|---|---|
| Micro-controller Architecture | STMicroelectronics STM32 |
| Processor model | STM32H723 |
| Build Katapult deployment application | 128KiB bootloader |
| Clock Reference | 25 MHz crystal |
| Communication interface | USB (on PA11/PA12) |
| Application start offset | 128KiB offset |
| GPIO pins to set on bootloader entry | (blank) |
| Support bootloader entry on rapid double click of reset | enabled |
| Enable bootloader entry on button (or gpio) state | disabled |
| Enable Status LED | enabled |
| Status LED GPIO Pin | `PA15` |

Save and exit, then build:

```sh
# Rebuild against the saved config
make clean
make -j4
```

### Put the board in DFU mode and flash

1. On the Ouroboros board, hold the **BOOT** button, tap **RESET**, then
   release **BOOT**. This drops the STM32H723 into its ROM DFU bootloader.
2. Confirm it enumerated as a DFU device:

   ```sh
   lsusb | grep -i "0483:df11"
   ```

   You should see a line like `Bus 001 Device 004: ID 0483:df11
   STMicroelectronics STM Device in DFU Mode`. If nothing shows up, repeat
   the BOOT+RESET sequence. It's timing-sensitive.
3. Flash Katapult:

   ```sh
   sudo dfu-util -a 0 -s 0x08000000:leave -D ~/katapult/out/katapult.bin -d 0483:df11
   ```
4. After it leaves DFU, confirm Katapult is running:

   ```sh
   ls /dev/serial/by-id/ | grep katapult
   ```

   You should see something like
   `usb-katapult_stm32h723xx_<serial>-if00`. If nothing shows up, double-tap
   **RESET**. Katapult's double-reset entry (enabled above) also drops it
   back into the bootloader if the `leave` reset didn't fully take. This is
   a one-time step. Katapult stays resident even as you reflash FOCI
   itself.

## 2. Downloading and flashing the firmware

FOCI release builds are published as GitHub Release assets on
[`foci-rs/foci`](https://github.com/foci-rs/foci/releases), named
`ouroboros-fw-v<version>.bin`.

The six active diagnostic test commands (see the G-code reference) are
compiled out of these images. To use them, build the firmware yourself
with the `diagnostics` feature:

```sh
cargo build -p ouroboros-fw --release --target thumbv7em-none-eabihf --features diagnostics
cargo build -p openffboard-fw --release --target thumbv7em-none-eabi --features diagnostics
```

On firmware built without the feature, the `FOCI_*_TEST` commands are not
registered, and `klipper-foci-diagnostics` logs one line at connect naming
the missing commands.

With Katapult already resident on the board (step 1), flashing FOCI itself
never needs DFU or the BOOT/RESET buttons again. Katapult's own
`flashtool.py` handles it over the serial connection.

### Download

On the Pi:

1. Look up the latest release's version tag:

   ```sh
   FOCI_VERSION=$(curl -s https://api.github.com/repos/foci-rs/foci/releases/latest \
     | grep -Po '"tag_name": *"v\K[^"]+')
   ```

2. Download the firmware binary and its checksum into your home directory
   (the flash step below reads it from there), then verify it:

   ```sh
   cd ~
   curl -LO "https://github.com/foci-rs/foci/releases/download/v${FOCI_VERSION}/ouroboros-fw-v${FOCI_VERSION}.bin"
   curl -LO "https://github.com/foci-rs/foci/releases/download/v${FOCI_VERSION}/ouroboros-fw-v${FOCI_VERSION}.bin.sha256"

   sha256sum -c "ouroboros-fw-v${FOCI_VERSION}.bin.sha256"
   ```

### Flash

1. Find the Katapult device:

   ```sh
   ls /dev/serial/by-id/ | grep katapult
   ```

2. Flash the downloaded `.bin`:

   ```sh
   python3 ~/katapult/scripts/flashtool.py \
     -d /dev/serial/by-id/usb-katapult_stm32h723xx_<serial>-if00 \
     -f ~/ouroboros-fw-v${FOCI_VERSION}.bin \
     -v
   ```

   `flashtool.py` connects to the bootloader, writes the application, and
   verifies it against a SHA1 of the written flash. A `Flash Success` (or
   `Programming Complete`, depending on the Katapult version) line at the end
   means the board is now running FOCI and will enumerate as a Klipper MCU.

3. Confirm the board enumerates as FOCI/Klipper, not Katapult:

   ```sh
   ls /dev/serial/by-id/ | grep -i foci
   ```

   Note down this `/dev/serial/by-id/...` path. You'll need it for the
   `[foci <stepper>]` section in your printer config.

To reflash later, for a firmware update, repeat the Download and Flash
steps. Katapult is already there waiting.

Update the host wheels and the firmware together. An older host ignores
the plant gain value that newer firmware reports, and a newer host
against older firmware reports it as unavailable.

## 3. Installing foci-tune

foci-tune is the service you tune with later. It runs on the Pi next to
Klipper and Moonraker and has a browser UI. Run this on the printer's Pi
as your normal user, not root, while no print is active:

```sh
curl -sL https://raw.githubusercontent.com/foci-rs/foci-tune/main/install.sh | bash
```

This installs foci-tune into `~/foci-tune`, sets it up as a systemd service
and registers it with Moonraker's `update_manager`, like the Klipper module
below.

:::caution
- The installer runs `sudo`, so it may ask for your password.
- It restarts Moonraker.
- Updates from Mainsail or Fluidd restart the foci-tune service, even in the
  middle of a tuning run. Update only when no run is active.
:::

When it finishes, open `http://<pi-address>:7130`. See
[Tuning](/getting-started/tuning/) for how to use it. The service moves the
toolhead when you start a run, so read that page before your first tune.

## 4. Installing the FOCI Klipper module

FOCI needs a small Python module (`klipper-foci`) installed into Klipper's
`klippy-env` so Klipper knows how to talk to the FOCI MCU. Run this on the
printer's Pi:

```sh
curl -sL https://raw.githubusercontent.com/foci-rs/foci/main/install.sh | bash
```

This detects Kalico vs. mainline Klipper, installs the package from the
release page, places the loader shim in the right `klippy/extras` (or
`klippy/plugins`) directory, and registers it with Moonraker's
`update_manager` so it keeps itself updated going forward.

Restart the Klipper service after installing. `FIRMWARE_RESTART` only resets
the MCU; it does not reload Klipper's Python modules. A newly installed
module needs the full service restart:

```sh
sudo systemctl restart klipper
```

Continue with [Configuration](/getting-started/configuration/) to add the
board to `printer.cfg`.

## Upgrading from FOCI_AUTOTUNE

The `FOCI_AUTOTUNE` command and its `autotune_*` options are removed.
foci-tune is the only tuning path. `FOCI_SETUP` now stores its gains
straight into `pid_velocity_p`, `pid_velocity_i`, `pid_position_p`,
`pid_position_i` and `pid_velocity_limit` (plus the inner `pid_flux_*` and
`pid_torque_*` gains and the `identified_*` values) and writes
`commissioning_status: commissioned` and `commissioning_profile`. There
are no `commissioned_*` options and no `tuned` status any more. A
commissioned stepper runs on its `pid_*` values, so a foci-tune result
pasted over the four gain keys takes effect after a restart with nothing
else to set.

After upgrading, re-run `FOCI_SETUP` and `SAVE_CONFIG` on every FOCI
stepper. Until you do, a printer that still carries the old options
starts that stepper uncommissioned, and its motor cannot be enabled.

From 0.5.0 FOCI no longer reads these options, so Klipper stops at startup
with "option is not valid in section" if one is left in a `[foci ...]`
section. Delete them from `printer.cfg`, from any file it includes and from
the `SAVE_CONFIG` block:

- `autotune_status`, `autotune_profile`, `autotune_mode`
- `autotune_probed_velocity_mrev_s`, `autotune_d_eq_q`,
  `autotune_confidence_q`
- `autotune_band_lower_percent`, `autotune_band_upper_percent`,
  `autotune_band_position_q`
- `autotune_position_bound_units`, `autotune_position_homing_peak_units`,
  `autotune_position_motion_cruise_units`,
  `autotune_position_velocity_ceiling_reached`,
  `autotune_position_peak_velocity_mrev_s`
- `commissioned_velocity_p`, `commissioned_velocity_i`,
  `commissioned_position_p`, `commissioned_position_i`,
  `commissioned_velocity_limit`
