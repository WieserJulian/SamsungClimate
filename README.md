# Samsung Klimaanlage Local Control Project

This project aims to implement local control for Samsung air conditioners using the OCF (Open Connectivity Foundation) protocol over DTLS/CoAP.

## Findings

- **Device IP:** `192.168.1.125`
- **Device Type:** `oic.d.airconditioner` (OCF)
- **Protocol:** CoAP over DTLS on UDP.
- **Security Model:**
  - The device uses DTLS for secure communication.
  - It trusts a specific "Samsung Cloud Server" UUID.
  - Any client certificate containing this UUID in its Subject DN (CN, OU, or SAN) is granted access (perm=31) via the device's factory-baked ACL.
- **Target UUID:** `ab0b0ac4-aae9-4958-a04d-8ec36fe1b2f9`
- **Discovery:** The secure port can be found by querying the device on port `5683` for the `/oic/res` resource. It typically responds on a port in the `49152-49160` range.

## Strategy

We will implement a Home Assistant custom component that:
1. Generates (or accepts) the necessary client certificates.
2. Establishes a DTLS-CoAP session with the device.
3. Controls features like Power, HVAC Mode (Cool, Heat, Dry, Fan), Temperature, Fan Speed, and Swing.

## Resources
- [karelkryda/ha-samsung-ac-local](https://github.com/karelkryda/ha-samsung-ac-local)
- [bonzanni/ha-samsung-ac-windfree](https://github.com/bonzanni/ha-samsung-ac-windfree)
- [QuiteYellow/SmartThings-Local](https://github.com/QuiteYellow/SmartThings-Local)
