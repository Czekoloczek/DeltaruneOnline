// DeltaruneOnline: virtual input layer + lockstep driver.
// Imported by the patcher as gml_GlobalScript_scr_dronline.
// The patcher rewrites every keyboard/gamepad read in the game and the mod to the dro_* functions below.
// This file itself is NOT rewritten, so it can still read the real devices.
//
// Config: dronline.ini in the game's save folder (%LOCALAPPDATA%\DELTARUNE), or dronline_<role>.ini
// when the environment variable DRONLINE_ROLE=<role> is set and that file exists (two copies on one PC).
//   [online]
//   mode   = off | solo | record | replay | host | client
//   players = 2 | 3                            (host/client) number of players; also the Local Multiplayer player count
//   host   = 192.168.1.10                      (client) host address
//   port   = 7845                              (host/client) UDP port, the host must have it open
//   delay  = auto                              (host/client) input delay in frames: auto = from the measured ping, so the game
//                                              never waits; your own SOUL is still drawn without delay. A number fixes it.
//   maxdelay = 6                               (host/client) upper limit for delay=auto, at most 7
//   lag    = 0                                 (testing) extra one-way latency in ms added to every packet this machine sends
//   jitter = 0                                 (testing) random extra 0..jitter ms per packet
//   player = 1 | 2 | 3                         local player
//   seed   = 1234                              shared random seed
//   pad    = -1                                local gamepad index, -1 = first connected
//   debug  = 0 | 1                             (testing) 1: also write dronline_state.txt (the instances at every
//                                              checkpoint up to frame 2400, for tools/diff_state.py) and log every
//                                              state hash after that frame
//   script = dronline_script.bin               (host/client/solo) take the local player's input from this file instead of
//                                              the keyboard and gamepad: one little-endian u16 of action bits per input
//                                              frame, written by script_record or by tools/input_script.py from a text script
//   script_end = idle | keys | quit            what follows the last scripted frame: no input (default), the real
//                                              keyboard and gamepad, or closing the game (the others see "left")
//   script_record = dronline_rec.bin           (host/client/solo) write the local player's input of every frame to this
//                                              file, to replay it later with script=. An existing file is kept: the
//                                              recording then goes to <name>.2, <name>.3, ... With DRONLINE_ROLE
//                                              the role goes into the name: dronline_rec_host.bin
//   agent  = 0                                 (host/client/solo) TCP port of the Agent API, 0 = off: a program on this
//                                              PC connects to 127.0.0.1:<port>, reads the game state as JSON and
//                                              sends input for the local player (docs/agent-api.md). Never open to
//                                              the network; any program on this PC can connect, so leave it off
//                                              unless you use it
//   arrows = 1 | 0                             (host/client) 1: an arrow at the edge of your screen points to every
//                                              character out of your view (overworld only), your own labelled YOU
//   camera = shared | own                      (host/client) own: in the overworld your screen follows your own
//                                              character once it leaves the shared view; the game itself keeps the
//                                              shared camera. Where the patcher can't show that the drawing code
//                                              stores nothing from the own view, the screen stays shared
//                                              (docs/DESIGN.md, "Players off screen")
//   other_souls = 0.1                          (host/client) opacity of the other players' SOULs in battle on this screen,
//                                              so they are not mistaken for your own: 0 = hidden, 1 = as in the game.
//                                              Drawing only, the hearts still dodge and get hit on every machine
//   saves  = own | session                     (host) own (default): play on this PC's own saves. session: on the co-op
//                                              copy in the folder dronline_session, as a client always does; for a
//                                              player who was a client before and now hosts the same game
//   immortal = 0 | 1                           (testing; any mode but off) 1: damage does not lower HP and there is
//                                              no game over, for AI test runs. Online the host's value applies on
//                                              every machine (sent in WELCOME); a client's own is only logged. Not
//                                              in battles that are meant to be lost (story). The status line shows
//                                              IMMORTAL SOUL while it is on
//   leash = 0 | 1                              (host/client) 1: players 2 and 3 can't walk off the screen. The shared
//                                              camera follows Kris: a step that would take their character further
//                                              out of the view is taken back, and a character the view left behind
//                                              (fully out of view for a second) is put next to Kris. Overworld only.
//                                              Online the host's value applies on every machine (sent in WELCOME)
// With no file (or mode=off) the game behaves exactly like the unpatched one.
//
// A client's game reads and writes its saves in the folder dronline_session, not its own ("session files" below).

function dronline_init()
{
    global.dro_mode = "off";
    global.dro_debug = 0;
    global.dro_player = 1;
    global.dro_seed = 1234;
    global.dro_pad = -1;
    global.dro_delay = -1;
    global.dro_maxdelay = 6;
    global.dro_lag = 0;
    global.dro_jitter = 0;
    global.dro_script_file = "";
    global.dro_script_end = "idle";
    global.dro_srec_file = "";
    global.dro_agent_port = 0;
    global.dro_agent_on = false;
    global.dro_immortal_ini = 0;
    global.dro_immortal_want = false;   // asked for: immortal= here, or online the host's flag
    global.dro_immortal = false;        // on: asked for, and the hooks are in this build
    global.dro_leash_ini = 0;
    global.dro_leash = false;           // on: the host asked for it (online only, set when everybody is connected)
    global.dro_agent_tries = 0;
    global.dro_arrows = 1;
    global.dro_camera = "shared";
    global.dro_other_souls = 0.1;
    // Two copies on one PC share the save folder. With the environment variable DRONLINE_ROLE=<name>
    // (letters and digits, at most 16), a copy reads dronline_<name>.ini instead, if that file exists.
    // drnet.dll follows the same rule for its log (drnet_<name>.log). See tools/local_test.bat.
    global.dro_ini = "dronline.ini";
    global.dro_role = "";
    global.dro_save_dir = "";           // client: the folder of its session files, in the save folder (dro_save_name)
    global.dro_saves = "own";           // host: saves=
    global.dro_files_flags = 0;         // this machine's settings, language, seed and saves as session flags
    global.dro_keys_differ = false;     // client: other key settings than the host's (status line)
    var role = environment_get_variable("DRONLINE_ROLE");
    if (role != "" && string_length(role) <= 16 && string_lettersdigits(role) == role && file_exists("dronline_" + role + ".ini"))
    {
        global.dro_ini = "dronline_" + role + ".ini";
        global.dro_role = role;
    }
    if (file_exists(global.dro_ini))
    {
        ini_open(global.dro_ini);
        global.dro_mode = string_lower(ini_read_string("online", "mode", "off"));
        global.dro_player = clamp(ini_read_real("online", "player", 1), 1, 3);
        global.dro_seed = ini_read_real("online", "seed", 1234);
        global.dro_pad = ini_read_real("online", "pad", -1);
        global.dro_players = ini_read_real("online", "players", 2);
        global.dro_saves = string_lower(ini_read_string("online", "saves", "own"));
        global.dro_host = ini_read_string("online", "host", "127.0.0.1");
        global.dro_port = ini_read_real("online", "port", 7845);
        var d = string_lower(ini_read_string("online", "delay", "auto"));
        global.dro_delay = (d == "auto" || string_digits(d) == "") ? -1 : real(string_digits(d));
        global.dro_maxdelay = ini_read_real("online", "maxdelay", 6);
        global.dro_lag = ini_read_real("online", "lag", 0);
        global.dro_jitter = ini_read_real("online", "jitter", 0);
        global.dro_debug = ini_read_real("online", "debug", 0);
        global.dro_script_file = ini_read_string("online", "script", "");
        global.dro_script_end = string_lower(ini_read_string("online", "script_end", "idle"));
        global.dro_srec_file = ini_read_string("online", "script_record", "");
        global.dro_agent_port = ini_read_real("online", "agent", 0);
        global.dro_arrows = ini_read_real("online", "arrows", 1);
        global.dro_camera = string_lower(ini_read_string("online", "camera", "shared"));
        global.dro_other_souls = clamp(ini_read_real("online", "other_souls", 0.1), 0, 1);
        global.dro_immortal_ini = (ini_read_real("online", "immortal", 0) != 0) ? 1 : 0;
        global.dro_leash_ini = (ini_read_real("online", "leash", 0) != 0) ? 1 : 0;
        ini_close();
    }
    global.dro_on = (global.dro_mode != "off");
    global.dro_frame = 0;
    global.dro_held = array_create(256, 0);
    global.dro_prev = array_create(256, 0);
    global.dro_supp = array_create(256, 0);
    global.dro_slots = array_create(4, 0);      // every player's action bits in this frame and the one before (dro_slot_check)
    global.dro_slots_prev = array_create(4, 0);
    global.dro_bits = array_create(4, 0);
    global.dro_rec = -1;
    global.dro_rec_pos = 0;
    global.dro_script = -1;
    global.dro_script_pos = 0;
    global.dro_script_done = false;
    global.dro_srec = -1;
    global.dro_hashlog = -1;
    global.dro_net = false;
    global.dro_connecting = false;
    global.dro_wait = 0;
    global.dro_wait_ms = 120000;
    global.dro_wait_start = 0;
    global.dro_wait_quit = 0;
    global.dro_leaving = false;
    global.dro_restarting = false;
    global.dro_netframe = 0;
    global.dro_desync = -1;
    global.dro_msg = "";
    global.dro_lagf = array_create(4, 0);
    global.dro_hit = array_create(4, 0);
    global.dro_press_bits = 0;          // FIGHT bar (dronline_press_event): this player's buttons in the last frame
    global.dro_press_age = array_create(4, 0);  // how many frames old each player's input is when it is applied
    global.dro_press_by = 1;            // whose press the game is handling, and in which frame (dronline_pressed)
    global.dro_press_at = -1;
    global.dro_obj_press = asset_get_index("obj_attackpress");
    global.dro_vid_state = 0;           // virtual video clock (dro_video_open): 0 closed, 2 playing, 3 paused
    global.dro_vid_since = 0;           // the frame since when it plays
    global.dro_vid_played = 0;          // frames played before that (pauses do not count)
    global.dro_vid_len = 0;             // length in frames
    global.dro_vid_opened = 0;          // the frame the game opened it in
    global.dro_vid_owner = noone;       // the instance that opened it and gets its events
    global.dro_vid_event = "";          // the event being sent to it (dronline_video_step)
    global.dro_vid_shown = false;       // this PC's own player reported that the video started
    global.dro_px = 0;
    global.dro_py = 0;
    global.dro_swap = 0;
    global.dro_sx = 0;
    global.dro_sy = 0;
    global.dro_obj_heart = asset_get_index("obj_heart");
    global.dro_obj_bullet = asset_get_index("obj_collidebullet");
    global.dro_obj_solid = asset_get_index("obj_battlesolid");
    global.dro_obj_purple = asset_get_index("obj_purplecontrols");
    global.dro_obj_kris = asset_get_index("obj_mainchara");
    global.dro_obj_cater = asset_get_index("obj_caterpillarchara");
    global.dro_obj_wall = asset_get_index("obj_solidblock");
    global.dro_obj_clamper = asset_get_index("obj_camera_clamper");
    global.dro_cam_moved = false;
    global.dro_cam_pending = false;
    global.dro_cam_handle = -1;
    global.dro_cam_moved_room = -1;
    global.dro_cam_room = -1;
    global.dro_cam_x = 0;
    global.dro_cam_y = 0;
    global.dro_cam_vx = 0;
    global.dro_cam_vy = 0;
    global.dro_cam_sx = 0;
    global.dro_cam_sy = 0;
    global.dro_cam_depth = 0;
    if (!global.dro_on)
        return;
    if (global.dro_mode == "host" || global.dro_mode == "client")
    {
        if (global.dro_mode == "host")
            global.dro_player = 1;
        var files_why = dronline_files_begin();
        if (files_why != "")
        {
            drnet_log("session files: " + files_why);
            show_message("DeltaruneOnline: " + files_why + " Starting offline, with your own saves.");
            global.dro_save_dir = "";
            global.dro_mode = "off";
            global.dro_on = false;
            return;
        }
        drnet_set_host(global.dro_host);
        drnet_option("maxdelay", global.dro_maxdelay);
        if (global.dro_lag > 0)
            drnet_option("lag", global.dro_lag);
        if (global.dro_jitter > 0)
            drnet_option("jitter", global.dro_jitter);
        // session flags: the host's go to every machine in WELCOME (bit 0: immortal SOUL, bit 1: leash, bits 2 and
        // 4-31: dronline_files_flags)
        drnet_option("session", global.dro_immortal_ini + 2 * global.dro_leash_ini + global.dro_files_flags);
        if (!drnet_start(global.dro_mode == "host", global.dro_port, global.dro_players, global.dro_player, global.dro_delay))
        {
            var why = drnet_status();
            drnet_stop();
            show_message("DeltaruneOnline: could not connect (" + global.dro_mode + "): " + why + ". Starting offline, with your own saves. Details in drnet.log in the save folder.");
            global.dro_save_dir = "";       // offline on its own saves: the game has not read any file yet
            global.dro_mode = "off";
            global.dro_on = false;
            return;
        }
        // The session decides the Local Multiplayer player count, not each machine's keyconfig_mod.ini.
        // The mod sets it again whenever it starts or loads a game: from its own default (dro_player_amount) and
        // from its settings file (dro_ini_player_amount).
        global.playeramount = global.dro_players;
        // Connect from the next frame on: frame 0 runs without input on every machine (so they stay identical),
        // then the game is frozen from frame 1 until everybody is there, with the waiting screen drawn every
        // frame (dronline_wait).
        global.dro_net = true;
        global.dro_connecting = true;
        drnet_log("init: network started, room " + room_get_name(room) + ", config " + global.dro_ini);
        if (global.dro_debug)
        {
            // hits travel as plain instance numbers: check that the runtime accepts them as ids
            var nid = real(id);
            var ok = false;
            with (nid)
                ok = true;
            drnet_log("id test: " + string(nid) + " exists " + string(instance_exists(nid)) + " with " + string(ok));
        }
        global.dro_netframe = 0;
        global.dro_msg = drnet_status();
    }
    else
    {
        // offline modes: this machine's own immortal=; online it is set once connected (dronline_step)
        global.dro_immortal_want = (global.dro_immortal_ini != 0);
        global.dro_immortal = global.dro_immortal_want && dro_immortal_hooked();
    }
    if (global.dro_mode == "host" || global.dro_mode == "client" || global.dro_mode == "solo")
        dronline_agent_init();
    else
        global.dro_agent_port = 0;
    random_set_seed(global.dro_seed);
    if (global.dro_mode == "host" || global.dro_mode == "client" || global.dro_mode == "solo")
        dronline_script_init();
    if (global.dro_mode == "record")
    {
        global.dro_rec = buffer_create(4096, buffer_grow, 1);
        global.dro_hashlog = file_text_open_write("dronline_hash_record.txt");
    }
    else if (global.dro_mode == "replay")
    {
        if (file_exists("dronline_input.bin"))
            global.dro_rec = buffer_load("dronline_input.bin");
        global.dro_hashlog = file_text_open_write("dronline_hash_replay.txt");
    }
}

function dronline_ready()
{
    if (!variable_global_exists("dro_mode"))
        dronline_init();
    return global.dro_on;
}

