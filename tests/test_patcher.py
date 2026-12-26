"""Tests for the patcher's rewrite rules, the obj_heart hooks and the faint SOULs of the other players.

The GML snippets below are written for these tests and only imitate the shape of the game's code;
nothing from the game or the mod is stored here. Run: python3 -m unittest discover -s tests -v
"""
import contextlib
import copy
import io
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "patcher"))
import dronline_patch as dp  # noqa: E402


class RewriteRules(unittest.TestCase):
    def check(self, src, expected, count):
        out, n = dp.rewrite(src)
        self.assertEqual(out, expected)
        self.assertEqual(n, count)

    def test_keyboard_reads(self):
        self.check("if (keyboard_check_pressed(vk_enter) || keyboard_check(ord(\"Z\")))",
                   "if (dro_kb_pressed(vk_enter) || dro_kb_check(ord(\"Z\")))", 2)
        self.check("a = keyboard_check_released(vk_left); b = keyboard_check_direct(vk_f4);",
                   "a = dro_kb_released(vk_left); b = dro_kb_check(vk_f4);", 2)
        self.check("keyboard_clear(vk_escape); io_clear();", "dro_kb_clear(vk_escape); dro_io_clear();", 2)

    def test_gamepad_reads(self):
        self.check("gamepad_button_check_pressed(0, gp_face1) + gamepad_button_check(0, gp_face2)",
                   "dro_gp_pressed(0, gp_face1) + dro_gp_check(0, gp_face2)", 2)
        self.check("gamepad_axis_value(0, gp_axislh); gamepad_is_connected(1); gamepad_get_device_count();",
                   "dro_gp_axis(0, gp_axislh); dro_gp_connected(1); dro_gp_count();", 3)

    def test_mouse_reads(self):
        # flower-bullet style hit check + button, wheel, window and device mouse reads
        self.check("if (position_meeting(mouse_x, mouse_y, id) || mouse_check_button_pressed(mb_left))",
                   "if (position_meeting(dro_mouse_x(), dro_mouse_y(), id) || dro_mouse_pressed(mb_left))", 3)
        self.check("a = mouse_check_button(mb_right); b = mouse_check_button_released(mb_middle);",
                   "a = dro_mouse_check(mb_right); b = dro_mouse_released(mb_middle);", 2)
        self.check("if (mouse_wheel_up() || mouse_wheel_down( ))",
                   "if (dro_mouse_wheel_up() || dro_mouse_wheel_down())", 2)
        self.check("wx = window_mouse_get_x(); wy = window_mouse_get_y( );",
                   "wx = dro_window_mouse_x(); wy = dro_window_mouse_y();", 2)
        # DELTARUNE's runner has no window_mouse_get_delta_x/y: no rule, or the stand-in would stop the game on load
        self.check("dx = window_mouse_get_delta_x(); dy = window_mouse_get_delta_y();",
                   "dx = window_mouse_get_delta_x(); dy = window_mouse_get_delta_y();", 0)
        self.check("dx = device_mouse_x(0); dy = device_mouse_y(0); gx = device_mouse_x_to_gui(0); gy = device_mouse_y_to_gui(0);",
                   "dx = dro_device_mouse_x(0); dy = dro_device_mouse_y(0); gx = dro_device_mouse_x_to_gui(0); gy = dro_device_mouse_y_to_gui(0);", 4)
        self.check("a = device_mouse_check_button(0, mb_left); b = device_mouse_check_button_pressed(0, mb_left); c = device_mouse_check_button_released(0, mb_left);",
                   "a = dro_device_mouse_check(0, mb_left); b = dro_device_mouse_pressed(0, mb_left); c = dro_device_mouse_released(0, mb_left);", 3)
        # comparisons and ternary still rewrite mouse_x/mouse_y
        self.check("ok = (mouse_x == x && mouse_y <= y && mouse_x >= 0) ? mouse_x : mouse_y;",
                   "ok = (dro_mouse_x() == x && dro_mouse_y() <= y && dro_mouse_x() >= 0) ? dro_mouse_x() : dro_mouse_y();", 5)
        # strings, comments, field/member access (including across whitespace/comments), assignments and lookalikes stay untouched
        untouched = (
            'show_debug_message("mouse_x mouse_y mouse_check_button(mb_left) window_mouse_get_x()");\n'
            "// mouse_x + mouse_y + mouse_check_button(mb_left)\n"
            "/* mouse_x device_mouse_x(0) */ a = obj.mouse_x + other.mouse_y + my_mouse_x + mouse_y2;\n"
            "b = obj.mouse_check_button(mb_left) + other.window_mouse_get_x() + mgr.device_mouse_x(0);\n"
            "c = obj. mouse_x + obj . /* note */ mouse_y + obj.\nmouse_check_button(mb_left) + obj.\n// note\nwindow_mouse_get_x();\n"
            "mouse_x = 0; mouse_y += 1; mouse_x();\n"
            "mouse_x /* note */ = 0; mouse_y /* a */ /* b */ -= 1; mouse_x // note\n= 2; mouse_y // note\n<<= 1;\n"
        )
        self.check(untouched, untouched, 0)
        # a comment before a comparison does not hide the read
        self.check("if (mouse_x /* note */ == 0 || mouse_y // note\n>= 1)",
                   "if (dro_mouse_x() /* note */ == 0 || dro_mouse_y() // note\n>= 1)", 2)
        # an `=` further on, inside or after another comment, does not make a read an assignment
        self.check("var cursor_x = mouse_x /* read */;\nx /* write */ = 0;\nb = mouse_y // c = d\n+ 1; e = mouse_x /* = */ + 1;",
                   "var cursor_x = dro_mouse_x() /* read */;\nx /* write */ = 0;\nb = dro_mouse_y() // c = d\n+ 1; e = dro_mouse_x() /* = */ + 1;", 3)
        # a dot inside a preceding comment must not suppress standalone rewrites
        self.check("v = a + /* . */ mouse_x + /* . */ mouse_check_button(mb_left);",
                   "v = a + /* . */ dro_mouse_x() + /* . */ dro_mouse_check(mb_left);", 2)

    def test_randomize_with_spaces(self):
        self.check("randomize( ); randomise(); randomise( );",
                   "dro_randomize(); dro_randomize(); dro_randomize();", 3)

    def test_clock(self):
        # a made-up Draw-style line: an instance position that follows the clock must use the frame clock
        self.check("offset = sin(phase + (get_timer() / 400000)) * 2;",
                   "offset = sin(phase + (dro_get_timer() / 400000)) * 2;", 1)
        self.check("t = get_timer( );", "t = dro_get_timer();", 1)
        self.check("t = my_get_timer() + get_timerx();", "t = my_get_timer() + get_timerx();", 0)
        # current_time (ms) and delta_time (us) built-in variables
        self.check("y = ystart + sin(current_time * 0.004) * 8; song_t += delta_time / 1000000;",
                   "y = ystart + sin(dro_current_time() * 0.004) * 8; song_t += dro_delta_time() / 1000000;", 2)
        self.check("ok = (current_time >= t0 && delta_time <= 50000) ? current_time : delta_time;",
                   "ok = (dro_current_time() >= t0 && dro_delta_time() <= 50000) ? dro_current_time() : dro_delta_time();", 4)
        # strings, comments, field access (including across whitespace/comments), assignments and lookalikes stay untouched
        untouched = (
            'show_debug_message("current_time delta_time");\n'
            "// current_time + delta_time\n"
            "/* delta_time */ a = obj.current_time + other.delta_time + my_current_time + delta_time2;\n"
            "b = obj . current_time + obj. /* note */ delta_time + obj.\n// note\ncurrent_time;\n"
            "current_time = 0; delta_time += 1; current_time(); delta_time++;\n"
        )
        self.check(untouched, untouched, 0)
        # a dot inside a preceding comment must not suppress standalone rewrites
        self.check("v = a + /* . */ current_time + /* . */ delta_time;",
                   "v = a + /* . */ dro_current_time() + /* . */ dro_delta_time();", 2)
        # GML verbatim strings (@"..." and @'...') treat backslashes literally
        self.check(r's = @"current_time\" + string(current_time);',
                   r's = @"current_time\" + string(dro_current_time());', 1)
        self.check(r"s = @'delta_time\' + string(delta_time);",
                   r"s = @'delta_time\' + string(dro_delta_time());", 1)
        self.check(r's = @"/* " + string(current_time);',
                   r's = @"/* " + string(dro_current_time());', 1)

    def test_audio(self):
        self.check("snd = audio_play_sound_on(em, mus, 1, 0); audio_play_sound(snd_x, 1, 0);",
                   "snd = dro_audio_play_sound_on(em, mus, 1, 0); dro_audio_play_sound(snd_x, 1, 0);", 2)
        self.check("if (!audio_is_playing(s)) audio_stop_all();",
                   "if (!dro_audio_is_playing(s)) dro_audio_stop_all();", 2)
        self.check("audio_destroy_stream(stream);", "dro_audio_destroy_stream(stream);", 1)

    def test_audio_length(self):
        self.check("t = audio_sound_length(snd) * 3;", "t = dro_audio_length(snd) * 3;", 1)

    def test_video(self):
        self.check('video_open("vid/a.mp4"); if (video_get_status() == 2) video_pause();',
                   'dro_video_open("vid/a.mp4"); if (dro_video_get_status() == 2) dro_video_pause();', 3)
        self.check("p = video_get_position() / video_get_duration(); video_resume(); video_close();",
                   "p = dro_video_get_position() / dro_video_get_duration(); dro_video_resume(); dro_video_close();", 4)
        # handed over without a call, and what only draws or concerns this PC alone
        self.check("scr_script_delayed(video_resume, 90);", "scr_script_delayed(dro_video_resume, 90);", 1)
        src = "d = video_draw(); f = video_get_format(); video_enable_loop(false); my_video_resume = 1; x = a.video_resume;"
        self.check(src, src, 0)
        self.check('s = "video_resume"; // video_resume', 's = "video_resume"; // video_resume', 0)

    def test_async_type_only(self):
        self.check('var t = ds_map_find_value(async_load, "type");', "var t = dro_async_type();", 1)
        for src in ('ds_map_find_value(async_load, "event_type")', 'ds_map_find_value(async_load, "id")',
                    'ds_map_find_value(other_map, "type")'):
            self.check(src, src, 0)

    def test_video_ini_value_where_it_is_used(self):
        self.check("if (scr_get_video_ini_value() == 1)", "if (dro_video_ini_value() == 1)", 1)
        src = "function scr_get_video_ini_value()\n{\n    return 1;\n}\nscr_set_video_ini_value(0);"
        self.check(src, src, 0)

    def test_save_files(self):
        self.check('if (file_exists("a")) { ini_open("a"); file_copy("a", "b"); file_delete("a"); }',
                   'if (dro_file_exists("a")) { dro_ini_open("a"); dro_file_copy("a", "b"); dro_file_delete("a"); }', 4)
        self.check('f = file_text_open_read(n); g = file_text_open_write(n);',
                   'f = dro_file_text_open_read(n); g = dro_file_text_open_write(n);', 2)
        src = ('ossafe_ini_open("a"); my_file_exists("a"); ini_open_from_string(d); o.file_copy(1, 2); '
               's = "ini_open(x)"; // file_delete(x)')
        self.check(src, src, 0)

    def test_player_amount_only(self):
        self.check('readval = ini_read_real("PLAYER_AMOUNT", "1", -1);',
                   'readval = dro_ini_player_amount("PLAYER_AMOUNT", "1", -1);', 1)
        self.check('readval = ini_read_real("SHARE_INV", "1", -1);',
                   'readval = ini_read_real("SHARE_INV", "1", -1);', 0)

    def test_keys_by_slot(self):
        # the key table's slot goes on, not the key: two players may have the same key
        self.check("if (sunkus_kb_check(global.input_k[i]) || other)",
                   "if ((!global.kbdBlocked && dro_slot_check(i)) || other)", 1)
        self.check("sunkus_kb_check_pressed(global.input_k[j + 200])",
                   "(!global.kbdBlocked && dro_slot_pressed(j + 200))", 1)
        self.check("if (keyboard_check_pressed(global.input_k[800]))", "if (dro_slot_pressed(800))", 1)
        self.check("keyboard_check( global.input_k[ 4 ] )", "dro_slot_check( 4 )", 1)
        # no slot: a key code, another table, the table itself
        self.check("keyboard_check(k); keyboard_check(other_k[i])", "dro_kb_check(k); dro_kb_check(other_k[i])", 2)
        for src in ("if (global.input_k[i] == new_key)", "sunkus_kb_check(vk_escape)",
                    's = "sunkus_kb_check(global.input_k[i])"; // sunkus_kb_check(global.input_k[i])'):
            self.check(src, src, 0)

    def test_key_settings_do_not_see_the_real_keyboard(self):
        self.check('if (string(keyboard_key) == "91")', 'if (string(dro_keyboard_key()) == "91")', 1)
        self.check("keyboard_key = 3; keyboard_lastkey = -1;", "keyboard_key = 3; keyboard_lastkey = -1;", 0)

    def test_word_boundaries(self):
        # names that only contain a rewritten name must stay as they are
        src = "my_keyboard_check(1); scr_randomize(); scr_randomise(); xaudio_is_playing(2); keyboard_check_pressedx(3); my_mouse_check_button(1)"
        self.check(src, src, 0)

    def test_idempotent(self):
        src = ("if (keyboard_check_pressed(vk_up) || mouse_check_button(mb_left)) { randomize(); audio_play_sound(a, 1, 0); }\n"
               'x = mouse_x + mouse_y; t = current_time + delta_time; n = ini_read_real("PLAYER_AMOUNT", "1", -1);\n'
               'video_open(f); scr_script_delayed(video_resume, 90); e = ds_map_find_value(async_load, "type"); '
               "v = scr_get_video_ini_value(); k = sunkus_kb_check(global.input_k[i]) || keyboard_check(global.input_k[1]);")
        once, _ = dp.rewrite(src)
        twice, n = dp.rewrite(once)
        self.assertEqual(once, twice)
        self.assertEqual(n, 0)


