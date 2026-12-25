# Samsung AC Local for Home Assistant
 
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validate](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/validate.yml/badge.svg)](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/validate.yml)
[![Tests](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/tests.yml/badge.svg)](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/tests.yml)
![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)
 
Custom integration (domain `samsung_ac_local`) for **Samsung Air Conditioners** (local control via CoAP/DTLS).
Everything is **local** (HTTP/CoAP in your LAN, no cloud).
 
It is developed to communicate with Samsung AC units that expose a local CoAP interface (typical for OCF-compliant devices).
 
- [Features](#features)
- [Installation](#installation)
- [Setup](#setup)
- [Devices and entities](#devices-and-entities)
- [How it works](#how-it-works)
- [Development](#development)
 
## Features
 
| Feature | Description |
|------------|-------------|
| **Local Control** | Send HVAC mode and temperature commands directly over your LAN. |
| **State Sync** | The integration monitors the device state and updates Home Assistant automatically. |
| **Secure** | Uses DTLS (Datagram Transport Layer Security) to ensure all communication is encrypted. |
| **Discovery** | Automatically discovers the proper secure port on the device. |
 
> **Warning: you are changing the settings of a real device.**
> Every command sent via the integration is a live instruction. A wrong command or setting can affect
> your device behavior. Change only what you understand, and consider monitoring the device status.
 
## Installation
 
### HACS (custom repository)
 
1. Open **HACS** in Home Assistant.
2. Three dots (top right), **Custom repositories**.
3. Repository: `https://github.com/WieserJulian/samsung`, Type: **Integration**, **Add**.
4. Search for **Samsung AC Local** in HACS, open it, **Download**.
5. **Restart Home Assistant.**
6. Continue with [Setup](#setup).
 
### Manual
 
1. Copy the folder `custom_components/samsung_ac_local` of this repository to `<your HA config>/custom_components/samsung_ac_local`.
2. Restart Home Assistant.
 
Requires Home Assistant 2025.1.0 or newer. No extra Python packages are needed.
 
## Setup
 
**Settings, Devices & services, Add integration, "Samsung AC Local".**
 
| Field | Value |
|-------|-------|
| Host | IP address of the Samsung AC |
| Cert PEM | Path or content of the client certificate |
| Key PEM | Path or content of the client key |
 
### What happens on the first start
 
1. The integration attempts to connect to the device using the provided certificates.
2. It performs a discovery process to find the correct secure CoAP port.
3. It monitors the device properties (temperature, mode) via the discovered URI.
 
## Devices and entities
 
### Devices
 
| Device | Example | Contains |
|--------|---------|----------|
| **Samsung AC** | `Samsung AC` | Temperature, HVAC mode, and other properties exposed by the device. |
 
### Real entity ids
 
| Entity | What it is |
|--------|------------|
| `sensor.samsung_ac_...` | Temperature sensor (read-only) |
| `climate.samsung_ac_...` | Climate entity (controllable) |
| `switch.samsung_ac_...` | Power/On-Off state |
 
## How it works
 
- **Local Communication over CoAP.** The integration uses the CoAP protocol to communicate with the device. 
- **Secure DTLS.** All communication is encrypted using the provided DTLS certificates.
- **State Synchronization.** The integration polls the device properties and updates the Home Assistant entity state.
- **Direct Control.** Commands are sent directly to the device's property endpoints (e.g., `/device/0/properties/target_temperature`).
 
## Development
 
```bash
pip install -r requirements_test.txt
PYTHONPATH=. pytest
```
 
The project is configured with `ruff` for linting and `pytest` for testing.
 
## Disclaimer and license
 
This is an independent community project. It is **not affiliated with, endorsed by or supported by Samsung**. You use it at your own risk.
 
Licensed under the [MIT License](LICENSE).