// ---- local devices -> action bits of the local player ----
// bit 0 down, 1 right, 2 up, 3 left, 4 confirm, 5 cancel, 6 menu,
// bit 7 teleport (mod), 8..10 F1..F3 player amount (mod)
function dronline_local_bits()
{
    var b = 0;
    if (!variable_global_exists("input_k"))
        return 0;
    for (var a = 0; a < 10; a++)
    {
        var k = global.input_k[a];
        if (keyboard_check(k))
            b |= (1 << dronline_action_of(a));
    }
    for (var e = 0; e < 4; e++)
    {
        if (array_length(global.input_k) > (800 + e) && keyboard_check(global.input_k[800 + e]))
            b |= (1 << (7 + e));
    }
    var dev = global.dro_pad;
    if (dev < 0)
    {
        for (var i = 0; i < 12; i++)
        {
            if (gamepad_is_connected(i))
            {
                dev = i;
                break;
            }
        }
    }
    if (dev >= 0 && gamepad_is_connected(dev))
    {
        for (var a = 0; a < 10; a++)
        {
            if (array_length(global.input_g) > a && gamepad_button_check(dev, global.input_g[a]))
                b |= (1 << dronline_action_of(a));
        }
        if (array_length(global.input_g) > 800 && gamepad_button_check(dev, global.input_g[800]))
            b |= 128;   // teleport to player 1: the mod's Start button
        var ax = gamepad_axis_value(dev, gp_axislh);
        var ay = gamepad_axis_value(dev, gp_axislv);
        if (ay > 0.5) b |= 1;
        if (ax > 0.5) b |= 2;
        if (ay < -0.5) b |= 4;
        if (ax < -0.5) b |= 8;
    }
    return b;
}

// ---- scripted input: unattended tests, and replaying a recorded session ----
// A script covers one launch of the chapter: after a chapter change the new game process starts it again.
function dronline_script_init()
{
    if (global.dro_script_file != "")
    {
        if (file_exists(global.dro_script_file))
        {
            global.dro_script = buffer_load(global.dro_script_file);
            drnet_log("script " + global.dro_script_file + ": " + string(buffer_get_size(global.dro_script) div 2) + " frames, then " + global.dro_script_end);
        }
        else
        {
            drnet_log("script " + global.dro_script_file + " not found, using the keyboard and gamepad");
        }
    }
    if (global.dro_srec_file != "")
    {
        // Copies on one PC (DRONLINE_ROLE) share the save folder and can start at the same moment, before either
        // has written its file: the role goes into the name (dronline_rec.bin -> dronline_rec_host.bin), so two
        // copies never pick the same file.
        if (global.dro_role != "")
        {
            var ext = filename_ext(global.dro_srec_file);
            global.dro_srec_file = string_copy(global.dro_srec_file, 1, string_length(global.dro_srec_file) - string_length(ext))
                + "_" + global.dro_role + ext;
        }
        var f = global.dro_srec_file;
        for (var n = 2; file_exists(f) && n < 100; n++)
            f = global.dro_srec_file + "." + string(n);
        if (file_exists(f))
        {
            drnet_log("not recording: " + global.dro_srec_file + " and .2 to .99 all exist, and recordings are never overwritten");
        }
        else
        {
            global.dro_srec_file = f;
            global.dro_srec = buffer_create(4096, buffer_grow, 1);
            drnet_log("recording the local input to " + f);
        }
    }
    if ((global.dro_script != -1 || global.dro_srec != -1) && (global.dro_mode == "host" || global.dro_mode == "client") && global.dro_delay < 0)
        drnet_log("delay=auto: a script replays a recording frame for frame only with the same delay, so set delay=<frames> on every machine");
}

// The local input of one frame (devices or replay bits in, the bits to use out). Called once per input frame:
// every frame offline, every exchanged frame online.
function dronline_script_frame(mine)
{
    if (global.dro_script != -1)
    {
        if (global.dro_script_pos + 2 <= buffer_get_size(global.dro_script))
        {
            mine = buffer_peek(global.dro_script, global.dro_script_pos, buffer_u16) & 2047;
            global.dro_script_pos += 2;
        }
        else
        {
            if (!global.dro_script_done)
            {
                global.dro_script_done = true;
                drnet_log("script finished at frame " + string(global.dro_frame) + " (input frame " + string(global.dro_script_pos div 2) + "), then " + global.dro_script_end);
                // the normal way out: Game End says goodbye (dronline_shutdown), so the others see "left" at once
                if (global.dro_script_end == "quit")
                    game_end();
            }
            if (global.dro_script_end != "keys")
                mine = 0;
        }
    }
    // The agent's buttons join the keyboard's or the script's, so a person can still step in. This comes before
    // script_record, so a recording holds the agent's input too.
    mine |= dronline_agent_bits();
    if (global.dro_srec != -1)
        buffer_write(global.dro_srec, buffer_u16, mine);
    return mine;
}

// P1 slots 7..9 are the alternate confirm/cancel/menu keys
function dronline_action_of(a)
{
    if (a >= 7)
        return a - 3;
    return a;
}

// ---- action bits of every player -> virtual keyboard ----
function dronline_apply_bits()
{
    if (!variable_global_exists("input_k"))
        return;
    array_copy(global.dro_slots_prev, 0, global.dro_slots, 0, 4);
    array_copy(global.dro_slots, 0, global.dro_bits, 0, 4);
    array_copy(global.dro_prev, 0, global.dro_held, 0, 256);
    for (var i = 0; i < 256; i++)
        global.dro_held[i] = 0;
    for (var p = 1; p <= 3; p++)
    {
        var bits = global.dro_bits[p];
        if (bits == 0)
            continue;
        var base = (p == 1) ? 0 : ((p == 2) ? 200 : 300);
        for (var a = 0; a < 6; a++)
        {
            if (bits & (1 << a))
                dronline_press(global.input_k[base + a]);
        }
        if ((bits & 64) && p == 1)
            dronline_press(global.input_k[6]);
        for (var e = 0; e < 4; e++)
        {
            if ((bits & (1 << (7 + e))) && array_length(global.input_k) > (800 + e))
                dronline_press(global.input_k[800 + e]);
        }
    }
    for (var i = 0; i < 256; i++)
    {
        if (!global.dro_held[i])
            global.dro_supp[i] = 0;
    }
}

function dronline_press(k)
{
    if (k >= 0 && k < 256)
        global.dro_held[k] = 1;
}

// ---- called first in obj_time Begin Step, once per frame ----
// The patcher inserts `if (dronline_step()) exit;`: true = the game is frozen this frame (waiting for the others),
// so the rest of obj_time's Begin Step (the game's input polling, global.time) does not run either.
function dronline_step()
{
    if (!dronline_ready())
        return false;
    // what drawing moved goes back first (after a frame whose Post-Draw or heart code did not run to its end), so
    // that the agent is told the shared state too
    dronline_cam_end();
    global.dro_cam_moved = false;
    dronline_heart_unswap();
    dronline_agent_poll();
    global.dro_restarting = false;
    for (var p = 0; p < 4; p++)
        global.dro_bits[p] = 0;
    var mine = dronline_local_bits();
    if (global.dro_mode == "replay")
    {
        mine = 0;
        if (global.dro_rec != -1 && global.dro_rec_pos + 2 <= buffer_get_size(global.dro_rec))
        {
            mine = buffer_peek(global.dro_rec, global.dro_rec_pos, buffer_u16);
            global.dro_rec_pos += 2;
        }
    }
    else if (global.dro_mode == "record")
    {
        buffer_write(global.dro_rec, buffer_u16, mine);
    }
    if (!global.dro_net)
        mine = dronline_script_frame(mine);
    global.dro_bits[global.dro_player] = mine;
    if (global.dro_net && global.dro_frame < 5 && !(global.dro_connecting && global.dro_wait > 0))
        drnet_log("step frame " + string(global.dro_frame) + " room " + room_get_name(room) + " connecting " + string(global.dro_connecting));
    if (global.dro_net && global.dro_connecting)
    {
        if (global.dro_frame == 0)
            mine = 0;
        else if (dronline_wait())
            return true;
        else
        {
            global.dro_connecting = false;
            // the host's session flags, the same on every machine from this frame on (the first frame after the wait)
            var _sf = drnet_session();
            global.dro_immortal_want = (_sf >= 0) && ((_sf & 1) != 0);
            global.dro_immortal = global.dro_immortal_want && dro_immortal_hooked();
            global.dro_leash = (_sf >= 0) && ((_sf & 2) != 0);
            drnet_log("connected at frame " + string(global.dro_frame) + " after " + string(global.dro_wait) + " frames frozen, immortal SOUL " + (global.dro_immortal ? "on" : "off") + ", leash " + (global.dro_leash ? "on" : "off"));
        }
        global.dro_bits[global.dro_player] = mine;
    }
    if (global.dro_net && !global.dro_connecting)
    {
        // the script and the recording count exchanged frames, so waiting for the others does not use them up
        mine = dronline_script_frame(mine);
        var _press = dronline_press_event(mine);
        var _hit = dronline_detect_hit();
        drnet_set_aux((_hit > 0) ? _hit : _press);
        var _all = drnet_exchange(global.dro_netframe, mine);
        global.dro_netframe++;
        if (_all < 0)
        {
            // -2: another player said goodbye (closed the game) and their input ran out; -1: no answer for 10 s
            var why = drnet_status();
            drnet_stop();
            global.dro_net = false;
            if (global.dro_leaving)
            {
                // this game is changing chapter too (dro_game_change), so the others leaving is expected
                drnet_log("network closed while changing chapter at frame " + string(global.dro_frame));
                return false;
            }
            var left_at = " (frame " + string(global.dro_frame) + ")";
            if (global.dro_frame <= 10)     // a client that can't play along leaves at once (dronline_files_agree)
                left_at = " before it began. If their game shows a message, it says why, for example that the saves differ";
            if (_all == -2)
                show_message("DeltaruneOnline: " + why + left_at + ". Closing the game.");
            else
                show_message("DeltaruneOnline: connection lost at frame " + string(global.dro_frame) + ".");
            game_end();
            return false;
        }
        for (var p = 1; p <= 3; p++)
        {
            var raw = _all % 65536;
            _all = floor(_all / 65536);
            global.dro_bits[p] = raw & 2047;
            global.dro_lagf[p] = (raw >> 11) & 1;
            dronline_take_event(p, (p <= global.dro_players) ? drnet_aux(p) : 0);
        }
    }
    dronline_apply_bits();
    dronline_leash();
    if (global.dro_net && (global.dro_frame % 300) == 0 && global.dro_frame > 0)
        drnet_log("frame " + string(global.dro_frame) + " room " + room_get_name(room) + " desync " + string(global.dro_desync) + " ping " + string(round(drnet_ping())) + " delay " + string(drnet_delay()) + " wait " + string_format(drnet_wait(), 1, 1));
    dronline_video_step();
    // Game End closes the hash log, and DELTARUNE fires Game End when it restarts itself at chapter start. The
    // game goes on, but dronline_init runs only once per process, so the log is opened again here; otherwise
    // record and replay would both stop at the chapter start and compare_hashes.py would have little to check.
    if (global.dro_hashlog == -1 && (global.dro_mode == "record" || global.dro_mode == "replay"))
        global.dro_hashlog = file_text_open_append((global.dro_mode == "record") ? "dronline_hash_record.txt" : "dronline_hash_replay.txt");
    if ((global.dro_hashlog != -1 || global.dro_net) && (global.dro_frame % 30) == 0)
        dronline_write_hash();
    if ((global.dro_mode == "record" || global.dro_srec != -1) && (global.dro_frame % 300) == 299)
        dronline_flush();
    if ((global.dro_frame % 300) == 150)
        dro_aud_prune();
    // Do not close the network here: DELTARUNE fires Game End when it restarts itself at chapter start
    // (room_gms_debug_failsafe -> ROOM_INITIALIZE), which closed the socket before the first connect.
    // The socket is closed by the system when the game really exits.
    global.dro_frame++;
    return false;
}

// ---- waiting for the others (issue #46): frozen game, live waiting screen ----
// Called by dronline_step in every frame from frame 1 on until everybody is there; true = still waiting (frozen).
// Frame 0 runs as usual on every machine, without input. Then the game is frozen the way its own console pause does
// it: every instance except obj_time is deactivated (instance_deactivate_all(true)) and the sound paused. obj_time's
// Begin Step stops right after dronline_step (no input polling, no global.time), and global.dro_frame, which drives
// every virtual clock (current_time, get_timer, the sound positions), stays where it is. So the game state that comes
// out is the same however many frames a machine waited: the instances are deactivated in the first frozen frame and
// activated again in a later one, never in the same frame, on every machine. Meanwhile the game keeps running its
// frames, so the window stays responsive, dronline_draw shows the waiting screen and Esc works.
function dronline_wait()
{
    if (global.dro_wait == 0)
    {
        instance_deactivate_all(true);
        audio_pause_all();
        global.dro_wait_start = current_time;
        drnet_log("frozen at frame " + string(global.dro_frame) + " until everybody is there");
    }
    else
    {
        var r = drnet_connect_poll(global.dro_wait_ms);
        if (r > 0)
        {
            var differ = dronline_files_agree();
            if (differ != "")
            {
                drnet_log("session files: " + differ);
                drnet_stop();
                global.dro_net = false;
                global.dro_connecting = false;
                show_message("DeltaruneOnline: " + differ);
                game_end();
                return true;
            }
            instance_activate_all();
            audio_resume_all();
            return false;
        }
        if (r < 0)
        {
            var why = drnet_status();
            drnet_stop();
            global.dro_net = false;
            global.dro_connecting = false;
            show_message("DeltaruneOnline: could not connect (" + global.dro_mode + "): " + why + ". Closing the game.");
            game_end();
            return true;
        }
    }
    global.dro_wait++;
    // Esc held for a second closes the game, like the game's own quit key (which is in the Begin Step that is skipped)
    global.dro_wait_quit = keyboard_check(vk_escape) ? global.dro_wait_quit + 1 : 0;
    if (global.dro_wait_quit >= 30)
    {
        drnet_log("Esc held while waiting: closing the game");
        drnet_stop();
        global.dro_net = false;
        game_end();
    }
    return true;
}

// Cheap state fingerprint for desync checks: frame, room, instances, summed positions.
function dronline_write_hash()
{
    var sx = 0;
    var sy = 0;
    with (all)
    {
        sx += floor(x);
        sy += floor(y);
    }
    var plot = variable_global_exists("plot") ? global.plot : -1;
    if (global.dro_debug && global.dro_frame <= 2400)
        dronline_dump_state();
    if (global.dro_hashlog != -1)
    {
        file_text_write_string(global.dro_hashlog, string(global.dro_frame) + " " + string(room) + " " + string(instance_count) + " " + string(sx) + " " + string(sy) + " " + string(plot));
        file_text_writeln(global.dro_hashlog);
    }
    if (global.dro_net)
    {
        var h = abs(((global.dro_frame * 31 + room * 131 + instance_count * 7 + sx * 3 + sy + plot * 17) mod 2147483647));
        drnet_hash(global.dro_frame, h);
        // the parts, so that after a desync the two logs show at once whether the room, the instances or a position differ
        if (global.dro_debug || global.dro_frame <= 2400)
            drnet_log("hash frame " + string(global.dro_frame) + " " + room_get_name(room) + " instances " + string(instance_count) + " x " + string(sx) + " y " + string(sy) + " plot " + string(plot) + " = " + string(h));
        if (global.dro_desync < 0)
            global.dro_desync = drnet_desync();
    }
}

// debug=1: list every instance at each checkpoint (first 2400 frames) to find what differs after a desync.
function dronline_dump_state()
{
    var f = file_text_open_append("dronline_state.txt");
    file_text_write_string(f, "== frame " + string(global.dro_frame) + " room " + room_get_name(room));
    file_text_writeln(f);
    with (all)
    {
        file_text_write_string(f, object_get_name(object_index) + " " + string(floor(x)) + " " + string(floor(y)) + " " + string(floor(depth)));
        file_text_writeln(f);
    }
    file_text_close(f);
}

