# Flow: Campaign Join (identify, world snapshot, character load)

**Status:** DRAFT. Identify (row 1) and the fast snapshot (row 3)
runtime-verified 2026-12-24 on one PC. Network joiners still get the stock
snapshot (row 2)
**Validated against commit:** `faster-join` `2b69380`. Engine VAs from RE 2026-12-24 against the deployed 1145 campaign
exe, without the workbench project; function names marked * are ours.

## Scope

From the client's first campaign map frame until its character has arrived.
Starts with `syncPlayer` on the server, right after the client reports it is
ready. Ends when the "sent last" join step reaches the client. Battle server
joins are in `battle-pipeline.md`.

Module paths relative to `wse2work/Native-Coop-master/`. Engine addresses are
preferred-base VAs of `mb_warband_wse2_dedicated_campaign.exe`.

## Sequence diagram

```mermaid
sequenceDiagram
    participant C as Client
    participant A as ASI (client)
    participant CS as Campaign Server
    CS->>CS: syncPlayer: queue the whole world as events for this player
    CS->>CS: multiplayer_campaign_player_joined: party, slots, "added" step
    CS-->>C: world snapshot starts (seconds in resend mode 0)
    C->>C: first map frame
    A->>C: $g_coop_my_steam_acctid, every frame (-1 = no Steam)
    C->>CS: ch49 identify (8), first frame that has the id
    note over CS: join handler not run yet?<br/>keep it in slot_player_coop_early_ident
    CS->>CS: coop_player_hydrate: enable party, load character
    CS-->>C: queued BEHIND the snapshot: "added" step, character,<br/>inventory, own position, "sent last" step
```

## Code anchors

| # | Step | File / binary | Line / VA | Symbol |
|---|------|---------------|-----------|--------|
| 1 | Queue the world snapshot on the joiner, all in resend mode 0 | campaign exe | 0x49DEF0 (called from 0x497413) | `mbnetNetworkServer::syncPlayer` |
| 2 | Local joiner: switch the queued events to resend mode 1 | `src/coop_campaign.c` | 492 | `sync_player_detour`, installed by `install_fast_join` |
| 3 | Join handler; also loads the character if the identify came first | `module_coop_scripts.py` | 10289, 10374 | `multiplayer_campaign_player_joined` |
| 4 | Steam account id into the module global, every frame | `src/asi/coop.c` | 298 | `publish_steam_acctid` |
| 5 | Client identify, per frame | `module_simple_triggers.py` | 4676 | `coop_identify_send` (`module_coop_scripts.py` 19025) |
| 6 | Backup identify in the 0.5 h poller (2 s); without the ASI after 10 passes | `module_simple_triggers.py` | 4699 | `$g_coop_identify_ticks` |
| 7 | Server identify arm | `module_coop_scripts.py` | 16733 | ch49 ev 8 |
| 8 | Server fallback without any identify: 10 passes of the same poller | `module_simple_triggers.py` | 4753 | `slot_player_join_time` |
| 9 | Load or create the character | `module_coop_scripts.py` | 10011 | `coop_player_hydrate` |
| 10 | `[JOIN]` messages, debug launcher only | `module_coop_scripts.py` | 10220, 10243, 10279 | `coop_join_report`, `coop_client_recv_join_step`, `coop_join_ms_since_added` |
| 11 | Pick one packet's events: 10400 bits (1300 B) or 250 events, 19 header bits each | campaign exe | 0x4A6AC0 | `fillPacket`* |
| 12 | Ack: remove the packet's events from the queue, front first | campaign exe | 0x499890 | -- |
| 13 | Receive rule: take an event only if the packet it was first sent in is newer than the last one received | campaign exe | 0x497290 | reader 0x4971D0; client side assumed the same, not checked |
| 14 | Local joiner: several packets in one frame | `src/coop_campaign.c` | 419 | `fj_burst`, calls `sendToPlayer` 0x499D30 |
| 15 | Read the client's acks: 30 at most per client packet | campaign exe | 0x496C53 | -- |
| 16 | One-pass version of anchor 12 | `src/coop_campaign.c` | 322 | `receive_confirmed_detour`, installed by `install_confirmed_events` |
| 17 | Client: build and send a packet, if due and if it has a reason to | client exe | 0x5455E0, gate at 0x545901 | `mbnetNetworkClient::sendToPlayer` |
| 18 | Client: confirm at once while joining | `src/asi/coop.c` | 313 | `client_send_detour`, hook on 0x545540 `mbnetNetworkClient::send` |
| 19 | Client: hold back packets until the server's backlog is through | client exe | 0x53F3A7 | `mbnetNetworkClient::receivePacket`, `m_stalledPackets` |

## State & events

- **Event queue:** `mbnetPlayer+0x21C`, a vector of 0x228-byte events:
  `+0x000` serial (server only, never sent), `+0x204` payload bits, `+0x20C`
  packet first sent in, `+0x210` packet last sent in, `+0x214` resend mode.
  `mbnetPlayer+0x198` = newest packet the client acked, `+0x54` = its IPv4.
