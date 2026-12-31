# RC Motion 3, RC3 identity and Neo 2 Manual-mode spoof path

**Status:** mixed — live Motion 3/Neo 2 link baseline, static binary
findings, and a designed-but-not-deployed goggles-side spoof mod. The air
relay and whether Neo 2 accepts Manual mode from a spoofed RC3 state remain
unproven. Complement to
[`n3-gfsk-motion3-re.md`](n3-gfsk-motion3-re.md) and
[`../../docs/guides/rc-and-motion-usb.md`](../../docs/guides/rc-and-motion-usb.md).

---

## 1. Link architecture

- Product codes: Motion 3 is `RC221` / module string `rc3221`; RC-N3 is
  `RC151B`; RC 2 is `RC331`. `WM169` (Avata) and `WM170` (DJI FPV) are
  aircraft codes, not controllers. See
  [`controller-gfsk-public-refs.md`](controller-gfsk-public-refs.md).
- The controller link is the `1403` GFSK / NRF52810 path handled by
  `dji_gfsk_agent`, **not** Sparrow2/Pigeon. Public FCC filing
  `SS3-TKMO324` for Motion 3: GFSK, 37 channels at 2 MHz spacing
  (`2402..2474 MHz`), 1/2 Mbps, SISO, 99 % BW 2.05 MHz at 2402 MHz.
- `dji_gfsk_agent::gfsk_stick_fwd` converts GFSK controller traffic into DUSS
  messages for host `0x1c00`:
  - `0x01/0x02`: 13-byte stick report carrying five 11-bit channel values;
  - `0x06/0x05`: 25-byte button/mode-change report.
- No peer/type/auth check was found in the agent path for this conversion.
- `dji_glasses` consumes these in `SpecialManager::specialRemoteControl`;
  `SpecialManager: channel_4` was observed updating live on N3 via
  `specialPushChannelsValueToEw()`.

## 2. AP↔modem and DUSS framing

- **Local `wl` frame** (AP↔GFSK modem, not the over-the-air PHY): SOF `0x69`
  local / `0x96` remote; `u16 total_len` at `+1`; `u16` additive checksum at
  `+3` over bytes `5..len-1`; `data_type` at `+5`; extra byte at `+6`;
  payload at `+7`. `data_type` 1 = event/forwarded DUSS, 2 = stick, 4 =
  pairing ack. No AEAD/MAC is checked at this layer.
- **`gfsk_stick_fwd`:** derives `stick mode = (*(u32*)(payload+9) >> 2) & 7`;
  handles modes `3`, `4`, `6`. Mode 6 also copies the full frame to `0x1c06`,
  then sends the 13-byte `0x01/0x02` to `0x1c00`; modes 3/4 rate-limit
  `0x01/0x02` to 50 ms. It checks neither peer state nor RC type.
- **DUSS `0x01/0x02` (`uav_action_virtual_rc_joystick`, 13 B):**
  `[0]` flags; `[1..8]` five 11-bit LE channels at bit offsets 0, 11, 22, 33,
  44 (raw 364..1684 normalized to 0..100 %); `[9]` bits 2..4 = stick mode;
  `[10..11]` state/record bits; `[12]` flags. `SpecialManager::specialRemoteControl`
  rejects any other length and branches on `getRCType()`; type 6 (`rc171`)
  takes the RC3 path, type 5 (`rc221`) the Motion 3/RC221 path.
- **DUSS `0x06/0x05` (`RC_PUSH_RC_PARAMETER`, 25 B):** five LE u16 channels at
  bytes 0..9 (centered `0x0400` = 1024), button/mode byte at 12 (bits 6..7
  record long/short, bits 4..5 C1, bits 2..3 C2, bit 1 mode 3-way bottom),
  rest zero/state. `RemoteControlManager::pushParameterCB` rejects if
  `isStandardController()` is true and does not require `isRCTypeValid()`.

## 3. Identity and gating