// Small status line, drawn from obj_time's Draw GUI (hooked by the patcher).
function dronline_draw()
{
    if (!variable_global_exists("dro_mode") || !global.dro_on)
        return;
    if (global.dro_net && global.dro_connecting)
    {
        dronline_draw_waiting();
        return;
    }
    dronline_draw_video_note();
    var txt = "ONLINE " + global.dro_mode;
    if (global.dro_net)
        txt += " | " + drnet_status();
    if (global.dro_script != -1)
        txt += global.dro_script_done ? " | script done" : (" | script " + string(global.dro_script_pos div 2) + "/" + string(buffer_get_size(global.dro_script) div 2));
    if (global.dro_srec != -1)
        txt += " | REC";
    if (global.dro_desync >= 0)
        txt += " | DESYNC at frame " + string(global.dro_desync);
    if (global.dro_immortal)
        txt += " | IMMORTAL SOUL";
    else if (global.dro_immortal_want && !dro_immortal_hooked())
        txt += " | immortal SOUL not in this build";
    if (global.dro_keys_differ && global.dro_frame < 900)
        txt += " | your key settings differ from the host's";
    draw_set_alpha(0.8);
    draw_set_color((global.dro_desync >= 0) ? c_red : c_white);
    draw_text(4, 4, txt);
    draw_set_alpha(1);
    draw_set_color(c_white);
    if (global.dro_net && global.dro_arrows)
        dronline_draw_arrows();
}

// ---- where the other players are: own camera and arrows (overworld) ----
// Drawing only, like the own SOUL: nothing here changes game state or uses the shared random numbers, so every
// machine may draw something different. Only reads: no instances, no game variables written.

// True in the overworld while the players walk freely: not in a battle, menu, textbox or cutscene. The game sets
// global.interact for its menus too; an open menu (global.menuno above 0) counts on its own as well, for the leash and
// the own camera alike: the patcher's analysis lets drawing code under a menu check stay as it is
// (patcher/camera_scan.py, MENU_TERM), so the own view must be off whenever one holds.
function dronline_walking()
{
    if (variable_global_exists("fighting") && global.fighting)
        return false;
    if (variable_global_exists("interact") && global.interact != 0)
        return false;
    if (variable_global_exists("menuno") && global.menuno > 0)
        return false;
    return true;
}

// True when the character is shown the way the mod requires before it lets a player steer it: visible, not
// transparent, not in a scripted pose. In climbing sections the mod hides the party members and hands control to
// other objects, so a hidden one is nobody's character.
function dronline_shown(c)
{
    return c != noone && c.visible && c.image_alpha != 0 && !(variable_instance_exists(c, "fun") && c.fun);
}

// The instance player p walks with in the overworld, or noone. Player 1 is Kris (obj_mainchara). In the Local
// Multiplayer mod players 2 and 3 steer a party member: the obj_caterpillarchara whose `controls` is 1 or 2.
function dronline_chara(p)
{
    if (p == 1)
    {
        if (global.dro_obj_kris < 0 || !instance_exists(global.dro_obj_kris))
            return noone;
        return instance_find(global.dro_obj_kris, 0);
    }
    if (global.dro_obj_cater < 0)   // with (-1) would mean "with self"
        return noone;
    var found = noone;
    with (global.dro_obj_cater)
    {
        if (variable_instance_exists(id, "controls") && controls == p - 1)
            found = id;
    }
    return found;
}

// ---- leash (leash=1, off by default; the host's value applies): players 2 and 3 stay on the screen ----
// The shared camera follows Kris (player 1), and the Local Multiplayer mod lets players 2 and 3 walk anywhere, also
// off the screen, where nobody sees their character, not even its own player. With the leash, a step that takes such
// a character further out of the view is taken back, and a character that the view left behind (fully out of view
// for a second, because Kris walked on) is put next to Kris, where it would stand when following him. This is game
// logic: it changes positions, so it must be the same on every machine. It reads only the shared camera, the
// positions and the frame number, once per frame at the start of obj_time's Begin Step (dronline_step), in the
// overworld only (no battle, menu, textbox or cutscene: dronline_walking), and the host decides whether it is on
// (session flags, bit 1). A step is what moved the character since the start of the previous frame, and only a frame
// that the leash checked too counts: whatever moved it in a frame without the check (a cutscene that moves it and
// gives control back, say) is not taken back.
function dronline_leash()
{
    if (!global.dro_leash || !global.dro_net || global.dro_connecting || global.dro_obj_cater < 0)
        return;
    var cam = view_camera[0];
    if (cam == -1)
        return;
    var walking = dronline_walking();
    var vx = camera_get_view_x(cam);
    var vy = camera_get_view_y(cam);
    var vw = camera_get_view_width(cam);
    var vh = camera_get_view_height(cam);
    var kris = dronline_chara(1);
    with (global.dro_obj_cater)
    {
        if (variable_instance_exists(id, "controls") && controls >= 1)
        {
            if (!variable_instance_exists(id, "dro_leash_frame"))
            {
                dro_leash_frame = -2;   // the frame the leash last checked this character in (-2: none yet)
                dro_leash_room = -1;
                dro_leash_out = 0;
                dro_leash_x = x;
                dro_leash_y = y;
            }
            var shown = visible && image_alpha != 0 && !(variable_instance_exists(id, "fun") && fun);
            var checked = walking && shown && vw > 0 && vh > 0;
            // the step since the start of the previous frame counts only if the leash checked that frame too, in this
            // room: in a frame without the check (a cutscene, a menu, a hidden character, nobody steering it, the leash
            // waiting) something else may have moved the character, and that is not taken back
            if (checked && dro_leash_frame == global.dro_frame - 1 && dro_leash_room == room)
            {
                // a step outwards past an edge is taken back, on that axis only; steps back in are free. One axis
                // back and the other not is a place where the character never stood: it is kept only if no wall is
                // there, otherwise the whole step is taken back.
                var bx = (bbox_left < vx && x < dro_leash_x) || (bbox_right > vx + vw && x > dro_leash_x);
                var by = (bbox_top < vy && y < dro_leash_y) || (bbox_bottom > vy + vh && y > dro_leash_y);
                if (bx != by && global.dro_obj_wall >= 0
                    && place_meeting(bx ? dro_leash_x : x, by ? dro_leash_y : y, global.dro_obj_wall))
                {
                    bx = true;
                    by = true;
                }
                if (bx)
                    x = dro_leash_x;
                if (by)
                    y = dro_leash_y;
                // left behind by the view: after a second fully out of it, next to Kris
                if (bbox_right < vx || bbox_left > vx + vw || bbox_bottom < vy || bbox_top > vy + vh)
                    dro_leash_out++;
                else
                    dro_leash_out = 0;
                if (dro_leash_out >= 30 && kris != noone)
                {
                    x = kris.x - (variable_instance_exists(id, "halign") ? halign : 0);
                    y = kris.y - (variable_instance_exists(id, "valign") ? valign : 0);
                    dro_leash_out = 0;
                }
            }
            else
            {
                dro_leash_out = 0;
            }
            dro_leash_frame = checked ? global.dro_frame : -2;
            dro_leash_room = room;
            dro_leash_x = x;
            dro_leash_y = y;
        }
    }
}

// The view this machine shows: the shared camera, or the own camera rendered by dronline_cam_begin this frame.
function dronline_view_x()
{
    var cam = view_camera[0];
    if (global.dro_cam_moved && room == global.dro_cam_moved_room && cam == global.dro_cam_handle)
        return global.dro_cam_vx;
    return (cam != -1) ? camera_get_view_x(cam) : 0;
}

function dronline_view_y()
{
    var cam = view_camera[0];
    if (global.dro_cam_moved && room == global.dro_cam_moved_room && cam == global.dro_cam_handle)
        return global.dro_cam_vy;
    return (cam != -1) ? camera_get_view_y(cam) : 0;
}

// Draw GUI: one arrow at the screen edge for every player whose character is out of view. That includes your own:
// the shared camera follows Kris, and the mod lets players 2 and 3 walk off screen, so the arrow labelled YOU is
// often the one you need.
function dronline_draw_arrows()
{
    if (global.dro_connecting || !dronline_walking())
        return;
    var cam = view_camera[0];
    if (cam == -1)
        return;
    var vx = dronline_view_x();
    var vy = dronline_view_y();
    var vw = camera_get_view_width(cam);
    var vh = camera_get_view_height(cam);
    var gw = display_get_gui_width();
    var gh = display_get_gui_height();
    var s = max(1, gw / 640);
    var m = 14 * s;
    if (vw <= 0 || vh <= 0 || gw <= m * 4 || gh <= m * 4)
        return;
    // the draw settings are put back afterwards, since game code may measure text with the font that is set
    var old_font = draw_get_font();
    var old_col = draw_get_color();
    var old_alpha = draw_get_alpha();
    var old_ha = draw_get_halign();
    var old_va = draw_get_valign();
    var fnt = asset_get_index("fnt_main");
    if (fnt >= 0 && font_exists(fnt))
        draw_set_font(fnt);
    draw_set_halign(fa_center);
    draw_set_valign(fa_middle);
    // the players in the game now: F1 to F3 can change their number after the session started
    var np = (variable_global_exists("playeramount") && is_numeric(global.playeramount)) ? clamp(global.playeramount, 1, 3) : global.dro_players;
    // your own first, then the others: its label gets its place before theirs (below)
    var n = 0;
    var ltext = [], lang = [], lx = [], ly = [], lw = [], lh = [];
    for (var i = 0; i < 3; i++)
    {
        var p = ((global.dro_player - 1 + i) mod 3) + 1;
        if (p > np)
            continue;
        var c = dronline_chara(p);
        if (!dronline_shown(c))
            continue;
        var cx = (c.sprite_index != -1) ? (c.bbox_left + c.bbox_right) / 2 : c.x;
        var cy = (c.sprite_index != -1) ? (c.bbox_top + c.bbox_bottom) / 2 : c.y;
        if (cx >= vx && cx <= vx + vw && cy >= vy && cy <= vy + vh)
            continue;
        // from the middle of the screen towards the character, stopped at the edge
        var dx = (cx - vx) * gw / vw - gw / 2;
        var dy = (cy - vy) * gh / vh - gh / 2;
        var t = min((abs(dx) > 0) ? (gw / 2 - m) / abs(dx) : 1000000, (abs(dy) > 0) ? (gh / 2 - m) / abs(dy) : 1000000);
        var ax = gw / 2 + dx * t;
        var ay = gh / 2 + dy * t;
        var ang = point_direction(0, 0, dx, dy);
        var len = 20 * s;
        var half = 9 * s;
        var bx = ax - lengthdir_x(len, ang);
        var by = ay - lengthdir_y(len, ang);
        // a black arrow 3 px larger all round, then the white one
        var o = 3 * s;
        var obx = bx - lengthdir_x(o, ang);
        var oby = by - lengthdir_y(o, ang);
        draw_set_alpha(0.9);
        draw_set_color(c_black);
        draw_triangle(ax + lengthdir_x(o * 1.6, ang), ay + lengthdir_y(o * 1.6, ang), obx + lengthdir_x(half + o * 1.6, ang + 90), oby + lengthdir_y(half + o * 1.6, ang + 90), obx + lengthdir_x(half + o * 1.6, ang - 90), oby + lengthdir_y(half + o * 1.6, ang - 90), false);
        draw_set_color(c_white);
        draw_triangle(ax, ay, bx + lengthdir_x(half, ang + 90), by + lengthdir_y(half, ang + 90), bx + lengthdir_x(half, ang - 90), by + lengthdir_y(half, ang - 90), false);
        // the label goes behind the arrow
        ltext[n] = (p == global.dro_player) ? "YOU" : ("P" + string(p));
        lang[n] = ang;
        lw[n] = string_width(ltext[n]) * s;
        lh[n] = string_height(ltext[n]) * s;
        var back = o + 4 * s + (abs(lengthdir_x(1, ang)) * lw[n] + abs(lengthdir_y(1, ang)) * lh[n]) / 2;
        lx[n] = bx - lengthdir_x(back, ang);
        ly[n] = by - lengthdir_y(back, ang);
        n++;
    }
    // the labels, over all the arrows, in the game's font with a black outline. Characters that are off the screen in
    // the same direction (Kris and a follower, seen from the own camera) have their arrows in the same place: a label
    // that would cover an earlier one goes further back, towards the middle of the screen, until it doesn't.
    for (var i = 0; i < n; i++)
    {
        for (var tries = 0; tries < 100; tries++)
        {
            var hit = false;
            for (var j = 0; j < i; j++)
            {
                if (abs(lx[i] - lx[j]) < (lw[i] + lw[j]) / 2 + 4 * s && abs(ly[i] - ly[j]) < (lh[i] + lh[j]) / 2)
                    hit = true;
            }
            if (!hit)
                break;
            lx[i] -= lengthdir_x(4 * s, lang[i]);
            ly[i] -= lengthdir_y(4 * s, lang[i]);
        }
        draw_set_color(c_black);
        for (var k = 0; k < 8; k++)
            draw_text_transformed(lx[i] + lengthdir_x(2 * s, k * 45), ly[i] + lengthdir_y(2 * s, k * 45), ltext[i], s, s, 0);
        draw_set_color(c_white);
        draw_text_transformed(lx[i], ly[i], ltext[i], s, s, 0);
    }
    draw_set_font(old_font);
    draw_set_color(old_col);
    draw_set_alpha(old_alpha);
    draw_set_halign(old_ha);
    draw_set_valign(old_va);
}

// Own camera (camera=own), DRAFT. Pre-Draw of obj_time (hooked by the patcher): while the local character is
// out of the shared view, move the view so that it follows the local character, only for drawing. Post-Draw
// (dronline_cam_end) puts the shared camera back before anything else runs, so every Step, Alarm and script
// reads the shared camera on every machine. Draw events in between read the own camera: a Draw event that
// stores something computed from the camera would make the machines differ (docs/DESIGN.md, "Own camera").
function dronline_cam_begin()
{
    if (!variable_global_exists("dro_mode"))
        return;
    // recover first if a previous draw ended without Post-Draw, then drop the previous frame's GUI snapshot
    dronline_cam_end();
    global.dro_cam_moved = false;
    global.dro_cam_depth = 0;
    if (!global.dro_net || global.dro_connecting || global.dro_camera != "own")
        return;
    // the shared camera follows player 1 anyway, and with the leash on every character stays on the shared screen.
    // dronline_walking() keeps it shared in a battle, menu, textbox or cutscene, also while a menu is open
    // (global.menuno above 0) whatever global.interact says: the patcher's analysis relies on that
    if (global.dro_player == 1 || !dronline_walking() || global.dro_leash)
    {
        global.dro_cam_room = -1;
        return;
    }
    var c = dronline_chara(global.dro_player);
    if (!dronline_shown(c) || dro_cam_unsafe())
    {
        // dro_cam_unsafe() (generated by the patcher): an object exists whose drawing code would carry the own view
        // into the game state, so this machine shows the shared view while it is there
        global.dro_cam_room = -1;
        return;
    }
    var cam = view_camera[0];
    if (cam == -1)
        return;
    // a camera that follows an instance (the game does this in dash and platforming sections) is moved by the engine
    // itself, possibly after this event, so putting the shared position back could undo that move here only
    var tgt = camera_get_view_target(cam);
    if (tgt != -1 && tgt != noone)
    {
        global.dro_cam_room = -1;
        return;
    }
    var sx = camera_get_view_x(cam);
    var sy = camera_get_view_y(cam);
    var vw = camera_get_view_width(cam);
    var vh = camera_get_view_height(cam);
    if (vw <= 0 || vh <= 0)
        return;
    var cx = (c.sprite_index != -1) ? (c.bbox_left + c.bbox_right) / 2 : c.x;
    var cy = (c.sprite_index != -1) ? (c.bbox_top + c.bbox_bottom) / 2 : c.y;
    // the shared view while the own character is at least m px inside it; otherwise the view moves just as far as it
    // must to keep the character m px inside, so it follows smoothly
    var m = 40;
    var tx = clamp(sx, cx + m - vw, cx - m);
    var ty = clamp(sy, cy + m - vh, cy - m);
    var follow = (tx != sx || ty != sy);
    // the game limits Kris's camera to the room and to the camera clamper he stands in (obj_mainchara's End Step); the
    // own view keeps to the ones the own character stands in, so it never shows what the game keeps off screen
    var lc = 0;
    var rc = max(0, room_width - vw);
    var uc = 0;
    var dc = max(0, room_height - vh);
    if (global.dro_obj_clamper >= 0)
    {
        var cl = noone;
        var clo = global.dro_obj_clamper;
        with (c)
            cl = instance_place(x, y, clo);
        if (cl != noone)
        {
            if (cl.xmin != -4)
                lc = cl.xmin;
            if (cl.xmax != -4)
                rc = cl.xmax;
            if (cl.ymin != -4)
                uc = cl.ymin;
            if (cl.ymax != -4)
                dc = cl.ymax;
        }
    }
    rc = max(lc, rc);
    dc = max(uc, dc);
    if (follow)
    {
        tx = clamp(tx, lc, rc);
        ty = clamp(ty, uc, dc);
    }
    // glide there; jump on a new room or after a cutscene
    if (global.dro_cam_room != room)
    {
        global.dro_cam_x = sx;
        global.dro_cam_y = sy;
        global.dro_cam_room = room;
    }
    global.dro_cam_x += (tx - global.dro_cam_x) * 0.2;
    global.dro_cam_y += (ty - global.dro_cam_y) * 0.2;
    if (abs(tx - global.dro_cam_x) < 1)
        global.dro_cam_x = tx;
    if (abs(ty - global.dro_cam_y) < 1)
        global.dro_cam_y = ty;
    // the glide itself stays inside that clamper too. The game's camera does not glide into a clamper either: it is
    // inside at once when Kris walks into one. So a glide that would start outside (the shared view keeps to Kris's
    // clamper, which can be another one) starts at the clamper's edge, and on the way back the view goes straight to
    // the shared one where the glide would leave the clamper.
    if (follow)
    {
        global.dro_cam_x = clamp(global.dro_cam_x, lc, rc);
        global.dro_cam_y = clamp(global.dro_cam_y, uc, dc);
    }
    else if (global.dro_cam_x < lc || global.dro_cam_x > rc || global.dro_cam_y < uc || global.dro_cam_y > dc)
    {
        global.dro_cam_x = sx;
        global.dro_cam_y = sy;
    }
    var rx = round(global.dro_cam_x);
    var ry = round(global.dro_cam_y);
    if (rx == round(sx) && ry == round(sy))
        return;
    global.dro_cam_sx = sx;
    global.dro_cam_sy = sy;
    global.dro_cam_vx = rx;
    global.dro_cam_vy = ry;
    global.dro_cam_handle = cam;
    global.dro_cam_moved_room = room;
    camera_set_view_pos(cam, rx, ry);
    global.dro_cam_pending = true;
    global.dro_cam_moved = true;
}

