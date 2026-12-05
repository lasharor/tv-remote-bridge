# Protocol notes

Findings from building the bridge against an iPhone (`iPhone17,3`) and an Apple Watch (`Watch8,1`) on current iOS and watchOS. None of this is official; it is what was observed. Where it differs from the pyatv client behavior, the difference is called out.

## Discovery

The phone lists a device in the Remote only when it finds the Bonjour services of an Apple TV. The bridge registers all three, on the Home Assistant host's shared Zeroconf instance:

| Service | Purpose | Notes |
| --- | --- | --- |
| `_companion-link._tcp` | The control channel | TXT: `rpMac=1`, `rpHA`, `rpHN`, `rpVr=715.2`, `rpMd=AppleTV14,1`, `rpFl=0x36782`, `rpBA`, `rpAD`, `rpHI` |
| `_mediaremotetv._tcp` | Older MediaRemote advert | Needed for discovery even though nothing is spoken on its port. TXT: `Name`, `UniqueIdentifier`, `AllowPairing=YES`, ... |
| `_airplay._tcp` | Device class | `model=AppleTV14,1`, `flags=0x44`, `pk` = the Ed25519 public key. A stub answers `/info`. |

The device was only listed after the `_mediaremotetv._tcp` advert was added together with the AirPlay and Companion details above; which of them is strictly required was not isolated. Each configured TV gets a deterministic identity (keys, UUID and MAC derived from the config entry id) so pairings survive restarts and several TVs do not collide.

## Frames

TCP frames: 1 byte type, 3 byte big-endian length, payload. Types seen: `NoOp (1)`, `PS_Start (3)`, `PS_Next (4)`, `PV_Start (5)`, `PV_Next (6)`, `E_OPACK (8)`.

**Only `E_OPACK` frames are encrypted.** `NoOp` keepalives arrive unencrypted after the session is encrypted. Decrypting one fails and, because the ChaCha20 nonce is a counter, desynchronizes every following frame. Symptom: `InvalidTag` on all frames after the first keepalive.

## Pairing and verification

PIN pairing is HAP pair-setup (SRP-3072 with the PIN), then pair-verify (X25519 + Ed25519) on every connection. Both are provided by pyatv's `CompanionServerAuth`; the bridge replaces its fixed keys with per-device ones. The first pair-verify message arrives as `PV_Start`; a phone with no stored pairing answers the reply with `PS_Start` instead of continuing.

## OPACK back-references (the important one)

OPACK compresses repeated values into back-references (`0xA0`–`0xC4`, an index into the list of objects seen so far). The numbering rule matters:

- pyatv's **decoder** numbers scalars only and skips lists/dicts, while pyatv's **encoder** numbers containers too. Messages written by one are not always readable by the other (69 of 400 random messages failed in a round-trip test).
- The **iPhone** uses the rule "number every value whose encoding is longer than one byte, containers excluded, no de-duplication". With pyatv's rule the key `_i` of its first message resolved to a UUID string, the message looked unidentified, was dropped, and the Remote spun.

`opack_flex.decode` tries several rules and returns the first that yields a message with an identifier. Replies are written by `opack_flex.pack`, which never emits a back-reference, so every decoder reads them.

## Session

After pair-verify the phone sends, in this order: `_systemInfo`, `_sessionStart`, `TVRCSessionStart`, then a burst of `Fetch...` requests and `_interest` registrations (`NowPlayingInfo`, `SupportedActions`, `TopShelfItems`, `SiriStatus`, `MediaControlStatus`).

- Requests (`_t = 2`) are answered with `_t = 3`, the same `_i` and `_x`, and `_rT = 0`. Events are `_t = 1`.
- The reply to `_systemInfo` should carry the device's identity (`name`, `model`, `_idsID`, `_pubID`, ...). An empty reply made the iPhone wait and give up after about 30 seconds, while the Watch did not mind.
- After `_systemInfo`, send `SystemStatus` and `TVSystemStatus` events with `state = 3` (awake) and **no** `_x`.
- After `TVRCSessionStart`, send `MediaControlStatus` and `_iMC` events advertising the volume capability (`0x0100`).

## Background probe connections

iOS opens extra connections that do the handshake and `_systemInfo` and then never start a session. Their transaction number (`_x`) has the high bit set (>= 2^31). While one sits idle the Remote seems to wait on it. The bridge closes a connection about one second after `_systemInfo` if no `_sessionStart`, `TVRCSessionStart` or `_hidC` arrives (3 seconds after the handshake for connections that send nothing at all).

## Buttons (`_hidC`)

`_hBtS`: `1` = down, `2` = up, `0` = a click (and also the release of a press that started with `1`). Fire once on `0` or `2`; the time between `1` and the release gives long presses.

| Code | Name in pyatv | Meaning on current iOS |
| --- | --- | --- |
| 1–4 | Up, Down, Left, Right | D-pad |
| 5 | Menu | Back |
| 6 | Select | OK |
| 7 | Home | TV / Home |
| 8, 9 | VolumeUp, VolumeDown | Volume |
| 14 | PlayPause | Play / pause |
| **18** | PageUp | **Mute** |
| **19** | PageDown | **Power** |

Codes 18 and 19 are named for page scrolling in pyatv but the current Control Center remote uses them for Mute and Power.

## Touch (`_hidT`)

Sent as events (no reply). `_tPh`: `1` begin, `2` move, `4` end; `_cx`/`_cy` on a 0–1000 pad. The bridge sums movement and emits one arrow press per 140 units on the dominant axis; a short touch with almost no travel is OK.
