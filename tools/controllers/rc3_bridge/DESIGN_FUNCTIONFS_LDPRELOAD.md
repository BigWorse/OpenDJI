# Design sketch: rooted-goggles LD_PRELOAD tap + FunctionFS HID bridge

**Status:** design only. Nothing in this repository deploys this, opens a
device node, restarts a service, mounts FunctionFS, or sends USB/RF traffic.
Future deployment requires explicit owner approval and a recoverable bench
unit with props off and aircraft disconnected.

## 1. Data path

```
FPV RC3 --2.4 GHz GFSK--> goggles nRF52810 --SPI--> dji_gfsk_agent
                                                        |
                                 13-byte stick payload (RM 0x96 type 2 body)
                                                        v
                    LD_PRELOAD tap in dji_gfsk_agent (wrap memcmp len==13)
                    or non-consuming ptrace read tap (Riebart approach)
                                                        |
                                        local AF_UNIX SOCK_DGRAM (abstract)
                                                        v
                    bridge daemon: rc3_protocol.decode_* -> classify
                                   -> HidMapper -> VirtualGamepad watchdog
                                                        |
                                   FunctionFS HID interrupt-IN endpoint
                                                        v
                              USB host sees standard HID gamepad
```

No RC firmware change is needed for the FPV RC3 path: the goggles already
receive the 13-byte payloads. The bridge only reads what `dji_gfsk_agent`
already forwards and re-exports it as USB HID on the goggles gadget port.

## 2. Tap options (owner-gated on device)

1. **LD_PRELOAD on `memcmp` (public hambats approach)** — `dji_gfsk_agent`
   calls `memcmp(last, packet, 13)` in `gfsk_stick_fwd`; wrapping `memcmp` and
   copying the second argument when `n == 13` observes the stream without
   changing agent behavior. Caveats: any other 13-byte `memcmp` in that process
   could be seen (validate payloads with `decode_stick_payload` and range/mode
   checks); service restart is runtime-only and removed by reboot.
2. **Non-consuming `ptrace` read tap (public Riebart approach)** — observes the
   agent's own `read()` buffer from `/dev/slave_nrf52810_rx`, preserving the
   full 20-byte RM frame. Higher complexity/permissions and can only have one
   tracer per thread; direct second readers of the char device compete with the
   agent and are not safe.

Our reference decoder accepts both raw 13-byte payloads and full 20-byte RM
frames (`decode_stick_payload`, `decode_rm_frame`, `extract_rm_frame`). The tap
should preserve bytes unchanged; if only the 13-byte payload is available, the
RM checksum is not available, so classification should use payload-level checks
(flags bit 0, documented other0 body bytes, channel range union/strict profile,
and stick mode bits) and reject/quarantine uncertain records.

## 3. Bridge daemon behavior (in-memory first)

* Receive one datagram/frame at a time, preserve raw bytes in a bounded log.
* Classify: `stick` updates HID state; `other0`/`unknown`/`bad_checksum` do not
  alter stick values and do not refresh the watchdog.
* Run `VirtualGamepad` semantics with monotonic timestamps:
  * initial report is fail-safe neutral (sticks centered, throttle bottom, no
    buttons);
  * 11-byte HID reports carry Dial heartbeat flips every 8 fresh packets so a
    host that only reports changes still sees liveness;
  * if no fresh stick record arrives within the timeout (0.25 s default in this
    reference; tune only after measurement), emit one neutral report and stop
    updating until fresh sticks return.
* Never auto-arm or emit a non-neutral report on startup, decode error, or
  daemon shutdown.

## 4. FunctionFS HID gadget sketch (no code here)

Public hambats notes the tested goggles kernel has no `f_hid`, so the gadget is
implemented through **FunctionFS**:

1. Userspace daemon mounts/prepares a FunctionFS instance and writes a HID
   interface descriptor, HID descriptor and one interrupt-IN endpoint
   descriptor to `ep0` (endpoint address/name assigned by the gadget setup;
   placeholders only in this design).
2. Daemon answers HID class requests: `GET_DESCRIPTOR` (report/HID),
   `SET_IDLE`, `SET_PROTOCOL`, `GET_REPORT`, `GET_IDLE`, `GET_PROTOCOL`.
3. Gadget function is added next to the existing ACM/adb functions and the UDC
   is re-bound; the host re-enumerates and sees a standard gamepad. This is a
   disruptive gadget reconfiguration: only on a dedicated bench session with a
   documented restore path back to stock gadget configuration.
4. Input reports are 11 bytes matching `hid_map.Rc3HidReport.to_bytes()`:
   4 × `u16 LE` axes (`X,Y,Z,Rz`, 0..1600), buttons 1–8, buttons 9–16, Dial
   heartbeat. Default state is neutral; a watchdog timer in the daemon writes
   the neutral report on stale input.

Report-descriptor sketch (conceptual, must be validated against host enum):

```
Usage Page (Generic Desktop)
Usage (Gamepad), Collection (Application)
  Usage (X),  Logical Min 0, Logical Max 1600, Report Size 16, Report Count 4,
              Input (Data,Var,Abs)          # X,Y,Z,Rz
  Usage Page (Button), Usage Min 1, Usage Max 16,
              Logical Min 0, Logical Max 1, Report Size 1, Report Count 16,
              Input (Data,Var,Abs)
  Usage Page (Vendor Defined), Usage 0x01,
              Logical Min 0, Logical Max 255, Report Size 8, Report Count 1,
              Input (Data,Var,Abs)          # Dial heartbeat
End Collection
```

## 5. Safety/interlocks

* Props off, aircraft disconnected/off for all bench capture and HID tests.
* No RF transmission, no pairing/bind commands, no loader/OTA, no writes to
  controller/air-unit/goggles system partitions.
* Bounded capture windows and log sizes; restore non-persistent debug properties
  and stock gadget configuration after every session.
* Watchdog neutral on link loss, daemon crash/exit, malformed input, or host
  disconnect attempt; verify neutral before connecting any simulator/aircraft.
* No flight test until separate bench gates establish the air relay and FC
  acceptance; this bridge design does not prove the RC3→aircraft relay.