COLL = """if (global.invc > 0)
    exit;
with (other)
{
    if (active == 1)
        hit = 1;
}
global.hp -= other.damage;
"""
STEP = """if (canmove2)
    x2 += 1;
var b2 = instance_place(x2, y2, obj_collidebullet);
var b3 = instance_place( x3 ,y3, obj_collidebullet );
var other_check = instance_place(x, y, obj_collidebullet);
"""
END = "wspeed = 4;\n"
DRAW = "draw_sprite(sprite_index, 0, x, y);\n"


def heart_texts(**over):
    t = {dp.HEART_COLL: COLL, dp.HEART_STEP: STEP, dp.HEART_END: END, dp.HEART_DRAW: DRAW}
    t.update(over)
    return {k: v for k, v in t.items() if v is not None}


class SessionFiles(unittest.TestCase):
    """No code may reach a save file without the module, or a client would write to its own saves."""

    def rewritten(self, **entries):
        return {name: dp.rewrite(code)[0] for name, code in entries.items()}

    def stops(self, naming, **entries):
        with self.assertRaises(SystemExit) as e:
            dp.file_check(self.rewritten(**entries))
        self.assertIn(naming, str(e.exception))

    def test_rewritten_calls_pass(self):
        note = dp.file_check(self.rewritten(a='if (file_exists(n)) ini_open(n);', b="x = 1;",
                                            c='s = "file_rename"; // ini_open'))
        self.assertEqual(note, "2 file calls in 1 entries")

    def test_a_function_handed_over_without_a_call_stops(self):
        self.stops("a: file_delete", a="scr_script_delayed(file_delete, 90);")

    def test_another_way_to_a_file_stops(self):
        for code in ('file_rename("a", "b");', 'f = file_text_open_append("a");', 'buffer_save(b, "a");',
                     'b = buffer_load("a");', 'game_save("a");', 'ds_map_secure_save(m, "a");', 'f = file_bin_open("a", 1);'):
            with self.subTest(code):
                self.stops("new_entry: ", new_entry=code)

    def test_known_entries_pass(self):
        for name in dp.OTHER_FILE_OK:
            dp.file_check(self.rewritten(**{name: 'buffer_load(f);'}))
        self.stops("ini_open", gml_GlobalScript_scr_84_load_map_json="x = ini_open;")

    def test_pictures_pass(self):
        dp.file_check(self.rewritten(a='screen_save("a.png"); surface_save(s, f); sprite_save_strip(s, f);'))

    def test_chapter_number(self):
        def number(code):
            gen, n = dp.chapter_gml({dp.CHAPTER_ENTRY: code})
            self.assertIn("return " + n + ";", gen)
            return n
        self.assertEqual(number("function f()\n{\n    global.chapter = 5;\n}"), "5")
        self.assertEqual(number("x = 1;"), "0")
        self.assertEqual(number("global.chapter = 4; global.chapter = 5;"), "0")
        self.assertEqual(dp.chapter_gml({})[1], "0")