- Device identity comes from a DUSS `0x00/0xFF` `device_info` reply on
  `peer_host 0x0d01`, matched by `strstr` in `getFpvRCInfoSync`; no signature.
  Table: `rcjs170`→1, `rcss170`→2, `rcs231`→3, `rm220`→4, `rc221`→5,
  `rc171`→6. `updateRCInfo(type)` sets type + valid flag (`this[0x138]=1`).
- Observed Motion 3 reply on N3 build `38448`: `NAVI rc221 20240812|110759`
  → `RC_TYPE_RC221` (type 5), logged as `updateRCInfo ... 0 to 5`.
- The peer cache is a 40-byte record (`sta`, non-crypto name hash,
  `type/model`, 24-byte `sn`, flags). `query_peer_rc_info` runs about every
  1 s when empty; `query_peer_rc_ack` reads `ack_ret` at payload `+0x14`,
  `sn_len` at `+0x15`, SN at `+0x17`. The hash is an identifier key, not a
  signature.
- **Notation warning:** the GFSK peer log tuple `sn/hash-id/type/model/sta
  [..., 6, 1, 1]` is not the goggle `rc171` type-6 enum. Static RE shows
  `type=6` is hardcoded for a newly created peer and the byte logged as
  `model` is overwritten with the link status (`model=1` == `sta=1`).
  Motion 3 is selected by **stick mode 6 → `gfsk_special_stick_fwd_221`**;
  the UI `rc171` type 6 comes from the separate `device_info` string match.
  See [`n3-gfsk-motion3-re.md`](n3-gfsk-motion3-re.md).
- Pairing is DUSS `cmd_set 6, cmd_id 0x2f` op bytes: `0/4` status query,
  `1/5/6/7` start, `2` cancel, `3` get state; the agent sends `04 00 00 01`
  (start) / `04 00 00 02` (cancel) over the modem path and waits for a
  `data_type 4` ack with retry timer.
- Manual UI availability is gated by `DeviceRCInfo.Valid` plus RC category,
  not a signature check.
- Live linked Neo 2 baseline on the same N3: aircraft ID prefix
  `UAV-common_UAV-WA020-...`, `uav_current_product_type = 140`, battery 82 %,
  `RCSignalPercent=90` (`rc/rc2Gls/gls2Uav`), with Motion 3 in **stick mode
  6** at ~198–199 Hz.
- A spoofed RC3 path would inject `rc171` and use **stick mode 3**
  (`out[9]=0x0c`) rather than Motion 3 mode 6.

## 4. Manual-mode FC path (static)

- `FlyCtrlManager` sends `0x03/0xF9` parameter writes (`fswitch_selection_2_0`,
  `fpv_mode_type_0`, `manual_limit_enable_0`) and `0x03/0x2A 0x46`
  pre-switch confirm to FC host `0x0300`.
- No dedicated arm DUML command was found; arm/CSC is stick/button state.
- **Open blocker:** no goggles userspace sender to the aircraft was found in
  the inspected N3/G3 binaries. It is unproven whether RC3/Motion 3 sticks go
  directly to the aircraft or through a lower goggles/WLM/Sparrow2 relay, and
  whether Neo 2 accepts Manual mode from a spoofed goggle RC3 state.
- Safe discriminating test: props off, aircraft on the bench, compare
  behaviour with goggles powered off vs on.

## 5. Goggles-side RC3 spoof mod (not deployed)

A mod design in the parallel worktree hooks the goggle UI state:

- `RCProductTypeManager::getRCType` → 6
- `isRCTypeValid` → 1
- `isStandardController` → 0
- `RCConnectionHandler::getRcLinkStatus` → 1
- `GfskManager::getGfskState` → 4
- Inject 13-byte `0x01/0x02` via `SpecialManager::specialRemoteControl` at
  20 Hz when `/data/local/tmp/odji/neo2-rc-spoof-spoof` exists; kill file
  `rc-kill`.

Status: cross-built but **not deployed/tested on N3**. Treat all of the
above as static RE plus live baseline until a bench run proves the ingress,
relay and Neo 2 Manual acceptance.

