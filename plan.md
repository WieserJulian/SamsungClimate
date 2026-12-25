# Plan: Local Control for Samsung Klimaanlage (OCF/CoAP)

## 🎯 Goal
Implement fully local control of the Samsung Air Conditioner (`192.168.1.125`) via the OCF (Open Connectivity Foundation) protocol over DTLS/CoAP, bypassing the SmartThings cloud dependency.

## 🔍 Current Status
- **Device IP:** `192.168.1.125`
- **Device Type:** `oic.d.airconditioner` (Samsung `AR50F24C1AHNEU`, "Samsung Room A/C")
- **Authentication Method:** OCF DTLS using a specific "Samsung Cloud Server" identity.
- **Bypass Key:** A client certificate containing the UUID `ab0b0ac4-aae9-4958-a04d-8ec36fe1b2f9` in the Subject DN (CN/OU/SAN) is trusted by the device's factory ACL.
- **Implementation:** Phase 1–4 complete, shipped as **v0.3.0** (`custom_components/samsung_ac_local/`).

## 📋 Phased Implementation Plan

### Phase 1: Credential Validation (Immediate) — ✅ done
- [x] **Generate Certificates:** Run `python3 scripts/generate_certs.py` to create the local bypass credentials.
- [x] **Verify Certificate Identity:** Use `openssl x509 -noout -subject -in certs/client_fullchain.pem` to ensure the UUID is correctly embedded.
- [x] **Network Probe (DTLS Test):** DTLS 1.2 handshake verified on port 49154; CoAP GET requests return `2.05 Content`.

### Phase 2: Protocol Implementation (Core Development) — ✅ done
- [x] **Robust DTLS/CoAP Client:** `api.py` wraps the `smartthings-local` library (`DtlsCoapSession` +
      `CertificateAuth`) — pure Python, no native dtls bindings needed. Async wrapper serializes requests
      with a lock, reconnects once on broken sessions, and maps errors to a small exception hierarchy.
- [x] **Resource Discovery:** Device verified via `/oic/d` (`oic.d.airconditioner` rt); port fallback
      49154 → 49155 → 49153 in `connect_ac()`; the working port is stored in the config entry.
- [x] **Command Mapping:** POST (CBOR) to the Samsung vendor resources:
    - power (on/off) → `/power/vs/0` `{"x.com.samsung.da.power": "On"|"Off"}`
    - `hvac_mode` → `/mode/vs/0` `{"x.com.samsung.da.modes": [mode]}` (Auto/Cool/Dry/Fan/Heat)
    - `target_temperature` → `/temperatures/vs/0` items body, quantized to the device increment
    - `fan_mode` → `/wind/strength/vs/0` codes 0–4 (auto/low/medium/high/turbo)
    - `swing_mode` → `/wind/direction/vs/0` (Fix/Up_And_Low/Left_And_Right/All)
    - `preset_mode` → `/mode/convenient/vs/0` (Sleep/Quiet/Smart/Speed)

### Phase 3: Home Assistant Integration (UI & Automation) — ✅ done
- [x] **State Synchronization:** `DataUpdateCoordinator` polls all six resources every 30 s;
      per-resource failures keep the last known values; `UpdateFailed` only when nothing is readable.
- [x] **Error Handling:** config flow validates with a live DTLS handshake; setup raises
      `ConfigEntryNotReady` on connection failure; entity setters convert client errors to
      `HomeAssistantError`; broken sessions are reconnected and retried once.
- [x] **Integration Testing:** verified against the real AC (reads of all resources, no-op writes
      answered `2.04` "unchanged", real fan change 3→2→3 with readback); 76 unit tests at 100% coverage.

### Phase 4: Zero-Configuration Setup — ✅ done (v0.3.0)
- [x] **Network Auto-Detection:** blank host triggers OCF multicast discovery (`GET /oic/res` to
      `224.0.1.187:5683` from every local interface). Multicast replies are only a detection signal
      (Samsung firmware truncates them at 1024 bytes); each candidate is read unicast for the full
      directory (device UUID, DTLS port, `oic.d.airconditioner` check) and identity (`/oic/d`).
      One hit connects directly, several show a picker, none re-shows the form.
      Live-verified: finds the AC in ~3 s, filters non-AC LAN responders.
- [x] **Auto-Generated Credentials:** blank cert/key fields generate the bypass certificate in
      memory at setup (`certs.py`, RSA 2048 / SHA-256 / 10 years, Samsung DN+SAN identity).
      `resolve_credentials()` reads given files or generates; half-filled pairs are rejected in the
      form. Live-verified: DTLS handshake + resource read with generated credentials.
- [x] **Config Flow Polish:** all fields optional, whitespace stripped, reauth shares the same
      logic (including discovery); 135 unit tests at 100% line coverage.

### Phase 5: Optimization & Deployment — 🔜 next
- [ ] **Resilience:** exponential backoff for reconnections if the device goes offline
      (HA's `ConfigEntryNotReady` retry already covers basic cases).
- [ ] **Deployment:** move the `custom_component` to the permanent Home Assistant configuration directory.
- [ ] Optional: OBSERVE-based updates instead of polling; additional sensors (outdoor temperature
      from `/mode/vs/0` options, filter state, …).

## 🛠️ Tools & Technologies
- **Language:** Python 3.12+
- **Libraries:** `smartthings-local` (CoAP-over-DTLS transport), `cbor2`, `Home Assistant Core`
- **Protocol:** CoAP (RFC 7252) over DTLS (RFC 6347), OCF resource model
- **Security:** OpenSSL for certificate management