class ExportCheck(unittest.TestCase):
    def test_all_entries(self):
        self.assertEqual(dp.export_check("noise\nEXPORT_OK 12345 entries, failed 0\n"), 12345)

    def test_failed_entry_stops(self):
        out = "DECOMPILE_FAIL gml_Object_obj_x_Step_0: oops\nEXPORT_OK 10 entries, failed 1\n"
        with self.assertRaises(SystemExit) as e:
            dp.export_check(out)
        self.assertIn("1 of 10 code entries could not be decompiled", str(e.exception))

    def test_no_report_stops(self):
        with self.assertRaises(SystemExit):
            dp.export_check("something else\n")

    def test_an_export_that_cannot_say_it_is_complete_builds_and_says_so(self):
        # the output of UndertaleModTool is not shown, so without this note nothing would say why
        # tools/scan_camera_draw.py refuses the folder of a build that worked
        for out, noted in (("COMPLETE_FAIL disk full\nEXPORT_OK 7 entries, failed 0\n", True),
                           ("EXPORT_OK 7 entries, failed 0\n", False)):
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(dp.export_check(out), 7)
            self.assertEqual("_export_complete.txt could not be written (disk full)" in printed.getvalue(), noted)
            self.assertEqual("scan_camera_draw.py" in printed.getvalue(), noted)