// The drawing code that the patcher found to store a value computed from the camera reads the shared camera instead:
// it becomes dro_cam_o(dro_cam_s() ? (value) : 0). dro_cam_s() puts the shared position back for that expression and
// dro_cam_o() the own view again, so the stored value is the same on every machine while the drawing around it
// still uses the own view. Such expressions can nest (the value calls a script that creates an instance whose Create
// event has one too), so only the outermost dro_cam_o() puts the own view back. Outside the own view (no move
// pending) the view stays as it is.
function dro_cam_moved_here()
{
    return variable_global_exists("dro_cam_pending") && global.dro_cam_pending
        && view_camera[0] == global.dro_cam_handle && room == global.dro_cam_moved_room;
}

function dro_cam_s()
{
    if (!variable_global_exists("dro_cam_depth"))
        global.dro_cam_depth = 0;
    global.dro_cam_depth++;
    if (dro_cam_moved_here())
        camera_set_view_pos(global.dro_cam_handle, global.dro_cam_sx, global.dro_cam_sy);
    return true;
}

function dro_cam_o(v)
{
    if (variable_global_exists("dro_cam_depth") && global.dro_cam_depth > 0)
        global.dro_cam_depth--;
    if (variable_global_exists("dro_cam_depth") && global.dro_cam_depth == 0 && dro_cam_moved_here())
        camera_set_view_pos(global.dro_cam_handle, global.dro_cam_vx, global.dro_cam_vy);
    return v;
}

// Post-Draw of obj_time (hooked by the patcher, and called defensively at Begin Step / Pre-Draw): the shared
// camera again, exactly where the game left it. Single-use and bound to the camera handle and room moved in
// Pre-Draw; dro_cam_moved (dro_cam_vx/vy) stays valid until the next Begin Step / Pre-Draw for Draw GUI arrows.
// A camera that the view no longer shows is not written to (its handle may be another camera's by then), so drawing
// code that gives the view another camera keeps the own camera off: the patcher lists its object (camera_scan.py,
// CAM_WRITE), since the camera switched away from would keep the own position.
function dronline_cam_end()
{
    if (!variable_global_exists("dro_mode") || !global.dro_cam_pending)
        return;
    global.dro_cam_pending = false;
    if (global.dro_cam_handle != -1 && view_camera[0] == global.dro_cam_handle && room == global.dro_cam_moved_room)
        camera_set_view_pos(global.dro_cam_handle, global.dro_cam_sx, global.dro_cam_sy);
}

// The waiting screen (dronline_wait), in the game's own fonts: "Waiting for the Other Player" and what this machine
// is doing. Drawing only; the draw settings it changes are put back, since game code may measure text with the font
// that is set.
function dronline_draw_waiting()
{
    var gw = display_get_gui_width();
    var gh = display_get_gui_height();
    var s = max(1, gw / 640);
    var big = asset_get_index("fnt_mainbig");
    var small = asset_get_index("fnt_main");
    var old_font = draw_get_font();
    var old_col = draw_get_color();
    var old_alpha = draw_get_alpha();
    var old_ha = draw_get_halign();
    var old_va = draw_get_valign();
    draw_set_alpha(1);
    draw_set_color(c_black);
    draw_rectangle(0, 0, gw, gh, false);
    draw_set_halign(fa_center);
    draw_set_valign(fa_top);
    var cx = gw / 2;
    var y0 = gh / 2 - 90 * s;
    if (big >= 0 && font_exists(big))
        draw_set_font(big);
    draw_set_color(c_white);
    var title = (global.dro_players > 2) ? "Waiting for the Other Players" : "Waiting for the Other Player";
    draw_text_transformed(cx, y0, title, s, s, 0);
    // three dots that fill up once a second: the game is alive, not hung
    var dots = string_repeat(".", 1 + (floor(current_time / 333) mod 3));
    draw_text_transformed(cx, y0 + 34 * s, dots, s, s, 0);
    if (small >= 0 && font_exists(small))
        draw_set_font(small);
    var line;
    if (global.dro_mode == "host")
    {
        line = "You are the host (player 1), waiting on UDP port " + string(global.dro_port) + ".";
        if (global.dro_save_dir != "")
            line += " You play on the co-op copy of the saves.";
        if (global.dro_players > 2)
        {
            var _here = drnet_lobby();
            line += " " + string(_here) + " of " + string(global.dro_players) + " players " + ((_here == 1) ? "is" : "are") + " here.";
        }
    }
    else
    {
        line = "You are player " + string(global.dro_player) + ", calling the host at " + global.dro_host + ":" + string(global.dro_port) + ". You play on a copy of your saves.";
    }
    draw_set_color(c_ltgray);
    var w = 600 * s;
    draw_text_ext_transformed(cx, y0 + 90 * s, line, -1, w / s, s, s, 0);
    var t = (global.dro_wait > 0) ? floor((current_time - global.dro_wait_start) / 1000) : 0;
    var left = max(0, floor(global.dro_wait_ms / 1000) - t);
    draw_text_transformed(cx, y0 + 130 * s, "Waited " + string(t) + " s, giving up in " + string(left) + " s.", s, s, 0);
    // the host keeps waiting when it turns a player away; say why, so nobody waits out the timeout for nothing
    var note = drnet_lobby_note();
    if (note != "")
    {
        draw_set_color(c_yellow);
        draw_text_ext_transformed(cx, y0 + 160 * s, "Turned away: " + note, -1, w / s, s, s, 0);
    }
    draw_set_color(c_gray);
    draw_text_transformed(cx, gh - 40 * s, (global.dro_wait_quit > 0) ? "Quitting..." : "Hold Esc to quit", s, s, 0);
    draw_set_font(old_font);
    draw_set_color(old_col);
    draw_set_alpha(old_alpha);
    draw_set_halign(old_ha);
    draw_set_valign(old_va);
}

// Writes the recorded input when the game ends (called from obj_time Game End / Clean Up by the patcher).
function dronline_flush()
{
    if (global.dro_mode == "record" && global.dro_rec != -1)
        buffer_save_ext(global.dro_rec, "dronline_input.bin", 0, buffer_tell(global.dro_rec));
    if (global.dro_srec != -1)
        buffer_save_ext(global.dro_srec, global.dro_srec_file, 0, buffer_tell(global.dro_srec));
}

function dronline_shutdown()
{
    if (!variable_global_exists("dro_mode"))
        return;
    // Game End: the window was closed, Esc was held or game_end ran, so tell the others now, while the game still
    // runs (a goodbye sent by the DLL at process exit never arrived). Not on game_restart: the game goes on.
    // The socket stays open: DELTARUNE also fires Game End when it restarts itself at chapter start.
    if (global.dro_net && !global.dro_restarting)
        drnet_bye("game end");
    dronline_flush();
    if (global.dro_hashlog != -1)
    {
        file_text_close(global.dro_hashlog);
        global.dro_hashlog = -1;
    }
}

// ---- replacements for the built-in input functions ----
// Is the action behind a slot of the key table (global.input_k) held? Slots 0-9 are player 1's, 200-205 player 2's,
// 300-305 player 3's, 800-803 the mod's keys, which anybody can press. Online the answer comes from the player's
// action bits and not from the key, so players can have the same key (player 1 on WASD, which is also player 2's
// default). 7-9 are player 1's second keys for confirm, cancel and menu; they arrive as 4-6.
function dronline_slot(bits, s)
{
    if (s >= 800)
        return s <= 803 && ((bits[1] | bits[2] | bits[3]) & (1 << (s - 793))) != 0;
    var p = (s < 100) ? 1 : (s div 100);
    var a = s mod 100;
    if (p > 3 || a > ((p == 1) ? 6 : 5))
        return false;
    return (bits[p] & (1 << a)) != 0;
}

function dro_slot_check(s)
{
    if (!dronline_ready())
        return keyboard_check(global.input_k[s]);
    return dronline_slot(global.dro_slots, s);
}

function dro_slot_pressed(s)
{
    if (!dronline_ready())
        return keyboard_check_pressed(global.input_k[s]);
    return dronline_slot(global.dro_slots, s) && !dronline_slot(global.dro_slots_prev, s);
}

// The key held on this PC. The key settings cancel with it when it is the Windows key; online that would happen on
// one machine only.
function dro_keyboard_key()
{
    if (!dronline_ready())
        return keyboard_key;
    return 0;
}

// Two keys only affect this machine and read the real keyboard: holding Esc quits (the game asks with
// keyboard_check) and F4 switches fullscreen (keyboard_check_pressed). Every other question about them gets the
// shared answer: a newly pressed Esc also cancels in the key settings, and that would happen on one machine only.
function dro_kb_check(k)
{
    if (!dronline_ready() || k == vk_escape)
        return keyboard_check(k);
    if (k == vk_anykey)
    {
        for (var i = 0; i < 256; i++)
        {
            if (global.dro_held[i] && !global.dro_supp[i])
                return true;
        }
        return false;
    }
    if (k < 0 || k >= 256)
        return false;
    return global.dro_held[k] && !global.dro_supp[k];
}

function dro_kb_pressed(k)
{
    if (!dronline_ready() || k == vk_f4)
        return keyboard_check_pressed(k);
    if (k == vk_anykey)
    {
        for (var i = 0; i < 256; i++)
        {
            if (global.dro_held[i] && !global.dro_prev[i] && !global.dro_supp[i])
                return true;
        }
        return false;
    }
    if (k < 0 || k >= 256)
        return false;
    return global.dro_held[k] && !global.dro_prev[k] && !global.dro_supp[k];
}

function dro_kb_released(k)
{
    if (!dronline_ready())
        return keyboard_check_released(k);
    if (k < 0 || k >= 256)
        return false;
    return !global.dro_held[k] && global.dro_prev[k];
}

function dro_kb_clear(k)
{
    if (!dronline_ready())
        return keyboard_clear(k);
    if (k >= 0 && k < 256)
        global.dro_supp[k] = 1;
}

function dro_io_clear()
{
    if (!dronline_ready())
        return io_clear();
    for (var i = 0; i < 256; i++)
        global.dro_supp[i] = global.dro_held[i];
}

// In online modes every gamepad is reported as disconnected: pads are read locally above
// and reach the game only as action bits on the virtual keyboard.
function dro_gp_connected(d)
{
    if (!dronline_ready())
        return gamepad_is_connected(d);
    return false;
}

function dro_gp_count()
{
    return gamepad_get_device_count();
}

function dro_gp_check(d, b)
{
    if (!dronline_ready())
        return gamepad_button_check(d, b);
    return false;
}

function dro_gp_pressed(d, b)
{
    if (!dronline_ready())
        return gamepad_button_check_pressed(d, b);
    return false;
}

function dro_gp_released(d, b)
{
    if (!dronline_ready())
        return gamepad_button_check_released(d, b);
    return false;
}

function dro_gp_axis(d, a)
{
    if (!dronline_ready())
        return gamepad_axis_value(d, a);
    return 0;
}

// In online/record/replay/solo modes mouse reads must return the same values on every machine (for example
// obj_attack_blue_flowerbullet explodes a bullet when the cursor is over it): a position far off screen and
// no buttons or wheel pressed. Offline they pass straight through to the real mouse.
function dro_mouse_x()
{
    if (!dronline_ready())
        return mouse_x;
    return -100000;
}

function dro_mouse_y()
{
    if (!dronline_ready())
        return mouse_y;
    return -100000;
}

function dro_mouse_check(b)
{
    if (!dronline_ready())
        return mouse_check_button(b);
    return false;
}

function dro_mouse_pressed(b)
{
    if (!dronline_ready())
        return mouse_check_button_pressed(b);
    return false;
}

function dro_mouse_released(b)
{
    if (!dronline_ready())
        return mouse_check_button_released(b);
    return false;
}

function dro_mouse_wheel_up()
{
    if (!dronline_ready())
        return mouse_wheel_up();
    return false;
}

function dro_mouse_wheel_down()
{
    if (!dronline_ready())
        return mouse_wheel_down();
    return false;
}

function dro_window_mouse_x()
{
    if (!dronline_ready())
        return window_mouse_get_x();
    return -100000;
}

function dro_window_mouse_y()
{
    if (!dronline_ready())
        return window_mouse_get_y();
    return -100000;
}

function dro_device_mouse_x(d)
{
    if (!dronline_ready())
        return device_mouse_x(d);
    return -100000;
}

function dro_device_mouse_y(d)
{
    if (!dronline_ready())
        return device_mouse_y(d);
    return -100000;
}

function dro_device_mouse_x_to_gui(d)
{
    if (!dronline_ready())
        return device_mouse_x_to_gui(d);
    return -100000;
}

function dro_device_mouse_y_to_gui(d)
{
    if (!dronline_ready())
        return device_mouse_y_to_gui(d);
    return -100000;
}

function dro_device_mouse_check(d, b)
{
    if (!dronline_ready())
        return device_mouse_check_button(d, b);
    return false;
}

function dro_device_mouse_pressed(d, b)
{
    if (!dronline_ready())
        return device_mouse_check_button_pressed(d, b);
    return false;
}

function dro_device_mouse_released(d, b)
{
    if (!dronline_ready())
        return device_mouse_check_button_released(d, b);
    return false;
}

