# DeltaruneOnline

Online multiplayer for DELTARUNE, built on top of the [Local Multiplayer mod](https://gamebanana.com/mods/601376) by Yomsman.
Every player runs the game on their own PC, and the games stay in sync by exchanging only controller input each frame.

> **Status:** Chapter 5 runs in lockstep between two PCs over the internet (a Windows host and a Linux client under
> Proton, about 14 ms ping). Two people have played it that way through the first battle of the Dark World without a
> desync (2026-11-23), and when one player quits, the other game shows it within 50 ms. On one PC, a host and a client
> have played that battle to its end on a newer build, again without a desync (2026-11-26). Not tested yet: a longer
> session, a chapter change, and three players on separate PCs. With `agent=<port>` a program on the same PC, such as
> an AI agent, can read the game state as JSON and send input ([docs/agent-api.md](docs/agent-api.md)); its network
> side is tested without the game. In the game it has been tried in `mode=solo` and in an online session on one PC,
> with an agent on the host and one on the client (not yet between two PCs or across a chapter change).
> `tools/deepseek_player.py` lets a DeepSeek model play through it toward a goal given in words (with your own API
> key; tried in the game in solo, see its section there).

> **Vibecoded:** this project is made with AI (Claude): code, analysis and documentation.

## How it works

- **You build it locally.** The patcher takes files you already have: your copy of DELTARUNE and the Local Multiplayer mod
  downloaded from GameBanana. It applies the changes on your machine. No game or mod files are distributed here.
- **Input lockstep.** All players run the full game from the same save. Each frame, every game sends the pressed buttons
  of its local player and receives everyone else's. Because every game receives the same input, they all compute the
  same result, so no game objects need to be synchronized over the network.
- **No input lag, no slowdown.** Each game measures its ping and sends its input just early enough that nobody ever
  waits, so the game keeps its full 30 fps. Your own SOUL is still drawn without delay, and bullets hit it where you
  see it: your game decides your hits and tells the others, so dodging feels like single player. The other players'
  hearts are drawn faint on your screen (`other_souls`, 10 % by default), so you never mistake one for your own.
- **Waiting screen.** Until everybody is connected, the game is paused and shows "Waiting for the Other Player" in
  the game's own font, with your role, the address, the time left (it gives up after 2 minutes) and, on the host,
  why a player was turned away. Hold Esc to quit. Who hosts is set in each player's `dronline.ini` (`mode=host` or
  `mode=client` with `host=<address>`). Tried with two and three copies of the game on one Windows PC, not yet
  between two PCs.

### Roadmap

1. **Virtual input layer**: route every keyboard and gamepad read (game and mod) through one layer that returns
   network input for remote players.
2. **Transport**: a small native DLL (UDP, star topology through the host, automatic input delay from the ping).
3. **Determinism**: shared random seed; game logic must not depend on audio playback state, the mouse or the
   system clock. The virtual audio clock, the virtual video clock (the intro video ends for everybody in the same
   frame, also on a PC that can't play it), the lockstep frame clock (`get_timer()`, plus `current_time` and
   `delta_time`) and deterministic mouse reads (off-screen cursor, no buttons online) are done.
   See [docs/DESIGN.md](docs/DESIGN.md).
4. **Desync detection**: every N frames compare a hash of the game state (positions, RNG state, flags).
5. **Patcher**: UndertaleModTool CLI scripts that apply the changes to the user's own files.

6. **Own SOUL**: your heart reacts without delay and is hit where you see it (done for the red SOUL), and the
   other players' hearts are drawn faint (`other_souls` in `dronline.ini`, default 0.1, 0 hides them; checked in
   an online two-player battle). A press on the FIGHT timing bar counts where you saw the bolt. Next: your
   character in the overworld.