class PlayerAmount(unittest.TestCase):
    """The mod's start value for the player count, which a PC without its settings file keeps."""

    # made up, in the shape of the mod's code
    START = """function scr_gamestart()
{
    global.gold = 0;
    global.playeramount = 3;
    if (ossafe_file_exists("keyconfig_mod.ini"))
    {
        n = ini_read_real("PLAYER_AMOUNT", "1", -1);
        if (n != -1)
            global.playeramount = n;
    }
}
"""

    def test_start_value(self):
        other = "global.playeramount = 2;"
        texts = {dp.GAMESTART: dp.rewrite(self.START)[0], "gml_Object_obj_mainchara_Step_0": other}
        self.assertEqual(dp.player_amount_hook(texts), "the mod's start value")
        self.assertIn("global.playeramount = dro_player_amount(3);", texts[dp.GAMESTART])
        self.assertIn('dro_ini_player_amount("PLAYER_AMOUNT"', texts[dp.GAMESTART])
        self.assertIn("global.playeramount = n;", texts[dp.GAMESTART])
        # F1-F3 set the count on purpose; they travel as input
        self.assertEqual(texts["gml_Object_obj_mainchara_Step_0"], other)

    def test_other_code_stays(self):
        for src in ("global.gold = 0;", self.START + "global.playeramount = 1;"):
            texts = {dp.GAMESTART: src}
            self.assertTrue(dp.player_amount_hook(texts).startswith("skipped"))
            self.assertEqual(texts[dp.GAMESTART], src)
        self.assertTrue(dp.player_amount_hook({}).startswith("skipped"))