// Replaces game_change (patcher): the chapter select starts a new game process and this one exits. Every
// machine does that in the same frame, so goodbyes that arrive meanwhile must not show "player left".
function dro_game_change(_dir, _params)
{
    if (variable_global_exists("dro_net") && global.dro_net)
    {
        global.dro_leaving = true;
        drnet_bye("chapter change at frame " + string(global.dro_frame));
    }
    // The Agent API's port must be free for the new process, which listens on it again. Port 0: this process
    // does not open it once more while it is on its way out.
    if (variable_global_exists("dro_agent_port") && global.dro_agent_port > 0)
    {
        global.dro_agent_port = 0;
        global.dro_agent_on = false;
        drnet_agent_stop();
    }
    return game_change(_dir, _params);
}

// Replaces game_restart (patcher): it fires Game End, but the game goes on, so Game End must not say goodbye.
// Every machine restarts in the same frame; the flag is cleared again in the next dronline_step.
function dro_game_restart()
{
    if (variable_global_exists("dro_net") && global.dro_net)
    {
        global.dro_restarting = true;
        drnet_log("game_restart at frame " + string(global.dro_frame));
    }
    game_restart();
}

// Replaces randomize() and randomise() (patcher). Online every machine seeds with the session's seed. randomize()
// returns the new seed and the game may use it (Chapter 5's canopy shadows seed the generator with it again), so this
// returns the seed too: without it the game got undefined and both machines stopped with an error in the same frame.
function dro_randomize()
{
    if (!dronline_ready())
        return randomize();
    random_set_seed(global.dro_seed);
    return global.dro_seed;
}

// Replaces get_timer() (patcher). Online every machine must read the same clock, so it counts lockstep frames:
// microseconds at the game's 30 fps since the session started. Offline it is the real timer. Draw events use it
// too, and some of them move instances with it (obj_spin_petal sets x), which changes the game state.
function dro_get_timer()
{
    if (!dronline_ready())
        return get_timer();
    return global.dro_frame * (1000000 / 30);
}

// Replaces current_time (patcher). Online: milliseconds since session start from the lockstep frame clock
// (20 Chapter 5 game-logic entries read current_time, docs/DESIGN.md). Offline: the real current_time.
function dro_current_time()
{
    if (!dronline_ready())
        return current_time;
    return global.dro_frame * (1000 / 30);
}

// Replaces delta_time (patcher). Online: one fixed 30 fps frame in microseconds, matching dro_get_timer()
// and the virtual audio clock (used by the rhythm game). Offline: the real delta_time.
function dro_delta_time()
{
    if (!dronline_ready())
        return delta_time;
    return 1000000 / 30;
}

// The mod's start value for its player count in scr_gamestart (patcher, player_amount_hook): online the session's
// count, so a PC without keyconfig_mod.ini does not keep the mod's 3.
function dro_player_amount(_default)
{
    if (variable_global_exists("dro_net") && global.dro_net)
        return global.dro_players;
    return _default;
}

// Replaces the mod's ini_read_real("PLAYER_AMOUNT", ...) (patcher). Online, every machine uses the session's
// player count from dronline.ini instead of its own keyconfig_mod.ini, so new game, loading a save and the
// config menu agree everywhere. The game has the ini open while it calls this, so no other file is touched.
function dro_ini_player_amount(_section, _key, _default)
{
    if (variable_global_exists("dro_net") && global.dro_net)
        return global.dro_players;
    return ini_read_real(_section, _key, _default);
}

// ---- session files ----
// Every machine must start from the same saves, gameplay settings and language (docs/DESIGN.md, "Session start").
// The host plays on its own files. A client plays on a copy in a folder of its own: the patcher sends the six file
// functions below through dro_save_name, so while a session runs nothing the game does touches the client's own saves.
// The copy is kept, so the next session goes on from it, and with saves=session its player can also host the co-op game.

// The name the game's file is opened under. A name with a path (language files) is not one of the save files.
function dro_save_name(_name)
{
    if (!variable_global_exists("dro_mode"))
        dronline_init();
    if (global.dro_save_dir == "" || string_pos("/", _name) > 0 || string_pos("\\", _name) > 0 || string_pos(":", _name) > 0)
        return _name;
    return global.dro_save_dir + _name;
}

function dro_ini_open(_name)
{
    ini_open(dro_save_name(_name));
}

function dro_file_exists(_name)
{
    return file_exists(dro_save_name(_name));
}

function dro_file_delete(_name)
{
    return file_delete(dro_save_name(_name));
}

function dro_file_copy(_from, _to)
{
    file_copy(dro_save_name(_from), dro_save_name(_to));
}

function dro_file_text_open_read(_name)
{
    return file_text_open_read(dro_save_name(_name));
}

function dro_file_text_open_write(_name)
{
    return file_text_open_write(dro_save_name(_name));
}

// Before the network starts, and before the game reads its first file: a client gets its session folder, and
// everybody works out dro_files_flags. Returns "" or, in plain words, why this machine can't go online.
function dronline_files_begin()
{
    if (global.dro_mode == "client" || global.dro_saves == "session")
    {
        var dir = "dronline_session" + ((global.dro_role != "") ? "_" + global.dro_role : "") + "/";
        var why = dronline_files_seed(dir);
        if (why != "")
            return why;
        global.dro_save_dir = dir;
        drnet_log("session files: this " + global.dro_mode + " plays on its copy in " + dir);
    }
    global.dro_files_flags = dronline_files_flags();
    return "";
}

// The first start makes the folder and copies this machine's own saves into it. A mark next to the folder stays until all
// of them are there, and as long as it does, the next start goes on with the copy. The last pass finds nothing to do, so
// the folder holds one state of the saves, also when they changed meanwhile. Own files are only ever read here.
function dronline_files_seed(_dir)
{
    var mark = string_replace(_dir, "/", "") + ".seeding";
    if (!directory_exists(_dir) || file_exists(mark))
    {
        if (!file_exists(mark) && !dronline_files_write_test(mark))
            return "the folder for the session's saves can't be written: " + game_save_id + _dir + ".";
        directory_create(_dir);
        var names = dronline_files_names();
        var copied = 1;
        for (var turn = 0; copied > 0; turn++)
        {
            if (turn == 3)
                return "your saves change while they are copied for the session. Close other copies of the game and start again.";
            copied = 0;
            for (var i = 0; i < array_length(names); i++)
            {
                var did = dronline_files_copy(names[i], _dir, mark);
                if (did < 0)
                    return "a save could not be copied to " + game_save_id + _dir + names[i] + ". The game must be able to write this file and " + mark + " next to the folder.";
                copied += did;
            }
        }
        file_delete(mark);
        // left behind, it would make the next start copy again, into a folder that holds the session's progress by then
        if (file_exists(mark))
            return "the mark of the first copy can't be deleted: " + game_save_id + mark + ". Close other programs that use it and start again.";
        drnet_log("session files: copied this machine's saves to " + _dir);
    }
    var test = _dir + "dronline_write_test.tmp";
    if (!dronline_files_write_test(test))
        return "the folder for the session's saves can't be written: " + game_save_id + _dir + ".";
    file_delete(test);
    return "";
}

// Brings one file of the first copy up to date: 1 = the folder changed, 0 = nothing to do, -1 = failed. The mark keeps
// the hash of every file made here, so a file that somebody else put into the folder is known and never touched. A file
// gets its name only when it is complete, and an old one goes before the mark names the new one: stopped anywhere, the
// next start finds a missing file, not a wrong one.
function dronline_files_copy(_name, _dir, _mark)
{
    var to = _dir + _name;
    var part = _dir + "dronline_copying.tmp";
    var own = file_exists(_name) ? md5_file(_name) : "";
    var there = file_exists(to) ? md5_file(to) : "";
    if (own == there)
        return 0;
    if (there != "")
    {
        ini_open(_mark);
        var made = ini_read_string("copied", _name, "");
        ini_close();
        if (made != there)
            return 0;
    }
    if (own != "")
    {
        if (file_exists(part))
            file_delete(part);
        file_copy(_name, part);
        if (!file_exists(part) || md5_file(part) != own)
            return -1;
    }
    if (there != "")
    {
        file_delete(to);
        if (file_exists(to))
            return -1;      // still the old one: with the new hash in the mark it would count as somebody else's file
    }
    if (own != "")
    {
        ini_open(_mark);
        ini_write_string("copied", _name, own);
        ini_close();
        ini_open(_mark);
        var noted = ini_read_string("copied", _name, "");
        ini_close();
        if (noted != own)
            return -1;      // without its hash in the mark, the next start would take the copy for somebody else's file
        file_rename(part, to);
    }
    var now = file_exists(to) ? md5_file(to) : "";
    return (now == own) ? 1 : -1;
}

// Writes a file and an ini key into it, and reads both back.
function dronline_files_write_test(_name)
{
    if (file_exists(_name))
        file_delete(_name);
    var f = file_text_open_write(_name);
    if (f < 0)
        return false;
    file_text_write_string(f, "[test]");
    file_text_writeln(f);
    file_text_close(f);
    if (!file_exists(_name))
        return false;
    ini_open(_name);
    ini_write_string("test", "written", "yes");
    ini_close();
    ini_open(_name);
    var ok = ini_read_string("test", "written", "") == "yes";
    ini_close();
    return ok;
}

// The files a session starts from: the saves of all chapters (0-2 the slots, 3-5 the finished chapters, 9 the last
// save), what the menus show about them, and the settings.
function dronline_files_names()
{
    var names = ["dr.ini", "keyconfig_mod.ini", "true_config.ini"];
    for (var s = 0; s < 6; s++)
        array_push(names, "keyconfig_" + string(s) + ".ini");
    for (var c = 1; c <= 5; c++)
    {
        for (var s = 0; s < 10; s++)
            array_push(names, "filech" + string(c) + "_" + string(s));
    }
    return names;
}

// The gameplay settings of the Local Multiplayer mod, in the order of their session flags (bits 8 to 13).
function dronline_files_settings()
{
    return ["OLD_RHYTHM", "EASIER_BOSS", "SHARE_INV", "PREF_RALSEI", "P2_FEATHER_INVERT", "P3_FEATHER_INVERT"];
}

// Those settings as they are in the file, one bit each.
function dronline_files_settings_bits()
{
    var keys = dronline_files_settings();
    var name = dro_save_name("keyconfig_mod.ini");
    var bits = 0;
    if (file_exists(name))
    {
        ini_open(name);
        for (var i = 0; i < array_length(keys); i++)
        {
            if (ini_read_real(keys[i], "1", 0) > 0)
                bits |= (1 << i);
        }
        ini_close();
    }
    return bits;
}

// What must be the same on every machine, as session flags. Bits 4 to 7: hash of the key settings, 8 to 13: the mod's
// settings, 14: the language (1 = Japanese), 15 to 18: hash of the seed, 19 to 31: hash of the saves this chapter
// reads and the seed (so a seed that slips through the first one is still found). Bit 2, only from the host: it plays
// on the co-op copy (saves=session). drnet.log gets the hash of every file.
function dronline_files_flags()
{
    var flags = (dronline_files_keys() << 4) | (dronline_hex(string_copy(md5_string_utf8(string(global.dro_seed)), 1, 1)) << 15);
    flags |= (dronline_files_settings_bits() << 8);
    if (dronline_files_lang() == "ja")
        flags |= (1 << 14);
    if (global.dro_mode == "host" && global.dro_save_dir != "")
        flags |= 4;
    var chapter = dro_chapter();        // appended by the patcher; 0 = unknown, then every chapter's saves count
    var all_files = "";
    var report = "";
    for (var c = max(1, chapter - 1); c <= ((chapter > 0) ? chapter : 5); c++)
    {
        for (var s = 0; s < 6; s++)
        {
            var save = "filech" + string(c) + "_" + string(s);
            var sum = file_exists(dro_save_name(save)) ? md5_file(dro_save_name(save)) : "-";
            all_files += save + " " + sum + "|";
            if (sum != "-")
                report += " " + save + " " + string_copy(sum, 1, 8);
        }
    }
    var about = dronline_files_dr_ini(chapter);
    report += " dr.ini " + string_copy(about, 1, 8);
    var hash = md5_string_utf8(all_files + about + "|" + string(global.dro_seed));
    flags |= ((dronline_hex(string_copy(hash, 1, 4)) >> 3) << 19);
    drnet_log("session files: flags " + string(flags) + ", language " + dronline_files_lang() + "," + report);
    return flags;
}

// Hash of the keyboard settings of the three slots, 0 to 15; without a file (or a key in it) the game's defaults count.
function dronline_files_keys()
{
    var keys = [40, 39, 38, 37, 90, 88, 67, 13, 16, 17];
    var text = "";
    for (var s = 0; s < 3; s++)
    {
        var name = dro_save_name("keyconfig_" + string(s) + ".ini");
        var there = file_exists(name);
        if (there)
            ini_open(name);
        for (var i = 0; i < 10; i++)
            text += string(there ? ini_read_real("KEYBOARD_CONTROLS", string(i), keys[i]) : keys[i]) + " ";
        if (there)
            ini_close();
    }
    return dronline_hex(string_copy(md5_string_utf8(text), 1, 1));
}

// The language the game will start in: the same rule as its own scr_84_init_localization.
function dronline_files_lang()
{
    var lang = (string_copy(os_get_language(), 1, 2) != "ja") ? "en" : "ja";
    var name = dro_save_name("true_config.ini");
    if (file_exists(name))
    {
        ini_open(name);
        lang = ini_read_string("LANG", "LANG", lang);
        ini_close();
    }
    return lang;
}

// Hash of dr.ini without what may differ between equal saves: the clock time of a save, the sections of other
// chapters' slots, the note whether the intro video was watched, [VHS] (chapter 3's, chapter 5 never reads it), and the
// order (the engine turns it around with every write).
function dronline_files_dr_ini(_chapter)
{
    var name = dro_save_name("dr.ini");
    if (!file_exists(name))
        return md5_string_utf8("none");
    var own = (_chapter >= 2) ? "[G_" + string(_chapter) + "_" : "[G";      // chapter 1 has [G0] to [G9]; then all count
    var lines = [];
    var section = "";
    var keep = true;
    var f = file_text_open_read(name);
    while (!file_text_eof(f))
    {
        var line = string_trim(file_text_read_string(f));
        file_text_readln(f);
        if (string_char_at(line, 1) == "[")
        {
            section = line;
            keep = (string_char_at(line, 2) != "G" || string_pos(own, line) == 1) && string_pos("[video", line) != 1
                && !(_chapter == 5 && line == "[VHS]");
        }
        else if (keep && line != "" && string_pos("Date=", line) != 1)
            array_push(lines, section + line);
    }
    file_text_close(f);
    array_sort(lines, true);
    var text = "";
    for (var i = 0; i < array_length(lines); i++)
        text += lines[i] + "\n";
    return md5_string_utf8(text);
}

function dronline_hex(_digits)
{
    var v = 0;
    for (var i = 1; i <= string_length(_digits); i++)
        v = v * 16 + max(0, string_pos(string_lower(string_char_at(_digits, i)), "0123456789abcdef") - 1);
    return v;
}

