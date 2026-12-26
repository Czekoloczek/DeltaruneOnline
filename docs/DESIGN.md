# Design

## Where input comes from

DELTARUNE computes all player input once per frame in the **Begin Step of `obj_time`**:
it reads keys from `global.input_k[]` and gamepad buttons from `global.input_g[]` and fills
`global.input_pressed[]`, `global.input_held[]` and `global.input_released[]`.

| Player | Action slots | Default keys |
|---|---|---|
| P1 | 0 down, 1 right, 2 up, 3 left, 4 confirm, 5 cancel, 6 menu, 7–9 alternates (Enter, Shift, Ctrl) | arrows, Z, X, C |
| P2 (mod) | 200–203 directions, 204 confirm, 205 cancel | WASD, J, I |
| P3 (mod) | 300–303 directions, 304 confirm, 305 cancel | TFGH, M, K |
| mod extras | 800 teleport, 801–803 player amount | P, F1–F3 |

Besides that, about 330 direct reads (`keyboard_check*`, `gamepad_*`) are spread over ~66 code entries
of the game and the mod (Chapter 5, game 0.253 + mod v19).

The **mouse** is not sent over the network, because DELTARUNE does not use it for multiplayer controls, yet 8
entries in Chapter 5 read it (7 editors, test objects and debug code, plus one battle attack: in
`obj_attack_blue_flowerbullet` (Step) a flower bullet explodes as soon as the mouse cursor is over it, so
different cursor positions would desync the machines). The patcher therefore rewrites mouse reads (`mouse_x`,
`mouse_y`, `mouse_check_button*`, `mouse_wheel_*`, `window_mouse_get_x/y`, `device_mouse_*`) to `dro_*` functions:
online (and in `solo`/`record`/`replay`) they return a constant off-screen position (`-100000`) and `false` for
buttons and wheel; offline they pass through to the real mouse. `window_mouse_get_delta_x/y` are left alone:
DELTARUNE's runner doesn't have them, and a stand-in that calls a function the runner lacks stops the game while
it loads ("Unable to find function", seen in the first build of this change).

## Virtual input layer (`gml/scr_dronline.gml`)

1. Every machine reads **its own** keyboard and gamepad and turns them into **action bits** of its local
   player, using its own key config (bit 0 down, 1 right, 2 up, 3 left, 4 confirm, 5 cancel, 6 menu,
   7 teleport, 8–10 F1–F3).
2. Where the game asks for a key by its slot in the key table (`sunkus_kb_check(global.input_k[200])`), the
   patcher passes the slot on (`dro_slot_check(200)`), and the answer comes straight from the action bits of the
   slot's player. The key itself plays no part in it, so two players may have the same key (player 1 on WASD, which
   is also player 2's default). The key config should still be the same on every machine (see "Session start"): the
   virtual keyboard below is keyed by it, and dialogue shows the names of the keys.
3. For every other question about the keyboard, the bits of all players are combined into a **virtual keyboard**:
   player *p*'s action *a* presses `global.input_k[base_p + a]`. All virtual gamepads report "disconnected".
   The patcher rewrites every built-in input read to the `dro_*` functions, which answer from it (or pass through
   to the real device when the online mode is off).
4. `randomize()` / `randomise()` becomes `dro_randomize()`, which seeds every machine with the same seed and, like
   `randomize()`, returns it: the game may use the value (Chapter 5's canopy shadows seed the generator with it again).
   Every `dro_*` stand-in for an engine function that returns a value must return one online too;
   `tests/test_consistency.py` checks that.

Because every machine feeds the same bits into the same game state, every machine computes the same frame.

## Lockstep

Each frame *F*, a machine sends its bits for frame *F + D* and waits until it has every player's bits
for frame *F*. Waiting has to block inside the frame, which GameMaker's asynchronous networking cannot do, so
the native DLL `native/drnet.c` (Windows build, also under Proton) handles UDP, resends and the blocking wait.
A network thread receives packets the moment they arrive, so the ping is measured exactly and the host relays
input without waiting for its own next frame. Nothing polls: the network thread sleeps until a packet arrives
(`WSAEventSelect`) or a delayed test packet is due, and a game waiting in `drnet_exchange` sleeps until input
arrives or its 16 ms resend is due. Star topology: clients talk only to the host, which relays
everyone's input, so only the host needs an open UDP port (default 7845). Every packet carries the sender's
last 16 frames, so a lost packet is covered by the next one. During the handshake (`HELLO` / `WELCOME` / `REJECT`, protocol 5),
`drnet.dll` hashes the running chapter's `data.win` (from `-game <path>` or next to `drnet.dll`) with SHA-256 —
refusing to start if `data.win` cannot be read — and the host rejects clients with a build, protocol or player-count
mismatch (showing both SHA-256 hash prefixes on a `data.win` mismatch) while keeping the lobby open for valid peers
so an incompatible or stray packet cannot abort a session. `WELCOME` carries the host's session flags (bit 0: immortal
SOUL, bit 1: leash, both below; bits 2 and 4 to 31: settings and hashes of the saves, see "Session start"), and
every machine applies the host's, so a setting that changes the game cannot differ between
players. All players must update `drnet.dll` together: mixing protocol 4 and protocol 5 peers is refused as a
version mismatch, and mixing protocol 3 with a newer one can still hit the connection timeout on the protocol-3 side.
State fingerprints are exchanged every 30 frames to detect desyncs.

**Waiting for the others** (issue #46). Frame 0 runs as usual on every machine, without input. From frame 1 the game
is frozen until everybody is connected, and it keeps running frames meanwhile, so the window stays responsive: obj_time
draws "Waiting for the Other Player" in the game's own font (`fnt_mainbig`), with the role, the address and port, the
time waited and left (2 minutes), on the host the players in so far (3 players) and why it last turned someone away
(`drnet_lobby`, `drnet_lobby_note`). Holding Esc for a second closes the game. Each frame calls
`drnet_connect_poll` once, which sends the client's HELLO every 200 ms and never blocks. Frozen works like the game's
own console pause: `instance_deactivate_all(true)` from obj_time and `audio_pause_all()`. The patcher's hook is
`if (dronline_step()) exit;`, so the rest of obj_time's Begin Step (the game's input polling and `global.time`) is
skipped too, and `global.dro_frame`, which drives every virtual clock, does not move. So the state that comes out
does not depend on how long a machine waited: every machine deactivates in its first frozen frame and activates
again in a later one (never the same frame), and the connected frame then runs as frame 1 did before. What keeps
running while frozen is outside the instances: obj_time's own Step, Draw and alarms (window and debug only on PC),
room layers and `call_later` time sources, which the chapter start does not use.

Neither input delay nor a slowing game is acceptable in DELTARUNE, where a few milliseconds decide whether
a bullet hits, so the design avoids both:

- **Automatic delay, so the game never waits.** Each machine measures its ping (timestamps echoed in every
  packet) and picks its own *D*: the frames its input needs to reach every other player, minus the ~16 ms of a
  frame that a wait can use without delaying the frame. Below roughly 30 ms ping *D* is 0; at 80 ms ping it is
  1–2. *D* grows at once when the ping rises and shrinks after 3 s of clearly better ping. Players do not need
  to agree on it: every frame of every player is filled exactly once (a sample is repeated when *D* grows and
  merged into the next one when it shrinks), and the frames are what everybody agrees on.
- **Own SOUL without delay.** A delay would make your own heart react late, so your own heart is drawn where it
  will be once your already-sent input is applied, and bullets hit it there (next section). Everything else
  is shared state and stays in lockstep.

(Rollback, the textbook answer, would need saving and restoring the complete GameMaker state every frame:
instance ids cannot be recreated and data structure ids are plain numbers, so DELTARUNE gives no way to do it.)

**Goodbye.** A game that closes sends a BYE packet with its last inputs: from obj_time's Game End (window
closed, Esc held, `game_end`) and from `dro_game_change` (chapter change), through `drnet_bye`, and from
`drnet_stop`. The others stop waiting for it as soon as they run out of its input, then show "the other player
left the game" and close, instead of freezing for the 10 s timeout. The last inputs inside the BYE let a partner
that is a frame behind still reach the same last frame. Every machine changes chapter in the same frame, so
`dro_game_change` also marks the game as leaving: a goodbye that arrives then shows no message. `game_restart`
fires Game End too, but the game goes on, so `dro_game_restart` suppresses that goodbye, and a player who sends
input newer than their goodbye counts as back. Older input that arrives after the goodbye (sent just before it, or
reordered) does not. With 3 players, a client gets the other client's input only through the host, so once the host
said goodbye, a client counts any missing input as "left". The host therefore sends the other players' last inputs
along with its goodbye, and a client gives packets that the goodbye overtook 250 ms to arrive. That holds for the other
client's goodbye too: the host may have stopped because of it, and the message then names the player who left first. A
crash or a killed process sends nothing, so the 10 s timeout remains for those.