7. **Online-only quality of life** (planned):
   - **players off screen**: an arrow at the screen edge points to every character you can't see, your own
     included (`arrows=1`, the default); optionally players 2 and 3 can't walk off the screen (`leash=1`, set by
     the host); optionally your screen follows your own character when it walks away from the others
     (`camera=own`), wherever the patcher can show that this cannot change the game (docs/DESIGN.md, "Players off
     screen"). Tried with two copies of the game on one PC.
8. **Session start**: a client plays on a copy of its saves and never writes to its own; the host's mod settings
   (`keyconfig_mod.ini`) apply to everybody, and different saves or another language are found before the game starts
   (done). Next: send the host's saves automatically; for now they are copied into `dronline_session` by hand.
9. **Chapters 1 to 4**: port the patch; the hazard counts per chapter are in [docs/DESIGN.md](docs/DESIGN.md).

The first prototype targets Chapter 5 and is tested with two copies of the game on one PC before going over a network.

## Usage

Step-by-step guides for players (building, playing with a friend, settings, troubleshooting) are in the
[wiki](https://github.com/Czekoloczek/DeltaruneOnline/wiki).

You need Python 3.11 or newer, the [UndertaleModTool](https://github.com/UnderminersTeam/UndertaleModTool) CLI
and `drnet.dll` (build it with `native/build.sh`). Every player must build UndertaleModTool from the same commit:
a different version writes a different `data.win` from the same files.

The easiest way is `patcher/build.py`. It checks that your Chapter 5 and the mod are exactly the versions it knows,
applies the mod with xdelta3, runs `dronline_patch.py`, and writes `data.win` and `drnet.dll` to
`build/chapter5_windows/`. At the end it prints the SHA-256 of the new `data.win`:

```
python3 patcher/build.py --game "DELTARUNE" --mod "deltarunelocalmultiplayer_v19" \
    --utmt PATH/UndertaleModCli.dll --out build
```

Or run the patcher yourself on a Chapter 5 `data.win` that already has the mod. It writes `chapter5_online.win`
and puts `drnet.dll` next to it:

```
python3 patcher/dronline_patch.py --utmt PATH/UndertaleModCli.dll \
    --data "DELTARUNE/chapter5_windows/data.win" --out chapter5_online.win
```

To install, whichever way you built it:

1. Copy your whole DELTARUNE folder and play from the copy. Leave the Steam folder as it is: Steam can put its own
   files back when it updates or verifies the game, and then your `data.win` no longer matches your partner's.
2. Put both files into the copy's `chapter5_windows` folder: the patched file as `data.win` (rename
   `chapter5_online.win` if you ran the patcher yourself) and `drnet.dll` next to it.
3. Compare the SHA-256 of that `data.win` with every other player's. `build.py` prints it; otherwise run
   `certutil -hashfile data.win SHA256` on Windows or `sha256sum data.win`. If they differ, the games will not stay
   in sync (and `drnet.dll` refuses to connect with a message showing both hash prefixes): check that everyone started
   from the same game, mod and UndertaleModTool versions.

Without a config file the patched game behaves like the original. To enable a mode, copy
`config/dronline.ini.example` to the save folder as `dronline.ini`. See [docs/DESIGN.md](docs/DESIGN.md) for how it
works and how to test determinism.

For tests, `immortal=1` in `dronline.ini` keeps the party alive in battles: damage does not lower HP and there is
no game over (story battles meant to be lost still end as written). Online the host's setting applies to everyone.
The status line shows `IMMORTAL SOUL` while it is on. In a session of three copies on one PC it was on in all
three and the games stayed in sync; it has not been checked in a battle yet.

## Requirements

Every player needs:

- their own copy of DELTARUNE (current Steam version),
- the Local Multiplayer mod by Yomsman, downloaded from [GameBanana](https://gamebanana.com/mods/601376).

## Known challenges

From a review of the Chapter 5 code (game patch 0.253 + Local Multiplayer v19):

- random number calls in about 660 code files,
- about 36 files that depend on audio state (for example the rhythm minigame),
- about 52 files that read the system clock,
- an intro video whose start and end come from each PC's own player (it does not play under Proton),
- input is read directly in many places of both the game and the mod,
- every chapter is a separate `data.win`, so changes have to be redone after game and mod updates.

## Contributing

- **Found a bug?** Open an issue with the bug report form. Report security problems privately, as described in
  [SECURITY.md](SECURITY.md).
- **Never commit game or mod files**: `data.win`, `.xdelta` patches, decompiled code, sprites, audio, or built output.
  The `.gitignore` blocks the common ones.
- Express changes as code and rules that the patcher applies to the user's local files, not as copies of modified
  game or mod code.
- Say which chapter, game version and mod version a change targets.
- Update the docs your change affects in the same pull request (README, `docs/DESIGN.md`, the ini example, script
  help), and list the wiki pages that need an update in its description. The rules for AI agents and reviewers,
  this one included, are in [CLAUDE.md](CLAUDE.md).
- Before opening a pull request, run `bash tools/verify.sh`: unit tests, the `drnet.dll` build, the lockstep test
  and the Agent API test, all without game files. The last two need Wine on Linux; without it `verify.sh` skips
  them and says so.
  `bash tools/setup_env.sh` installs what it needs (Python 3.11+, mingw-w64, Wine).
- Test with two copies of the game on one PC before testing over a network.
- Claude reviews every pull request from a branch of this repository on its own. A pull request from a fork gets no
  review, because GitHub keeps the token from its runs, so the review check fails and says so; someone with write
  access can push the commits to a branch here and open a pull request from it. For a second opinion from DeepSeek, PolskiKapsel or Czekoloczek
  (the only logins on the workflow's list) comments `/deepseek-review` on the pull request (options:
  `model=flash|pro`, `reasoning=none|low|high|max`). A manual run of DeepSeek Review with scope `repo` reviews the
  whole repository instead, in five parts, and puts the report on the run's page (`parts`, such as `1,2`, repeats
  only some of them). See
  [the workflow](.github/workflows/deepseek-review.yml).

## License

DeltaruneOnline's own code (the patcher, the GML, `drnet.dll`, the tools and the tests) is free software under the
[GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later). If you give someone a changed
version, you must also give them its source code under the same license; it does not have to be published for
everyone. If you run a changed version that other people use over a network (for example a server they connect
to), that version must clearly offer each of those users its source code, free of charge, from a network server,
for example with a link to its repository (section 13 of the license).

The license does not cover DELTARUNE or the Local Multiplayer mod: they keep their own licenses (the mod's is
CC BY-NC-ND). A `data.win` you build combines this code with the game's, so never share it: everyone builds their own.

## Credits

- **Local Multiplayer mod** by Yomsman, based on the multiplayer mods by Across_the_games and -S-.
- **DELTARUNE** by Toby Fox.

This project is not affiliated with Toby Fox or the authors of the Local Multiplayer mod.