// Once everybody is there (dronline_wait): the host's settings apply to every client; seed, saves and language must
// already be the same. Returns "" or, in plain words, why this machine can't play along.
function dronline_files_agree()
{
    if (global.dro_mode != "client")
        return "";
    var host = drnet_session();
    var mine = global.dro_files_flags;
    if (((host >> 15) & 15) != ((mine >> 15) & 15))
        return "seed= in " + global.dro_ini + " differs from the host's. Set the same number on every PC and start again.";
    if ((host >> 19) != (mine >> 19))
        return "your saves differ from the host's. Copy dr.ini and all files whose names start with filech or keyconfig from the " + ((host & 4) ? "folder that the host plays on (dronline_session in the host's save folder, or dronline_session_<role>; the host's drnet log names it)" : "host's save folder") + " into " + game_save_id + string_replace(global.dro_save_dir, "/", "") + ", delete the ones the host does not have, and start again. That folder holds your co-op progress: keep a copy if yours is the newer one. Your own saves stay as they are. If it does not help, check that seed= is the same.";
    if (((host >> 14) & 1) != ((mine >> 14) & 1))
    {
        ini_open(dro_save_name("true_config.ini"));
        ini_write_string("LANG", "LANG", ((host >> 14) & 1) ? "ja" : "en");
        ini_close();
        if (dronline_files_lang() != (((host >> 14) & 1) ? "ja" : "en"))
            return "the host's language can't be saved in " + game_save_id + dro_save_name("true_config.ini") + ". Is the file read-only?";
        return "the host plays in " + (((host >> 14) & 1) ? "Japanese" : "English") + ". This is set for the session now; start the game again.";
    }
    var keys = dronline_files_settings();
    var vars = ["oldrhythmgame", "easierBoss", "shareInv", "prefRalsei", "p2FeatherInvert", "p3FeatherInvert"];
    global.dro_keys_differ = ((host >> 4) & 15) != ((mine >> 4) & 15);
    if (global.dro_keys_differ)
        drnet_log("session files: the key settings (keyconfig_*.ini) differ from the host's; dialogue that names a key, and the rhythm game when confirm and cancel are swapped, can go out of step");
    if (((host >> 8) & 63) == 0 && !file_exists(dro_save_name("keyconfig_mod.ini")))
        return "";      // all off on both: don't make a file that the host may not have (the game asks whether it exists)
    if (((host >> 8) & 63) != ((mine >> 8) & 63))
        drnet_log("session files: the host's settings apply here: " + string((host >> 8) & 63) + " instead of " + string((mine >> 8) & 63));
    // in the file too: the menu and every loaded save read it again
    ini_open(dro_save_name("keyconfig_mod.ini"));
    for (var i = 0; i < array_length(keys); i++)
    {
        var on = (host >> (8 + i)) & 1;
        ini_write_real(keys[i], "1", on);
        variable_global_set(vars[i], on);
    }
    ini_close();
    if (dronline_files_settings_bits() != ((host >> 8) & 63))
        return "the host's settings can't be saved in " + game_save_id + dro_save_name("keyconfig_mod.ini") + ". Is the file read-only?";
    return "";
}

// ---- virtual audio clock ----
// Music and sounds start with a different latency on every machine, and some game logic follows the
// playback position (the chapter 5 logo, rhythm sections). Online, positions and "is playing" are
// computed from the lockstep frame counter instead of the real audio device, so every machine agrees.
// The real sound still plays; only what the game logic reads is virtual.
// entry (array, always written back with ds_map_set):
//   [asset, start_frame, offset_s, paused_frame (-1), stopped, loop, length_s, pitch]
function dro_aud_map()
{
    if (!variable_global_exists("dro_aud"))
        global.dro_aud = ds_map_create();
    return global.dro_aud;
}

function dro_aud_add(sid, snd, loop, offset, pitch)
{
    if (sid >= 0)
        ds_map_set(dro_aud_map(), sid, [snd, global.dro_frame, offset, -1, 0, loop, audio_sound_length(snd), pitch]);
    return sid;
}

function dro_aud_pos(e)
{
    if (e[4])
        return 0;
    var f = (e[3] >= 0) ? e[3] : global.dro_frame;
    var t = e[2] + ((f - e[1]) / game_get_speed(gamespeed_fps)) * e[7];
    if (e[5] && e[6] > 0)
        t = t mod e[6];
    else if (e[6] > 0)
        t = min(t, e[6]);
    return t;
}

function dro_aud_playing(e)
{
    if (e[4])
        return false;
    if (e[5])
        return true;
    return dro_aud_pos(e) < e[6];
}

// A sound that ends on its own stays in the table, and the game plays thousands of short sounds (text, steps).
// Every 300 frames, the ones that ended more than 10 s ago go, so that a query by sound asset neither scans
// them nor answers with one of them. It runs in the same frame on every machine and looks only at the
// shared clock, never at what the audio device did.
function dro_aud_prune()
{
    if (!variable_global_exists("dro_aud"))
        return;
    var m = global.dro_aud;
    var spd = game_get_speed(gamespeed_fps);
    var old = [];
    var k = ds_map_find_first(m);
    while (!is_undefined(k))
    {
        var e = ds_map_find_value(m, k);
        if (!e[5] && e[3] < 0 && e[2] + ((global.dro_frame - e[1]) / spd) * e[7] >= max(e[6], 0) + 10)
            array_push(old, k);
        k = ds_map_find_next(m, k);
    }
    for (var i = 0; i < array_length(old); i++)
        ds_map_delete(m, old[i]);
}

// keys of the entries matching an instance id, or of every instance of a sound asset
function dro_aud_keys(idx)
{
    var m = dro_aud_map();
    if (ds_map_exists(m, idx))
        return [idx];
    var out = [];
    var k = ds_map_find_first(m);
    while (!is_undefined(k))
    {
        var e = ds_map_find_value(m, k);
        if (e[0] == idx)
            array_push(out, k);
        k = ds_map_find_next(m, k);
    }
    return out;
}

function dro_audio_play_sound(snd, prio, loop, gain = 1, offset = 0, pitch = 1)
{
    var sid = audio_play_sound(snd, prio, loop, gain, offset, pitch);
    if (dronline_ready())
    {
        dro_aud_add(sid, snd, loop, offset, pitch);
        dro_aud_failed(sid, snd);
    }
    return sid;
}

function dro_audio_play_sound_on(emitter, snd, loop, prio, gain = 1, offset = 0, pitch = 1)
{
    var sid = audio_play_sound_on(emitter, snd, loop, prio, gain, offset, pitch);
    if (dronline_ready())
    {
        dro_aud_add(sid, snd, loop, offset, pitch);
        dro_aud_failed(sid, snd);
    }
    return sid;
}

// A sound that does not play on this machine (no audio device, or a music file not found) returns -1, and game
// logic that waits for its position stops here but not elsewhere. Example: Chapter 5 started without the
// "launcher" parameter looks for its music in chapter5_windows/mus/, and the logo never finishes.
function dro_aud_failed(sid, snd)
{
    if (sid >= 0 || !global.dro_net)
        return;
    drnet_log("sound " + string(snd) + " did not play at frame " + string(global.dro_frame) + " (audio device, or music file not found), so the game can go out of sync");
}

function dro_audio_get_pos(idx)
{
    if (!dronline_ready())
        return audio_sound_get_track_position(idx);
    var ks = dro_aud_keys(idx);
    if (array_length(ks) == 0)
        return 0;
    return dro_aud_pos(ds_map_find_value(dro_aud_map(), ks[0]));
}

function dro_audio_set_pos(idx, t)
{
    audio_sound_set_track_position(idx, t);
    if (!dronline_ready())
        return;
    var m = dro_aud_map();
    var ks = dro_aud_keys(idx);
    for (var i = 0; i < array_length(ks); i++)
    {
        var e = ds_map_find_value(m, ks[i]);
        e[2] = t;
        e[1] = global.dro_frame;
        if (e[3] >= 0)
            e[3] = global.dro_frame;
        ds_map_set(m, ks[i], e);
    }
}

function dro_audio_pitch(idx, p)
{
    audio_sound_pitch(idx, p);
    if (!dronline_ready())
        return;
    var m = dro_aud_map();
    var ks = dro_aud_keys(idx);
    for (var i = 0; i < array_length(ks); i++)
    {
        var e = ds_map_find_value(m, ks[i]);
        e[2] = dro_aud_pos(e);
        e[1] = global.dro_frame;
        if (e[3] >= 0)
            e[3] = global.dro_frame;
        e[7] = p;
        ds_map_set(m, ks[i], e);
    }
}

function dro_audio_is_playing(idx)
{
    if (!dronline_ready())
        return audio_is_playing(idx);
    var m = dro_aud_map();
    var ks = dro_aud_keys(idx);
    for (var i = 0; i < array_length(ks); i++)
    {
        if (dro_aud_playing(ds_map_find_value(m, ks[i])))
            return true;
    }
    return false;
}

function dro_audio_is_paused(idx)
{
    if (!dronline_ready())
        return audio_is_paused(idx);
    var ks = dro_aud_keys(idx);
    if (array_length(ks) == 0)
        return false;
    var e = ds_map_find_value(dro_aud_map(), ks[0]);
    return e[3] >= 0 && !e[4];
}

function dro_aud_set_paused(ks, paused)
{
    var m = dro_aud_map();
    for (var i = 0; i < array_length(ks); i++)
    {
        var e = ds_map_find_value(m, ks[i]);
        if (paused && e[3] < 0)
            e[3] = global.dro_frame;
        else if (!paused && e[3] >= 0)
        {
            e[1] += global.dro_frame - e[3];
            e[3] = -1;
        }
        ds_map_set(m, ks[i], e);
    }
}

function dro_audio_pause(idx)
{
    audio_pause_sound(idx);
    if (dronline_ready())
        dro_aud_set_paused(dro_aud_keys(idx), true);
}

function dro_audio_resume(idx)
{
    audio_resume_sound(idx);
    if (dronline_ready())
        dro_aud_set_paused(dro_aud_keys(idx), false);
}

function dro_aud_all_keys()
{
    var out = [];
    var m = dro_aud_map();
    var k = ds_map_find_first(m);
    while (!is_undefined(k))
    {
        array_push(out, k);
        k = ds_map_find_next(m, k);
    }
    return out;
}

function dro_audio_pause_all()
{
    audio_pause_all();
    if (dronline_ready())
        dro_aud_set_paused(dro_aud_all_keys(), true);
}

function dro_audio_resume_all()
{
    audio_resume_all();
    if (dronline_ready())
        dro_aud_set_paused(dro_aud_all_keys(), false);
}

function dro_audio_stop(idx)
{
    audio_stop_sound(idx);
    if (!dronline_ready())
        return;
    var m = dro_aud_map();
    var ks = dro_aud_keys(idx);
    for (var i = 0; i < array_length(ks); i++)
        ds_map_delete(m, ks[i]);
}

function dro_audio_stop_all()
{
    audio_stop_all();
    if (dronline_ready())
        ds_map_clear(dro_aud_map());
}

// Replaces audio_destroy_stream (patcher). The game frees its music without stopping it first (a door that fades the
// music out), and a freed sound does not play any more. A loop has no end of its own in the table, so without this it
// counted as playing for good, and the next room, which starts its music only when none plays, stayed silent.
function dro_audio_destroy_stream(st)
{
    if (dronline_ready())
    {
        var m = dro_aud_map();
        var ks = dro_aud_keys(st);
        for (var i = 0; i < array_length(ks); i++)
            ds_map_delete(m, ks[i]);
    }
    return audio_destroy_stream(st);
}

// Replaces audio_sound_length (patcher). A sound instance that has ended is unknown to the audio device, and each
// machine's device ends it at its own time, so online the length comes from the table above.
function dro_audio_length(idx)
{
    if (dronline_ready() && ds_map_exists(dro_aud_map(), idx))
    {
        var e = ds_map_find_value(dro_aud_map(), idx);
        return e[6];
    }
    return audio_sound_length(idx);
}

// ---- virtual video clock (issue #63) ----
// Chapter 5 plays an intro video. The game leaves its room when the runner reports "video_end", and it counts frames
// only while video_get_status() says that the video plays. Both come from each PC's own video player: the video starts
// with a different latency everywhere, and where the player can't decode it (Proton) it never starts and never ends,
// so the game waits forever. Online (and in solo/record/replay) the status, the position and the length come from the
// lockstep frame counter, and the start and end events are sent in the same frame on every machine. The real video
// still plays wherever it can; only its own end is ignored. Offline everything passes through to the real player.

// Length in frames (30 per second). The files are part of the game, the same on every PC, but a PC that can't play
// one can't tell its length either, so it stands here. A new video needs a line; until then it counts as 30 s.
function dronline_video_length(_path)
{
    switch (filename_name(_path))
    {
        case "ch5_intro_en.mp4":
        case "ch5_intro_jp.mp4":
            return 910;     // 30.33 s
    }
    drnet_log("video " + _path + ": length not known (dronline_video_length), using 30 s");
    return 900;
}

function dro_video_open(_path)
{
    video_open(_path);
    if (!dronline_ready())
        return;
    global.dro_vid_state = 2;
    global.dro_vid_since = global.dro_frame;
    global.dro_vid_played = 0;
    global.dro_vid_len = dronline_video_length(_path);
    global.dro_vid_opened = global.dro_frame;
    global.dro_vid_owner = id;
    global.dro_vid_shown = false;
    drnet_log("video " + _path + " opened at frame " + string(global.dro_frame));
}

function dro_video_close()
{
    video_close();
    if (dronline_ready())
        global.dro_vid_state = 0;
}

// Pause and resume reach the real player only where it is playing or paused: on a PC that can't play the video, or
// is still loading it, there is nothing to pause.
function dro_video_pause()
{
    if (!dronline_ready())
    {
        video_pause();
        return;
    }
    if (video_get_status() == 2)
        video_pause();
    if (global.dro_vid_state == 2)
    {
        global.dro_vid_played = dronline_video_pos();
        global.dro_vid_state = 3;
    }
}

function dro_video_resume()
{
    if (!dronline_ready())
    {
        video_resume();
        return;
    }
    if (video_get_status() == 3)
        video_resume();
    if (global.dro_vid_state == 3)
    {
        global.dro_vid_since = global.dro_frame;
        global.dro_vid_state = 2;
    }
}

// Frames played so far.
function dronline_video_pos()
{
    if (global.dro_vid_state != 2)
        return global.dro_vid_played;
    return min(global.dro_vid_len, global.dro_vid_played + global.dro_frame - global.dro_vid_since);
}

function dro_video_get_status()
{
    if (!dronline_ready())
        return video_get_status();
    return global.dro_vid_state;
}

// Milliseconds, like the runner's own functions.
function dro_video_get_position()
{
    if (!dronline_ready())
        return video_get_position();
    return dronline_video_pos() * (1000 / 30);
}

function dro_video_get_duration()
{
    if (!dronline_ready())
        return video_get_duration();
    return global.dro_vid_len * (1000 / 30);
}

// Replaces the read of the type of an asynchronous event (patcher). While dronline_video_step sends the start or the
// end of the video there is no async_load, so the type comes from here. The real end is ignored online; the real start
// goes through, because only drawing follows it (the game draws the video from then on).
function dro_async_type()
{
    if (dronline_ready() && global.dro_vid_event != "")
        return global.dro_vid_event;
    var t = ds_map_find_value(async_load, "type");
    if (!dronline_ready())
        return t;
    if (t == "video_end")
    {
        drnet_log("this PC's video ended at frame " + string(global.dro_frame) + ", the game goes on in step with the others");
        return "";
    }
    if (t == "video_start" && global.dro_vid_state != 0 && !global.dro_vid_shown)   // it comes again after a pause
    {
        global.dro_vid_shown = true;
        drnet_log("this PC shows the video from frame " + string(global.dro_frame));
    }
    return t;
}

// Once per frame (dronline_step): sends the end of the video in the same frame on every machine. The start goes first:
// the game acts on the end only after a start, and on a PC that can't play the video there was none.
function dronline_video_step()
{
    if (global.dro_vid_state != 2 || dronline_video_pos() < global.dro_vid_len)
        return;
    global.dro_vid_state = 0;
    drnet_log("video over at frame " + string(global.dro_frame) + (global.dro_vid_shown ? "" : ", this PC could not show it"));
    var _types = ["video_start", "video_end"];
    for (var i = 0; i < 2; i++)
    {
        if (!instance_exists(global.dro_vid_owner))
            break;
        global.dro_vid_event = _types[i];
        with (global.dro_vid_owner)
            event_perform(ev_other, ev_async_social);
    }
    global.dro_vid_event = "";
}