## 6. Injection points and auth caveats

1. **Inside `dji_glasses`** (fits the existing `LD_PRELOAD` mod loader): hook
   `RCProductTypeManager::getRCType`/`isRCTypeValid`, `isStandardController`,
   `RCConnectionHandler::getRcLinkStatus`, `GfskManager::getGfskState`, and
   inject 13-byte `0x01/0x02` via `SpecialManager::specialRemoteControl`.
   This only affects the UI/side; it cannot by itself prove the air relay.
2. **Inside `dji_gfsk_agent`** (service-domain injection): hook
   `gfsk_stick_fwd` / `gfsk_link_mgr_*` and feed synthesized DUSS frames;
   bypasses SPI/modem/air framing. Needs a service-domain vector on G3/N3.
3. **Direct DUSS injection to `0x1c00`:** send `0x01/0x02`/`0x06/0x05` to
   `glass_service/gls_sdr`; blocked from adb `su` on G3 by LSM/shm/socket
   restrictions, so it requires a service-domain sender.

Authentication findings: the AP-side `gfsk_agent` verifies only local
`wl`/`v1` checksums; it does not see AEAD keys. The 1403 modem firmware
contains AES-CCM/ECB code, but whether the RC3↔goggles air frames use it,
whether pairing provisions keys, and whether a cloned RC3 SN/type is accepted
are **unverified** (no RC3 capture in the repo).

## 7. Bumblebee HID mapping (live, host side)

- Device: `OpenTX Jumper Bumblebee Joystick`, VID:PID `1209:4f54`, 24 buttons
  + 8 ABS axes `0–2048` (+ battery byte).
- `ABS_X/Y/Z/RX` → roll/pitch/throttle/yaw (CH1–4);
  `ABS_RY`/CH5 = SF latching = ARM; `ABS_RZ`/CH6 = SB three-position =
  N/S/M (`0/1024/2048`); buttons CH9–CH32.
- ELRS/LoRa cannot speak DJI's proprietary GFSK RC link, and the goggles have
  no SBUS/UART RC input; SBUS through the goggles is not a working path.

## 8. Ordered bench gates

1. **Air relay:** props off, real RC3 + goggles + Neo 2/transceiver on the
   bench. Capture sticks via the `dji_glasses` DUSS hook/WLM channels; power
   the goggles off to see whether RC3 still controls the aircraft. Use
   `tools/controllers/rc_watch.sh`, `dbg.gfsk_msg_*` props and the
   `tools/headtrack` DUSS-hook pattern.
2. **UI spoof on N3, no aircraft:** preload mod hooking `updateRCInfo`/
   `getRCType`/`isRCTypeValid`/`getRcLinkStatus`/`getGfskState` to force type
   6 + valid + link; inject 13-byte `0x01/0x02` via
   `SpecialManager::specialRemoteControl`; verify Manual/Custom Mode UI and
   neutral/stick callbacks.
3. **Bumblebee HID Gate 0/1:** capture Bumblebee HID report descriptor on PC;
   root N3 host-mode probe enumerating `/dev/input/eventN`; mod reads
   axes/buttons with config-driven mapping. N3/G3 have `usbhid`,
   `hid_generic`, `evdev`, `uinput` built in (no `joydev`/`hidraw`); N3
   USB-C OTG host mode is live-proven (`otg_state` 3→9, ADB drops). Do not
   use `keep_awake.sh` on N3; arm `/data/sysmode/ac103_disable_shutdown`.
4. **Integration, props off:** if the UI spoof works, link Neo 2/Digital
   Transceiver and test whether injected sticks + Manual `0x03/F9` params
   change FC mode/telemetry. If not, instrument WLM/SDRS/die lower layers to
   find the relay; do not fly.
5. **Safety gates before any motor/spin test:** no auto-arm, neutral on HID
   loss/watchdog, physical kill switch, bounded logging, verified backup and
   stock restore. No flight test until bench gates pass.
