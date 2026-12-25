# Samsung AC Local for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validate](https://github.com/WieserJulian/SamsungClimate/actions/workflows/validate.yml/badge.svg)](https://github.com/WieserJulian/SamsungClimate/actions/workflows/validate.yml)
[![Tests](https://github.com/WieserJulian/SamsungClimate/actions/workflows/tests.yml/badge.svg)](https://github.com/WieserJulian/SamsungClimate/actions/workflows/tests.yml)
![Version](https://img.shields.io/badge/version-0.3.0-blue.svg)

Custom integration (domain `samsung_ac_local`) for **Samsung Air Conditioners** with **fully local control** via CoAP-over-DTLS.
Everything stays in your LAN — no SmartThings cloud, no internet.

It talks to Samsung AC units that expose the OCF device model (`oic.d.airconditioner`) on a local CoAP-over-DTLS interface,
using the same vendor resources the official app uses (`x.com.samsung.da.*`).

- [Features](#features)
- [Installation](#installation)
- [Setup](#setup)
- [Devices and entities](#devices-and-entities)
- [How it works](#how-it-works)
- [Development](#development)

## Features

| Feature | Description |
|------------|-------------|
| **Local Control** | HVAC mode, target temperature, fan speed, swing and preset modes — all over your LAN. |
| **Auto-Detection** | Leave the host blank and the integration finds your AC on the network via OCF multicast discovery. |
| **Zero Configuration** | Leave the certificate fields blank and a working client certificate is generated automatically. |
| **State Sync** | Polls the device's OCF resources every 30 s and keeps Home Assistant in sync. |
| **Secure** | CoAP-over-DTLS with client certificate authentication; all communication is encrypted. |
| **Live Setup Validation** | The config flow performs a real DTLS handshake before saving anything, and falls back to alternate Samsung ports (49155/49153) automatically. |
| **Resilient** | Broken DTLS sessions are transparently reconnected and retried once; per-resource failures keep the last known values. |

> **Warning: you are changing the settings of a real device.**
> Every command sent via the integration is a live instruction. A wrong command or setting can affect
> your device behavior. Change only what you understand, and consider monitoring the device status.

## Installation

### HACS (custom repository)

1. Open **HACS** in Home Assistant.
2. Three dots (top and right), **Custom repositories**.
3. Repository: `https://github.com/WieserJulian/SamsungClimate`, Type: **Integration**, **Add**.
4. Search for **Samsung AC Local** in HACS, open it, **Download**.
5. **Restart Home Assistant.**
6. Continue with [Setup](#setup).

### Manual

1. Copy the folder `custom_components/samsung_ac_local` of this repository to `<your HA config>/custom_components/samsung_ac_local`.
2. Restart Home Assistant.

Requires Home Assistant 2025.1.0 or newer. The Python dependencies (`smartthings-local`, `cbor2`,
`cryptography`, `ifaddr`) are declared in the integration manifest and installed by Home Assistant automatically.

## Setup

**Settings, Devices & services, Add integration, "Samsung AC Local".**

Every field is optional — the default (all blank) is the fastest path:

| Field | Value |
|-------|-------|
| Host | IP address of the Samsung AC (e.g. `192.168.1.125`). **Leave blank to search the network automatically.** |
| Port | CoAP-over-DTLS port (default `49154`; `49155`/`49153` are tried automatically). Discovery fills this in when it finds the AC. |
| Client certificate | Path to the client certificate PEM, relative to your HA config dir (e.g. `certs/client_fullchain.pem`). **Leave blank to generate one automatically.** |
| Client key | Path to the client key PEM, relative to your HA config dir (e.g. `certs/client.key`). **Leave blank to generate one automatically.** |

### Automatic network detection

With a blank host, the integration sends an OCF discovery request (`GET /oic/res` to the CoAP
multicast group `224.0.1.187:5683`) from every local network interface, verifies each responder
unicast, and lists the air conditioners it finds (name, IP and DTLS port). With one AC found it
connects directly; with several it shows a picker. If nothing answers, enter the IP manually.

> **Note:** discovery uses LAN multicast. If Home Assistant runs in Docker with bridge networking
> (or on a different VLAN/subnet than the AC), multicast may not reach the AC — enter the IP
> address manually in that case. Home Assistant OS and most host-network setups work out of the box.

### Automatic certificates

With blank certificate fields, the integration generates a client certificate in memory at setup
(RSA 2048, self-signed, 10 years validity) carrying the Samsung bypass identity the device's
factory ACL trusts. Nothing is written to disk and no manual certificate steps are needed.
Provide your own certificate/key pair only if you already have one (e.g. from
`scripts/generate_certs.py`); both fields must be filled or both blank.

The connection details are verified with a live DTLS handshake while the form is still open, so a
wrong host, port or certificate is rejected immediately instead of producing a broken entry.

### What happens on the first start

1. The integration resolves the credentials (reads the PEM files, or generates them) and connects
   to the AC over DTLS.
2. It verifies the device really is an air conditioner (`oic.d.airconditioner`) and registers it
   in the device registry with its name, model and serial number.
3. A coordinator starts polling the AC's resources and creates the climate entity.

## Devices and entities

### Devices

| Device | Example | Contains |
|--------|---------|----------|
| **Samsung AC** | `Samsung Room A/C` | One climate entity, named after the device. |

### Entities

| Entity | What it is |
|--------|------------|
| `climate.samsung_ac_...` | Climate entity: on/off, HVAC mode (auto/cool/dry/fan/heat), target temperature, fan speed, swing, presets. |

## How it works

- **CoAP-over-DTLS.** The integration uses the `smartthings-local` library to open an encrypted
  DTLS 1.2 session to the AC (port 49154 by default) and exchanges CoAP requests/responses.
- **Discovery.** A plaintext CoAP multicast probe (`GET /oic/res` to `224.0.1.187:5683`) finds
  candidates; each is then read unicast for its full resource directory and identity. Samsung
  firmware truncates the multicast reply, so the unicast read is what decides.
- **Samsung OCF resources.** State and commands live in the device's vendor resources:
  `/power/vs/0`, `/mode/vs/0`, `/mode/convenient/vs/0`, `/temperatures/vs/0`,
  `/wind/strength/vs/0` and `/wind/direction/vs/0`.
- **State synchronization.** A `DataUpdateCoordinator` reads all resources every 30 seconds;
  individual failures keep the last known values instead of marking the entity unavailable.
- **Direct control.** Climate commands are written back as CBOR bodies to the same resources,
  e.g. turning the AC off posts `{"x.com.samsung.da.power": "Off"}` to `/power/vs/0`.

## Development

```bash
pip install -r requirements_test.txt
PYTHONPATH=. pytest
```

The project is configured with `ruff` for linting and `pytest` for testing (100% coverage required).

## Disclaimer and license

This is an independent community project. It is **not affiliated with, endorsed by or supported by Samsung**. You use it at your own risk.

Licensed under the [MIT License](LICENSE).