// Replaces scr_get_video_ini_value (patcher): the game's own way around a video that did not finish last time. It reads
// dr.ini on this PC and then asks "Skip the intro / Try and watch anyway", so the machines would go different ways
// when only one of them has failed before. Online the video always ends, so nobody is asked.
function dro_video_ini_value()
{
    if (!dronline_ready())
        return scr_get_video_ini_value();
    return 0;
}

// On a PC that can't show the video the screen would stay black until it is over: say why. Drawing only; the draw
// settings it changes are put back.
function dronline_draw_video_note()
{
    if (global.dro_vid_state == 0 || global.dro_vid_shown || global.dro_frame - global.dro_vid_opened < 60)
        return;
    var gw = display_get_gui_width();
    var gh = display_get_gui_height();
    var s = max(1, gw / 640);
    var small = asset_get_index("fnt_main");
    var old_font = draw_get_font();
    var old_col = draw_get_color();
    var old_alpha = draw_get_alpha();
    var old_ha = draw_get_halign();
    var old_va = draw_get_valign();
    if (small >= 0 && font_exists(small))
        draw_set_font(small);
    draw_set_alpha(1);
    draw_set_color(c_gray);
    draw_set_halign(fa_center);
    draw_set_valign(fa_top);
    draw_text_ext_transformed(gw / 2, gh - 60 * s, "This PC can't play the video. The game goes on when it is over.", -1, 600, s, s, 0);
    draw_set_font(old_font);
    draw_set_color(old_col);
    draw_set_alpha(old_alpha);
    draw_set_halign(old_ha);
    draw_set_valign(old_va);
}

// ---- own SOUL: the local player sees and dodges with their heart without input delay ----
// With an input delay of D frames (automatic, from the ping), the shared simulation moves a heart D frames
// after its owner pressed the keys. Its owner instead sees the heart where it is going to be: the shared
// position plus the moves already sent for later frames (drnet_pending). Bullets hit a heart where its
// owner sees it: the owner's machine checks the collision and sends the bullet's instance number with its
// input, and every machine applies that hit in the same frame through the game's own hit code.
// Frames sent without delay (LAG_BIT clear) keep the game's normal collisions: there the shared
// position already is what the owner sees. Hooks in obj_heart come from the patcher (dro_heart_* below it).

function dronline_ownhit_mode()
{
    if (!dro_heart_hooked() || global.dro_obj_heart < 0 || global.dro_obj_bullet < 0)
        return false;
    if (global.dro_obj_purple >= 0 && instance_exists(global.dro_obj_purple))
        return false;
    var h = instance_find(global.dro_obj_heart, 0);
    if (h == noone)
        return false;
    if (variable_instance_exists(h, "inMode7") && h.inMode7)
        return false;
    return true;
}

// Does the owner of heart p decide its hits in this frame? Same answer on every machine.
function dronline_ownhit(p)
{
    if (!variable_global_exists("dro_net") || !global.dro_net || global.dro_connecting)
        return false;
    return global.dro_lagf[p] && dronline_ownhit_mode();
}

// The bullet that hit heart p in its owner's view, applied in this frame, or noone.
function dronline_hit_bullet(p)
{
    var b = global.dro_hit[p];
    if (b < 100000 || !instance_exists(b))
        return noone;
    var ok = false;
    with (b)
        ok = (object_index == global.dro_obj_bullet) || object_is_ancestor(object_index, global.dro_obj_bullet);
    return ok ? b : noone;
}

// Replaces instance_place(x2, y2, obj_collidebullet) and (x3, y3) in obj_heart's Step (patcher).
function dronline_place(p, hx, hy)
{
    if (!dronline_ownhit(p))
        return instance_place(hx, hy, global.dro_obj_bullet);
    return dronline_hit_bullet(p);
}

// Start of obj_heart's End Step (patcher): heart 1's collision event is skipped while its owner decides,
// so the reported hit runs the same event code here, with the reported bullet as `other`.
function dronline_heart_endstep()
{
    if (!dronline_ownhit(1))
        return;
    var b = dronline_hit_bullet(1);
    if (b != noone)
        dro_heart_collide_p1(b);
}

// ---- FIGHT bar: a press counts where its player saw the bolt (issue #14) ----
// With an input delay of D frames a press reaches the shared simulation D frames after its player pressed, and by
// then the bolts on the bar are D frames further. So while the bar is there, every machine sends the number of the
// frame its input was read in (as the event that otherwise carries a hit, drnet_set_aux), and everybody gets the age
// of each player's input from it: the same number on every machine. The game then judges a press with the bar's
// position of that many frames ago, which is what the player saw, and lets a bolt go as missed only when the oldest
// input can no longer hit it. The hooks in the game's scripts come from the patcher (fight_hooks).
//
// The event: bit 29 = only the frame number, bit 30 = the frame of a press, bits 0-19 = the frame. Instance numbers
// (hits) stay far below. drnet.dll knows bit 29: when the delay shrinks, two samples go out as one with one event, so
// it shrinks only in a frame whose event is none or has that bit, and the frame of a press (or a hit) is never lost.
function dronline_press_event(mine)
{
    var fresh = (mine & 112) & ~global.dro_press_bits;   // confirm, cancel, menu: the bar has a one-player mode with all three
    global.dro_press_bits = mine;
    if (global.dro_obj_press < 0 || !instance_exists(global.dro_obj_press))
        return 0;
    return ((fresh != 0) ? 1073741824 : 536870912) + (global.dro_netframe mod 1048576);
}

// Player p's event of the frame applied now: a hit (an instance number) or the frame its input was read in.
// A frame without either is one frame older than the last: the delay just grew and the sample before is repeated, or
// the bar has just appeared and the first inputs are from before it, when no bolt is near the target yet.
function dronline_take_event(p, a)
{
    if (a < 536870912)
    {
        global.dro_hit[p] = a;
        if (global.dro_lagf[p] && global.dro_obj_press >= 0 && instance_exists(global.dro_obj_press))
            global.dro_press_age[p] = min(global.dro_press_age[p] + 1, 60);
        else
            global.dro_press_age[p] = 0;
        return;
    }
    global.dro_hit[p] = 0;
    global.dro_press_age[p] = clamp((global.dro_netframe - 1 - (a mod 1048576) + 1048576) mod 1048576, 0, 60);
}

// Around each button check of the bar (patcher): passes the answer on and remembers whose press it is.
function dronline_pressed(p, v)
{
    if (v)
    {
        global.dro_press_by = p;
        global.dro_press_at = dronline_ready() ? global.dro_frame : -1;
        if (dronline_ready() && global.dro_net && global.dro_debug && variable_instance_exists(id, "boltframe"))
        {
            // per bolt: frames from the target, where the player saw it and where it is now
            var line = "";
            for (var b = 0; b < bolttotal; b++)
                line += " " + string(boltchar[b]) + (boltalive[b] ? ":" : " gone:") + string(boltframe[b] - boltx + dronline_press_age()) + "/" + string(boltframe[b] - boltx);
            drnet_log("fight bar: frame " + string(global.dro_frame) + " player " + string(p) + " press " + string(dronline_press_age()) + " frames old, bolts" + line);
        }
    }
    return v;
}

// How many frames ago the player whose press is being judged saw the bar. 0 offline and without a delay.
function dronline_press_age()
{
    if (!dronline_ready() || !global.dro_net || global.dro_connecting || global.dro_press_at != global.dro_frame)
        return 0;
    return global.dro_press_age[global.dro_press_by];
}

// The oldest input of all players: a bolt can still be hit until it is out of reach for that one.
function dronline_press_late()
{
    if (!dronline_ready() || !global.dro_net || global.dro_connecting)
        return 0;
    var late = 0;
    for (var p = 1; p <= global.dro_players && p <= 3; p++)
        late = max(late, global.dro_press_age[p]);
    return late;
}

// Before sending this frame's input: did a bullet touch my heart where I saw it in the last frame?
function dronline_detect_hit()
{
    if (drnet_pending_count() <= 0 && drnet_delay() <= 0)
        return 0;
    if (!dronline_ownhit_mode())
        return 0;
    var h = instance_find(global.dro_obj_heart, 0);
    var p = global.dro_player;
    var found = 0;
    with (h)
    {
        dronline_predict(p);
        var ox = x;
        var oy = y;
        x = global.dro_px;
        y = global.dro_py;
        with (global.dro_obj_bullet)
        {
            if (found == 0 && place_meeting(x, y, other) && (!variable_instance_exists(id, "active") || active == 1))
                found = real(id);
        }
        x = ox;
        y = oy;
    }
    return found;
}

// Where the owner sees heart p: the shared position plus the moves already sent for later frames.
// Mirrors obj_heart's red SOUL movement (speed, slow walk while cancel is held, walls of the box);
// in the other SOUL modes it keeps the shared position. Call from the heart instance.
function dronline_predict(p)
{
    var hx = x;
    var hy = y;
    if (p == 2)
    {
        hx = x2;
        hy = y2;
    }
    else if (p == 3)
    {
        hx = x3;
        hy = y3;
    }
    global.dro_px = hx;
    global.dro_py = hy;
    var n = drnet_pending_count();
    if (n <= 0 || color != 0 || global.dro_obj_solid < 0)
        return;
    var suf = (p == 1) ? "" : string(p);
    var w = variable_instance_get(id, "wspeed" + suf);
    var cm = variable_instance_get(id, "canmove" + suf);
    var ds = variable_instance_get(id, "disableslow" + suf);
    var bf = variable_instance_get(id, "box_factor" + suf);
    var gh = variable_instance_get(id, "grav_h" + suf);
    var dh = variable_instance_get(id, "dash_h" + suf);
    var da = variable_instance_get(id, "p" + string(p) + "DeathAnimation");
    if (is_undefined(w) || is_undefined(cm) || !cm)
        return;
    if ((!is_undefined(bf) && bf != 0) || (!is_undefined(gh) && gh != 0) || (!is_undefined(dh) && dh != 0) || (!is_undefined(da) && da))
        return;
    var slow = (is_undefined(ds) || ds == 0) && global.flag[22] == 0;
    for (var i = 0; i < n; i++)
    {
        var b = drnet_pending(i);
        var px = 0;
        var py = 0;
        if (b & 2)
            px = w;
        if (b & 8)
            px = -w;
        if (b & 1)
            py = w;
        if (b & 4)
            py = -w;
        if ((b & 32) && slow)
        {
            px = ceil(px * 0.5);
            py = ceil(py * 0.5);
        }
        // steps of 1 towards 0, as obj_heart does: with a fractional speed (stealth) the last step goes to 0
        while (px != 0 && place_meeting(hx + px, hy, global.dro_obj_solid))
            px = (abs(px) < 1) ? 0 : px - sign(px);
        hx += px;
        while (py != 0 && place_meeting(hx, hy + py, global.dro_obj_solid))
            py = (abs(py) < 1) ? 0 : py - sign(py);
        hy += py;
    }
    global.dro_px = hx;
    global.dro_py = hy;
}

// Around obj_heart's Draw (patcher): draw my own heart where I see it, then put the shared position back.
// Only the heart's own Draw sees the other position; every other object keeps the shared state.
function dronline_heart_draw(start)
{
    if (!start)
    {
        dronline_heart_unswap();
        return;
    }
    if (!variable_global_exists("dro_net") || !global.dro_net || global.dro_connecting || drnet_pending_count() <= 0)
        return;
    var p = global.dro_player;
    dronline_predict(p);
    if (p == 1 && (global.dro_px != x || global.dro_py != y))
    {
        global.dro_sx = x;
        global.dro_sy = y;
        x = global.dro_px;
        y = global.dro_py;
        global.dro_swap = 1;
    }
    else if (p == 2 && (global.dro_px != x2 || global.dro_py != y2))
    {
        global.dro_sx = x2;
        global.dro_sy = y2;
        x2 = global.dro_px;
        y2 = global.dro_py;
        global.dro_swap = 2;
    }
    else if (p == 3 && (global.dro_px != x3 || global.dro_py != y3))
    {
        global.dro_sx = x3;
        global.dro_sy = y3;
        x3 = global.dro_px;
        y3 = global.dro_py;
        global.dro_swap = 3;
    }
}

function dronline_heart_unswap()
{
    if (!variable_global_exists("dro_swap") || global.dro_swap == 0)
        return;
    var h = instance_find(global.dro_obj_heart, 0);
    if (h != noone)
    {
        with (h)
        {
            if (global.dro_swap == 1)
            {
                x = global.dro_sx;
                y = global.dro_sy;
            }
            else if (global.dro_swap == 2)
            {
                x2 = global.dro_sx;
                y2 = global.dro_sy;
            }
            else
            {
                x3 = global.dro_sx;
                y3 = global.dro_sy;
            }
        }
    }
    global.dro_swap = 0;
}

// ---- other players' SOULs: drawn faint (other_souls), so nobody mistakes another heart for their own ----
// Drawing only. The patcher multiplies the alpha argument of the draw calls that draw a SOUL (obj_heart's Draw,
// the graze sparkles, the purple, orange-chase, date and slime hearts) by one of the functions below. The game
// state never changes: every heart still moves, dodges and is hit on every machine, and nothing here reads the
// shared random numbers. Offline, in solo and for the local player's own heart the factor is 1.

// Opacity factor for the SOUL of player p (1..3) on this screen; p < 1 means "no owner" (single player): 1.
function dronline_soul_alpha(p)
{
    if (!variable_global_exists("dro_net") || !global.dro_net || global.dro_other_souls >= 1)
        return 1;
    if (p < 1 || p > 3 || p == global.dro_player)
        return 1;
    return global.dro_other_souls;
}

// In an object that draws one player's SOUL and says whose in `controls`: first = the value of player 1
// (obj_grazebox counts 1..3, obj_orangeheart, obj_date_heart and obj_heart_slime 0..2 with -1 for no owner).
function dronline_soul_alpha_controls(first)
{
    if (!variable_instance_exists(id, "controls") || !is_numeric(controls))
        return 1;
    return dronline_soul_alpha(controls - first + 1);
}

// draw_self() with the alpha multiplied by f (the patcher's replacement in the SOUL draws).
function dronline_draw_self(f)
{
    if (sprite_index >= 0)
        draw_sprite_ext(sprite_index, image_index, x, y, image_xscale, image_yscale, image_angle, image_blend, image_alpha * f);
}

// In obj_heart (its Draw, or code inside with (obj_heart)): heart k is drawn at x/y, x2/y2 or x3/y3. In the purple
// SOUL's mode 7 only the heart at x/y is drawn and it belongs to whoever plays the turn, so it stays as it is.
function dronline_heart_alpha(k)
{
    if (k == 1 && variable_instance_exists(id, "inMode7") && inMode7)
        return 1;
    return dronline_soul_alpha(k);
}

// For a draw in obj_heart's Draw whose position names no heart (an orange tail at tx, ty, ...): the heart
// nearest to (px, py). A tie goes to the local player, so an overlapping own heart is never dimmed.
function dronline_heart_alpha_at(px, py)
{
    if (!variable_global_exists("dro_net") || !global.dro_net || global.dro_other_souls >= 1)
        return 1;
    var n = (variable_global_exists("playeramount") && is_numeric(global.playeramount)) ? clamp(global.playeramount, 1, 3) : 1;
    var me = global.dro_player;
    var best = 0;
    var bd = -1;
    for (var k = 1; k <= n; k++)
    {
        var hx = x;
        var hy = y;
        if (k == 2)
        {
            if (!variable_instance_exists(id, "x2"))
                break;
            hx = x2;
            hy = y2;
        }
        else if (k == 3)
        {
            if (!variable_instance_exists(id, "x3"))
                break;
            hx = x3;
            hy = y3;
        }
        var d = (hx - px) * (hx - px) + (hy - py) * (hy - py);
        if (bd < 0 || d < bd || (d == bd && k == me))
        {
            best = k;
            bd = d;
        }
    }
    return dronline_heart_alpha(best);
}