class HeartHooks(unittest.TestCase):
    def test_applied(self):
        t = heart_texts()
        gen, note = dp.heart_hooks(t)
        self.assertIn("2 hit checks for hearts 2/3", note)
        self.assertIn("own heart drawn ahead", note)
        self.assertIn("dronline_place(2, x2, y2)", t[dp.HEART_STEP])
        self.assertIn("dronline_place(3, x3, y3)", t[dp.HEART_STEP])
        # heart 1's own check (x, y) is not one of the hooked calls
        self.assertIn("instance_place(x, y, obj_collidebullet)", t[dp.HEART_STEP])
        self.assertEqual(t[dp.HEART_COLL], "if (!dronline_ownhit(1))\n    dro_heart_collide_p1(other);\n")
        self.assertTrue(t[dp.HEART_END].startswith("dronline_heart_endstep();\n"))
        self.assertTrue(t[dp.HEART_DRAW].startswith("dronline_heart_draw(true);\n"))
        self.assertTrue(t[dp.HEART_DRAW].rstrip().endswith("dronline_heart_draw(false);"))
        self.assertIn("function dro_heart_hooked()\n{\n    return true;", gen)
        self.assertIn("function dro_heart_collide_p1(_dro_b)", gen)
        self.assertIn("with (_dro_b)", gen)
        self.assertIn("_dro_b.damage", gen)
        self.assertNotRegex(gen.split("function dro_heart_collide_p1")[1], r"\bother\b")

    def test_draw_with_exit_turns_the_hooks_off(self):
        # the wrap would be skipped, and hits would land where the owner does not see the heart
        for draw in ("if (!visible)\n    exit;\n" + DRAW, DRAW + "return;\n"):
            with self.subTest(draw=draw):
                self.assert_off(heart_texts(**{dp.HEART_DRAW: draw}))

    def test_missing_draw_turns_the_hooks_off(self):
        self.assert_off(heart_texts(**{dp.HEART_DRAW: None}))

    def assert_off(self, t):
        before = copy.deepcopy(t)
        gen, _ = dp.heart_hooks(t)
        self.assertEqual(gen, dp.HEART_OFF)
        self.assertEqual(t, before, "hooks must change nothing when they are off")

    def test_all_or_nothing(self):
        self.assert_off(heart_texts(**{dp.HEART_STEP: None}))
        self.assert_off(heart_texts(**{dp.HEART_COLL: COLL.replace("with (other)", "with (obj_heart)")}))
        self.assert_off(heart_texts(**{dp.HEART_COLL: COLL + "function f()\n{\n}\n"}))
        self.assert_off(heart_texts(**{dp.HEART_STEP: "x2 += 1;\n"}))

    def test_off_module_defines_both_functions(self):
        self.assertIn("function dro_heart_hooked()", dp.HEART_OFF)
        self.assertIn("return false;", dp.HEART_OFF)
        self.assertIn("function dro_heart_collide_p1(_dro_b)", dp.HEART_OFF)


# Made-up scripts in the shape the decompiler prints (a // comment after the arguments), not the game's code.
def script(name, args="", body="    global.hp[1] -= 1;\n"):
    return "function %s(%s) //gml_Script_%s\n{\n%s}\n" % (name, args, name, body)


def immortal_texts(**over):
    t = {"gml_GlobalScript_" + n: script(n) for n in dp.IMMORTAL_DAMAGE}
    t["gml_GlobalScript_scr_gameover"] = script("scr_gameover", "arg0 = true", "    room_goto(0);\n")
    t["gml_Object_obj_other_Step_0"] = "scr_damage();\n"
    t.update(over)
    return {k: v for k, v in t.items() if v is not None}


class ImmortalHooks(unittest.TestCase):
    def test_applied(self):
        t = immortal_texts()
        gen, note = dp.immortal_hooks(t)
        self.assertEqual(note, "guards in %d damage scripts and scr_gameover" % len(dp.IMMORTAL_DAMAGE))
        for n in dp.IMMORTAL_DAMAGE:
            self.assertEqual(t["gml_GlobalScript_" + n], script(n, body="    if (dro_immortal())\n        return;\n"
                                                                     "    global.hp[1] -= 1;\n"), n)
        self.assertIn("{\n    if (dro_immortal_gameover())\n        return;\n    room_goto(0);",
                      t["gml_GlobalScript_scr_gameover"])
        self.assertEqual(t["gml_Object_obj_other_Step_0"], "scr_damage();\n", "callers stay as they are")
        self.assertIn("function dro_immortal_hooked()\n{\n    return true;", gen)

    def test_relatives_may_be_missing(self):
        t = immortal_texts(gml_GlobalScript_scr_damage_sneo_final_attack=None, gml_GlobalScript_scr_damage_all=None)
        gen, note = dp.immortal_hooks(t)
        self.assertEqual(note, "guards in %d damage scripts and scr_gameover" % (len(dp.IMMORTAL_DAMAGE) - 2))
        self.assertIn("return true;", gen)

    def test_plain_signature_and_nested_default(self):
        t = immortal_texts(gml_GlobalScript_scr_damage="function scr_damage(a = max(1, 2))\n{\n    x = a;\n}\n")
        dp.immortal_hooks(t)
        self.assertEqual(t["gml_GlobalScript_scr_damage"],
                         "function scr_damage(a = max(1, 2))\n{\n    if (dro_immortal())\n        return;\n    x = a;\n}\n")

    def assert_off(self, t):
        before = copy.deepcopy(t)
        gen, _ = dp.immortal_hooks(t)
        self.assertEqual(gen, dp.IMMORTAL_OFF)
        self.assertEqual(t, before, "hooks must change nothing when they are off")

    def test_all_or_nothing(self):
        self.assert_off(immortal_texts(gml_GlobalScript_scr_damage=None))
        self.assert_off(immortal_texts(gml_GlobalScript_scr_gameover=None))
        # a script that is there but looks different (no function of that name, or two)
        self.assert_off(immortal_texts(gml_GlobalScript_scr_damage_all="global.hp[1] = 0;\n"))
        self.assert_off(immortal_texts(gml_GlobalScript_scr_damage=script("scr_damage") + script("scr_damage")))
        # scr_damage_all is not scr_damage
        self.assert_off(immortal_texts(gml_GlobalScript_scr_damage=script("scr_damage_all")))

    def test_off_module_defines_the_function(self):
        self.assertIn("function dro_immortal_hooked()", dp.IMMORTAL_OFF)
        self.assertIn("return false;", dp.IMMORTAL_OFF)