The host welcomes nobody before its own game waits for the players (the first `drnet_connect_poll`), although its
network thread already hears them: up to then DELTARUNE can still fire Game End while it starts a chapter, and that
goodbye would end the session for a player who has just been welcomed.

**Packets from elsewhere.** The host takes a player's input, goodbye and hashes only from the address that said `HELLO`
for that player, and only once everybody is in; a client takes them only from the host. Otherwise a game of an earlier
session that is still closing would end the new one with its goodbye. A client repeats its hash of frame 0, which it
sent before it was connected. If two games say `HELLO` with the same player number, the one that is here keeps it as
long as it goes on calling, and the host's waiting screen says that two players use the same number. Once the second
game has asked, the host starts the session only after the first one has called again: if the first one crashed, it is
silent, and the second one gets its place after 1 s instead of being shut out of a session with a dead game. The number
is a setting and proves nothing: there are no passwords, so any game with the same build that can reach the host's port
can take a free place. The network between the players should be private, such as a WireGuard VPN. The address check
does not tell two sessions between the same address and port apart, because packets carry no session number (that needs
a new protocol): a goodbye of the old host that arrives after a new host took over its port stops a client that is
still calling, which then has to join again, and a late `LEAVE` from a client's old game stops the host if the new one
got the same port and has not sent its first input yet.

**Leaving before everybody is there** (issue #58). With 3 players the host welcomes nobody until both clients have
said `HELLO`, so a client can leave while the host still waits for the other one. If the host went on counting it, it
would welcome the last player into a session that waits for the input of a player who is gone, and the host and that
player would stop after the 10 s timeout with "connection lost". So when a client that is not connected yet closes
(the same `drnet_bye` and `drnet_stop` calls as above), it sends `LEAVE` instead of a goodbye, three times, and the
host stops counting it. A client that is killed or crashes sends nothing, so the host also stops counting a client it
has not heard `HELLO` from for 2 s (clients repeat it every 200 ms until they are welcomed). Either way the waiting
screen's count (`drnet_lobby`) drops with it, and a client that was only slow counts again with its next `HELLO`. A
`HELLO` sent before the `LEAVE` but arriving after it (reordered, or held in the test lag queue) would count a player
who is gone, so for 2 s after a `LEAVE` the host ignores `HELLO` from that address, also when the `LEAVE` overtook all
of them; a game that starts again gets a new port. A client sends `LEAVE` only once it has said `HELLO`, so the Game
End that DELTARUNE fires when it restarts itself at chapter start, before the first `HELLO`, sends nothing. A `LEAVE`
that crosses the host's `WELCOME` arrives when the host already plays, also with 2 players; it counts as a goodbye
without input, so the host stops at once and tells the others who left. The host ignores a `LEAVE` from a client whose
input it has: that is a late one of an earlier session, because a client that plays says goodbye with `BYE`. A client
whose `WELCOME` got lost hears only that goodbye: it stops waiting then, because the host's port closes and nothing
answers its `HELLO` any more. With 3 players it waits 250 ms first, so that it can name the player who left even if that
goodbye arrives after the host's.
Protocol-5 builds from before `LEAVE` ignore it, and the 2 s rule works with any client, so this needs no protocol
change. What remains is a client that crashes in the 2 s before the last player arrives (unless it was started again
and has already asked for its place, see above), and a `HELLO` from before a `LEAVE` that arrives more than 2 s late.

Neither `delay` nor `maxdelay` can be more than 7 frames: a packet repeats the last 16 frames, and after a lost packet
that covers what the others may still miss only while two machines' delays add up to 14 at most.

`delay=<frames>` in `dronline.ini` fixes *D* instead; with a fixed 0 the game waits out the network every
frame and slows down above roughly 30 ms ping.

## Own SOUL

The shared simulation moves a heart *D* frames after its owner pressed the keys. On the owner's screen:

- **Drawing**: obj_heart's Draw temporarily moves the local player's heart to the shared position plus the
  moves already sent for later frames (`drnet_pending`), following obj_heart's red SOUL movement (speed, slow
  walk while cancel is held, walls of the box). Only the heart's own Draw sees that position, so the shared
  state never changes. Other SOUL modes keep the shared position.
- **Hits**: before sending a frame's input, the owner's machine checks whether a bullet touched the heart where
  it was drawn, and sends that bullet's instance number with the input (`drnet_set_aux`). Every machine applies
  it in the same frame through the game's own hit code: heart 1's collision event is skipped and its body runs
  from obj_heart's End Step with the reported bullet as `other`; the `instance_place` checks for hearts 2 and
  3 return the reported bullet. Instance numbers match on every machine because the simulation is identical.
- Frames sent without delay carry no `LAG_BIT` and keep the game's own collisions, since there the shared
  position already is what the owner sees. Purple/mode 7 and other special hit code stay shared too.
- The hooks are all or nothing. Hits may only follow the owner's view if the owner's heart is drawn there, so
  the patcher also leaves them off when obj_heart has no Draw event, or its Draw contains `exit` or `return`
  (which would skip the call that puts the shared position back). It then prints why after "own SOUL hooks",
  and every heart moves and is hit with the delay. Chapter 5's Draw is wrapped.

The price: the other players' hearts on your screen lag behind what they see by their delay, so now and then a
bullet seems to pass through another player's heart without a hit, or to hit it from a distance. Every hit
follows what the dodging player saw.

**Other players' SOULs are faint.** Several hearts of the same shape on one screen get mixed up, so each machine
draws only its own player's SOUL fully; the others are drawn at `other_souls` opacity from `dronline.ini` (default
0.1, 0 hides them, 1 draws them as the game does). The setting is local: players may choose different values, and
they don't need to match. It is drawing only. The patcher multiplies the alpha argument of the calls that draw a SOUL
by a factor that is 1 offline, in solo and for the local player's own heart, and adds, removes or reorders no
statement, so every heart still moves, dodges, grazes and is hit on every machine and the state hash is unchanged
(obj_heart's Draw advances the animation of hearts 2 and 3 itself, and obj_grazebox counts down its timer there:
both keep running). The calls it changes:

- obj_heart's Draw, which draws all hearts of the Local Multiplayer mod (heart *k* at x/y, x2/y2, x3/y3): a call
  belongs to the heart whose coordinates its position names. That covers the heart, the invulnerability animation
  (a sprite animation, no blink), the death break and the yellow and orange extras. A position that names no heart
  (an orange tail at `tx, ty`) goes to the nearest heart, with ties going to the local player; a position that
  contains a call is not evaluated twice and stays as it is. `draw_self()` becomes `dronline_draw_self(factor)`.
  In the purple SOUL's mode 7 only the heart at x/y is drawn, for whoever plays the turn, so it stays full.
- The purple SOUL draws the hearts a second time inside `with (obj_heart)` in obj_purplecontrols' Draw: the same
  rule, only inside that block.
- Objects that hold one player's SOUL and say whose in `controls`: obj_grazebox (graze sparkles, 1–3),
  obj_orangeheart (the orange chase SOUL with its afterimages, 0–2), obj_date_heart (0–2) and obj_heart_slime
  (0–2; it draws into a surface, so only the surface on the screen is dimmed). -1 means no owner and stays full.

Not covered yet: the heart shards after a death (plain obj_marker instances without an owner, whose alpha is game
state), obj_dashpath (the mod draws it at heart 1 for every player) and the mod's outline in obj_fusebomb_big
(also always at heart 1). The patcher prints how many calls it changed per object after "other players' SOULs
drawn faint".

## FIGHT bar