- **Globals (client, wiped on every connect):** `$g_coop_my_steam_acctid`
  (ASI-written), `$g_coop_identify_sent`, `$g_coop_identify_ticks`,
  `$g_coop_join_t_*` and `$g_coop_join_fast` (timing, debug only).
- **Slots:** `slot_player_coop_early_ident` (75, account id + 1),
  `slot_player_coop_join_ms` (74), `slot_player_join_time`.
- **Network events:** ch49 8 `identify`; ch125 70 `join_step` (debug launcher).
- **Ini:** `[NetTuning] FastLocalJoin` (default 1, 0 = stock); `SendRateHz`
  and `BacklogPeriodMs` set the packet rate.

## Why a join takes seconds

**Confirmed in game, 2026-12-24** (one PC, same build, 3861 events): 2710 ms
from the first map frame to the character in resend mode 0, 788 ms in mode 1.
The client drew 242 and 69 frames in that time with no pause over 13 ms, so it
was waiting for data, not loading.

`syncPlayer` queues one event per player, per party and per **troop stack of
every party**. All that module scripts send to the joiner waits behind them.
How fast the queue empties depends on each event's resend mode:

| Mode | Rule (anchor 11) | Speed | On packet loss |
|------|------------------|-------|----------------|
| 0, default | In every packet until acked | One packet per **round trip** | Nothing lost, doubled or reordered |
| 1 | Once; again only when a packet at least as new as its last one was acked | One packet per **send period** | Events can arrive twice and out of order |

In mode 0 the packets sent while an ack is under way repeat the same events,
so a higher send rate barely helps. In mode 1 it sets the pace.

Mode 1 doubles events because acks remove events front first (anchor 12):
while a lost packet's events sit at the front, acks for later packets remove
nothing. All of them go out again as new, and the receiver has no serial to
tell them apart.

**Measured** (client and server on one PC, debug launcher, 2026-12-24): 2.6 to
2.8 s from the first map frame to the first server message. No real change
with `SendRateHz=62` + `BacklogPeriodMs=16`.

**Emulated, not a prediction** (event count, event size and ack delay are
assumed; the exe's own code of anchors 11 and 12, 4500 made-up events of
95 bits):

| Mode | Send period | Ack after 45 ms | Ack after 60 ms |
|------|-------------|-----------------|-----------------|
| 0 | 33 ms | 3.3 s | 3.3 s |
| 0 | 16 ms | 2.4 s | 3.2 s |
| 1 | 33 ms | 1.7 s | 1.7 s |
| 1 | 16 ms | 0.8 s | 0.8 s |

In the last case one lost packet doubled 364 events, one lost ack 455.

### Results so far

One PC, debug launcher, 2026-12-24, first map frame to character received:

| Build | Time |
|-------|------|
| Stock snapshot | 2.6 to 2.8 s |
| Resend mode 1, one packet per frame | 0.7 to 0.8 s |
| Resend mode 1, up to 24 packets per frame | 0.3 to 0.4 s |
| The same, with anchors 16 and 18 | 0.17 s (one join) |

### Several packets per frame

Still one packet per server frame in the 788 ms above. `fj_burst` now sends
up to 24 at once and refills as acks come in. **In game, 2026-12-24** (one PC,
reported by the tester): 300 to 400 ms, no doubled troops seen.
Emulated with 3861 events of 95 bits, 10 ms frames and acks after 30 ms, on
the exe's own `sendToPlayer` and ack code: 460 ms before, 80 ms now, 43
packets both times, nothing missing or doubled. In the real server process the
plugin's own loop sent the same queue in two rounds, 24 + 19 packets.

Both exes read up to 1000 datagrams per frame and keep 100 per player.

### Where the 300 to 400 ms went

Host log of a join with the burst (4466 events, about 75 packets, 372 ms on the
client): the next batch left 172, 125 and 31 ms after the one before. Two causes,
found with the client exe and its PDB, 2026-12-24:

1. **The server froze on every confirmation.** `receiveConfirmedPackets`
   (anchor 12) takes events out of the queue one by one and moves the rest of
   it down each time, 0x228 bytes per event. Timed in the real exe under Wine
   with 4466 made-up events: 80, 48 and 20 ms for the first three batches. That
   hits every join, network ones too, and every player on the server. Anchor 16
   does it in one pass: 0.3, 0.2 and 0.1 ms.
2. **The client has no reason to answer while it joins.** Until its own
   `m_ready` is set it sends only when it has an event of its own; packets to
   confirm do not count (anchor 17). It learns `m_ready` from the snapshot,
   and it applies the snapshot only when the last packet of the backlog is there
   (anchor 19). Otherwise it answers every 33 ms. Anchor 18 opens the gate for
   the send and drops the wait, 10 ms apart at least.

In game with both, 2026-12-24: 171 ms (one join, reported by the tester).

