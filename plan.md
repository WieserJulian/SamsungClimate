# Plan: Local Control for Samsung Klimaanlage (OCF/CoAP)

## 🎯 Goal
Implement fully local control of the Samsung Air Conditioner (`192.168.1.125`) via the OCF (Open Connectivity Foundation) protocol over DTLS/CoAP, bypassing the SmartThings cloud dependency.

## 🔍 Current Status
- **Device IP:** `192.168.1.125`
- **Device Type:** `oic.d.airconditioner`
- **Authentication Method:** OCF DTLS using a specific "Samsung Cloud Server" identity.
- **Bypass Key:** A client certificate containing the UUID `ab0b0ac4-aae9-4958-a04d-8ec36fe1b2f9` in the Subject DN (CN/OU/SAN) is trusted by the device's factory ACL.
- **Implementation Scaffolding:** Completed.
    - `scripts/generate_certs.py` (Certificate generation)
    - `custom_components/samsung_ac_local/` (HA integration skeleton)

## 📋 Phased Implementation Plan

### Phase 1: Credential Validation (Immediate)
- [ ] **Generate Certificates:** Run `python3 scripts/generate_certs.py` to create the local bypass credentials.
- [ ] **Verify Certificate Identity:** Use `openssl x509 -noout -subject -in certs/client_fullchain.pem` to ensure the UUID is correctly embedded.
- [ ] **Network Probe (DTLS Test):** Attempt a DTLS handshake or a CoAP GET request to `/oic/sec/acl` using a manual script or `aiocoap` to verify the certificate is actually accepted (expecting `2.05 Content` rather than `4.01 Unauthorized`).

### Phase 2: Protocol Implementation (Core Development)
- [ ] **Robust DTLS/CoAP Client:** Refine `api.py` to correctly use `aiocoap` with the generated PEM files for a secure DTLS context.
- [ ] **Resource Discovery:** Implement automated discovery of the secure CoAP port (searching the `49152-49160` range) and mapping the resource paths (e.g., `/device/0/properties`).
- [ ] **Command Mapping:** Map specific CoAP `PUT` payloads to Home Assistant climate commands:
    - `hvac_mode` $\rightarrow$ `PUT` to temperature/mode resource.
    - `target_temperature` $\rightarrow$ `PUT` with numeric payload.
    - `fan_mode` / `swing` $\rightarrow$ `PUT` to respective resources.

### Phase 3: Home Assistant Integration (UI & Automation)
- [ ] **State Synchronization:** Implement a polling or `OBSERVE` loop in `climate.py` to keep the HA UI in sync with the physical AC state.
- [ ] **Error Handling:** Add logic to handle network timeouts, DTLS handshake failures, and "Device Busy" responses.
- [ ] **Integration Testing:** Test the integration with the actual AC unit to ensure commands (Cool, Heat, Power) work without latency issues.

### Phase 4: Optimization & Deployment
- [ ] **Resilience:** Implement exponential backoff for reconnections if the device goes offline.
- [ ] **Deployment:** Move the `custom_component` to the permanent Home Assistant configuration directory.

## 🛠️ Tools & Technologies
- **Language:** Python 3.12+
- **Libraries:** `aiocoap[dtls]`, `cryptography`, `Home Assistant Core`
- **Protocol:** CoAP (RFC 7252) over DTLS (RFC 6347)
- **Security:** OpenSSL for certificate management