The timing bar has the same problem as the SOUL: a press reaches the shared simulation *D* frames after its player
pressed, and by then the bolts are *D* frames further, so at 80 ms ping a perfect press counted as one or two frames
late (issue #14). It is solved the same way: a press counts where its player saw the bolt, on every machine.

- **What is sent.** While the bar (`obj_attackpress`) is there, every machine sends the number of the frame its input
  was read in, as the event that otherwise carries a hit (`drnet_set_aux`; the packets do not change). An instance number is
  far below bit 29; bit 29 marks a frame number, bit 30 the frame of a press. When a frame's input is applied, everybody
  gets its age from it (`dronline_take_event`), the same number on every machine.
- **How it is judged.** The patcher marks whose button each check in the bar's Draw reads (`dronline_pressed`), and
  the two scripts that look for a bolt near the target use the bar's position of that many frames ago
  (`dronline_press_age`). The burst appears there too.
- **Missed bolts.** The game gives a bolt up when it is 5 frames past the target. A press may still be on its way
  then, so a bolt goes only when the oldest input of all players can no longer hit it (`dronline_press_late`). It is
  invisible by then, so the only change on the screen is that the attack starts up to *D* frames later.
- **A changing delay.** When the delay shrinks, two samples go out as one, and a frame has room for one event. So the
  delay waits for a frame without a hit or a press before it shrinks (`update_delay` in `drnet.c`): what gives way is
  only a frame number, to a newer one, a press or a hit. `native/test_merge.sh` checks this.
  When it grows, one sample fills several frames and only the first carries the frame number. In each further one the
  input is a frame older, so a bolt is not given up while a press may still be on its way.
- Without a delay, offline, in solo and in replays the age is 0 and the bar works as in the game.

The hooks are all or nothing (`fight_hooks`); the patcher prints them after "FIGHT bar hooks". What stays delayed: the
player sees the burst *D* frames after the press.

## Immortal SOUL (test aid)

`immortal=1` in `[online]` keeps the party alive, so an AI player (`tools/deepseek_player.py`, which cannot dodge
bullets) or a tester can get through battles. It works in every mode but `off`; the status line then shows
`IMMORTAL SOUL`.

- **Where.** In Chapter 5 the bullets reach `scr_damage` or `scr_damage_all` through obj_collidebullet's User
  Event 5 (also from the own SOUL hit path above). `scr_damage_proportional`, `scr_damage_sneo_final_attack`,
  `scr_damage_all_overworld` and `scr_damage_all_platmode` lower HP too, and each of these scripts ends with the
  game-over check: no party member above 0 HP calls `scr_gameover`. A few objects call `scr_gameover` directly.
- **How.** The patcher puts `if (dro_immortal()) return;` at the start of each damage script, so HP never drops,
  and `if (dro_immortal_gameover()) return;` at the start of `scr_gameover`, which gives every party member at 0 HP
  their full HP back and skips the game over. It is all or nothing like the own SOUL hooks: if `scr_damage` or
  `scr_gameover` is missing or a script looks different, nothing changes, the patcher prints why after "immortal
  SOUL hooks", and the status line says `immortal SOUL not in this build`.
- **Story losses still happen.** With `global.flag[35]` set, running out of HP is a scripted loss (the battle goes
  on) or an instant retry, so the guards let damage through then; some story battles need it.
- **Online.** HP is shared state, so immortality must be the same on every machine in every frame. The host's
  value goes to the clients in `WELCOME`, every machine sets it in the frame it connects (frame 1, the first frame
  after the waiting screen, before anything can hurt: `dronline_step` reads `drnet_session()` as soon as
  `dronline_wait` reports everybody there), and a client's own `immortal=` is only logged in `drnet.log`. The
  hooks only read shared state, so the lockstep and the desync check are unchanged.
- **In the game:** in a session of three copies on one PC, immortal SOUL was on in all three and the frame-300
  hashes matched (2026-11-28). Not checked in a battle yet.

`native/test_drnet.c` checks the DLL alone: host and client exchange pseudo-random input and events under
Wine, optionally with test latency, and print running checksums of everything they received; they must match.
Results: no latency → delay 0, 33 ms frames; 30 ms each way → ping 61 ms, delay 1, 33 ms frames; 60 ms each
way → ping 121 ms, delay 2, 33 ms frames; 30 ms each way with a fixed delay 0 → 36 ms frames (the slowdown the
automatic delay avoids). Checksums identical in every run.

CPU (2026-11-28, `test_drnet` host and client under Wine 9.0, 30 fps, no game): until then the network thread woke
every 1 ms and a waiting `drnet_exchange` every 2 ms. That cost the host 5 %, the client 6 % and wineserver 16 % of a
core, so about a quarter of a core for two copies doing nothing; under Wine and Proton every wake is a wineserver
call. Sleeping until a packet comes (above) brought it to 1.2 %, 1.3 % and 1.8 % (40 ms test latency: 1.8 %, 2.4 %,
3.3 %), with the same checksums and the same ping (0.6–1.2 ms on one machine, run-to-run noise either way). It is
a lead for the stutter at about 23 fps with Ctrl held on a fully loaded PC under Proton (two-PC test, 2026-11-23),
not yet proven to be its cause.

In the game (one Windows PC, two copies at the file menu, 2026-11-28, per thread over 8 s): one copy offline uses
98 % of a core, nearly all on the main thread, so the game's own frame pacing keeps a core busy whatever drnet does.
Online the client used 98 % (main) and 101 % (now): it never waits in `drnet_exchange` (`wait 0.0` in `drnet.log`),
because the host's input is always there first. The host waits 5–24 ms a frame for the client, and that wait now
sleeps: host 69 % → 42 % (main thread 61 % → 34 %). drnet's own threads used 1 % or less before and 0 % now.

Session start: all machines must start from the same files (saves, `dr.ini`) and the same seed. The key config should
be the same too; a difference only gives a warning.
The host plays on its own files. **A client plays on a copy of its saves** in the folder `dronline_session` inside the
save folder (`dronline_session_<role>` when a `dronline_<role>.ini` is used), so a session never writes to the client's own saves:

- The game opens files through six engine functions, 27 calls in Chapter 5 with the mod. The patcher turns them into
  `dro_ini_open`, `dro_file_exists` and so on, and `dro_save_name` puts the folder in front of every name without a
  path. The build stops when code can reach a file in another way (`file_check`), because a client could then write to
  its own saves without a word. Chapters 1 to 4 pass the check too.
- The first start makes the folder and copies the client's own saves and settings into it (`dronline_files_seed`). A
  copy that was interrupted goes on at the next start. The file `dronline_session.seeding` marks it and holds the hash
  of every file the copy made, so a copy whose original changed since is made again, and the folder never mixes two
  states of the saves. A file that somebody put into the folder is never overwritten; only the names that start with
  `dronline_` are the mod's own there. Later sessions go on from the folder. If it can't be written, the mark doesn't
  keep a hash, or another program holds the old copy of a file or the mark so that they can't be replaced or deleted,
  the game says so and starts offline, on the own saves. The next start goes on with the copy.
- The host sends its gameplay settings, its language and short hashes of its seed, saves and key settings in the
  session flags of WELCOME (`dronline_files_flags`). Before the first shared frame a client takes over the settings,
  also in the folder's `keyconfig_mod.ini`, and reads them back: a file that can't be written would bring the old ones
  back with the next loaded save, so the client closes then. With another language it stores the host's and asks for a
  new start (the texts are loaded before the connection exists). With another seed or other saves it closes and says
  what to do.
  Other key settings only give a warning (log, and the status line for the first 30 s). They matter where dialogue or
  a prompt names a key, where a prompt waits for any key, in the key settings menu, and in the rhythm game, which swaps
  its buttons when confirm and cancel are swapped. Only `keyconfig_0.ini` to `keyconfig_2.ini` are compared.
- The hash of the saves (13 bits: one in 8192 different saves passes) covers slots 0 to 5 of this chapter and the one
  before, and `dr.ini` without the clock times of the saves, the slots of other chapters, the note whether the intro
  video was watched, and `[VHS]`, which chapter 3 writes and chapter 5 never reads. The order of its lines does not count, because the engine turns it around with every write. The
  seed is in this hash too: its own 4 bits are only there for a clear message, and one in 16 seeds would pass them.
  `drnet.log` lists every file's hash.
- Slot 9, the game's own last save, is copied but not compared: it differs as soon as the host plays alone for a moment.
  The game reads it only after a game over (`scr_tempload`), and writes it before: whenever it loads a save, and when
  the party lands in a Dark World. A game over earlier than that leads to the hospital in Chapter 5, without slot 9.
- The files are compared once everybody is connected, so a client that can't play along ends the attempt for the others
  too, and everybody starts again. The host could refuse it earlier only if `HELLO` carried the hashes, which needs a
  new protocol; sending the files (issue #15) makes the comparison unnecessary.
- A player who was a client can host the same co-op game with `saves=session`: the host then plays on the folder too,
  and says so in bit 2, so that the message below names the right source.
- Still by hand: when the saves differ, the client deletes `dr.ini` and all `filech*` in the folder and copies the
  host's `dr.ini`, `filech*` and `keyconfig_*.ini` into it (from the host's save folder, or with `saves=session` from
  the folder that the host's `drnet.log` names in the line `session files: this host plays on its copy in ...`). The
  folder is the client's only copy of the co-op progress, so it keeps a copy first when its own is the newer one.
  Sending the files is the next step (issue #15).

Two files change gameplay although they are not saves:

- **`keyconfig_mod.ini`**, the Local Multiplayer settings: `SHARE_INV` (one invincibility timer after a hit
  for all players instead of one each), `EASIER_BOSS`,
  `OLD_RHYTHM` (old rhythm game), `PREF_RALSEI`, `P2_FEATHER_INVERT` / `P3_FEATHER_INVERT`. Colours and
  controller numbers are local only. `PLAYER_AMOUNT` does not need copying: online, the player count comes from
  `players` in `dronline.ini`. The mod sets it whenever it starts or loads a game, first to its own default of 3 and
  then from this file, if there is one. The patcher turns the default into `dro_player_amount` and the reads into
  `dro_ini_player_amount`, and both return the session's count, so a PC without the file plays with it too.
  F1–F3 still change it during play; they travel as input, so every machine applies them.
- **`true_config.ini`**, which holds the language (`LANG`). English and Japanese text have different lengths, so
  dialogue would end on different frames. Without the file the game picks the language from the OS locale, so a
  Japanese Windows starts in Japanese.

The chapter select launcher cannot carry session settings: it builds a fresh parameter list for the chapter
(only `launcher`, `switch_<n>` and `returning_<n>`), so anything passed to `DELTARUNE.exe` is dropped. That is
why the settings live in `dronline.ini`.

## Automated tests (no game needed)

`bash tools/verify.sh` runs all of them in one go, with the lockstep test in four variants: 0 and 30 ms with 2
players, 3 players, and 3 players of whom the last joins 12 s late, and then the Agent API test. Both need Wine on
Linux (Git Bash on Windows runs them natively); without Wine, or with `SKIP_LOCKSTEP=1`, `verify.sh` skips them,
says so, and still ends with OK, so read its output.
`bash tools/setup_env.sh` installs the tools with apt, dnf or pacman, and only warns when no Wine package is
available. Cloud agents such as CodeRabbit run `setup_env.sh` as their setup script and are told to check
changes with `verify.sh`.

They also run on every pull request and push to main (`.github/workflows/tests.yml`):

- `python3 -m unittest discover -s tests -v` (standard library only):
  - `tests/test_patcher.py`: the rewrite rules (word boundaries, idempotence, only `PLAYER_AMOUNT` among the mod's
    settings), the obj_heart hooks and the immortal SOUL guards, including "all or nothing" when the game's
    code looks different, the faint SOULs of the other players (which heart a draw belongs to, nothing
    but the alpha changes), and the session files (the build stops when code can reach a save without the module; the
    chapter number). The GML snippets are written for the tests and only imitate the game's code.
  - `tests/test_camera_scan.py`: the own camera (`patcher/camera_scan.py`): which drawing code gets the shared camera,
    which objects keep the own one off, and the hooks that switch between the two, on snippets of the same kind. A
    file of its own because the whole-repository DeepSeek review (`tools/deepseek_review.py`) skips any file with
    more than 150 000 characters.
  - `tests/test_consistency.py`: a client's file functions all go through `dro_save_name`, and the host's settings
    land in the right globals. Every function the patcher points the game at exists in `gml/scr_dronline.gml`,
    and every `drnet_*` call is exported by `native/drnet.c` and registered in `add_extension.csx` with the same
    types, with no function of more than 4 arguments taking a string (the pitfalls below). Every option the GML
    passes to `drnet_option` is one `drnet.c` knows, and every `dronline.ini` key the GML reads is in
    `config/dronline.ini.example` and in the settings comment of `gml/scr_dronline.gml`.
- `sh native/build.sh && sh native/test_merge.sh`: puts made-up samples and events into frames while a made-up ping
  moves the delay up and down, and fails if a button, a hit or a FIGHT bar press gets lost, or if a press comes with
  the wrong frame number.
- `sh native/test_pair.sh [lag_ms] [frames] [players] [late_s]`: runs `test_drnet.exe` as a
  host and its clients and fails unless every side ends with the same checksum of all received input and no
  desync, and uses the host's session flags (the host asks for 5, the clients for 0). With `late_s`, the last client starts that many seconds after the others. On Linux it uses Wine
  (`WINE=…/GE-Proton…/files/bin/wine` tests Proton's Wine), on Windows (Git Bash, `CC=gcc`) it runs natively. CI
  runs it on Linux under Wine and on a real Windows machine, each with 0, 30 and 60 ms test latency, with 3
  players, and with a third player who joins 12 s late.
- `sh native/test_handshake.sh`: checks that peers with matching `-game` files connect with identical checksums,
  while mismatched `data.win` hashes (with both SHA-256 prefixes) and mismatched player counts are refused promptly
  without aborting the host or waiting compatible peers, and a missing `data.win` (even on both sides) fails on
  start (Wine on Linux, native on Windows). With 3 players, player 2 leaves the lobby before player 3 arrives: with
  `LEAVE`, with `LEAVE` and 300 ms test latency (so its last `HELLO`s reach the host after the `LEAVE`), and killed
  without a word (`test_drnet … lobby` / `lobby-crash`). The host's count of players (`drnet_lobby`) must drop back,
  the host must wait for a new player 2 instead of starting with player 3 alone, and all three must end in sync.
- `python3 native/test_packets.py`: a script plays the missing side and sends what a normal game does not send: a
  stranger's goodbye, input and hash, a `LEAVE` that crosses `WELCOME` (with 3 players also when a `WELCOME`
  gets lost, with the goodbyes in either order), two games with the same player number (also when the first one
  crashed), a `LEAVE` from a client that already plays, a host's goodbye that overtakes another player's last input or
  goodbye, and a delay setting above the limit. It also has a host whose game says goodbye before it waits for the
  players, as at the start of a chapter, and compares the input that the host passes on with what was sent.
- `python3 native/test_agent.py [solo] [long] [online]`: the Agent API of the DLL, with `test_agent.exe` standing
  in for the game (see "Agent API" below). About a minute; CI runs it on Linux under Wine and on Windows.
  `tests/test_agent_client.py`, among the unit tests, covers `tools/agent_client.py` without a game or a network
  and checks that its limits and button names are the DLL's. `tests/test_deepseek_player.py` covers
  `tools/deepseek_player.py` against a small game written in Python and a fake DeepSeek API (no key, no
  network), and `test_agent.py solo` runs it once more against the DLL with its fake model.

Tests that need the game and the mod (the headless test, record/replay, battle tests) stay local, because those
files must not be in the repository or in CI.

## Testing on one PC

`tools/local_test.sh` runs a host and a client in two Wine prefixes with copies of the same save folder.

On Windows both copies share one save folder (`%LOCALAPPDATA%\DELTARUNE`), so they would read the same
`dronline.ini`. A copy started with the environment variable `DRONLINE_ROLE=<name>` (letters and digits) reads
`dronline_<name>.ini` instead, if that file exists, and `drnet.dll` then logs to `drnet_<name>.log`.
`tools\local_test.bat "<game folder>"` creates `dronline_host.ini` and `dronline_client.ini` (client connects to
127.0.0.1) and starts both copies; choose Chapter 5 in each window. Without the variable, or without the
matching file, a copy uses `dronline.ini` and `drnet.log` as before. Windows passes environment variables on to
child processes, so the role should survive the launcher's chapter change too. The host saves into the shared folder,
the client into `dronline_session_client`.

## Testing without a network: record and replay

`mode=record` stores the local bits of every frame in `dronline_input.bin` and writes a state
fingerprint every 30 frames to `dronline_hash_record.txt`. `mode=replay` plays the same bits back and
writes `dronline_hash_replay.txt`. Load the same save both times, then:

```
python3 tools/compare_hashes.py dronline_hash_record.txt dronline_hash_replay.txt
```

If the logs match, the game is deterministic for that stretch of play, which is exactly what lockstep needs.
The script fails when they differ and also when the replay log is shorter than the record log, since a replay
that stopped early proves nothing. A longer replay is fine: it goes on without input after the recording ends.
Game End closes the log, and DELTARUNE fires Game End when it restarts itself at chapter start; the next frame
opens the log again, so both logs cover the whole run.

## Scripted input: unattended tests and replays

For tests with nobody at the keys, each machine can take its own player's input from a file instead of the
keyboard and gamepad. Settings in `[online]` (host, client and solo):

- `script=<file>`: one little-endian u16 of action bits per input frame (the layout of `dronline_local_bits`), the
  same format `mode=record` writes. Esc and F4 still read the real keyboard. Online, an input frame is an
  exchanged frame, so the time spent waiting for the others does not use up the script.
- `script_end=idle|keys|quit`: after the last frame, no input (default), the real keyboard and gamepad again, or
  closing the game the normal way, so the others see "the other player left the game" (test G4 without a person).
- `script_record=<file>`: writes the input this machine used, frame by frame, in the same format. An existing file
  is kept and the recording goes to `<file>.2`, `<file>.3`, ..., because a chapter change starts a new game process.
  Copies on one PC share the save folder, so with `DRONLINE_ROLE` the role goes into the name
  (`dronline_rec.bin` becomes `dronline_rec_host.bin`) and two copies never write the same file.

`tools/input_script.py compile <script.txt> <out.bin>` turns a text script into that file
(`wait 3s`, `tap confirm 2 15`, `20 right`, `10 up+cancel`; see the tool's help), `dump` turns a recording back into
text. To replay a two-player session: record it with the same `delay=<frames>` on every machine (`delay=auto`
picks the delay from the ping, and a different delay moves every input), then give each machine its own
recording as `script=` with that delay and the same saves and seed. The recording holds only the input, so the host
also needs the `leash` and `immortal` values it had then: both change what the same input does, and the line
`connected at frame ...` in each `drnet.log` of the recorded session names them (`drnet_<role>.log` where the copy
was started with `DRONLINE_ROLE=<role>` and has its own `dronline_<role>.ini`). The status line shows
`script n/total` and `REC`, and `drnet.log` notes when the script starts and ends.

A script covers one launch of the chapter: after a chapter change the new process starts it from the top again.
The launcher itself is not patched, so a test without people starts Chapter 5 directly, in `chapter5_windows`:
`DELTARUNE.exe -game data.win launcher`. The `launcher` parameter matters: without it the chapter looks for its
music in `chapter5_windows/mus/`, the music stream fails, and the Chapter 5 logo (which follows the music
position) never finishes. Online that is a desync as soon as the other machine's logo moves on (two-PC idle test,
frame 90). A sound that fails to play online is logged in `drnet.log`, and the first 2400 frames log the parts of
every state hash (room, instance count, summed x and y, plot), so the first differing checkpoint shows what differs.

## Agent API

`agent=<port>` in `[online]` (host, client and solo) lets a program on the same PC, such as an AI agent, read the
game state as JSON and send input for the local player. The protocol, the keys of the state and the security
notes are in [agent-api.md](agent-api.md); `tools/agent_client.py` is a client for the command line and a module,
and `tools/deepseek_player.py` lets a DeepSeek model play toward a goal given in words.
**In the game** it has been tried in chapter 5 in `mode=solo` and in an online session on one PC, with an agent on
the host and one on the client; not yet between two PCs or across a chapter change
(the status at the top of agent-api.md says what was seen).

- **The DLL holds the protocol.** `drnet.dll` listens on 127.0.0.1 only, on a TCP socket of its own (the lockstep
  UDP socket is open to the network on the host and does not exist in `mode=solo`). A thread accepts one
  connection, reads the JSON lines and parses them; the input queue, the limits and the replies live in the DLL
  too. The thread never touches the game. Keeping all of that out of the GML means it can be tested without the
  game, and the GML that cannot be tested here stays small.
- **The game side is three calls per frame.** `dronline_step` calls `drnet_agent_frame()` first, right after it has put
  back what drawing may have moved (the shared camera, the SOULs), so the agent never gets a player's own view: the
  DLL runs the commands that came in. When a reply needs the game state (a `state` command, or an input that is
  done), it returns 1 and the GML hands the state over with `drnet_agent_state(json)`. `dronline_script_frame` adds
  `drnet_agent_bits()`, the agent's buttons for this input frame, to the local player's own, before
  `script_record` writes the frame. From there they travel like key presses: through `drnet_exchange` when online,
  so the lockstep and the desync detection are unchanged.
- **The state code only reads.** The agent runs on one machine, and whatever its code changed in the game there
  would be a desync: no random calls, no instances, data structures, buffers or surfaces created (ids are plain
  numbers and would shift), no game variable written, no events run. The JSON is built with plain string
  functions instead of structs and `json_stringify`, to stay with what UndertaleModTool's compiler is known to
  take. Game variables are read by name (`variable_global_exists`,
  `variable_instance_exists`), so a chapter without one of them gives `null` instead of an error.
- **When `done` is sent.** An input is done when the game has applied its last frame. The DLL knows the frame:
  `assign()` notes in `sample_frame` where the sample of the last `drnet_exchange` went, up to `delay` frames
  ahead. `done` goes out at the start of the first frame after it, so its state shows what the input did.
- **A changing delay.** With `delay=auto`, `assign()` holds a sample back when the delay shrinks (it goes out merged
  with the next one) and repeats it when the delay grows. Two taps one frame apart could become one press that
  way. `assign()` notes in `sample_put` how many frames the last sample went into, and `drnet_agent_bits()` gives
  the same buttons again after a held sample and leaves out the repeated frames of the step being played. So no
  press is lost or merged; a step can only get longer, by the frames the delay grew, when it grows during the
  step's last frames. A held sample has no frame yet, so its `done` waits until `assign()` has written it.
- **Chapter change.** The new game process listens on the same port. The listener is exclusive
  (`SO_EXCLUSIVEADDRUSE`), and Windows keeps such a port busy while a connection accepted on it still lives. So
  `dro_game_change` calls `drnet_agent_stop()`, which closes the port and then the connection with a reset, and a
  game that finds the port busy at its start tries again every second (`dronline_agent_poll`). The port goes first
  because an agent connects again as soon as its connection breaks, and must not get through to the old port.
- **Who may connect.** Any program on the PC: there is no password, which is why the key is off by default. A
  browser is kept out by the first line: a connection that does not start with a JSON object, as every HTTP
  request does not, gets one error and is closed. The socket is not inheritable (see "The socket must not be
  inheritable" below), so the process of the next chapter can listen on the same port.

`native/test_agent.py` tests the DLL side without the game, on Linux under Wine and on Windows: `test_agent.exe`
stands in for the game, calls the DLL in the order the GML does and moves a point with the input it gets. The
script checks the replies and their order, about 45 kinds of refused command, the limits, `clear`, a second
connection, input that ends with its connection, an HTTP request, the port closed and opened again while the
agent still holds its old connection, an agent that connects again right after closing (with the worst timing, which
a busy computer only has now and then, and with up to 1 MB still unread), replies of 300 KB, and, with a host and a client in lockstep, that `done`
shows exactly the frames of the input, also while the automatic delay grows and shrinks.

## Determinism hazards

`tools/scan_determinism.py` lists them. Chapter 5 (game 0.253 + mod v19):

| Hazard | Uses | Entries |
|---|---|---|
| random calls | 2939 | 660 |
| system clock | 94 | 52 |
| audio state | 58 | 40 |
| video | 13 | 3 |
| fps / delta time | 19 | 11 |
| window / display | 17 | 9 |
| file reads | 20 | 11 |
| mouse | 42 | 8 |

Random calls are fine as long as every machine consumes the RNG in the same order with the same seed.
Clock, audio and fps reads are the real risks; record/replay shows which ones matter in practice.

**System clock.** Audio state already goes through the virtual audio clock, the video through the virtual video
clock (both below), and the monotonic timers used in gameplay go through the lockstep frame clock online (and the
real built-ins offline):

- `get_timer()` (5 entries, including `obj_spin_petal`'s Draw which sets `x` and desynced the Chapter 5 garden on
  the first frame) → `dro_get_timer()`, returning `frames × 1000000 / 30` µs.
- `current_time` → `dro_current_time()`, returning `frames × 1000 / 30` ms (tested online in a two-player battle,
  where `obj_heart`'s Draw reads it, without a desync; the game-logic entries below are not tested in the game yet).
  That covers the 20 Chapter 5 game-logic entries (`scr_wave`, `obj_caterpillar_dash`, `obj_climb_susie`,
  `obj_cliff_petalwarp` and `_old`, `obj_dw_flowerydash`, `obj_dw_post_fountain_close`, `obj_flowery_runner`,
  `obj_flowery_shooter`, `obj_towery_flowery`, `obj_rotating_bullet_new`, `obj_waterpit`, `obj_plat_coin`,
  `obj_plat_enm_yellow_miniboss`, `obj_plat_finalflowery`, `obj_plat_hanging_key`, `obj_plat_pinatabell`,
  `obj_plat_stringed_object`), as well as Draw animations and `scr_screenspace`'s per-frame cache key (which still
  changes once every lockstep frame). `date_current_datetime()` is left untouched so `scr_save` writes the real date.
- `delta_time` → `dro_delta_time()`, returning `1000000 / 30` µs (one fixed 30 fps frame, matching `dro_get_timer()`
  and the virtual audio clock; covers the rhythm game, not tested in the game yet).

**Other chapters** (same scanner, game 0.253 + mod v19, uses / entries):

| Hazard | Ch 1 | Ch 2 | Ch 3 | Ch 4 |
|---|---|---|---|---|
| random calls | 416 / 113 | 1951 / 524 | 2507 / 660 | 2338 / 519 |
| system clock | 1 / 1 | 3 / 3 | 23 / 13 | 133 / 63 |
| (clock outside Draw) | 1 | 3 | 7 | 34 |
| audio state | 2 / 2 | 80 / 45 | 50 / 33 | 74 / 47 |
| video | 0 / 0 | 0 / 0 | 9 / 3 | 0 / 0 |
| fps / delta time | 2 / 2 | 3 / 3 | 14 / 7 | 21 / 13 |
| window / display | 14 / 9 | 15 / 9 | 22 / 13 | 20 / 12 |
| file reads | 10 / 8 | 15 / 12 | 26 / 19 | 19 / 14 |
| mouse | 0 / 0 | 15 / 6 | 34 / 9 | 36 / 8 |

All five chapters share the same input design (`obj_time` Begin Step, slots 0–9 / 200–205 / 300–305), so the
virtual input layer carries over; the work per chapter is mostly these hazards. Chapter 4 has the most clock
reads in game logic.

## Pitfalls found while testing

- **GameMaker DLL functions with more than 4 arguments must take numbers only.** Otherwise the runner
  refuses to bind the function ("has more than 4 parameters and they are not all numbers") and every
  call silently returns 0. That is why the host address is passed separately (`drnet_set_host`).
- **Extension functions must also be in the FUNC table**, or the compiler emits a variable call and the
  game fails with "Variable drnet_... not set before reading it" (`patcher/utmt/add_extension.csx`).
- **Do not dispatch window messages while blocking.** Running GameMaker's window procedure in the
  middle of a frame deadlocked both games; peeking (`PM_NOREMOVE`) is enough to keep the window alive.
- **DELTARUNE fires Game End when it restarts itself at chapter start** (`room_gms_debug_failsafe`
  → `ROOM_INITIALIZE`), so nothing in Game End may close the network socket.
- Under Wine/Proton with two monitors, the game positions its window from the X11 monitor layout, which
  can differ from the Wayland compositor's layout, so windows may open off screen.
- **The socket must not be inheritable.** A chapter change (`game_change()`) starts a new game process that
  inherits the old one's handles, and the old process exits without Clean Up. An inherited socket kept the host
  port bound inside the new process, so hosting again failed. `drnet.c` creates its socket with
  `WSA_FLAG_NO_HANDLE_INHERIT` (making it non-inheritable afterwards passed the Windows test, 2026-11-23).
- **No networking at process exit.** A goodbye sent from `DllMain` (`DLL_PROCESS_DETACH`) was logged as sent
  but never arrived (Windows, 2026-11-23), so it is sent from Game End and the chapter change instead, while the
  game still runs.
- **Same sources, different `data.win`.** `import_code.csx` compiled the files in `Directory.GetFiles` order, which is
  the file system's own order. The import order decides where new strings, functions and variables land, so the same
  commit, input and UTMT gave `3ea8870e…` in one work folder and `64eeeb3f…` in another (2026-11-23). The import is
  now sorted (ordinal). The UTMT version changes the result too (`491b656` gave `96bbf214…`), so every player must
  build with the same UTMT commit, or use one shared build.

## Playing over WireGuard

WireGuard puts both PCs on one private network, so the game works as on a LAN:

- Only the PC that runs the **WireGuard server** needs a forwarded port on its router: WireGuard's own UDP port
  (51820 by default). The game's port needs no forwarding.
- In `dronline.ini` on the clients, `host=` is the game host's **WireGuard address** (for example `10.8.0.1`),
  not its public internet address.
- Windows Firewall often classes the WireGuard network as *Public* and blocks incoming traffic. The game host
  needs an inbound rule for **UDP 7845** (or for `DELTARUNE.exe`) on that network. With the star topology only
  the host needs it.
- Packets are small (16 frames of input per packet), so WireGuard's lower MTU is no problem.
- Any PC can be the game host; it does not have to be the one running the WireGuard server.

## Headless test

`tools/headless_test.sh` starts a host and a client of the patched chapter directly (no launcher) inside
invisible `gamescope --backend headless` instances and prints both `drnet.log` files. Result on Chapter 5
(Proton GE 10-34, one PC): connected at frame 1, 1500 frames in lockstep, no desync. (That run was before the
waiting screen; since then a game that waits for the others logs "frozen at frame 1" and "connected at frame 1
after N frames frozen, immortal SOUL off, leash off".)

## Players off screen: arrows, leash and own camera

The shared camera follows Kris (player 1), as in the game, and game logic reads it (`camerax()`/`cameray()` in about
345 Step, Alarm and Create events and 38 scripts of Chapter 5), so it must be identical on every machine. The Local
Multiplayer mod lets players 2 and 3 walk their party member anywhere, also off the screen, where nobody sees it, not
even its own player. There are three answers, and each can be turned on or off:

- **Arrows** (`arrows=1`, the default; drawing only): in the overworld an arrow at the edge of the screen points to
  every player whose character is out of the view that is drawn, your own included: that one is labelled YOU, the
  others P1 to P3. Where two of them are off the screen in the same direction, your own label keeps its place behind
  the arrow and the others line up behind it. Player 1 is Kris (`obj_mainchara`); players 2 and 3 steer the party
  member (`obj_caterpillarchara`) whose `controls` is 1 or 2. Drawn in obj_time's Draw GUI in the game's font with
  an outline; they only read instances and put the draw settings back. Tried with two copies on one PC: player 2
  walked off the screen, the host showed P2 and the client YOU, without a desync.
- **Leash** (`leash=1`, off by default; game logic): a step that takes player 2's or 3's character further past an
  edge of the shared view is taken back, on that axis only (steps back in are free), and a character that the view
  left behind (fully out of view for 30 frames, because Kris walked on) is put where it would stand when following
  Kris: Kris's position minus its `halign`/`valign`, as the mod's own follow code does. It runs once per frame at the
  start of obj_time's Begin Step (`dronline_leash` in `dronline_step`, after this frame's input is in place), only
  while the players walk freely (no battle, menu, textbox or cutscene: `global.fighting`, `global.interact`, and an
  open menu, `global.menuno` above 0, on its own; `dronline_walking`, the same check as the own camera's) and only
  for a character that is shown. A step is what moved the character since the previous frame, and it counts only
  where the leash checked the character in that frame too, in the same room (`dro_leash_frame`): whatever moved it in
  a frame without the check (a cutscene that moves it off the view and gives control back, say) is not taken back. It
  reads only the shared camera, positions, the room, the frame number and those three globals, so it changes
  positions the same way on every machine. The host decides: `leash` goes into the session flags (bit 1, next to the
  immortal SOUL in bit 0) that `WELCOME` carries, so drnet.dll needs no change, and the `data.win` check makes sure
  every machine runs the same code. A step taken back on one axis only puts the character where it never stood: that
  place is kept only if no wall (`obj_solidblock` or one of its children) is there, otherwise the whole step is taken
  back, to where the character stood one frame earlier. While a player pushes against the edge, the character is
  drawn up to one step past it. Tried with two copies on one PC: player 2 stopped at the left edge of the view, and
  when Kris walked away it came back next to him after a second; no desync.
- **Own camera** (`camera=own`, default `shared`; drawing only): in the overworld, once the own character gets
  closer than 40 px to an edge of the shared view, each machine moves its view just as far as it must to keep the
  character that far inside, so it follows smoothly, within the room and within the camera clamper the character
  stands in, as the game does for Kris; it glides back when the character returns. The glide keeps to that clamper
  as well. The game's own camera never glides into a clamper (it is inside at once when Kris walks into one), and
  neither does this one: a glide that would start outside the clamper (the shared view keeps to Kris's, which can
  be another one) starts at its edge, and on the way back the view goes straight to the shared one where the glide
  would leave the clamper. With the leash on it stays shared, since every character stays on the shared screen
  then, and so it does in a battle, a textbox or a cutscene (`global.fighting`, `global.interact`) and while a menu
  is open (`global.menuno` above 0, checked on its own, since the analysis below relies on it; `dronline_walking`,
  which the leash uses too). The own view exists only while the game draws: obj_time's Pre-Draw moves the view
  (`dronline_cam_begin`; the game itself moves the view in Pre-Draw for its sun shadows, and obj_time has no
  Pre-Draw in Chapter 5, so the importer creates one; a created event would replace one that obj_time inherits, so
  where obj_time has a parent it calls `event_inherited()` after the hook) and obj_time's Post-Draw puts the shared
  position back (`dronline_cam_end`, also called defensively at the start of the next Begin Step), into the camera
  it moved and only while the view still shows that one: its handle could be another camera's by then. Drawing
  code that gives the view another camera keeps the own camera off (below), since the camera it switched away from
  would keep the own position. The restore and its defensive call both run in obj_time's events, so drawing code that
  can deactivate obj_time, destroy it or turn it into another object keeps the own camera off as well (below):
  neither would run, and the view would keep the own position into the next step. A camera that follows an instance
  (the game sets one with `camera_set_view_target` in its dash and platforming sections) is moved by the engine
  itself, maybe after Pre-Draw, so the own view stays shared while one is set. So it does while the own character is
  hidden: in climbing sections the mod hides the party members and gives the players other objects to steer. There is
  still one view, so every Draw event runs once per frame. (A real split screen would run every Draw event twice per
  frame: about 400 of Chapter 5's 979 Draw events change variables and some call `random()`.)

  **The risk** is the drawing code itself: every Draw Begin, Draw and Draw End event, the other objects' Pre-Draw and
  Post-Draw events, and the user events and scripts they run read the own view, and some of them store what they
  compute into the game state. `patcher/camera_scan.py` finds those at build time (its docstring has the rules;
  `tools/scan_camera_draw.py` prints its decisions for your own decompiled chapter, the same ones the patcher makes:
  it rewrites the code as the patcher does before the analysis. Like the patcher it needs every code entry and the
  object parents: `export_code.csx` writes `_export_complete.txt`, with the number of entries, only when nothing
  failed. `--partial` runs without that, which is then not the patcher's decision. It stops when a file in
  the folder changes while it reads, as when another build exports into it) and the patcher acts on each.
  obj_time's own drawing code counts too, except its Post-Draw, where the restore comes first. The analysis also
  reads everything that drawing code runs right away, inside it: the user events it runs (also through
  `with (obj_x)` blocks; `event_user(n)` with a number that is not written out can run any of them, so they all count),
  the events it runs through `event_perform()` (every one of the type where the
  number is not written out; a drawing event run that way, other than obj_time's Pre-Draw and Post-Draw (below), is
  that instance's own drawing code, which is read anyway, and the instance exists while it runs), the Destroy and
  Clean Up events of instances it destroys (`instance_change(obj, true)` runs them too, before the instance becomes
  an `obj`), the Create events of instances it creates (and their parents') and, before those, their Pre-Create
  events, which set the object's variable definitions, both also of a copy (`instance_copy(true)` copies the
  instance that runs it and runs the copy's creation events), a parent's event run through
  `event_inherited()`, and so on from each of those (a Create event that creates another instance, say). A script
  runs for the instance it is called for, so one called inside `with (obj_x)` (also where its parentheses go on over
  several lines) runs its user events and `instance_destroy()` for `obj_x`, and one called in the parentheses, as in
  `with (scr_pick())`, for the instance that runs the `with`. What runs for the instances of an object runs for its
  children's too, each in its own version of the event. The object an instance is created from is read from its
  argument (`instance_create_layer(x, y, layer, obj, struct)` creates `obj`, whatever the struct names), also through
  scripts that pass their own parameter on (the game's `instance_create` is one; a chain of them is followed to its
  end), which are resolved where they are called; where such a script sets that parameter itself, the objects it sets
  it to count too, and anything else lists the object. What it finds there counts for the object whose drawing code
  ran them, also when they are reached through the scripts that drawing code calls; `script_execute(scr_x, ...)`
  counts as a call of `scr_x` and `script_execute(self.f)` as one of `self.f`, as with `script_execute_ext()` and
  `method_call()` (one spread over several lines keeps them, since the patcher fixes lines by their numbers), and a
  call whose arguments go on over several lines is read whole, where it starts, also for the camera in its arguments
  (`spawn(` with `camerax());` on the next line). The default values of a function's parameters count as the first
  lines of its body, where a call that leaves one out runs them
  (`function scr_drop(arg0 = camerax())`; one of Chapter 5's methods has defaults like that), strings included, so a
  default that sets a menu value by name (`arg0 = variable_global_set("menuno", 1)`) counts as below. A function kept
  in a variable is followed too: a method (`shake = function() {...}`, also
  `shake = method(inst, function() {...})`), a function declared by name in an object's event
  (`function shake() {...}`, which the instance keeps in its variable `shake`), or a script or method given to a
  variable (`f = shake`, `f = scr_x`, `f = method(self, shake)`, also through other such variables; `f = self.shake`
  and `f = obj_x.shake` give that instance's variable `shake`, also where a script has that name), called through its
  variable in the drawing code or in the scripts and functions that this code runs, and so on. What it creates,
  destroys and runs counts as above, from the function in the variable that the call reads: the instance's own
  (`f()`, `with (obj_x) f()`, `obj_x.f()`; `self.f()` and `obj_x.f()` read the variable also where a script has that
  name, which a bare `f()` calls), put there by the code of its object, its parents or children, a `with (obj_x)`
  block or `obj_x.f = ...`, or by code that can put it into any instance's variable (`inst.f = ...`, or a script,
  which sets it for the instance that calls it); for a call on an instance the analysis can't name (`other.f()`), any
  function of that name. A local variable (`var f = scr_x`) is the code's own, also inside a `with` block. It runs
  for the instance it is bound to, as in GameMaker: a method for the instance whose code made it, wherever it is
  called from (`obj_b.f = function() {...}` in obj_a's code runs for that obj_a instance), `method(inst, f)` for
  `inst`, whether `f` is a method or a script, and a script given without `method()` or a function declared by name
  in an event for the instance that calls it; what its lines put into variables goes to that instance's
  (`method(obj_b, function() { f = scr_x; })` sets obj_b's `f`). A call through a variable changes state as the
  function in it does: `spawn(camerax())` where `spawn = scr_spawn_at` counts as `scr_spawn_at(camerax())`, and so
  does `self.spawn(camerax())` where the instance's `spawn` holds it, also where a script is called `spawn`; a camera
  value in the arguments of a call that changes state counts also where the function keeps something of its own as
  well (`marker = cameray()` in `scr_spawn_at`), and so does a camera value that chooses the function
  (`f = (camerax() > 100) ? scr_x : scr_y`) or the instance the call names (`inst.f()`). Where such a function reads
  or moves the camera, that lists the
  object; for that a method is found by name, whichever object defines it, which errs on the side of listing. A
  function passed to a script as an argument (a parameter, a bare `arg0`, `arg1` and so on in the decompiled code,
  holds whatever each call passes; `self.arg0` is the instance's variable), written out in a struct
  (`{ f: scr_x }`), or returned by a call and kept in a variable (`f = pick()`: in the game such a value is mostly a
  number or an instance) is not followed. A variable that gets one of several
  (`f = k ? scr_x : scr_y`, `f = g ?? scr_x`) can hold each of them. Drawing code that runs one which
  `script_execute()` or `method_call()` gets from an expression (`script_execute(k ? a : b)`), or that calls
  one straight from an array or from what another call returns (`list[0]()`, `pick()()`), or through a parameter
  (`arg0()`), or through a variable that got it from an array or a parameter (`f = list[0]`,
  `f = variable_struct_get(s, "f")`, `f = arg0`, then `g = f ?? scr_x`, by the name of the variable), or that calls a local variable
  named like a script, keeps the own camera off, because any function could run there. A user event run on,
  or the destruction or creation of, an instance the analysis can't name (a variable, also one whose name starts with `obj_` where the game's code binds that name as a variable,
  as in
  `var obj_t = obj_sun; with (obj_t) ...`, since it holds whatever was put into it and not that object; `other`, an
  object number the decompiler left as a number) lists the object too, since its events can't be looked up, and so
  does an event that `event_perform()` runs where the type is not written out, or that `event_perform_object()` runs.
  A run of obj_time's Pre-Draw or Post-Draw (`with (obj_time) event_perform(ev_draw, ev_draw_post)`) lists the object
  as well: the patcher's calls there would move the view to the own camera or back in the middle of drawing, or keep
  the own view after the restore. So does code that can deactivate obj_time (`instance_deactivate_object()` of it, of
  an ancestor of it or of an instance the analysis can't name, `instance_deactivate_all()`,
  `instance_deactivate_region()` and `instance_deactivate_layer()`, but not `instance_deactivate_all(true)` that
  obj_time runs itself, which keeps it running), destroy it or turn it into another object: its Post-Draw and Begin
  Step, which put the shared camera back, would not run. In Chapter 5 only the game-over screen of the minigames does
  that (`instance_deactivate_layer()` in its Draw event), and it is on the list anyway. A script that answers under a
  camera condition ("is this on screen?") counts as a camera read, one that returns what a state-changing call gives
  (`return instance_create(...)`) counts as changing state, a with-block over a camera expression counts as a camera
  condition, and collision events count as logic. A script that returns a value computed from a variable that drawing
  code set from the camera carries that value to its caller, also through the scripts, methods and variables holding
  a function that it calls. Each variable of a declaration is read on its own (`var a = 0, b = camerax();`), and so
  is what the header of a `for` loop sets; a function made inside other code has local variables of its own. A static
  variable (`static edge = camerax();`) keeps what the first call of its function put there, for whoever calls it
  later, so one that gets a camera value, or gets its value when the camera decides so, keeps the own camera off (one
  that starts with a constant or a function is harmless until then). A camera
  value in a struct or an array counts for the variable that gets it, also over several lines. What one round of a
  loop leaves in a local variable is there in the next round, and in a loop that the camera ends (`break`, `exit`,
  `until`) every line runs as often as the camera says, its condition included. What a script does is summed up for
  its callers and read again until nothing is added, however long the chain of scripts that call each other. A target
  chosen by the camera (an index such as `global.slot[floor(camerax())]`, or an instance found at the camera position)
  counts even when the value written is a constant or it is a `++`, and a write through an accessor (`m[? key]`) goes
  into a data structure, also through a local variable.
  - a value stored straight from a camera read into a global, a data structure, or a variable that some logic
    reads (the object's own events outside drawing, its parents' and children's, the scripts they call, or any
    `obj.var`), is computed from the shared camera: the line's right-hand side becomes
    `dro_cam_o(dro_cam_s() ? (...) : 0)`, where `dro_cam_s()` puts the shared position back for that expression
    and `dro_cam_o()` the own view again. Such expressions can nest (the value calls a script that creates an
    instance whose Create event holds one too), so a counter makes only the outermost `dro_cam_o()` put the own
    view back. A line counts as fixed only where the patcher can rewrite it (one plain assignment, a comment at
    the end is kept); any other goes to the list below;
  - a value that only drawing code reads (also one that the object's logic always sets itself before reading it,
    where everything that its calls run counts as reading, however far down, and unless drawing code copies it into
    a variable that logic reads),
    one that stays inside its object (followed through the object's logic, it reaches no position, global, other
    instance, new or destroyed instance, random number, sound, data structure or camera move that uses it), and
    code under a condition that holds only while a menu, textbox or battle is on (when the own camera is off
    anyway) stay as they are. That needs the whole condition to guarantee it: `global.menuno == 1`, alone or joined
    to the rest by `&&`, does; `(global.menuno == 1) == false` or `a || global.menuno == 1` does not, and neither
    does a check on a value that drawing code itself sets (it runs after Pre-Draw turned the own view on, so a
    later Draw event in the same frame can see the value with the own view still on), by assignment or by name
    (`variable_global_set("menuno", 1)`, the setters on `global`; one that doesn't name the global with a string
    counts for all three). That includes the events, scripts and methods drawing code runs, repeated until nothing
    more is found, however many rounds that takes;
  - everything else (positions, new instances, random numbers, camera moves, also giving the view another camera
    (`view_camera[...] = cam` with any index), stores inside `with` blocks, values that went through local variables
    or scripts first, targets chosen by the camera, state changed under a camera condition) puts the object on a
    list, and while one of those objects exists the own camera stays on the shared view (`dro_cam_unsafe()`,
    generated per build). If the analysis itself fails, the build still works and the own camera never moves; that
    depends only on the decompiled code, so every build of the same files falls back alike. Running out of memory
    (`MemoryError`) stops the build instead: that is this machine's limit, and another machine would build a
    different `data.win`. If the object parents
    that `export_code.csx` writes for it can't be written or read, the build stops: a `data.win` built without them
    would differ from the other players' builds of the same files, and the handshake refuses a different `data.win`.
    An empty file is not an error: `export_code.csx` writes it whole or not at all, so it means that no object has a
    parent, and the build output says so.

  For Chapter 5 (1.05 with Local Multiplayer v19) that is 103 lines computed from the shared camera and 125 objects
  that keep the own camera off. An object whose drawing code creates one of those, or activates one
  (`instance_activate_object()` of it, of a parent or of an instance the analysis can't name,
  `instance_activate_all()`), is listed too, since the list is checked once per frame, in Pre-Draw, where a
  deactivated instance doesn't count. In 56 of the 152 Dark World rooms (14 of the 36 garden rooms) no such object is
  placed or created at room start; many others hold one from the start, for example the culling manager that every
  culled object creates. One created later (a talk bubble, say) turns the own camera off while it exists. The
  analysis reads the decompiler's output line by line and is deliberately cautious, but it is an analysis, not a
  proof: a desync shows in the status line, and `tools/diff_state.py` names the object. The price of the fixed lines
  is visual: where drawing code also uses such a value, players 2 and 3 with the own view moved see that part where
  the shared view would show it: the party's HP panel that stays up after an overworld hit (in a room with overworld
  bullets such as the scissor flowers it can stay until the menu is opened), the Dark World menu panels sliding out
  for 2 to 3 frames after the menu closes, and a textbox frame left for a few frames after a dialogue.

## Virtual audio clock

Some logic follows the music: the Chapter 5 logo appears on `audio_sound_get_track_position`, rhythm sections
time notes by it, and many scripts wait for `audio_is_playing`. Audio starts with a different latency on every
machine (this caused a 1-pixel desync in the intro), so online every audio state read is answered from the
lockstep frame counter: position = offset + frames since start / 30 × pitch, with pause, resume, stop,
set-position and pitch tracked per sound instance. The real sound still plays normally. A sound that ends on its
own is dropped from that table 10 s later (checked every 300 frames, the same on every machine), so the table
does not grow with every text sound and step of a long session. Music that the game frees without stopping it
(`audio_destroy_stream`, for example after a door has faded it out) leaves the table at once
(`dro_audio_destroy_stream()`): a loop has no end of its own, and rooms start their music only when none plays.

`audio_sound_length` of a playing sound comes from that table too (`dro_audio_length()`): a sound that has ended is
unknown to the audio device, and each machine's device ends it at its own time.

## Virtual video clock

Chapter 5 plays an intro video at the start of the Dark World. The game leaves the video's room when the runner
reports `video_end`, and it counts frames only while `video_get_status()` says that the video plays. Both come from
each PC's own video player, which starts with a different latency everywhere. Where the player can't decode the
video, as under Proton, it never starts and never ends, so the game waited in a black room forever (issue #63).

So online (and in solo, record and replay) everything the game reads about the video comes from the lockstep frame
counter, like the virtual audio clock:

- `video_open`, `video_close`, `video_pause` and `video_resume` still drive the real player where it works, and keep
  the state of the virtual one. The game also hands `video_resume` over without calling it
  (`scr_script_delayed(video_resume, 90)`), so the patcher replaces that reference too (`REF_RULES`).
- `video_get_status`, `video_get_position` and `video_get_duration` answer from the virtual one. The length stands in
  `dronline_video_length()` (910 frames for both language versions), because a PC that can't play the video can't
  tell its length either. A video that is not listed there counts as 30 s and leaves a line in `drnet.log`.
- When the length is over, `dronline_video_step()` sends the game `video_start` and `video_end` in the same frame on
  every machine. The start goes first because the game acts on the end only after a start. The runner's own
  `video_end` is ignored online (`dro_async_type()`); its own `video_start` goes through, because only drawing
  follows it.
- The game remembers in `dr.ini` that the video did not finish last time and then asks whether to skip it. That file
  differs between the PCs, so online the question is not asked (`dro_video_ini_value()`).

A PC that can't show the video keeps a black screen for its 30 seconds, with a line that says why
(`dronline_draw_video_note()`), and goes on together with the others. If the game runs slower than 30 frames per
second, the real video ends a little before the game goes on.

Tested in the game with copies on one PC (2026-12-21 and 22). Wine 9.0: a host that plays the video and a client
without a decoder left the room in the same frame with equal state hashes, also with 80 ms of added latency and a
client whose `dr.ini` says that the video failed last time. Real Proton (GE-Proton10-34, neither copy can play the
video): the same, with and without 80 ms. Windows: the video shows in both copies; their players ended it at frames
1788 and 1789, and both copies left at frame 1792. Not tested yet between two PCs. Chapter 3 plays a video as well;
the port needs its length in `dronline_video_length()`.

Local-only keys (`Esc` held to quit, `F4` fullscreen) read the real keyboard; they do not change game state.
Only these two questions do: a newly pressed `Esc` and the Windows key (`keyboard_key`) also cancel in the mod's key
settings, which every machine must do in the same frame, so there they count as not pressed. Online those settings
can only give an action a key that some player already uses, because no other key is sent.