**Packet loss.** The stock removal stops at the first event older than the one
it looks for (`jl` at 0x499975). After a lost packet, events that did arrive
stay in the queue; in mode 1 they are sent twice (emulated: 1710 of them).
Anchor 16 removes them wherever they are: in the real exe only the lost packet's
events are sent again. They arrive late, after newer ones. A lost confirmation
is repeated by the client in its next packet, 30 packet numbers at most.

## Invariants

- At most 30 packets unconfirmed in resend mode 1 (anchor 15). What the client
  cannot confirm is sent again and arrives twice. `FJ_MAX_UNACKED` is 24.
- Every packet needs its own packet number (0x8CF21C). The engine raises it
  once per tick, and a client drops a number it has already seen.
- Resend mode 1 only for joiners on this PC, and not with
  `SteamHost=1`: tunnel joiners look like loopback too (anchor 2).
- "On this PC" is not just 127.0.0.1: a join from the server browser comes
  from the PC's LAN address, only the automatic reconnect uses loopback
  (`fj_is_this_pc`).
- Never gate a client's join step on something the server sends at join, the
  own party id included: it arrives behind the snapshot (anchor 5).
- An identify that comes before the join handler is kept, not dropped
  (anchors 3, 7). Hydrating then would run without a party.
- The character is loaded once per connection: `coop_player_hydrate` returns
  unless `slot_player_coop_char_state` is 0.

## Audit: ours vs. native

Single player has no join; "native" here is the stock engine.

| # | Behavior | Ours (anchor) | Native ground truth (evidence) | Verdict |
|---|----------|---------------|--------------------------------|---------|
| 1 | Server learns who the player is | First map frame with the id (5) | No native counterpart. Before: waited for the own party id, so always fell back to the 2 s poller (334 and 1802 ms seen); now 26 ms | OK, runtime-verified 2026-12-24 |
| 2 | Snapshot to network joiners | Stock | Mode 0, one packet per round trip (1, 11-13) | OK (stock, slow; see Open questions) |
| 3 | Snapshot to a joiner on this PC | Mode 1, up to 24 packets per frame (2, 14) | Same as row 2 | OK, runtime-verified 2026-12-24: 300 to 400 ms, no doubled troops seen |

## Fix list

None.

## Plan: fast snapshot for network joiners

Not built. Written down 2026-12-24 with both exes at hand.

**Goal.** Today a network joiner gets one packet per round trip: about 75 for a
100 KB world, 7.5 s of waiting at 100 ms ping. With 24 packets per round trip it
is 4 rounds.

**What stands in the way.** Packets get lost. The events of a lost packet are sent
again later and reach the client after newer ones: troops for a party that was
not spawned yet.

**What helps.**

- The client applies nothing until the first packet without the backlog marker
  arrives (anchor 19). Until then `m_stalledPackets` is a list sorted by packet
  number, each with its own "highest received before" value
  (`m_stalledHighestReceivedPacketNos`).
- Every event on the wire carries how many packets ago it was first sent
  (server 0x4A4AB0, client `receiveEvent` 0x53F690). No format change needed.
- Event lengths are not on the wire, so the client can move whole packets, not
  single events.

**Steps.**

1. Server: mode 1 and `fj_burst` for network joiners too. Start with a few packets
   per round, grow while nothing is lost, shrink on loss. Keep `FJ_MAX_UNACKED`.
2. Server: send a lost packet's events again in a packet of their own and keep
   their first packet number. Stock mode 1 stamps a new one (0x4A6D63).
3. Server: keep the last packet, the one without the backlog marker, back until
   all others are confirmed. After it nothing can be put in order any more.
4. Client ASI, hook on `receivePacket` 0x53F1B0: a packet of old events goes to the
   place of its first number, with that number minus one as "highest received
   before". The stock rule would drop its events.
5. Only for clients that have step 4. The client says so in its identify, which
   arrives a round trip after the snapshot starts; until then the join is stock.
   Old clients stay stock.
6. The Steam tunnel comes last. Its joiners look like 127.0.0.1
   (`steam-tunnel.md`) and its packet budget is smaller.

**Test before a real join:** both exes' own code in an emulator with 50 to 200 ms
ping, 0 to 5 % loss and lost confirmations. The order and number of applied events
must equal the queue's. Then one join over the internet.

## Open questions

- Anchors 16 and 18 on a join over the network, not tested yet: it
  still moves one packet per round trip (row 2) but with faster answers.
- Changed map rows (party positions) are not part of the burst. They go out
  after the events, one packet per send period.
- Fast snapshot for network joiners: see the plan above.
- The fallback of anchor 8 is commented as about 5 s. Its poller runs every
  0.5 campaign hours, 2 s (`campaign-server-tick.md` audit row 6), so 10
  passes should be about 20 s. Not measured.

## Related docs

- `campaign-server-tick.md`: send pacing, `BacklogPeriodMs`, trigger clock
- `battle-pipeline.md`: battle server join, results applied at hydration
- `steam-tunnel.md`: why tunnel joiners look like loopback
- `party-screen-sync.md`: rosters arrive with the join snapshot
