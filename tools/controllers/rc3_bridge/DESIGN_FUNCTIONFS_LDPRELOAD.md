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
                         filesystem AF_UNIX SOCK_DGRAM (private dir, 0600)
                                                        v
                    bridge daemon: rc3_protocol.classify_stick_payload
                                   -> strict mode-3 / flags / range gate
                                   -> HidMapper -> VirtualGamepad watchdog
                                                        |
                                   FunctionFS HID interrupt-IN endpoint
                                                        v
                              USB host sees standard HID gamepad
```

No RC firmware change is needed for the FPV RC3 path: the goggles already
receive the 13-byte payloads. The bridge only reads what `dji_gfsk_agent`
already forwards and re-exports it as USB HID on the goggles gadget port.
The RC3 path accepts protocol mode 3 (`rc171`) only; mode 6 (Motion 3) needs a
separate mapper and must not be silently mapped as RC3.

## 2. Tap options (owner-gated on device)

1. **LD_PRELOAD on `memcmp` (public hambats approach)** — `dji_gfsk_agent`
   calls `memcmp(last, packet, 13)` in `gfsk_stick_fwd`; wrapping `memcmp` and
   copying the second argument when `n == 13` observes the stream without
   changing agent behavior. Caveats: any other 13-byte `memcmp` in that process
   could be seen; validate every datagram with `classify_stick_payload` (flags
   bit 0 clear, protocol mode 3, channels inside the selected strict range,
   other0 payload signature rejected). Service restart is runtime-only and
   removed by reboot.
2. **Non-consuming `ptrace` read tap (public Riebart approach)** — observes the
   agent's own `read()` buffer from `/dev/slave_nrf52810_rx`, preserving the
   full 20-byte RM frame (checksum + header + body). Higher complexity/
   permissions and can only have one tracer per thread; direct second readers
   of the char device compete with the agent and are not safe.

Our reference decoder accepts both raw 13-byte payloads and full 20-byte RM
frames (`classify_stick_payload`, `decode_stick_payload`, `decode_rm_frame`,
`extract_rm_frame`). The tap must preserve bytes unchanged. If only the
13-byte payload is available, the RM checksum is unavailable, so use
`classify_stick_payload` (flags/mode/range/other0 gate); if the full RM frame
is available, additionally require a valid u16 checksum and RM data_type 2.

## 3. Authenticated local IPC (no abstract socket)

Do **not** use an abstract AF_UNIX name: it is global in the network namespace
and has no filesystem permission check, so another process in the same
namespace could inject fake 13-byte payloads into a root/service daemon.

Use instead:

* a filesystem AF_UNIX `SOCK_DGRAM` socket in a service-private directory owned
  by the tap/bridge service uid, directory mode `0700`, socket mode `0600`;
* verify the peer with `SO_PEERCRED` (expected uid/pid of the tap) and, where
  available, the peer SELinux domain/context; whitelist only the tap process,
  reject/log unknown senders without blocking the receive loop;
* cap datagram size (expect 13 or 20 bytes; reject anything larger than a small
  fixed limit such as 64 bytes), use a bounded receive queue/drop counter and
  rate limiting, and never trust sender-provided lengths;
* bind kill-switch/neutral semantics to socket loss: EOF/receive error, tap
  restart, or missing heartbeat causes the watchdog/supervisor path to
  neutralise or disconnect the HID gadget. A root process in the same domain
  can still inject; service-domain isolation, owner-gated bench use, and the
  strict classifier are the remaining defense-in-depth layers.

## 4. Bridge daemon behavior (in-memory first)

* Receive one datagram/frame at a time, preserve raw bytes in a bounded log.
* Classify with strict defaults (`protocol_mode_bits == 3`, flags bit 0 clear,
  channels 364..1684, other0 payload signature rejected, RM data_type 2 and
  valid checksum when available). Public hambats endpoints 192..1792 are an
  explicit diagnostic/calibration opt-in only, not the HID default.
* `stick` updates HID state; `other0`/`unknown`/`bad_checksum`/malformed do
  **not** alter stick values and do **not** refresh the watchdog. Malformed or
  unknown input is rejected; the last good value is held only until the
  watchdog timeout expires, never treated as a newly accepted target.
* Run `VirtualGamepad` semantics with monotonic timestamps:
  * startup/`start()` emits the fail-safe neutral report (sticks centered,
    throttle bottom, no buttons) and resets counters;
  * 11-byte HID reports carry Dial heartbeat flips every 8 fresh accepted
    packets so a host that only reports changes still sees liveness;
  * if no fresh accepted stick record arrives within the timeout (0.25 s
    default in this reference; tune only after measurement), emit one neutral
    report and latch neutral until fresh sticks return.
* Never auto-arm or emit a non-neutral report on startup, decode error, or
  daemon shutdown.

## 5. Crash/exit neutral: external supervisor + UDC failsafe

A timer inside the bridge daemon **cannot** send neutral after the daemon
crashes, hangs, or exits: the process that owns the timer is gone. HID hosts
also have no guaranteed neutral-on-silence timeout; they may retain the last
report or simply stop receiving updates, so the design must not promise
neutral-on-crash from an in-process watchdog.

Required external failsafe (owner-gated, before any bench deploy):

1. **Independent supervisor** — a separate small process or init/service
   manager (different process/PID and ideally different SELinux domain) that
   monitors a heartbeat from the bridge daemon over a pipe/socket with a bounded
   timeout. The supervisor owns the fail-safe action, not the daemon.
2. **Neutral or disconnect action** — on missed heartbeat/daemon death/socket
   loss the supervisor must either:
   * write the 11-byte neutral report through a FunctionFS interrupt-IN path it
     controls (preferred; requires descriptor/endpoint ownership design so the
     daemon cannot be the only writer), or
   * soft-disconnect/unbind the UDC/gadget so the host removes the HID device
     (subsequent bind must start from the neutral report).
3. **Control/recovery path** — UDC unbind/rebind disrupts USB composition and
   drops USB-ADB/gadget ACM, so a bench setup cannot rely on that same USB link
   to recover. Document an alternative control path (physical access/power
   cycle, separate serial/UART or network console, or a bench host that can
   power-cycle the goggles) and a verified stock-gadget restore before testing.
   Prefer the supervisor-owned neutral-write path when a stable recovery link
   is required.
4. **Startup ordering** — bind/expose HID only after the daemon reports an
   initial neutral report and the supervisor sees healthy heartbeats; if the
   daemon dies during startup or fails to reach neutral, keep the gadget
   unbound/neutral.
5. **Socket/tap kill-switch** — loss of the authenticated tap socket or
   supervisor heartbeat trips neutral/disconnect.

## 6. FunctionFS HID gadget sketch (no code here)

Public hambats notes the tested goggles kernel has no `f_hid`, so the gadget is
implemented through **FunctionFS**:

1. Userspace daemon/supervisor mounts/prepares a FunctionFS instance and writes
   a HID interface descriptor, HID descriptor and one interrupt-IN endpoint
   descriptor to `ep0` (endpoint address/name assigned by the gadget setup;
   placeholders only in this design).
2. Handler answers HID class requests: `GET_DESCRIPTOR` (report/HID),
   `SET_IDLE`, `SET_PROTOCOL`, `GET_REPORT`, `GET_IDLE`, `GET_PROTOCOL`.
3. Gadget function is added next to the existing ACM/adb functions and the UDC
   is re-bound; the host re-enumerates and sees a standard gamepad. This is a
   disruptive gadget reconfiguration: only on a dedicated bench session with a
   documented restore path back to stock gadget configuration and an alternate
   control/recovery path (see §5).
4. Input reports are 11 bytes matching `hid_map.Rc3HidReport.to_bytes()`:
   4 × `u16 LE` axes (`X,Y,Z,Rz`, 0..1600), buttons 1–8, buttons 9–16, Dial
   heartbeat. Default state is neutral; the external supervisor writes neutral
   on stale input/daemon death.

Report-descriptor sketch (validate with a HID descriptor parser and host
enumeration before any implementation; not yet validated):

```
Usage Page (Generic Desktop)
Usage (Gamepad), Collection (Application)
  Usage (X),  Logical Min 0, Logical Max 1600, Report Size 16, Report Count 1,
              Input (Data,Var,Abs)
  Usage (Y),  Logical Min 0, Logical Max 1600, Report Size 16, Report Count 1,
              Input (Data,Var,Abs)
  Usage (Z),  Logical Min 0, Logical Max 1600, Report Size 16, Report Count 1,
              Input (Data,Var,Abs)
  Usage (Rz), Logical Min 0, Logical Max 1600, Report Size 16, Report Count 1,
              Input (Data,Var,Abs)
  Usage Page (Button), Usage Min 1, Usage Max 16,
              Logical Min 0, Logical Max 1, Report Size 1, Report Count 16,
              Input (Data,Var,Abs)
  Usage Page (Vendor Defined), Usage 0x01,
              Logical Min 0, Logical Max 255, Report Size 8, Report Count 1,
              Input (Data,Var,Abs)          # Dial heartbeat
End Collection
```

## 7. Safety/interlocks

* Props off, aircraft disconnected/off for all bench capture and HID tests.
* No RF transmission, no pairing/bind commands, no loader/OTA, no writes to
  controller/air-unit/goggles system partitions.
* Bounded capture windows and log sizes; restore non-persistent debug properties
  and stock gadget configuration after every session.
* Watchdog neutral on stale input; external supervisor neutral/disconnect on
  daemon death/hang/socket loss; malformed input rejected (never a new target),
  neutral only after the watchdog timeout; verify neutral before connecting any
  simulator/aircraft.
* No flight test until separate bench gates establish the air relay and FC
  acceptance; this bridge design does not prove the RC3→aircraft relay.
