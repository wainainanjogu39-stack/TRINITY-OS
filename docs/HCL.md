# Hardware Compatibility List and driver guide

**Tested hardware: none.** TRINITY has not been booted on physical hardware (the native kernel has one QEMU self-test log), so no device is listed as supported. This file is the template to fill from evidence; never add a row without a test date and log.

| Device | Firmware/version | Edition | Driver | Status | Known limits | Tested (date, log) |
|---|---|---|---|---|---|---|
| _(none yet)_ | | | | | | |

Status values: `untested`, `emulator-tested`, `hardware-tested`, `known-broken`.

## Linux Edition
Hardware support is whatever the Debian/Ubuntu kernel provides. TRINITY adds probes in `core/trinity_core/hardware.py` (Wi-Fi, Bluetooth, audio, brightness) that depend on system tools and are unverified on real devices.

## Native Edition: what exists
PCI enumeration (`dev/pci.c`), ACPI RSDP/MADT parser, serial, VGA text console, PS/2 keyboard, GPT. No USB, NVMe, AHCI, virtio, GPU, audio or NIC drivers.

## Writing a native driver
1. Implement `struct driver_ops` (`probe`, `start`, `stop`, optional `read`/`write`) from `include/driver.h`. `probe` must only inspect (never change) hardware and return negative errno when the device is not yours.
2. Register with `driver_register_match(name, ops, match, n)`; `{vendor, device, cls, subcls}` with `MATCH_ANY` wildcards.
3. The framework calls `device_autobind` for each PCI device; failures set `state = 2` and boot continues.
4. Validate everything read from a device (lengths, indices); treat DMA/MMIO input as hostile. Use UC mappings for MMIO.
5. Add host unit tests in `tests/unit/` and a QEMU test; then add an HCL row with the log.