# A made-up FIGHT bar in the shape of the game's (no game code): bolts that move, a check for a missed one, and a
# script per button that looks for a bolt near the target.
BAR = """for (i = 0; i < bolttotal; i += 1)
{
    if ((boltframe[i] - boltx) < -5)
        boltalive[i] = 0;
    draw_sprite(spr_bolt, 0, x + (boltframe[i] * 8) - (boltx * 8), y);
}
if (global.playeramount > 2)
{
    if (button1_p() && global.char[0] != 0)
        scr_boltcheck(0);
    if (button1_p(2) && global.char[2] != 0)
        scr_boltcheck(2);
}
else if (button1_p( 1 ))
    scr_boltcheck_onebutton(1);
if (button2_p())
    scr_boltcheck(1);
boltx += 1;
"""
CHECK = """function %s(arg0 = -1)
{
    close = boltframe[i] - boltx;
    spark = instance_create((boltframe[i] * 8) - (boltx * 8), y, obj_spark);
}
"""


def fight_texts(**over):
    t = {"gml_GlobalScript_" + n: CHECK % n for n in dp.FIGHT_CHECKS}
    t[dp.FIGHT_DRAW] = BAR
    t["gml_Object_obj_other_Step_0"] = "if (button1_p())\n    boltx = 3;\n"
    t.update(over)
    return {k: v for k, v in t.items() if v is not None}


class FightHooks(unittest.TestCase):
    def test_applied(self):
        t = fight_texts()
        self.assertEqual(dp.fight_hooks(t), "4 button checks, a press counts where its player saw the bolt")
        draw = t[dp.FIGHT_DRAW]
        # whose press it is: button1_p(k) belongs to player k + 1, the other buttons to player 1
        for old, new in (("button1_p()", "dronline_pressed(1, button1_p())"), ("button1_p(2)", "dronline_pressed(3, button1_p(2))"),
                         ("button1_p( 1 )", "dronline_pressed(2, button1_p( 1 ))"), ("button2_p()", "dronline_pressed(1, button2_p())")):
            self.assertIn("if (" + new, draw)
            self.assertNotIn("if (" + old, draw)
        # a bolt is missed only when the oldest input can no longer hit it; it is still drawn where it is
        self.assertIn("if ((boltframe[i] - (boltx - dronline_press_late())) < -5)", draw)
        self.assertIn("x + (boltframe[i] * 8) - (boltx * 8)", draw)
        self.assertIn("\nboltx += 1;\n", draw)
        for n in dp.FIGHT_CHECKS:
            self.assertEqual(t["gml_GlobalScript_" + n], (CHECK % n).replace("boltx", "(boltx - dronline_press_age())"), n)
        self.assertEqual(t["gml_Object_obj_other_Step_0"], fight_texts()["gml_Object_obj_other_Step_0"])

    def test_braces(self):
        code = "if (button1_p(1) && (global.char[1] != 0))\n{\n    scr_boltcheck(1);\n}\n"
        t = fight_texts(**{dp.FIGHT_DRAW: BAR + code})
        self.assertEqual(dp.fight_hooks(t), "5 button checks, a press counts where its player saw the bolt")

    def assert_off(self, **over):
        t = fight_texts(**over)
        before = copy.deepcopy(t)
        self.assertTrue(dp.fight_hooks(t).startswith("off, "))
        self.assertEqual(t, before, "hooks must change nothing when they are off")

    def test_all_or_nothing(self):
        self.assert_off(**{dp.FIGHT_DRAW: None})
        self.assert_off(gml_GlobalScript_scr_boltcheck=None)
        # no check for a missed bolt, or two: a late press would find its bolt gone
        self.assert_off(**{dp.FIGHT_DRAW: BAR.replace("< -5", "< 0")})
        self.assert_off(**{dp.FIGHT_DRAW: BAR + "if ((boltframe[i] - boltx) < -5)\n    x = 1;\n"})
        # a button of an unknown player, or none
        self.assert_off(**{dp.FIGHT_DRAW: BAR.replace("button1_p(2)", "button1_p(3)")})
        self.assert_off(**{dp.FIGHT_DRAW: BAR.replace("button", "key")})
        # one check among the known ones that gives its player in another way, or is no plain call
        for check in ("button1_p(1 + 1)", "button1_p(k)", "button1_p(scr_who(1))", "button2_p(1, 0)", "button4_p()",
                      "script_execute(button1_p, 1)"):
            with self.subTest(check):
                self.assert_off(**{dp.FIGHT_DRAW: BAR + "if (" + check + ")\n    scr_boltcheck(1);\n"})
        # a look for a bolt whose press comes from somewhere else, or that is not right under its button check
        for code in ("if (input_pressed(4))\n    scr_boltcheck(1);\n", "scr_boltcheck(1);\n",
                     "var a = button1_p();\nvar b = button1_p(2);\nif (a)\n    scr_boltcheck(0);\nif (b)\n    scr_boltcheck(2);\n",
                     "if (button1_p())\n    x = 1;\nscr_boltcheck(1);\n",
                     "if (button1_p())\n    x = 1;\nelse\n    scr_boltcheck(1);\n"):
            with self.subTest(code):
                self.assert_off(**{dp.FIGHT_DRAW: BAR + code})
        # a script that moves the bolts itself, or does not look at them
        self.assert_off(gml_GlobalScript_scr_boltcheck=CHECK % "scr_boltcheck" + "boltx += 1;\n")
        self.assert_off(gml_GlobalScript_scr_boltcheck="function scr_boltcheck()\n{\n}\n")
        # another caller would be judged by the last press of somebody else
        self.assert_off(gml_Object_obj_other_Step_0="scr_boltcheck(1);\n")


