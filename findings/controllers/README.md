# Controllers and RC tracks

[All findings](../README.md) · [Protocols and USB](../protocol/README.md)

Goggles-side controller identity/simulation notes. Host-side offline tools
live under `tools/controllers/`.

| Document | Summary | Status |
|---|---|---|
| [`goggles-ui-spoof-assessment.md`](goggles-ui-spoof-assessment.md) | Goggles UI/state spoof (`mod_neo2_rc_spoof`): verified `libapp_util.so` hook offsets/symbols, `SpecialManager::specialRemoteControl` side effects, ARM/failsafe gate, offline simulator and explicit UI-vs-radio limits | STATIC/cross-built, not deployed/tested on goggles |