// ---- immortal SOUL: a test aid (immortal=1), so an AI player can walk through battles it cannot play ----
// The patcher puts `if (dro_immortal()) return;` at the start of Chapter 5's damage scripts (scr_damage,
// scr_damage_all and their relatives) and `if (dro_immortal_gameover()) return;` at the start of scr_gameover, and
// appends dro_immortal_hooked() (false when the scripts looked different and nothing was changed). Online,
// global.dro_immortal comes from the host in WELCOME and is set in the same frame on every machine, and the hooks
// only read shared state, so the game stays in lockstep.

// Is damage ignored now? Not with global.flag[35] set: then running out of HP is a scripted loss (the battle goes
// on) or an instant retry, which some story battles need.
function dro_immortal()
{
    if (!variable_global_exists("dro_immortal") || !global.dro_immortal)
        return false;
    if (variable_global_exists("flag") && is_array(global.flag) && array_length(global.flag) > 35 && global.flag[35] != 0)
        return false;
    return true;
}

// Start of scr_gameover: true = no game over (the party gets its HP back), false = the game's own code goes on.
function dro_immortal_gameover()
{
    if (!dro_immortal())
        return false;
    dro_immortal_heal();
    if (global.dro_net)
        drnet_log("immortal SOUL: game over skipped at frame " + string(global.dro_frame));
    return true;
}

// Every party member at 0 HP or below gets their full HP back.
function dro_immortal_heal()
{
    if (!variable_global_exists("char") || !variable_global_exists("hp") || !variable_global_exists("maxhp"))
        return;
    if (!is_array(global.char) || !is_array(global.hp) || !is_array(global.maxhp))
        return;
    for (var i = 0; i < min(3, array_length(global.char)); i++)
    {
        var c = global.char[i];
        if (is_real(c) && c > 0 && c < array_length(global.hp) && global.hp[c] <= 0)
            global.hp[c] = (c < array_length(global.maxhp)) ? max(1, global.maxhp[c]) : 1;
    }
}

// ---- Agent API: a program on this PC reads the game state and plays (docs/agent-api.md) ----
// agent=<port> makes drnet.dll listen on 127.0.0.1:<port>. The DLL does the talking: it reads the agent's commands,
// keeps the input the agent queued and writes the replies (drnet.c, "Agent API"). The game side is two calls:
//   dronline_agent_poll   at the start of dronline_step, once the shared camera and SOULs are back in place: the
//                         DLL runs the commands that came in. When a reply needs the game state (a "state" command,
//                         or an input that is done), the state is built here, before this frame changes anything. While the port could not be opened yet (it can be
//                         busy for a moment after a chapter change), this tries again every second.
//   dronline_agent_bits   in dronline_script_frame: the agent's buttons for this input frame, added to the local
//                         player's own, so they travel like key presses (through drnet_exchange when online).
// The state is only read. The agent runs on one machine, and anything it changed in the game there would be a
// desync: no random calls, no instances, data structures, buffers or surfaces created, no game variable written,
// no events run. Strings and arrays only, and globals of its own (global.dro_agent_*).

function dronline_agent_init()
{
    var port = floor(global.dro_agent_port);
    if (port <= 0)
        return;
    global.dro_agent_tries++;
    if (!drnet_agent_start(port))
    {
        // Right after a chapter change the port can still belong to the last game process, or to the connection
        // the agent had with it. dronline_agent_poll tries again every second.
        if (global.dro_agent_tries == 1)
            drnet_log("agent API not on yet: could not listen on 127.0.0.1:" + string(port) + ", trying again every second");
        return;
    }
    // control characters and what JSON writes for them, for dronline_agent_str
    var hex = "0123456789abcdef";
    global.dro_agent_ctl = array_create(32, "");
    global.dro_agent_esc = array_create(32, "");
    for (var i = 1; i < 32; i++)
    {
        global.dro_agent_ctl[i] = chr(i);
        global.dro_agent_esc[i] = "\\u00" + string_char_at(hex, (i div 16) + 1) + string_char_at(hex, (i mod 16) + 1);
    }
    global.dro_agent_on = true;
    drnet_log("agent API on 127.0.0.1:" + string(port) + ((global.dro_agent_tries > 1) ? " (try " + string(global.dro_agent_tries) + ")" : ""));
}

function dronline_agent_poll()
{
    if (!global.dro_agent_on)
    {
        if (global.dro_agent_port > 0 && (global.dro_frame % 30) == 15)
            dronline_agent_init();
        return;
    }
    if (drnet_agent_frame())
        drnet_agent_state(dronline_agent_state());
}

// The agent's action bits for this input frame: bit 0 down, 1 right, 2 up, 3 left, 4 confirm, 5 cancel, 6 menu.
function dronline_agent_bits()
{
    if (!global.dro_agent_on)
        return 0;
    return drnet_agent_bits() & 127;
}

function dronline_agent_isnum(v)
{
    return is_real(v) || is_int32(v) || is_int64(v) || is_bool(v);
}

// A number as JSON; null for anything else (a missing variable, text, NaN, infinity).
function dronline_agent_num(v)
{
    if (!dronline_agent_isnum(v))
        return "null";
    if (is_bool(v))
        return v ? "1" : "0";
    var s = string(v);
    var last = ord(string_char_at(s, string_length(s)));
    if (last < 48 || last > 57)
        return "null";
    return s;
}

// Text as a JSON string. string_replace_all runs inside the runner, so long text costs no GML loop.
function dronline_agent_str(v)
{
    var s = string(v);
    s = string_replace_all(s, "\\", "\\\\");
    s = string_replace_all(s, "\"", "\\\"");
    for (var i = 1; i < 32; i++)
        s = string_replace_all(s, global.dro_agent_ctl[i], global.dro_agent_esc[i]);
    return "\"" + s + "\"";
}

// A global of the game as a JSON number; null when this chapter does not have it.
function dronline_agent_global(name)
{
    if (!variable_global_exists(name))
        return "null";
    return dronline_agent_num(variable_global_get(name));
}

// The game state as one JSON object. Keys and their meaning: docs/agent-api.md.
function dronline_agent_state()
{
    var battle = "null";
    var can_move = "null";
    if (variable_global_exists("fighting"))
    {
        battle = (global.fighting == 1) ? "true" : "false";
        if (variable_global_exists("interact"))
            can_move = (global.interact == 0 && global.fighting != 1) ? "true" : "false";
    }
    var cam = view_camera[0];
    return "{\"frame\":" + string(global.dro_frame)
        + ",\"chapter\":" + dronline_agent_global("chapter")
        + ",\"room\":" + dronline_agent_str(room_get_name(room))
        + ",\"mode\":" + dronline_agent_str(global.dro_mode)
        + ",\"player\":" + dronline_agent_num(global.dro_player)
        + ",\"players\":" + (variable_global_exists("playeramount") ? dronline_agent_global("playeramount") : dronline_agent_num(global.dro_players))
        + ",\"online\":" + (global.dro_net ? "true" : "false")
        + ",\"desync\":" + dronline_agent_num(global.dro_desync)
        + ",\"interact\":" + dronline_agent_global("interact")
        + ",\"menuno\":" + dronline_agent_global("menuno")
        + ",\"submenu\":" + dronline_agent_global("submenu")
        + ",\"battle\":" + battle
        + ",\"can_move\":" + can_move
        + ",\"players_pos\":" + dronline_agent_players()
        + ",\"dialogue\":" + dronline_agent_dialogue()
        + ",\"choice\":" + dronline_agent_choice()
        + ",\"save_menu\":" + dronline_agent_savemenu()
        + ",\"camera\":{\"x\":" + dronline_agent_num(camera_get_view_x(cam)) + ",\"y\":" + dronline_agent_num(camera_get_view_y(cam))
        + ",\"w\":" + dronline_agent_num(camera_get_view_width(cam)) + ",\"h\":" + dronline_agent_num(camera_get_view_height(cam)) + "}"
        + ",\"nearby\":" + dronline_agent_nearby()
        + "}";
}

// One entry of players_pos. `facing` is the name of the global that holds this character's direction.
function dronline_agent_player(p, inst, facing)
{
    var nm = "null";
    if (variable_instance_exists(inst, "name"))
        nm = dronline_agent_str(variable_instance_get(inst, "name"));
    return "{\"player\":" + string(p)
        + ",\"object\":" + dronline_agent_str(object_get_name(inst.object_index))
        + ",\"name\":" + nm
        + ",\"x\":" + dronline_agent_num(inst.x)
        + ",\"y\":" + dronline_agent_num(inst.y)
        + ",\"facing\":" + dronline_agent_global(facing) + "}";
}

// Player 1 is obj_mainchara. In the Local Multiplayer mod, players 2 and 3 are the obj_caterpillarchara
// instances with controls == 1 and controls == 2. A player without an instance is left out.
function dronline_agent_players()
{
    var out = "";
    var main = asset_get_index("obj_mainchara");
    if (main >= 0 && instance_exists(main))
        out = dronline_agent_player(1, instance_find(main, 0), "facing");
    var cat = asset_get_index("obj_caterpillarchara");
    if (cat >= 0)
    {
        var n = instance_number(cat);
        for (var p = 2; p <= 3; p++)
        {
            for (var i = 0; i < n; i++)
            {
                var c = instance_find(cat, i);
                if (c != noone && variable_instance_exists(c, "controls") && variable_instance_get(c, "controls") == p - 1)
                {
                    out += ((out == "") ? "" : ",") + dronline_agent_player(p, c, "facing" + string(p));
                    break;
                }
            }
        }
    }
    return "[" + out + "]";
}

// The text of a dialogue box without the writer's control codes: & is a line break, ` keeps the next character
// as it is, / % | are dropped, ^ takes one more character with it and \ two more (\E2, \cR, \M1, ...).
function dronline_agent_clean(s)
{
    var out = "";
    var len = string_length(s);
    var i = 1;
    while (i <= len)
    {
        var c = string_char_at(s, i);
        if (c == "&")
            out += "\n";
        else if (c == "`")
        {
            i++;
            if (i <= len)
                out += string_char_at(s, i);
        }
        else if (c == "^")
            i++;
        else if (c == "\\")
            i += 2;
        else if (c != "/" && c != "%" && c != "|")
            out += c;
        i++;
    }
    return out;
}

// Every obj_writer (a dialogue box that types its text): what it says and how far it is.
function dronline_agent_dialogue()
{
    var out = "";
    var wr = asset_get_index("obj_writer");
    if (wr < 0)
        return "[]";
    var n = min(instance_number(wr), 8);
    for (var i = 0; i < n; i++)
    {
        var w = instance_find(wr, i);
        if (w == noone)
            continue;
        var raw = "";
        if (variable_instance_exists(w, "mystring"))
            raw = string(variable_instance_get(w, "mystring"));
        var len = string_length(raw);
        var pos = 1;
        if (variable_instance_exists(w, "pos") && dronline_agent_isnum(variable_instance_get(w, "pos")))
            pos = variable_instance_get(w, "pos");
        // halt: 0 while the text is typed, anything else when the box waits for confirm
        var waiting = variable_instance_exists(w, "halt") && dronline_agent_isnum(variable_instance_get(w, "halt"))
            && variable_instance_get(w, "halt") != 0;
        out += ((out == "") ? "" : ",") + "{\"raw\":" + dronline_agent_str(raw)
            + ",\"text\":" + dronline_agent_str(dronline_agent_clean(raw))
            + ",\"shown\":" + dronline_agent_num(clamp(pos - 1, 0, len))
            + ",\"length\":" + string(len)
            + ",\"waiting\":" + (waiting ? "true" : "false")
            + ",\"x\":" + dronline_agent_num(w.x)
            + ",\"y\":" + dronline_agent_num(w.y) + "}";
    }
    return "[" + out + "]";
}

// The choice on screen (obj_choicer_neo), or null. Its options are global.choicemsg[0..choicetotal].
function dronline_agent_choice()
{
    var ch = asset_get_index("obj_choicer_neo");
    if (ch < 0 || !instance_exists(ch))
        return "null";
    var c = instance_find(ch, 0);
    var opts = "";
    if (variable_global_exists("choicemsg") && variable_global_exists("choicetotal")
        && is_array(global.choicemsg) && dronline_agent_isnum(global.choicetotal))
    {
        var n = min(global.choicetotal + 1, array_length(global.choicemsg), 8);
        for (var i = 0; i < n; i++)
            opts += ((i > 0) ? "," : "") + dronline_agent_str(string_hash_to_newline(string(global.choicemsg[i])));
    }
    var sel = "-1";
    if (variable_instance_exists(c, "mychoice"))
        sel = dronline_agent_num(variable_instance_get(c, "mychoice"));
    var can = variable_instance_exists(c, "canchoose") && variable_instance_get(c, "canchoose") == 1;
    return "{\"options\":[" + opts + "],\"selected\":" + sel + ",\"can_choose\":" + (can ? "true" : "false") + "}";
}

// A variable of an instance as a JSON number; null when the instance does not have it.
function dronline_agent_ivar(inst, name)
{
    if (!variable_instance_exists(inst, name))
        return "null";
    return dronline_agent_num(variable_instance_get(inst, name));
}

// The menu of a save point (obj_savemenu), or null: its stage and where its cursors stand, as the game's own
// numbers. The menu draws its labels itself, so there is no text to hand over; docs/agent-api.md says what the
// numbers mean.
function dronline_agent_savemenu()
{
    var sm = asset_get_index("obj_savemenu");
    if (sm < 0 || !instance_exists(sm))
        return "null";
    var m = instance_find(sm, 0);
    return "{\"stage\":" + dronline_agent_ivar(m, "menuno")
        + ",\"x\":" + dronline_agent_ivar(m, "xcoord")
        + ",\"y\":" + dronline_agent_ivar(m, "ycoord")
        + ",\"slot\":" + dronline_agent_ivar(m, "mpos")
        + ",\"overwrite\":" + dronline_agent_ivar(m, "overwrite")
        + ",\"overwrite_x\":" + dronline_agent_ivar(m, "overcoord") + "}";
}

// Up to 30 instances with a sprite within 240 px of player 1, nearest first, without the players themselves.
function dronline_agent_nearby()
{
    var main = asset_get_index("obj_mainchara");
    if (main < 0 || !instance_exists(main))
        return "[]";
    var cat = asset_get_index("obj_caterpillarchara");
    var me = instance_find(main, 0);
    var px = me.x;
    var py = me.y;
    var names = [];
    var xs = [];
    var ys = [];
    var flags = [];
    var dist = [];
    var n = 0;
    with (all)
    {
        if (sprite_index >= 0 && object_index != main && object_index != cat)
        {
            var d = (x - px) * (x - px) + (y - py) * (y - py);
            if (d <= 57600)
            {
                names[n] = object_get_name(object_index);
                xs[n] = x;
                ys[n] = y;
                flags[n] = (solid ? 1 : 0) + (visible ? 2 : 0);
                dist[n] = d;
                n++;
            }
        }
    }
    var out = "";
    var count = min(n, 30);
    for (var k = 0; k < count; k++)
    {
        var best = -1;
        for (var i = 0; i < n; i++)
        {
            if (dist[i] >= 0 && (best < 0 || dist[i] < dist[best]))
                best = i;
        }
        out += ((k > 0) ? "," : "") + "{\"object\":" + dronline_agent_str(names[best])
            + ",\"x\":" + dronline_agent_num(xs[best])
            + ",\"y\":" + dronline_agent_num(ys[best])
            + ",\"solid\":" + ((flags[best] & 1) ? "true" : "false")
            + ",\"visible\":" + ((flags[best] & 2) ? "true" : "false") + "}";
        dist[best] = -1;
    }
    return "[" + out + "]";
}