# Made-up draw code in the shape of the SOUL draws (no game code): what the other_souls rewrite must do.
SOUL_DRAW = """if (color == 2)
{
    draw_sprite_ext(spr_tail, 0, tx + x_offset, ty, image_xscale, image_yscale, 0, c_orange, 0.025);
    draw_sprite_ext(sprite_index, image_index2, x2 + _w2 + x_offset, y2 + _h2, xs, ys, image_angle, image_blend2, image_alpha);
    draw_sprite_ext(spr_arrow, 0, x + (i * 16) + 16, y + 10, 1, 1, 0, draw_get_colour(), 1);
    draw_sprite_ext(spr_x, 0, xx + get(1), yy, 1, 1, 0, c_white, 1);
    draw_text(x2, y2, "a, (b)");
}
else
{
    image_index3 += image_speed3;
    draw_sprite_ext(sprite_index, image_index3, x3, y3, 1, image_yscale, image_angle, image_blend3, 1);
    draw_sprite_part_ext(spr_part, 0, 0, 0, 10, 10, x2 - 5, y2, 1, 1, c_white, a[0]);
    draw_self();
}
"""


class SoulAlpha(unittest.TestCase):
    def run_on(self, **texts):
        t = dict(texts)
        note = dp.soul_alpha(t)
        return t, note

    def test_heart_draws_follow_the_heart_they_draw(self):
        t, note = self.run_on(**{dp.HEART_DRAW: SOUL_DRAW})
        d = t[dp.HEART_DRAW]
        self.assertIn("image_blend2, (image_alpha) * dronline_heart_alpha(2));", d)
        self.assertIn("image_blend3, (1) * dronline_heart_alpha(3));", d)
        self.assertIn("draw_get_colour(), (1) * dronline_heart_alpha(1));", d)
        self.assertIn("c_white, (a[0]) * dronline_heart_alpha(2));", d)
        # a position that names no heart: the nearest one, from the same expressions
        self.assertIn("c_orange, (0.025) * dronline_heart_alpha_at(tx + x_offset, ty));", d)
        # a position with a call is never evaluated twice
        self.assertIn("yy, 1, 1, 0, c_white, 1);", d)
        self.assertIn("dronline_draw_self(dronline_heart_alpha(1));", d)
        self.assertNotIn("draw_self()", d)
        self.assertIn('draw_text(x2, y2, "a, (b)");', d)
        self.assertTrue(note.startswith("obj_heart 6 draws (1 by the nearest heart, 1 left as they are)"))

    def test_only_alpha_changes(self):
        # drawing only: removing the factors gives back the original code, statement for statement
        t, _ = self.run_on(**{dp.HEART_DRAW: SOUL_DRAW})
        back = re.sub(r"\(([^()]*(?:\[[^\]]*\])?)\) \* dronline_heart_alpha(?:_at)?\((?:[^()]|\([^()]*\))*\)", r"\1",
                      t[dp.HEART_DRAW])
        back = back.replace("dronline_draw_self(dronline_heart_alpha(1))", "draw_self()")
        self.assertEqual(back, SOUL_DRAW)

    def test_owner_objects(self):
        graze = "if (controls == 2)\n    draw_sprite_ext(sprite_index, 0, x2 + x_offset, y2, 1, 1, angle, c_white, grazetimer / 6);\ngrazetimer -= 1;\n"
        slime = ("surface_set_target(s);\ndraw_sprite_ext(spr_white, 0, 10, 10, 1, 1, 0, c_white, 1);\nsurface_reset_target();\n"
                 "draw_surface_ext(s, x, y, 1, 1, 0, c_gray, 1);\n")
        orange = "draw_sprite_ext(sprite_index, image_index, x, y, 1, 1, 0, image_blend, image_alpha);\ndraw_self();\n"
        t, note = self.run_on(
            gml_Object_obj_grazebox_Draw_0=graze,
            gml_Object_obj_heart_slime_Draw_0=slime,
            gml_Object_obj_orangeheart_Draw_0=orange,
        )
        self.assertIn("c_white, (grazetimer / 6) * dronline_soul_alpha_controls(1));\ngrazetimer -= 1;", t["gml_Object_obj_grazebox_Draw_0"])
        # the slime is drawn into a surface first: only the surface on the screen is dimmed
        self.assertIn("c_white, 1);\nsurface_reset_target", t["gml_Object_obj_heart_slime_Draw_0"])
        self.assertIn("c_gray, (1) * dronline_soul_alpha_controls(0));", t["gml_Object_obj_heart_slime_Draw_0"])
        self.assertIn("image_blend, (image_alpha) * dronline_soul_alpha_controls(0));\n"
                      "dronline_draw_self(dronline_soul_alpha_controls(0));", t["gml_Object_obj_orangeheart_Draw_0"])
        self.assertIn("obj_grazebox 1", note)
        self.assertIn("obj_orangeheart 2", note)

    def test_purple_only_inside_with_obj_heart(self):
        purple = ("draw_sprite_ext(spr_ui, 0, x, y, 1, 1, 0, c_white, 1);\n"
                  "with (obj_heart)\n{\n    if (other.controls == 1)\n"
                  "        draw_sprite_ext(sprite_index, -1, x2 + other.x_shake, y2, 1, 1, 0, c_red, image_alpha);\n}\n"
                  "draw_sprite_ext(spr_ui, 1, x, y, 1, 1, 0, c_white, 1);\n")
        t, note = self.run_on(**{dp.PURPLE_DRAW: purple})
        p = t[dp.PURPLE_DRAW]
        self.assertIn("c_red, (image_alpha) * dronline_heart_alpha(2));", p)
        self.assertEqual(p.count("c_white, 1);"), 2, "the purple SOUL's own drawing is not a heart")
        self.assertIn("purple SOUL 1", note)

    def test_comments_in_and_around_draw_calls(self):
        src = (
            "// draw_sprite_ext(s, 0, x2, y2, 1, 1, 0, c_white, 1);\n"
            "// draw_self();\n"
            "/* draw_sprite_ext(s, 0, x3, y3, 1, 1, 0, c_white, 1); */\n"
            "draw_sprite_ext(s, 0, x2, y2, 1, 1, 0, c_white, 1 // alpha\n"
            ");\n"
            "draw_sprite_ext(s, 0, x3, y3, 1, 1, /* a, ) */ 0, c_white, // color, alpha\n"
            "    image_alpha // end\n"
            "    );\n"
            "draw_sprite_ext(spr_tail, 0, tx // x2 in comment\n"
            "    , ty, 1, 1, 0, c_orange, 0.5);\n"
        )
        t, note = self.run_on(**{dp.HEART_DRAW: src})
        d = t[dp.HEART_DRAW]
        # commented-out calls stay untouched
        self.assertIn("// draw_sprite_ext(s, 0, x2, y2, 1, 1, 0, c_white, 1);\n", d)
        self.assertIn("// draw_self();\n", d)
        self.assertIn("/* draw_sprite_ext(s, 0, x3, y3, 1, 1, 0, c_white, 1); */\n", d)
        # trailing newline after // in alpha is kept so the closing paren and factor are not commented out
        self.assertIn("c_white, (1 // alpha\n) * dronline_heart_alpha(2));\n", d)
        self.assertIn("c_white, (// color, alpha\n    image_alpha // end\n) * dronline_heart_alpha(3));\n", d)
        # comment mentioning x2 does not misclassify a tail draw, and newline after // in xa is preserved
        self.assertIn("(0.5) * dronline_heart_alpha_at(tx // x2 in comment\n, ty));\n", d)
        self.assertEqual(note, "obj_heart 3 draws (1 by the nearest heart, 0 left as they are)")

    def test_missing_entries(self):
        t, note = self.run_on()
        self.assertEqual(t, {})
        self.assertIn("obj_heart has no Draw", note)

    def test_after_the_heart_hooks(self):
        # the Draw wrap of the own SOUL and the alpha rewrite work together, in the order patch() runs them
        t = heart_texts(**{dp.HEART_DRAW: SOUL_DRAW})
        dp.heart_hooks(t)
        dp.soul_alpha(t)
        d = t[dp.HEART_DRAW]
        self.assertTrue(d.startswith("dronline_heart_draw(true);\n"))
        self.assertTrue(d.rstrip().endswith("dronline_heart_draw(false);"))
        self.assertIn("dronline_heart_alpha(3)", d)


if __name__ == "__main__":
    unittest.main()
