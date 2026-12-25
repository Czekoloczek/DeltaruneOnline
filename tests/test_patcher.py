"""Tests for the patcher's rewrite rules, the obj_heart hooks and the faint SOULs of the other players.

The GML snippets below are written for these tests and only imitate the shape of the game's code;
nothing from the game or the mod is stored here. Run: python3 -m unittest discover -s tests -v
"""
import contextlib
import copy
import io
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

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

    def test_player_amount_only(self):
        self.check('readval = ini_read_real("PLAYER_AMOUNT", "1", -1);',
                   'readval = dro_ini_player_amount("PLAYER_AMOUNT", "1", -1);', 1)
        self.check('readval = ini_read_real("SHARE_INV", "1", -1);',
                   'readval = ini_read_real("SHARE_INV", "1", -1);', 0)

    def test_word_boundaries(self):
        # names that only contain a rewritten name must stay as they are
        src = "my_keyboard_check(1); scr_randomize(); scr_randomise(); xaudio_is_playing(2); keyboard_check_pressedx(3); my_mouse_check_button(1)"
        self.check(src, src, 0)

    def test_idempotent(self):
        src = ("if (keyboard_check_pressed(vk_up) || mouse_check_button(mb_left)) { randomize(); audio_play_sound(a, 1, 0); }\n"
               'x = mouse_x + mouse_y; t = current_time + delta_time; n = ini_read_real("PLAYER_AMOUNT", "1", -1);\n'
               'video_open(f); scr_script_delayed(video_resume, 90); e = ds_map_find_value(async_load, "type"); '
               "v = scr_get_video_ini_value();")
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


class CameraRules(unittest.TestCase):
    """patcher/camera_scan.py on made-up code shaped like the decompiler's output (not the game's code)."""

    def rules(self, texts, parents=None):
        texts = dict(texts)
        gml, note, unsafe = dp.camera_scan.camera_rules(texts, parents or {})
        return texts, gml, unsafe

    def test_global_from_the_camera_reads_the_shared_camera(self):
        t, gml, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "global.spot = (x + 12) - camerax();\ndraw_self();"})
        self.assertIn("global.spot = dro_cam_o(dro_cam_s() ? ((x + 12) - camerax()) : 0);",
                      t["gml_Object_obj_a_Draw_0"])
        self.assertEqual(dict(unsafe), {})
        self.assertIn("function dro_cam_unsafe()", gml)

    def test_variable_that_logic_turns_into_an_instance_is_fixed(self):
        t, _, unsafe = self.rules({
            "gml_Object_obj_m_Draw_0": "xx = camerax();\ndraw_text(xx + 10, 20, \"menu\");",
            "gml_Object_obj_m_Step_0": "if (open)\n{\n    instance_create(xx + 30, 60, obj_box);\n}",
        })
        self.assertIn("xx = dro_cam_o(dro_cam_s() ? (camerax()) : 0);", t["gml_Object_obj_m_Draw_0"])
        self.assertEqual(dict(unsafe), {})

    def test_variable_kept_in_its_object_stays_as_it_is(self):
        src = "fade_target = camerax() / 640;\ndraw_set_alpha(fade);"
        t, _, unsafe = self.rules({
            "gml_Object_obj_b_Draw_77": src,
            "gml_Object_obj_b_Step_0": "fade += (fade_target - fade) * 0.1;\nglobal.window_scale = 2;",
        })
        self.assertEqual(t["gml_Object_obj_b_Draw_77"], src)
        self.assertEqual(dict(unsafe), {})

    def test_position_from_the_camera_keeps_the_own_camera_off(self):
        t, gml, unsafe = self.rules({"gml_Object_obj_hud_Draw_0": "x = camerax() + 20;\ndraw_self();"})
        self.assertIn("obj_hud", unsafe)
        self.assertIn('"obj_hud"', gml)

    def test_camera_move_and_value_through_a_local_keep_it_off(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_round_Draw_76": "camera_set_view_pos(view_camera[0], round(camerax()), round(cameray()));",
            "gml_Object_obj_loc_Draw_0": "var _cx = camerax();\nglobal.left = _cx;",
        })
        self.assertIn("obj_round", unsafe)
        self.assertIn("obj_loc", unsafe)

    def test_culling_that_changes_state_keeps_it_off(self):
        _, _, unsafe = self.rules({"gml_Object_obj_cull_Draw_0":
                                   "if (x < (camerax() - 40))\n{\n    exit;\n}\nsiner += 1;\nif (random(10) < 1)\n{\n    instance_create(x, y, obj_spark);\n}"})
        self.assertIn("obj_cull", unsafe)

    def test_code_that_runs_only_in_a_menu_is_harmless(self):
        _, _, unsafe = self.rules({"gml_Object_obj_menu_Draw_0":
                                   "if (global.menuno == 1)\n{\n    instance_create(camerax() + 30, cameray() + 60, obj_box);\n}"})
        self.assertEqual(dict(unsafe), {})

    def test_else_branch_of_a_menu_condition_still_counts(self):
        _, _, unsafe = self.rules({"gml_Object_obj_menu2_Draw_0":
                                   "if (global.menuno == 1)\n{\n    a = 1;\n}\nelse\n{\n    instance_create(camerax(), 0, obj_box);\n}"})
        self.assertIn("obj_menu2", unsafe)

    def test_child_logic_counts_for_a_parent_draw_event(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_parent_Draw_0": "spot = camerax();",
            "gml_Object_obj_child_Step_0": "x = spot;",
        }, {"obj_child": "obj_parent"})
        self.assertEqual(dict(unsafe), {}, "a direct read is fixed, inherited or not")
        t, _, _ = self.rules({
            "gml_Object_obj_parent_Draw_0": "spot = camerax();",
            "gml_Object_obj_child_Step_0": "x = spot;",
        }, {"obj_child": "obj_parent"})
        self.assertIn("dro_cam_s()", t["gml_Object_obj_parent_Draw_0"])

    def test_assignment_in_a_with_block_writes_another_instance(self):
        _, _, unsafe = self.rules({"gml_Object_obj_w_Draw_0":
                                   "with (obj_chart)\n{\n    camx = camerax();\n}"})
        self.assertIn("obj_w", unsafe)

    def test_create_event_of_an_instance_made_while_drawing_counts(self):
        t, _, unsafe = self.rules({
            "gml_Object_obj_spell_Draw_0": "instance_create(x, y, obj_num);",
            "gml_Object_obj_num_Create_0": "xx = camerax();",
            "gml_Object_obj_num_Draw_0": "x = xx + 600;\ndraw_self();",
        })
        self.assertIn("xx = dro_cam_o(dro_cam_s() ? (camerax()) : 0);", t["gml_Object_obj_num_Create_0"])
        self.assertEqual(dict(unsafe), {})

    def test_variable_that_logic_sets_before_reading_is_only_drawn(self):
        src = "xx = camerax();\ndraw_text(xx + 10, 20, \"panel\");"
        t, _, unsafe = self.rules({
            "gml_Object_obj_p_Draw_0": src,
            "gml_Object_obj_p_Step_0": "xx = camerax();\nif (open)\n{\n    instance_create(xx + 30, 60, obj_box);\n}",
        })
        self.assertEqual(t["gml_Object_obj_p_Draw_0"], src, "the Step sets xx itself before it reads it")
        self.assertEqual(dict(unsafe), {})

    def test_logic_that_reads_a_drawn_variable_further_down_does_not_set_it_first(self):
        draw = {"gml_Object_obj_a_Draw_0": "spot = camerax();\ndraw_text(spot, 0, \"x\");"}
        inner = {"gml_GlobalScript_scr_inner": "function scr_inner()\n{\n    return spot;\n}"}
        outer = {"gml_GlobalScript_scr_outer": "function scr_outer()\n{\n    return scr_inner();\n}"}
        top = {"gml_GlobalScript_scr_top": "function scr_top()\n{\n    return scr_outer();\n}"}
        sets_x = {"gml_GlobalScript_scr_inner": "function scr_inner()\n{\n    x = spot;\n}"}
        through = {"gml_GlobalScript_scr_outer": "function scr_outer()\n{\n    return look();\n}"}
        # made while drawing, so that its own lines are no logic of the object
        method = {"gml_Object_obj_a_Draw_0": draw["gml_Object_obj_a_Draw_0"] +
                  "\nlook = function()\n{\n    return spot;\n};"}
        returns = {"gml_Object_obj_a_Draw_0": draw["gml_Object_obj_a_Draw_0"] +
                   "\nlook = function()\n{\n    return scr_inner();\n};"}
        held = {"gml_Object_obj_a_Create_0": "look = scr_inner;"}
        fixed = "spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0);"
        for name, step, code in (
                ("through one script", "x = scr_outer();", (inner, outer)),
                ("through two scripts", "x = scr_top();", (inner, outer, top)),
                ("where the script sets the state", "scr_outer();", (sets_x, outer)),
                ("in the value it is set to", "spot = scr_outer();\nx = spot;", (inner, outer)),
                ("in a method", "x = look();", (method,)),
                ("in a method of the instance", "x = self.look();", (method,)),
                ("in a method that returns a script's value", "x = look();", (inner, returns)),
                ("in a script called through the instance", "x = self.scr_outer();", (inner, outer)),
                ("in the header of a loop", "for (spot = spot; spot < 9; spot++)\n{\n    y += spot;\n}", ()),
                ("in a script kept in a variable", "x = look();", (inner, held)),
                ("in one run by script_execute", "x = script_execute(look);", (inner, held)),
                ("in a method that a script calls", "x = scr_outer();", (method, through))):
            with self.subTest(name):
                texts = {**draw, "gml_Object_obj_a_Step_0": step}
                for part in code:
                    texts.update(part)
                t, _, _ = self.rules(texts)
                self.assertIn(fixed, t["gml_Object_obj_a_Draw_0"])
        for name, step in (("set first", "spot = 5;\nx = scr_outer();"), ("read by nothing", "x = scr_other();"),
                           ("set by a loop's header", "for (spot = 0; spot < 3; spot++)\n{\n    y += spot;\n}")):
            with self.subTest(name):
                t, _, unsafe = self.rules({**draw, **inner, **outer, "gml_Object_obj_a_Step_0": step,
                                           "gml_GlobalScript_scr_other": "function scr_other()\n{\n    return 4;\n}"})
                self.assertEqual(t["gml_Object_obj_a_Draw_0"], draw["gml_Object_obj_a_Draw_0"])
                self.assertEqual(dict(unsafe), {})

    def test_each_variable_of_a_declaration_is_read_on_its_own(self):
        for text in ("var row = 0, edge = camerax();\nx = edge;", "var edge = camerax(), row = 0;\nx = edge;",
                     "var row, edge = camerax();\nx = edge;", "var edge = camerax(), row;\nx = edge;",
                     "var row = max(1, 2), edge = max(camerax(), 3);\nx = edge;",
                     "var row = camerax(), edge = row + 1;\nx = edge;",
                     "var row = 0, edge = {\n    left: camerax()\n};\nx = edge.left;",
                     "var row = {\n    left: 1\n}, edge = camerax();\nx = edge;",
                     "var row = {\n    left: 1\n}, box, edge = camerax();\nx = edge;",
                     "var row = function()\n{\n    return 1;\n}, edge = camerax();\nx = edge;",
                     "var row = [\n    1\n], edge = camerax();\nx = edge;",
                     "var row = {\n    make: function()\n    {\n        var k = 1;\n    }\n}, edge = camerax();\nx = edge;",
                     "var row = function(arg0 = \n{\n    k: 0\n})\n{\n    return 1;\n}, edge = camerax();\nx = edge;",
                     "var sort = function()\n{\n    var row = 0, edge = camerax();\n    x = edge;\n};",
                     "var row = 0, box = instance_create(camerax(), 0, obj_box);"):
            with self.subTest(text):
                self.assertIn("obj_a", self.rules({"gml_Object_obj_a_Draw_0": text})[2])
        for text in ("var row = 0, edge = camerax();\ndraw_text(edge, row, \"x\");\nx = row;",
                     "var row = camerax(), edge = 0;\ndraw_text(row, 0, \"x\");\nx = edge;"):
            with self.subTest(text):
                self.assertEqual(dict(self.rules({"gml_Object_obj_a_Draw_0": text})[2]), {})

    def test_a_new_value_counts_down_to_the_end_of_its_branch(self):
        for text, listed in (
                # the loop's own start value, inside a branch as well
                ("if (y > camerax())\n{\n    for (var i = 0; i < 3; i++)\n    {\n        draw_text(i, 0, 0);\n    }\n}\n"
                 "if (global.a)\n{\n    for (var i = 0; i < 3; i++)\n    {\n        global.n += 1;\n    }\n}", False),
                ("var v = camerax();\nif (global.a)\n{\n    v = 0;\n    x = v;\n}", False),
                # a function made in the branch has its own v
                ("var v = 0;\nif (global.a)\n{\n    sort = function()\n    {\n        var v = camerax();\n        v = 0;\n"
                 "    };\n}\nx = v;", False),
                # the way around the branch, its else, the next case and the next round still have the old one
                ("var v = camerax();\nif (global.a)\n{\n    v = 0;\n}\nx = v;", True),
                ("var v = camerax();\nif (global.a)\n{\n    v = 0;\n}\nelse\n{\n    x = v;\n}", True),
                ("var v = camerax();\nif (global.a)\n{\n    v = 0;\n}\nelse if (global.b)\n{\n    x = v;\n}", True),
                ("var v = camerax();\nswitch (global.a)\n{\n    case 1:\n        v = 0;\n        break;\n    case 2:\n"
                 "        x = v;\n        break;\n}", True),
                ("var v = camerax();\nif (global.a)\n{\n    for (v = 0; v < 9; v++)\n    {\n    }\n}\nx = v;", True)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({"gml_Object_obj_a_Draw_0": text})[2], listed)

    def test_what_the_header_of_a_for_loop_sets_counts(self):
        count = {"gml_GlobalScript_scr_count": "function scr_count()\n{\n    for (row = 0; row < 3; row++)\n    {\n    }\n}"}
        body = "\n{\n    draw_text(0, 0, \"x\");\n}\n"
        for text in ("for (var i = camerax(); i < 100; i += 20)" + body + "x = i;",
                     "for (var i = 0; i < camerax(); i++)" + body + "x = i;",
                     "for (x = camerax(); x < 100; x += 20)" + body,
                     "for (global.row = 0; global.row < camerax(); global.row++)" + body,
                     "for (var i = 0; i < camerax(); global.row++)" + body,
                     # in a branch that the camera decides on, for another instance, and in a script
                     "if (camerax() > 0)\n{\n    for (global.row = 0; global.row < 3; global.row++)\n    {\n    }\n}",
                     "var i = 0;\nif (camerax() > 0)\n{\n    for (i = 0; i < 3; i++)\n    {\n    }\n}\nx = i;",
                     "with (obj_b)\n{\n    for (row = 0; row < camerax(); row++)\n    {\n    }\n}",
                     "if (camerax() > 0)\n{\n    scr_count();\n}"):
            with self.subTest(text):
                self.assertIn("obj_a", self.rules({**count, "gml_Object_obj_a_Draw_0": text})[2])
        for text in ("for (var i = 0; i < 100; i += 20)\n{\n    draw_text(camerax() + i, 0, \"x\");\n}\nx = i;",
                     "for (var i = 0; i < camerax(); i++)" + body,
                     # the second loop starts from a value of its own
                     "for (var i = 0; i < camerax(); i++)" + body + "for (i = 0; i < 9; i++)\n{\n    x = i;\n}"):
            with self.subTest(text):
                self.assertEqual(dict(self.rules({"gml_Object_obj_a_Draw_0": text})[2]), {})

    def test_each_variable_of_a_declaration_can_hold_a_function(self):
        spawn = {"gml_GlobalScript_scr_spawn": "function scr_spawn(arg0)\n{\n    instance_create(arg0, 0, obj_b);\n}"}
        for text in ("var row = 0, make = scr_spawn;\nmake(camerax());",
                     "var row = {\n    left: 1\n}, make = scr_spawn;\nmake(camerax());",
                     "var row = 0, make = function(arg0)\n{\n    instance_create(arg0, 0, obj_b);\n};\nmake(camerax());"):
            with self.subTest(text):
                self.assertIn("obj_a", self.rules({**spawn, "gml_Object_obj_a_Draw_0": text})[2])
        # what the function makes counts, whatever it is given
        makes = {"gml_GlobalScript_scr_make": "function scr_make()\n{\n    instance_create(0, 0, obj_b);\n}",
                 "gml_Object_obj_b_Create_0": "x = camerax();"}
        for text in ("var row = 0, make = scr_make;\nmake();", "var row = 0, hold = scr_make;\nmake = hold;\nmake();",
                     "var row = 0, make;\nmake = scr_make;\nwith (obj_c)\n{\n    make();\n}"):
            with self.subTest(text):
                self.assertIn("obj_a", self.rules({**makes, "gml_Object_obj_a_Draw_0": text})[2])

    def test_a_function_s_local_variables_are_its_own(self):
        fixed = "spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0);"
        for inner in ("var spot = 1;", "var row = 0, spot = 1;", "for (var spot = 0; spot < 9; spot++)\n    {\n    }"):
            with self.subTest(inner):
                t, _, _ = self.rules({
                    "gml_Object_obj_a_Draw_0": "sort = function()\n{\n    %s\n};\nspot = camerax();" % inner,
                    "gml_Object_obj_a_Step_0": "x = spot;",
                })
                self.assertIn(fixed, t["gml_Object_obj_a_Draw_0"])
        # a parameter is the function's own too, and a declaration that ends after a struct declares its last name
        for text in ("sort = function(spot)\n{\n    spot = camerax();\n};",
                     "var row = {\n    k: 1\n}, spot;\nspot = camerax();"):
            with self.subTest(text):
                t, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": text, "gml_Object_obj_a_Step_0": "x = spot;"})
                self.assertEqual((t["gml_Object_obj_a_Draw_0"], dict(unsafe)), (text, {}))
        # the last line of a default value looks like a declaration that goes on, but it names a parameter
        t, _, _ = self.rules({
            "gml_Object_obj_a_Draw_0": "sort = function(arg0 = \n{\n    left: 0\n}, spot = 1)\n{\n    return 0;\n};\n"
                                       "spot = camerax();",
            "gml_Object_obj_a_Step_0": "x = spot;",
        })
        self.assertIn(fixed, t["gml_Object_obj_a_Draw_0"])
        # the function's loop gives its own i a new value, not the i around it
        inner = "sort = function()\n{\n    for (var i = 0; i < 9; i++)\n    {\n    }\n};\n"
        self.assertIn("obj_a", self.rules({"gml_Object_obj_a_Draw_0": "var i = camerax();\n" + inner + "x = i;"})[2])
        inner = "sort = function()\n{\n    var i = 3;\n    x = i;\n};"
        self.assertEqual(dict(self.rules({"gml_Object_obj_a_Draw_0": "var i = camerax();\n" + inner})[2]), {})

    def test_a_drawn_value_copied_for_the_logic_is_fixed(self):
        keep = {"gml_GlobalScript_scr_keep": "function scr_keep()\n{\n    copy = spot;\n}",
                "gml_GlobalScript_scr_spot": "function scr_spot()\n{\n    return spot;\n}"}
        for how in ("copy = spot;", "var row = spot;\ncopy = row;", "scr_keep();", "copy = scr_spot();",
                    "for (copy = spot; copy > 640; copy -= 640)\n{\n}"):
            for step, fixed in (("x = copy;", True), ("copy = 4;\nx = copy;", False), ("x = other_row;", False)):
                with self.subTest(how=how, step=step):
                    t, _, unsafe = self.rules({**keep, "gml_Object_obj_a_Draw_0": "spot = camerax();\n" + how,
                                               "gml_Object_obj_a_Step_0": step})
                    self.assertEqual("dro_cam_s()" in t["gml_Object_obj_a_Draw_0"], fixed)
                    self.assertEqual(dict(unsafe), {})
        reads = {"gml_GlobalScript_scr_read": "function scr_read()\n{\n    x = copy;\n}"}
        for name, how, other in (
                ("a script in a variable", "hold();", {"Create_0": "hold = scr_keep;", "Step_0": "x = copy;"}),
                ("through the instance", "self.scr_keep();", {"Step_0": "x = copy;"}),
                ("the logic's script in a variable", "copy = spot;", {"Create_0": "hold = scr_read;", "Step_0": "hold();"}),
                ("a variable that holds a method", "copy = see();", {
                    "Create_0": "look = function()\n{\n    return spot;\n};\nsee = look;", "Step_0": "x = copy;"}),
                ("a struct", "copy = \n{\n    left: spot\n};", {"Step_0": "x = copy.left;"}),
                ("another object", "copy = spot;", {})):
            with self.subTest(name):
                texts = {**keep, **reads, "gml_Object_obj_a_Draw_0": "spot = camerax();\n" + how,
                         "gml_Object_obj_z_Step_0": "" if other else "x = obj_a.copy;"}
                texts.update({"gml_Object_obj_a_" + event: code for event, code in other.items()})
                self.assertIn("dro_cam_s()", self.rules(texts)[0]["gml_Object_obj_a_Draw_0"])

    def test_a_method_that_drawing_code_calls_can_carry_a_drawn_value(self):
        # the Create event sets spot before the method's text, so the logic alone looks like it always sets it first
        call = {"gml_GlobalScript_scr_go": "function scr_go()\n{\n    go();\n}"}
        for does, step, fixed in (("x = spot;", "", True), ("global.g = spot;", "", True), ("copy = spot;", "x = copy;", True),
                                  ("instance_create(spot, 0, obj_b);", "", True), ("draw_text(spot, 0, \"x\");", "", False)):
            for how in ("go();", "self.go();", "scr_go();", "var v = go();"):
                with self.subTest(does + " " + how):
                    t, _, unsafe = self.rules({
                        **call, "gml_Object_obj_a_Create_0": "spot = 0;\ngo = function()\n{\n    %s\n};" % does,
                        "gml_Object_obj_a_Draw_0": "spot = camerax();\n" + how, "gml_Object_obj_a_Step_0": step})
                    self.assertEqual("dro_cam_s()" in t["gml_Object_obj_a_Draw_0"], fixed)
                    self.assertEqual(dict(unsafe), {})
        # another object's method of the same name does not count
        t, _, unsafe = self.rules({
            "gml_Object_obj_a_Create_0": "spot = 0;\ngo = function()\n{\n    draw_text(spot, 0, \"x\");\n};",
            "gml_Object_obj_b_Create_0": "spot = 0;\ngo = function()\n{\n    x = spot;\n};",
            "gml_Object_obj_a_Draw_0": "spot = camerax();\ngo();", "gml_Object_obj_a_Step_0": "spot = 1;\nx = spot;"})
        self.assertEqual((t["gml_Object_obj_a_Draw_0"], dict(unsafe)), ("spot = camerax();\ngo();", {}))

    def test_an_increment_counts_like_an_assignment(self):
        for text, listed in (
                # the camera chooses the target
                ("global.slot[floor(camerax() / 40)]++;", True), ("--global.slot[floor(camerax())];", True),
                ("hits[floor(camerax())]++;", True), ("var i = floor(camerax());\nglobal.slot[i]--;", True),
                ("var t = instance_nearest(camerax(), 0, obj_b);\nt.hp--;", True),
                # the camera decides whether it runs, whatever its index looks like
                ("if (camerax() > 5)\n{\n    global.flag[200 + other_row]++;\n}", True),
                ("if (camerax() > 5)\n{\n    ++global.flag[200 + other_row];\n}", True),
                ("if (camerax() > 5)\n{\n    global.m[? \"k\"]++;\n}", True),
                ("if (camerax() > 5)\n{\n    obj_b.hp[other_row + 1]--;\n}", True),
                ("if (camerax() > 5)\n{\n    scr_inc(3);\n}", True),
                # neither does
                ("global.flag[200 + other_row]++;\ndraw_text(camerax(), 0, \"x\");", False),
                ("if (camerax() > 5)\n{\n    var i = 0;\n    i++;\n}", False),
                ("var i = floor(camerax());\ni++;\ndraw_text(i, 0, \"x\");", False),
                # a name after the dot is no index
                ("var row = floor(camerax());\nglobal.row++;\nobj_b.row = 1;", False),
                ("var row = floor(camerax());\nglobal.slot[row].hp = 1;", True),
                ("var row = instance_nearest(camerax(), 0, obj_b);\nrow.mate.hp = 1;", True)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({
                    "gml_GlobalScript_scr_inc": "function scr_inc(arg0)\n{\n    global.flag[200 + arg0]++;\n}",
                    "gml_Object_obj_a_Draw_0": text, "gml_Object_obj_a_Step_0": "x = hits[0];"})[2], listed)
        # a global of the same name as a drawn variable keeps its own value
        t, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "spot = camerax();",
                                   "gml_Object_obj_a_Step_0": "global.spot++;\nother_row = spot;"})
        self.assertEqual((t["gml_Object_obj_a_Draw_0"], dict(unsafe)), ("spot = camerax();", {}))

    def test_a_literal_over_several_lines_counts_in_a_camera_branch(self):
        start = "var s = \n{\n    k: 0\n};\nvar t = \n[\n    0\n];\n"
        for text, listed in (("if (camerax() > 3)\n{\n    s = \n    {\n        k: 1\n    };\n}\nx = s.k;", True),
                             ("if (camerax() > 3)\n{\n    t = \n    [\n        1\n    ];\n}\nx = t[0];", True),
                             ("s = \n{\n    k: camerax()\n};\ns = \n{\n    k: s.k\n};\nx = s.k;", True),
                             ("if (global.on)\n{\n    s = \n    {\n        k: 1\n    };\n}\nx = s.k + t[0];\n"
                              "draw_text(camerax(), 0, \"x\");", False)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({"gml_Object_obj_a_Draw_0": start + text})[2], listed)

    def test_a_write_to_what_a_call_gives_counts(self):
        # Chapter 5 has lines like scr_afterimage().image_alpha = 0.2;
        mark = {"gml_GlobalScript_scr_mark": "function scr_mark()\n{\n    if (camerax() > 0)\n    {\n        global.n = 1;\n    }\n"
                                             "    return obj_b;\n}"}
        for text, listed in (("instance_nearest(camerax(), 0, obj_b).hp = 0;", True),
                             ("instance_nearest(camerax(), 0, obj_b).hp++;", True),
                             ("--instance_nearest(camerax(), 0, obj_b).hp;", True),
                             ("instance_find(obj_b, 0).hp = camerax();", True),
                             ("instance_find(obj_b, 0).hp[2] += camerax();", True),
                             ("scr_all()[floor(camerax())] = 1;", True),
                             ("instance_find(obj_b, 0).pos = \n{\n    left: camerax()\n};", True),
                             ("if (camerax() > 3)\n{\n    instance_find(obj_b, 0).hp = 0;\n}", True),
                             ("scr_mark().hp = 0;", True),      # the script stores something itself
                             ("instance_find(obj_b, 0).hp = 0;\ndraw_text(camerax(), 0, \"x\");", False),
                             ("draw_text(camerax(), instance_find(obj_b, 0).hp, \"x\");", False)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({**mark, "gml_Object_obj_a_Draw_0": text})[2], listed)

    def test_names_that_begin_like_a_keyword_are_names(self):
        t, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "returnmode = camerax();",
                                   "gml_Object_obj_a_Step_0": "x = returnmode;"})
        self.assertIn("dro_cam_s()", t["gml_Object_obj_a_Draw_0"])
        _, _, unsafe = self.rules({
            "gml_Object_obj_a_Draw_0": "if (camerax() > 0)\n{\n    draw_text(0, 0, \"x\");\n}\nelsewhere = 1;",
            "gml_Object_obj_a_Step_0": "x = elsewhere;"})
        self.assertEqual(dict(unsafe), {})

    def test_a_loop_runs_its_condition_as_often_as_the_camera_says(self):
        count = {"gml_GlobalScript_scr_count": "function scr_count()\n{\n    global.n += 1;\n    return global.n;\n}"}
        body = "\n{\n    draw_text(0, 0, \"x\");\n}"
        for text, listed in (
                ("while (scr_count() < camerax())" + body, True),
                ("for (var i = 0; i < (camerax() + scr_count()); i++)" + body, True),
                ("for (var i = 0; i < camerax(); i += scr_count())" + body, True),
                ("do" + body + "\nuntil (scr_count() > camerax());", True),
                ("do\n{\n    if (camerax() > 5)\n    {\n        break;\n    }\n}\nuntil (scr_count() > 3);", True),
                # these run it once, whatever the camera says
                ("for (var i = scr_count(); i < camerax(); i++)" + body, False),
                ("repeat (scr_count() + camerax())" + body, False), ("if (scr_count() > camerax())" + body, False),
                ("do" + body + "\nuntil (scr_count() > 3);", False)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({**count, "gml_Object_obj_a_Draw_0": text})[2], listed)

    def test_a_struct_or_an_array_over_several_lines_can_hold_a_camera_value(self):
        view = {"gml_GlobalScript_scr_view": "function scr_view()\n{\n    return \n    {\n        left: camerax()\n    };\n}"}
        for draw, step, listed in (
                ("global.view = \n{\n    left: camerax(),\n    top: 0\n};", "", True),
                ("view = {\n    left: camerax()\n};", "x = view.left;", True),
                ("view = [\n    camerax()\n];", "x = view[0];", True),
                ("global.view = scr_view();", "", True),
                ("var rows = [];\nrows[0] = \n{\n    left: camerax()\n};\nglobal.view = rows;", "", True),
                ("view = {\n    left: camerax()\n};\ndraw_text(view.left, 0, \"x\");", "y = other_row;", False),
                ("global.view = \n{\n    left: 0\n};\ndraw_text(camerax(), 0, \"x\");", "", False)):
            with self.subTest(draw):
                t, _, unsafe = self.rules({**view, "gml_Object_obj_a_Draw_0": draw, "gml_Object_obj_a_Step_0": step})
                self.assertEqual("obj_a" in unsafe or "dro_cam_s()" in t["gml_Object_obj_a_Draw_0"], listed)
        # logic that builds the struct from what it held reads it
        t, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "view = camerax();",
                                   "gml_Object_obj_a_Step_0": "view = \n{\n    left: view\n};\nx = view.left;"})
        self.assertIn("dro_cam_s()", t["gml_Object_obj_a_Draw_0"])

    def test_a_call_inside_a_struct_or_an_array_over_several_lines_counts(self):
        for text, listed in (("var box = {\n    made: instance_create(camerax(), 0, obj_b)\n};", True),
                             ("var box = [\n    instance_create(camerax(), 0, obj_b)\n];", True),
                             ("var box = {\n    left: max(camerax(), 0)\n};\ndraw_text(box.left, 0, \"x\");", False)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({"gml_Object_obj_a_Draw_0": text})[2], listed)
        make = "var box = {\n%smade: instance_create(0, 0, obj_b)\n%s};"
        for draw in ("if (camerax() > 0)\n{\n    " + make % (" " * 8, " " * 4) + "\n}",
                     "if (camerax() > 0)\n{\n    scr_make();\n}"):
            with self.subTest(draw):
                self.assertIn("obj_a", self.rules({
                    "gml_GlobalScript_scr_make": "function scr_make()\n{\n    " + make % (" " * 8, " " * 4) + "\n}",
                    "gml_Object_obj_a_Draw_0": draw})[2])

    def test_the_later_rounds_of_a_loop_count(self):
        def loop(head, *lines, end=""):
            return head + "\n{\n" + "\n".join("    " + line for line in lines) + "\n}\n" + end
        rows, out = "for (var i = 0; i < 3; i++)", ("{", "    break;", "}")
        for text, listed in (
                # the value of one round is there in the next one
                ("var v = 0;\n" + loop(rows, "x = v;", "v = camerax();"), True),
                ("var v = 0;\n" + loop("while (v < 10)", "x += 1;", "v += camerax();"), True),
                (loop(rows, "var v = 0;", "x = v;", "v = camerax();"), False),
                ("var v = 0;\n" + loop(rows, "v = camerax();", "if (global.a)", "{", "    continue;", "}", "v = 0;",
                                       end="x = v;"), True),
                ("var v = 0;\n" + loop(rows, "x = v;", "v = camerax();", end="y = 1;"), True),
                ("var v = 0;\n" + loop("repeat (3)", "x = v;", "v = camerax();"), True),
                ("var v = 0;\n" + loop("with (obj_b)", "other.x = v;", "v = camerax();"), True),
                # the camera decides how many rounds there are
                (loop(rows, "x += 1;", "if (camerax() > i)", *out), True),
                (loop(rows, "x += 1;", "if (camerax() > i)", "{", "    exit;", "}"), True),
                (loop("do", "x += 1;", end="until (x > camerax());"), True),
                (loop(rows, "x += 1;", "for (var j = 0; j < 3; j++)", "{", "    if (camerax() > j)", "    {",
                      "        exit;", "    }", "}"), True),
                (loop(rows, "x += 1;", "sort = function()", "{", "    if (camerax() > 0)", "    {", "        exit;",
                      "    }", "};"), False),
                (loop(rows, "x += 1;", "if (camerax() > i)", "{", "    continue;", "}"), False),
                (loop(rows, "x += 1;", "if (camerax() > i)", "{", "    switch (i)", "    {", "        case 1:",
                      "            break;", "    }", "}"), False),
                (loop("do", "x += 1;", "draw_text(camerax(), 0, 0);", end="until (x > 5);"), False),
                # a loop that can end early may not reach the line that gives the variable a new value
                ("var v = camerax();\n" + loop("do", "if (global.a)", *out, "v = 0;", end="until (true);\nx = v;"), True)):
            with self.subTest(text):
                self.assertEqual("obj_a" in self.rules({"gml_Object_obj_a_Draw_0": text})[2], listed)

    def test_a_local_reassigned_in_a_branch_keeps_its_camera_value(self):
        _, _, unsafe = self.rules({"gml_Object_obj_par_Draw_76":
                                   "var cx = camerax();\nif (instance_exists(obj_cam))\n{\n    cx = obj_cam.x;\n}\nx = cx * 0.5;"})
        self.assertIn("obj_par", unsafe)

    def test_drawing_code_that_turns_a_drawn_value_into_state_counts(self):
        t, _, unsafe = self.rules({"gml_Object_obj_tr_Draw_0":
                                   "remx = camerax();\nif (timer == 26)\n{\n    obj_mainchara.x = remx;\n}"})
        self.assertIn("remx = dro_cam_o(dro_cam_s() ? (camerax()) : 0);", t["gml_Object_obj_tr_Draw_0"])

    def test_menu_number_zero_is_not_a_menu(self):
        _, _, unsafe = self.rules({"gml_Object_obj_m0_Draw_0":
                                   "if (global.menuno == 0)\n{\n    instance_create(camerax(), 0, obj_box);\n}"})
        self.assertIn("obj_m0", unsafe, "menuno is 0 after every room change while the party walks")

    def test_interact_value_set_while_drawing_is_not_a_menu(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_scare_Draw_0": "global.interact = 1;",
            "gml_Object_obj_i1_Draw_0": "if (global.interact == 1)\n{\n    instance_create(camerax(), 0, obj_box);\n}",
        })
        self.assertIn("obj_i1", unsafe)

    def test_method_called_while_drawing_that_reads_the_camera_counts(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_boulder_Step_0": "with (instance_create(x, y, obj_mk))\n{\n    draw_func = function()\n    {\n        if (y > (cameray() + 480))\n        {\n            instance_destroy();\n        }\n    };\n}",
            "gml_Object_obj_mk_Draw_0": "draw_func();",
        })
        self.assertIn("obj_mk", unsafe)

    def test_method_called_while_drawing_that_moves_the_camera_counts(self):
        # the restore in Post-Draw would undo the move on a machine with the own view on, and only there
        def rules(body):
            return self.rules({
                "gml_Object_obj_ctl_Create_0": "shake = function()\n{\n%s};" % body,
                "gml_Object_obj_mk_Draw_0": "shake();",
            })[2]
        for body in ("    camera_set_view_pos(view_camera[0], 0, 0);\n", "    __view_set(e__VW.XView, 0, 320);\n"):
            self.assertIn("obj_mk", rules(body), body)
        self.assertEqual(dict(rules("    image_index = 1;\n")), {}, "a method that leaves the camera alone")

    def test_a_method_made_inside_method_counts_too(self):
        # shake = method(id, function() {...}) makes a method just as shake = function() {...} does
        def rules(body):
            return self.rules({
                "gml_Object_obj_ctl_Create_0": "shake = method(id, function()\n{\n%s});" % body,
                "gml_Object_obj_mk_Draw_0": "shake();",
            })[2]
        self.assertIn("obj_mk", rules("    camera_set_view_pos(view_camera[0], 0, 0);\n"))
        self.assertIn("obj_mk", rules("    global.spot = camerax();\n"))
        self.assertEqual(dict(rules("    image_index = 1;\n")), {}, "a method that leaves the camera alone")

    def test_a_function_called_through_a_variable_counts(self):
        # a variable given a method (or a script) calls the same body, which the analysis does not follow
        shake = "shake = function()\n{\n    camera_set_view_pos(view_camera[0], 0, 0);\n};\n"
        scr = {"gml_GlobalScript_scr_cam": "function scr_cam()\n{\n    return camerax();\n}"}
        for how, create, draw in (
            ("a variable", shake + "f = shake;", "f();"),
            ("a variable of an instance", shake + "obj_mk.f = self.shake;", "f();"),
            ("a bound method", shake + "f = method(self, shake);", "f();"),
            ("a chain of variables", shake + "g = shake;\nf = g;", "f();"),
            ("a local variable", shake, "var f = shake;\nf();"),
            ("a script given to a variable", "f = scr_cam;", "f();"),
        ):
            _, _, unsafe = self.rules(dict(scr, gml_Object_obj_ctl_Create_0=create, gml_Object_obj_mk_Draw_0=draw))
            self.assertIn("obj_mk", unsafe, how)
        _, _, unsafe = self.rules({"gml_Object_obj_ctl_Create_0": "nod = function()\n{\n    image_index = 1;\n};\nf = nod;",
                                   "gml_Object_obj_mk_Draw_0": "f();"})
        self.assertEqual(dict(unsafe), {}, "a function that leaves the camera alone")

    def test_a_method_that_hands_the_camera_move_on_counts(self):
        inner = "inner = function()\n{\n    camera_set_view_pos(view_camera[0], 0, 0);\n};\n"
        mid = {"gml_GlobalScript_scr_mid": "function scr_mid()\n{\n    inner();\n}"}
        for how, create, draw in (
            ("to another method", inner + "outer = function()\n{\n    inner();\n};", "outer();"),
            ("through a script", inner + "outer = function()\n{\n    scr_mid();\n};", "outer();"),
            ("from a script that drawing code calls", inner + "outer = function()\n{\n    inner();\n};", "scr_draw();"),
        ):
            _, _, unsafe = self.rules(dict(mid, gml_Object_obj_ctl_Create_0=create, gml_Object_obj_mk_Draw_0=draw,
                                           gml_GlobalScript_scr_draw="function scr_draw()\n{\n    outer();\n}"))
            self.assertIn("obj_mk", unsafe, how)
        _, _, unsafe = self.rules({
            "gml_Object_obj_ctl_Create_0": "inner = function()\n{\n    image_index = 1;\n};\n"
                                           "outer = function()\n{\n    inner();\n};",
            "gml_Object_obj_mk_Draw_0": "outer();"})
        self.assertEqual(dict(unsafe), {}, "methods that leave the camera alone")

    def test_a_script_run_through_script_execute_is_read_like_a_call(self):
        scr = {"gml_GlobalScript_scr_left": "function scr_left()\n{\n    global.left = camerax();\n}"}
        for line in ("script_execute(scr_left);", "script_execute(scr_left, 1);"):
            _, _, unsafe = self.rules(dict(scr, gml_Object_obj_se_Draw_0=line))
            self.assertIn("obj_se", unsafe, line)

    def test_a_script_run_with_an_array_of_arguments_is_read_like_a_call(self):
        script = {"gml_GlobalScript_scr_edge": "function scr_edge()\n{\n    return camerax();\n}"}
        for text in ("x = script_execute_ext(scr_edge, [0]);", "x = method_call(scr_edge, [0]);"):
            with self.subTest(text):
                self.assertIn("obj_a", self.rules({**script, "gml_Object_obj_a_Draw_0": text})[2])

    def test_a_function_of_an_instance_run_through_script_execute_is_read_like_a_call(self):
        create = "f = function()\n{\n    x = camerax();\n};"
        for text in ("method_call(self.f, []);", "script_execute(self.f);", "script_execute(obj_ctl.f, 1);",
                     "script_execute_ext(other . f, [0]);", "method_call(obj_ctl.child.f, []);",
                     "method_call(inst[i].f, []);", "script_execute(global.list[n div 2][pick[0]].f, 1);"):
            with self.subTest(text):
                _, _, unsafe = self.rules({"gml_Object_obj_ctl_Create_0": create, "gml_Object_obj_a_Draw_0": text})
                self.assertIn("obj_a", unsafe)

    def test_a_script_execute_over_several_lines_keeps_the_line_numbers(self):
        # the patcher fixes lines by their numbers: one line fewer in the analysis's copy would wrap the line above
        t, _, unsafe = self.rules({
            "gml_GlobalScript_scr_nop": "function scr_nop(arg0)\n{\n    return arg0;\n}",
            "gml_Object_obj_se_Draw_0": "script_execute(scr_nop,\n    0);\nglobal.unrelated = 0;\n"
                                        "global.spot = camerax();",
            "gml_Object_obj_sf_Create_0": "f = function()\n{\n    image_index = 1;\n};",
            "gml_Object_obj_sf_Draw_0": "script_execute(self\n    .f,\n    0);\nglobal.unrelated = 0;\n"
                                        "global.spot = camerax();",
        })
        self.assertEqual(t["gml_Object_obj_se_Draw_0"], "script_execute(scr_nop,\n    0);\nglobal.unrelated = 0;\n"
                                                        "global.spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0);")
        self.assertEqual(t["gml_Object_obj_sf_Draw_0"], "script_execute(self\n    .f,\n    0);\nglobal.unrelated = 0;\n"
                                                        "global.spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0);")
        self.assertEqual(dict(unsafe), {})

    def test_a_user_event_whose_number_is_not_written_out_can_be_any(self):
        for call in ("event_user(n);", "event_user(state + 1);", "with (obj_sun)\n{\n    event_user(n);\n}"):
            owner = "obj_sun" if "with" in call else "obj_ev"
            _, _, unsafe = self.rules({"gml_Object_obj_ev_Draw_0": call,
                                       "gml_Object_%s_Other_12" % owner: "x = camerax() + 320;"})
            self.assertIn("obj_ev", unsafe, call)
            _, _, unsafe = self.rules({"gml_Object_obj_ev_Draw_0": call,
                                       "gml_Object_%s_Other_12" % owner: "image_index = 1;"})
            self.assertEqual(dict(unsafe), {}, call + " (an event that leaves the camera alone)")

    def test_an_event_run_through_event_perform_counts(self):
        for call, ev in (("event_perform(ev_step, ev_step_normal);", "Step_0"),
                         ("event_perform(ev_alarm, 0);", "Alarm_0"),
                         ("event_perform(ev_other, ev_user2);", "Other_12"),
                         ("event_perform(3, 2);", "Step_2"),
                         ("event_perform(ev_alarm, k);", "Alarm_3")):
            _, _, unsafe = self.rules({"gml_Object_obj_ep_Draw_0": call,
                                       "gml_Object_obj_ep_" + ev: "x = camerax() + 1;"})
            self.assertIn("obj_ep", unsafe, call)
        _, _, unsafe = self.rules({"gml_Object_obj_ep_Draw_0": "event_perform(kind, 0);"})
        self.assertIn("obj_ep", unsafe, "an event type it can't name")
        _, _, unsafe = self.rules({
            "gml_Object_obj_ep_Draw_0": "with (obj_b)\n{\n    event_perform(ev_draw, ev_draw_normal);\n}",
            "gml_Object_obj_b_Draw_0": "x = camerax();"})
        self.assertIn("obj_b", unsafe)
        self.assertNotIn("obj_ep", unsafe, "it is obj_b's own drawing code, and obj_b exists while it runs")

    def test_what_a_function_kept_in_a_variable_makes_destroys_or_runs_counts(self):
        spawn = {"gml_GlobalScript_scr_spawn": "function scr_spawn()\n{\n    instance_create(0, 0, obj_new);\n}",
                 "gml_Object_obj_new_Create_0": "x = camerax();"}
        poke = "poke = function()\n{\n    event_user(0);\n};"
        for how, texts in (
            ("a script given to a variable that creates", dict(spawn, gml_Object_obj_mk_Create_0="f = scr_spawn;",
                                                                gml_Object_obj_mk_Draw_0="f();")),
            ("a method that creates", dict(spawn, gml_Object_obj_mk_Draw_0="spawn();", gml_Object_obj_mk_Create_0=
                                           "spawn = function()\n{\n    instance_create(0, 0, obj_new);\n};")),
            ("a method that destroys its instance", {
                "gml_Object_obj_mk_Create_0": "pop = function()\n{\n    instance_destroy();\n};",
                "gml_Object_obj_mk_Draw_0": "pop();",
                "gml_Object_obj_mk_Destroy_0": "instance_create(camerax() + 320, 0, obj_respawn);"}),
            ("a method that runs a user event", {
                "gml_Object_obj_mk_Create_0": poke, "gml_Object_obj_mk_Draw_0": "poke();",
                "gml_Object_obj_mk_Other_10": "x = camerax() + 320;"}),
            ("another instance's method in a with-block", {
                "gml_Object_obj_sun_Create_0": poke, "gml_Object_obj_mk_Draw_0": "with (obj_sun)\n{\n    poke();\n}",
                "gml_Object_obj_sun_Other_10": "x = camerax() + 320;"}),
            ("another instance's method called through it", {
                "gml_Object_obj_sun_Create_0": poke, "gml_Object_obj_mk_Draw_0": "obj_sun.poke();",
                "gml_Object_obj_sun_Other_10": "x = camerax() + 320;"}),
            ("the method of an instance it can't name", {
                "gml_Object_obj_sun_Create_0": poke, "gml_Object_obj_mk_Draw_0": "other.poke();",
                "gml_Object_obj_sun_Other_10": "x = camerax() + 320;"}),
        ):
            _, _, unsafe = self.rules(texts)
            self.assertIn("obj_mk", unsafe, how)
        _, _, unsafe = self.rules({"gml_Object_obj_sun_Create_0": poke, "gml_Object_obj_mk_Draw_0": "obj_moon.poke();",
                                   "gml_Object_obj_sun_Other_10": "x = camerax() + 320;"})
        self.assertEqual(dict(unsafe), {}, "obj_moon has no poke of obj_sun's")

    def test_only_the_function_in_the_variable_that_the_call_reads_counts(self):
        # by name alone, every object's method of a common name would count for each object that calls its own
        def cleanup(prefix="", pad=""):
            body = ("%sclean_up = function()\n{\n    with (target)\n    {\n        instance_destroy();\n    }\n};"
                    % prefix)
            return "\n".join(pad + line for line in body.split("\n"))
        base = {"gml_Object_obj_b_Create_0": "clean_up = function()\n{\n    image_index = 1;\n};",
                "gml_Object_obj_b_Draw_0": "clean_up();"}
        _, _, unsafe = self.rules(dict(base, gml_Object_obj_a_Create_0=cleanup()))
        self.assertEqual(dict(unsafe), {}, "obj_a's own clean_up")
        _, _, unsafe = self.rules(dict(base, gml_Object_obj_a_Create_0=cleanup("obj_c.")))
        self.assertEqual(dict(unsafe), {}, "obj_c's clean_up")
        for how, texts in (
            ("set for obj_b in a with-block", {
                "gml_Object_obj_a_Create_0": "with (obj_b)\n{\n%s\n}" % cleanup(pad="    ")}),
            ("set through obj_b.", {"gml_Object_obj_a_Create_0": cleanup("obj_b.")}),
            ("set for an instance it can't name", {"gml_Object_obj_a_Create_0": cleanup("inst.")}),
            ("set by a script, for the instance that calls it", {
                "gml_GlobalScript_scr_setup": "function scr_setup()\n{\n%s\n}" % cleanup(pad="    ")}),
        ):
            _, _, unsafe = self.rules(dict(base, **texts))
            self.assertIn("obj_b", unsafe, how)

    def test_a_method_runs_for_the_instance_it_is_bound_to(self):
        # a method runs for the instance whose code made it, wherever it is called from: its instance_destroy()
        # destroys that one (method() binds it to another, a script too)
        reads = "instance_create(camerax() + 320, 0, obj_respawn);"
        pop = "pop = function()\n{\n    instance_destroy();\n};"
        kill = {"gml_GlobalScript_scr_kill": "function scr_kill()\n{\n    instance_destroy();\n}"}

        def made_inside(bind):
            return "pop = method(%s, function()\n{\n    instance_destroy();\n});" % bind
        for how, texts, listed in (
            ("a script that method() binds to an instance it can't name", {
                **kill, "gml_Object_obj_b_Create_0": "f = method(target, scr_kill);",
                "gml_Object_obj_b_Draw_0": "f();"}, True),
            ("a script that method() binds to obj_c", {
                **kill, "gml_Object_obj_b_Create_0": "f = method(obj_c, scr_kill);",
                "gml_Object_obj_c_Destroy_0": reads, "gml_Object_obj_b_Destroy_0": "image_index = 1;",
                "gml_Object_obj_b_Draw_0": "f();"}, True),
            ("the same, where only obj_b's Destroy event reads the camera", {
                **kill, "gml_Object_obj_b_Create_0": "f = method(obj_c, scr_kill);",
                "gml_Object_obj_b_Destroy_0": reads, "gml_Object_obj_c_Destroy_0": "image_index = 1;",
                "gml_Object_obj_b_Draw_0": "f();"}, False),
            ("a method made inside method(id, ...)", {
                "gml_Object_obj_b_Create_0": made_inside("id"), "gml_Object_obj_b_Destroy_0": reads,
                "gml_Object_obj_b_Draw_0": "pop();"}, True),
            ("a method made inside method(obj_c, ...)", {
                "gml_Object_obj_b_Create_0": made_inside("obj_c"), "gml_Object_obj_c_Destroy_0": reads,
                "gml_Object_obj_b_Destroy_0": "image_index = 1;", "gml_Object_obj_b_Draw_0": "pop();"}, True),
            ("the same, where only obj_b's Destroy event reads the camera", {
                "gml_Object_obj_b_Create_0": made_inside("obj_c"), "gml_Object_obj_b_Destroy_0": reads,
                "gml_Object_obj_c_Destroy_0": "image_index = 1;", "gml_Object_obj_b_Draw_0": "pop();"}, False),
            ("an instance it can't name, with its own method", {
                "gml_Object_obj_c_Create_0": pop, "gml_Object_obj_c_Destroy_0": reads,
                "gml_Object_obj_b_Draw_0": "with (target)\n{\n    pop();\n}"}, True),
            ("the same, with a Destroy event that leaves the camera alone", {
                "gml_Object_obj_c_Create_0": pop, "gml_Object_obj_c_Destroy_0": "image_index = 1;",
                "gml_Object_obj_b_Draw_0": "with (target)\n{\n    pop();\n}"}, False),
            ("a method that obj_a made for obj_b", {"gml_Object_obj_a_Create_0": "obj_b." + pop,
                                                    "gml_Object_obj_a_Destroy_0": reads,
                                                    "gml_Object_obj_b_Draw_0": "pop();"}, True),
            ("the same, where only obj_b's Destroy event reads the camera", {
                "gml_Object_obj_a_Create_0": "obj_b." + pop, "gml_Object_obj_b_Destroy_0": reads,
                "gml_Object_obj_b_Draw_0": "pop();"}, False),
            ("a method that a script makes for obj_b: bound to the script's caller", {
                "gml_GlobalScript_scr_arm": "function scr_arm()\n{\n    obj_b.pop = function()\n    {\n"
                                            "        instance_destroy();\n    };\n}",
                "gml_Object_obj_b_Draw_0": "pop();"}, True),
            ("another instance's method in a variable", {"gml_Object_obj_c_Create_0": pop,
                                                         "gml_Object_obj_c_Destroy_0": reads,
                                                         "gml_Object_obj_b_Create_0": "f = obj_c.pop;",
                                                         "gml_Object_obj_b_Draw_0": "f();"}, True),
            ("the same, bound to obj_b with method()", {"gml_Object_obj_c_Create_0": pop,
                                                        "gml_Object_obj_b_Destroy_0": reads,
                                                        "gml_Object_obj_b_Create_0": "f = method(self, obj_c.pop);",
                                                        "gml_Object_obj_b_Draw_0": "f();"}, True),
            ("given to a new instance, bound to it", {
                "gml_Object_obj_c_Create_0": pop + "\nvar p = instance_create(0, 0, obj_b);\n"
                                                   "p.f = method(p.id, pop);",
                "gml_Object_obj_c_Destroy_0": reads, "gml_Object_obj_b_Destroy_0": "image_index = 1;",
                "gml_Object_obj_b_Draw_0": "f();"}, False),
        ):
            _, _, unsafe = self.rules(texts)
            self.assertEqual("obj_b" in unsafe, listed, how)

    def test_a_parameter_is_not_a_variable_that_other_code_shares(self):
        # arg1 of scr_set holds what its caller passes (not followed, see DESIGN), not what scr_other puts in its own
        _, _, unsafe = self.rules({
            "gml_GlobalScript_scr_set": "function scr_set(arg0, arg1)\n{\n    f = arg1;\n}",
            "gml_GlobalScript_scr_other": "function scr_other(arg0, arg1)\n{\n    arg1 = scr_cam;\n    return arg1;\n}",
            "gml_GlobalScript_scr_cam": "function scr_cam()\n{\n    return camerax();\n}",
            "gml_Object_obj_mk_Draw_0": "f();",
        })
        self.assertEqual(dict(unsafe), {})

    def test_an_instance_variable_named_like_a_parameter_holds_a_function(self):
        # only a bare arg1 is the parameter of the function it is in: self.arg1 and obj_mk.arg1 are variables
        scr = {"gml_GlobalScript_scr_cam": "function scr_cam()\n{\n    return camerax();\n}"}
        for create in ({"gml_Object_obj_mk_Create_0": "self.arg1 = scr_cam;"},
                       {"gml_Object_obj_ctl_Create_0": "obj_mk.arg1 = scr_cam;"}):
            _, _, unsafe = self.rules(dict(scr, gml_Object_obj_mk_Draw_0="self.arg1();", **create))
            self.assertIn("obj_mk", unsafe, create)

    def test_a_call_through_a_variable_changes_state_like_the_function_in_it(self):
        # spawn = scr_spawn_at: spawn(camerax()) makes an instance where the camera is, as scr_spawn_at(camerax())
        # does; with a number written out it doesn't depend on the camera
        at = {"gml_GlobalScript_scr_spawn_at":
              "function scr_spawn_at(arg0)\n{\n    instance_create(arg0, 0, obj_box);\n}"}
        method = "spawn = function(arg0)\n{\n    instance_create(arg0, 0, obj_box);\n};"
        for how, create in (("a script in a variable", "spawn = scr_spawn_at;"), ("a method", method)):
            for draw, listed in (("spawn(camerax() + 320);", True),
                                 ("if (camerax() > 100)\n{\n    spawn(100);\n}", True),
                                 ("spawn(100);", False)):
                _, _, unsafe = self.rules(dict(at, gml_Object_obj_mk_Create_0=create, gml_Object_obj_mk_Draw_0=draw))
                self.assertEqual("obj_mk" in unsafe, listed, how + ": " + draw)

    def test_a_function_made_for_another_instance_sets_that_instance_s_variables(self):
        # the lines of a function run for the instance it is bound to: f = scr_kill in one that method() binds to
        # obj_b sets obj_b's f, in one bound to an instance the analysis can't name any instance's, and in one bound
        # to the instance that makes it (self) obj_a's own
        kill = {"gml_GlobalScript_scr_kill": "function scr_kill()\n{\n    instance_destroy();\n}",
                "gml_Object_obj_b_Destroy_0": "instance_create(camerax() + 320, 0, obj_respawn);",
                "gml_Object_obj_b_Draw_0": "f();"}
        for create, listed in (("arm = method(obj_b, function()\n{\n    f = scr_kill;\n});", True),
                               ("scr_later(method(obj_b, function()\n{\n    f = scr_kill;\n}));", True),
                               ("arm = method(target, function()\n{\n    f = scr_kill;\n});", True),
                               ("arm = method(self, function()\n{\n    f = scr_kill;\n});", False)):
            _, _, unsafe = self.rules(dict(kill, gml_Object_obj_a_Create_0=create))
            self.assertEqual("obj_b" in unsafe, listed, create)

    def test_a_comment_after_a_with_line_keeps_the_block_the_target_s(self):
        # f = scr_kill inside with (obj_b) // ... sets obj_b's f, so obj_b's f() destroys obj_b
        reads = "instance_create(camerax() + 320, 0, obj_respawn);"
        _, _, unsafe = self.rules({
            "gml_GlobalScript_scr_kill": "function scr_kill()\n{\n    instance_destroy();\n}",
            "gml_Object_obj_a_Create_0": "with (obj_b) // the box\n{\n    f = scr_kill;\n}",
            "gml_Object_obj_b_Draw_0": "f();", "gml_Object_obj_b_Destroy_0": reads})
        self.assertIn("obj_b", unsafe)
        _, _, unsafe = self.rules({
            "gml_Object_obj_layers_Draw_0": "with (obj_sun) // the sun layer\n{\n    event_user(0);\n}",
            "gml_Object_obj_sun_Other_10": "x = camerax() + 320;"})
        self.assertIn("obj_layers", unsafe)

    def test_a_call_through_an_instance_reads_its_variable_not_the_script(self):
        # self.scr_tick() calls the function in the instance's variable scr_tick, also where a script has that name;
        # a bare scr_tick() calls the script
        tick = {"gml_GlobalScript_scr_tick": "function scr_tick()\n{\n    image_index = 1;\n}"}
        for how, texts in (
            ("a method that moves the camera", {
                "gml_Object_obj_mk_Create_0":
                    "self.scr_tick = function()\n{\n    camera_set_view_pos(view_camera[0], 0, 0);\n};"}),
            ("a method that destroys its instance", {
                "gml_Object_obj_mk_Create_0": "self.scr_tick = function()\n{\n    instance_destroy();\n};",
                "gml_Object_obj_mk_Destroy_0": "instance_create(camerax() + 320, 0, obj_respawn);"}),
        ):
            for draw, listed in (("self.scr_tick();", True), ("scr_tick();", False)):
                _, _, unsafe = self.rules(dict(tick, gml_Object_obj_mk_Draw_0=draw, **texts))
                self.assertEqual("obj_mk" in unsafe, listed, how + ": " + draw)

    def test_a_local_variable_is_the_function_s_inside_a_with_block_too(self):
        # var f = ...; with (obj_b) f(); calls the local f, not obj_b's variable f: a script runs for its caller
        # (obj_b there), a function bound to obj_a (method(self, ...), or made by obj_a's line) for obj_a
        kill = {"gml_GlobalScript_scr_kill": "function scr_kill()\n{\n    instance_destroy();\n}"}
        reads = "instance_create(camerax() + 320, 0, obj_respawn);"
        for value, destroyed in (("scr_kill", "obj_b"), ("method(self, scr_kill)", "obj_a"),
                                 ("function()\n{\n    instance_destroy();\n}", "obj_a")):
            for where in ("obj_a", "obj_b"):
                _, _, unsafe = self.rules(dict(kill, **{
                    "gml_Object_obj_a_Draw_0": "var f = %s;\nwith (obj_b)\n{\n    f();\n}" % value,
                    "gml_Object_%s_Destroy_0" % where: reads}))
                self.assertEqual("obj_a" in unsafe, where == destroyed, "%s, Destroy of %s" % (value, where))

    def test_a_call_whose_arguments_go_on_over_lines_is_read_whole(self):
        reads = "x = camerax() + 320;"
        _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "instance_destroy(\n    obj_b);",
                                   "gml_Object_obj_b_Destroy_0": reads})
        self.assertIn("obj_a", unsafe, "it destroys obj_b, not its own instance")
        _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "event_user(\n    1);",
                                   "gml_Object_obj_a_Other_10": reads, "gml_Object_obj_a_Other_11": "image_index = 1;"})
        self.assertEqual(dict(unsafe), {}, "it runs user event 1, not any of them")
        _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "event_user(1\n    + 1);",
                                   "gml_Object_obj_a_Other_11": "image_index = 1;", "gml_Object_obj_a_Other_12": reads})
        self.assertIn("obj_a", unsafe, "1 + 1 is no number written out, so it can be any user event")

    def test_a_run_of_obj_time_s_pre_or_post_draw_lists_the_drawing_object(self):
        # the patcher's calls there move the view to the own camera or back: in the middle of drawing, or after the
        # restore in Post-Draw, so that it stays on the own camera into the next step
        for call in ("event_perform(ev_draw, ev_draw_post);", "event_perform(ev_draw, ev_draw_pre);",
                     "event_perform(8, 76);", "event_perform(ev_draw,\n        ev_draw_pre);",
                     "event_perform(ev_draw, k);"):
            _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": "with (obj_time)\n{\n    %s\n}" % call})
            self.assertIn("obj_a", unsafe, call)
        _, _, unsafe = self.rules({
            "gml_Object_obj_a_Draw_0": "with (obj_tick)\n{\n    event_perform(ev_draw, ev_draw_pre);\n}"},
            {"obj_tick": "obj_time"})
        self.assertIn("obj_a", unsafe, "a child of obj_time runs the Pre-Draw it inherits")
        _, _, unsafe = self.rules({
            "gml_Object_obj_a_Draw_0": "with (obj_time)\n{\n    event_perform(ev_draw, ev_draw_normal);\n}"})
        self.assertEqual(dict(unsafe), {}, "obj_time's own drawing code, which is read for obj_time anyway")

    def test_a_function_declared_by_name_in_an_event_is_the_instance_s(self):
        # function name() {...} in an object's event: the instance keeps it in its variable, bound to no instance,
        # so it runs for its caller
        reads = "instance_create(camerax() + 320, 0, obj_respawn);"

        def rules(create, **more):
            return self.rules(dict({"gml_Object_obj_mk_Create_0": create, "gml_Object_obj_mk_Draw_0": "shake();"},
                                   **more))[2]
        self.assertIn("obj_mk", rules("function shake()\n{\n    camera_set_view_pos(view_camera[0], 0, 0);\n}"))
        self.assertEqual(dict(rules("function shake()\n{\n    image_index = 1;\n}")), {},
                         "a function that leaves the camera alone")
        self.assertIn("obj_mk", rules("function shake()\n{\n    instance_destroy();\n}",
                                      gml_Object_obj_mk_Destroy_0=reads))
        for where, listed in (("obj_c", True), ("obj_mk", False)):
            _, _, unsafe = self.rules({
                "gml_Object_obj_mk_Create_0": "function pop()\n{\n    instance_destroy();\n}\nobj_c.f = pop;",
                "gml_Object_obj_c_Draw_0": "f();", "gml_Object_%s_Destroy_0" % where: reads})
            self.assertEqual("obj_c" in unsafe, listed, "given to obj_c, it destroys obj_c: Destroy of " + where)

    def test_a_parameter_list_over_several_lines_keeps_the_function_whole(self):
        # a default value can go on over lines (a struct): the function is still read, and its body to the end
        sig = "(arg0 = \n{\n    x: 0\n})"
        move = "{\n    camera_set_view_pos(view_camera[0], arg0.x, 0);\n}"
        _, _, unsafe = self.rules({"gml_GlobalScript_scr_pan": "function scr_pan%s\n%s" % (sig, move),
                                   "gml_Object_obj_mk_Draw_0": "scr_pan();"})
        self.assertIn("obj_mk", unsafe, "a script")
        _, _, unsafe = self.rules({"gml_Object_obj_ctl_Create_0": "pan = function%s\n%s;" % (sig, move),
                                   "gml_Object_obj_mk_Draw_0": "pan();"})
        self.assertIn("obj_mk", unsafe, "a method")

    def test_a_function_given_from_an_instance_s_variable_is_that_variable_s(self):
        # f = self.scr_tick gives f the function in the instance's variable scr_tick, also where a script has that
        # name; a bare f = scr_tick gives it the script
        texts = {"gml_GlobalScript_scr_tick": "function scr_tick()\n{\n    image_index = 1;\n}",
                 "gml_Object_obj_mk_Draw_0": "f();", "gml_Object_obj_mk_Other_10": "x = camerax() + 320;"}
        tick = "scr_tick = function()\n{\n    event_user(0);\n};\n"
        for alias, listed in (("f = self.scr_tick;", True), ("f = obj_mk.scr_tick;", True), ("f = scr_tick;", False)):
            _, _, unsafe = self.rules(dict(texts, gml_Object_obj_mk_Create_0=tick + alias))
            self.assertEqual("obj_mk" in unsafe, listed, alias)

    def test_a_default_value_on_the_function_s_first_line_is_read(self):
        # a call that leaves arg0 out runs its default, camerax(), at the start of the function, so the instance is
        # made where the camera is; a number written out as the default doesn't depend on it
        make = "\n{\n    instance_create(arg0, arg1, obj_box);\n}"
        for sig, listed in (("arg0 = camerax(), arg1 = 0", True), ("arg0 = camerax(),\n    arg1 = 0", True),
                            ("arg0 = 100, arg1 = 0", False)):
            _, _, unsafe = self.rules({"gml_GlobalScript_scr_drop": "function scr_drop(%s)%s" % (sig, make),
                                       "gml_Object_obj_mk_Draw_0": "scr_drop();"})
            self.assertEqual("obj_mk" in unsafe, listed, "a script: " + sig)
            _, _, unsafe = self.rules({"gml_Object_obj_mk_Create_0": "drop = function(%s)%s;" % (sig, make),
                                       "gml_Object_obj_mk_Draw_0": "drop();"})
            self.assertEqual("obj_mk" in unsafe, listed, "a method: " + sig)

    def test_a_call_whose_camera_argument_is_on_a_later_line_counts(self):
        # the arguments of a call that goes on over lines are read whole, where the call starts: spawn( with the
        # camera on the next line makes the instance where the camera is, and so on
        texts = {"gml_GlobalScript_scr_spawn_at":
                 "function scr_spawn_at(arg0)\n{\n    instance_create(arg0, 0, obj_box);\n}",
                 "gml_Object_obj_mk_Create_0": "spawn = scr_spawn_at;"}
        for draw, listed in (("spawn(\n    camerax() + 320);", True),
                             ("ds_list_add(global.marks,\n{\n    at: camerax()\n});", True),
                             ("global.mark = scr_mark(\n    camerax());", True),
                             ("spawn(\n    100);", False)):
            _, _, unsafe = self.rules(dict(texts, gml_Object_obj_mk_Draw_0=draw))
            self.assertEqual("obj_mk" in unsafe, listed, draw)

    def test_a_copy_runs_the_create_event_of_its_instance_s_object(self):
        # instance_copy(true) makes an instance of the object of the instance that runs it, and runs that object's
        # Create event; instance_copy(false) doesn't run it
        reads = "x = camerax() + 320;"
        for draw, create_of, listed in (("instance_copy(true);", "obj_a", True),
                                        ("with (obj_b)\n{\n    instance_copy(true);\n}", "obj_b", True),
                                        ("with (obj_b)\n{\n    instance_copy(true);\n}", "obj_a", False),
                                        ("instance_copy(false);", "obj_a", False),
                                        ("with (target)\n{\n    instance_copy(true);\n}", "obj_c", True)):
            _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": draw, "gml_Object_%s_Create_0" % create_of: reads})
            self.assertEqual("obj_a" in unsafe, listed, "%s, Create of %s" % (draw, create_of))

    def test_a_call_through_an_instance_changes_state_like_the_function_in_its_variable(self):
        # self.spawn(...) runs what the instance's variable spawn holds (scr_spawn_at), also where a script named
        # spawn changes nothing; a bare spawn(...) calls that script
        texts = {"gml_GlobalScript_scr_spawn_at":
                 "function scr_spawn_at(arg0)\n{\n    instance_create(arg0, 0, obj_box);\n}",
                 "gml_GlobalScript_spawn": "function spawn(arg0)\n{\n    return arg0 + 1;\n}",
                 "gml_Object_obj_mk_Create_0": "self.spawn = scr_spawn_at;"}
        for draw, listed in (("self.spawn(camerax() + 320);", True), ("obj_mk.spawn(camerax() + 320);", True),
                             ("self.spawn(100);", False), ("spawn(camerax() + 320);", False)):
            _, _, unsafe = self.rules(dict(texts, gml_Object_obj_mk_Draw_0=draw))
            self.assertEqual("obj_mk" in unsafe, listed, draw)

    def test_drawing_code_that_activates_a_listed_object_is_listed(self):
        # dro_cam_unsafe() is checked in Pre-Draw, where a deactivated instance doesn't count: one that drawing code
        # activates afterwards would draw with the own view on
        zoom = {"gml_Object_obj_zoom_Draw_0": "view_camera[0] = cam_zoom;",
                "gml_GlobalScript_scr_wake": "function scr_wake()\n{\n    instance_activate_object(obj_zoom);\n}"}
        for draw, listed in (("instance_activate_object(obj_zoom);", True),
                             ("instance_activate_object(obj_lens);", True), ("instance_activate_all();", True),
                             ("instance_activate_region(0, 0, 640, 480, true);", True), ("scr_wake();", True),
                             ("instance_activate_layer(\"Instances\");", True),
                             ("instance_activate_object(obj_lamp);", False)):
            _, _, unsafe = self.rules(dict(zoom, gml_Object_obj_a_Draw_0=draw), {"obj_zoom": "obj_lens"})
            self.assertEqual("obj_a" in unsafe, listed, draw)

    def test_changing_an_instance_runs_its_destroy_and_clean_up_events(self):
        # instance_change(obj, true) runs the Destroy and Clean Up events of the instance that changes, before it
        # becomes an instance of obj; instance_change(obj, false) runs neither
        reads = "instance_create(camerax() + 320, 0, obj_respawn);"
        own, other = "instance_change(obj_b, true);", "with (obj_c)\n{\n    instance_change(obj_b, true);\n}"
        for draw, event, listed in ((own, "obj_a_Destroy_0", True), (own, "obj_a_CleanUp_0", True),
                                    (other, "obj_c_Destroy_0", True), (other, "obj_a_Destroy_0", False),
                                    ("instance_change(obj_b, false);", "obj_a_Destroy_0", False),
                                    ("instance_change(obj_b, false);", "obj_a_CleanUp_0", False)):
            _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": draw, "gml_Object_" + event: reads})
            self.assertEqual("obj_a" in unsafe, listed, "%s, %s" % (draw, event))

    def test_a_call_s_camera_argument_counts_also_where_the_callee_stores_something(self):
        # scr_spawn_at keeps a value for itself (marker, which only drawing code reads) and makes an instance where
        # its caller says: scr_spawn_at(camerax()) makes it where the camera is, scr_spawn_at(100) doesn't
        texts = {"gml_GlobalScript_scr_spawn_at":
                 "function scr_spawn_at(arg0)\n{\n    marker = cameray();\n    instance_create(arg0, 0, obj_box);\n}"}
        for draw, listed in (("scr_spawn_at(camerax() + 320);", True), ("scr_spawn_at(100);", False)):
            _, _, unsafe = self.rules(dict(texts, gml_Object_obj_mk_Draw_0=draw))
            self.assertEqual("obj_mk" in unsafe, listed, draw)

    def test_script_summaries_are_read_until_nothing_is_added(self):
        # each pass carries what a script stores one caller further: a chain of 60 scripts takes 60 passes, more
        # than the old limit of 50
        texts = {"gml_GlobalScript_scr_step_%02d" % k:
                 "function scr_step_%02d()\n{\n    scr_step_%02d();\n}" % (k, k + 1) for k in range(59)}
        texts["gml_GlobalScript_scr_step_59"] = "function scr_step_59()\n{\n    x = camerax();\n}"
        _, _, unsafe = self.rules(dict(texts, gml_Object_obj_far_Draw_0="scr_step_00();"))
        self.assertIn("obj_far", unsafe)

    def test_a_chain_of_scripts_that_pass_the_object_on_is_followed_to_its_end(self):
        # each pass finds one more script that hands its caller's object on to the next: 60 of them take 60 passes
        texts = {"gml_GlobalScript_scr_make_%02d" % k:
                 "function scr_make_%02d(arg0)\n{\n    scr_make_%02d(arg0);\n}" % (k, k + 1) for k in range(59)}
        texts["gml_GlobalScript_scr_make_59"] = "function scr_make_59(arg0)\n{\n    instance_create(0, 0, arg0);\n}"
        texts["gml_Object_obj_spawn_Create_0"] = "x = camerax();"
        _, _, unsafe = self.rules(dict(texts, gml_Object_obj_far_Draw_0="scr_make_00(obj_spawn);"))
        self.assertIn("obj_far", unsafe)

    def test_a_menu_value_set_in_a_default_value_is_no_guarantee(self):
        # a call that leaves the parameter out runs its default value, which names the global in a string, also
        # after a // comment in a parameter list over several lines
        body = {"gml_Object_obj_mn_Draw_0":
                "if (global.menuno == 1)\n{\n    instance_create(camerax(), 0, obj_box);\n}",
                "gml_Object_obj_open_Draw_0": "scr_open();"}
        for sig, listed in (('function scr_open(arg0 = variable_global_set("menuno", 1))', True),
                            ('function scr_open(arg0 = 0, // the slot\n    arg1 = variable_global_set("menuno", 1))',
                             True),
                            ('function scr_open(arg0 = variable_global_set("menuno", 0))', False),
                            ('function scr_open(arg0 = variable_global_set("lastroom", 1))', False)):
            _, _, unsafe = self.rules(dict(body, gml_GlobalScript_scr_open=sig + "\n{\n    return arg0;\n}"))
            self.assertEqual("obj_mn" in unsafe, listed, sig)

    def test_a_with_header_over_several_lines_names_its_block_s_instance(self):
        # with ( with the instance on the next line, and ) on the one after: the block runs for that instance, not
        # for the one that runs the with
        for head in ("with (\n    obj_target\n)", "with (obj_target\n)", "with (\n    obj_target)"):
            for reads, listed in (("obj_target", True), ("obj_a", False)):
                _, _, unsafe = self.rules({"gml_Object_obj_a_Draw_0": head + "\n{\n    event_user(0);\n}",
                                           "gml_Object_%s_Other_10" % reads: "x = camerax();"})
                self.assertEqual("obj_a" in unsafe, listed, "%s, Other_10 of %s" % (head, reads))

    def test_drawing_code_that_gives_the_view_another_camera_counts(self):
        # the restore in Post-Draw writes only to the camera that the view still shows: one switched away from while
        # the own view is on would keep the own position, and the game could switch back to it
        for line in ("view_camera[0] = cam_zoom;", "view_set_camera(0, cam_zoom);",
                     "__view_set(e__VW.Camera, 0, cam_zoom);", "camera_destroy(cam_zoom);"):
            _, _, unsafe = self.rules({"gml_Object_obj_zoom_Draw_0": line})
            self.assertIn("obj_zoom", unsafe, line)
        for line in ("var c = view_camera[0];\ndraw_text(0, 0, c);",
                     "if (view_camera[0] == cam_zoom)\n{\n    draw_self();\n}"):
            _, _, unsafe = self.rules({"gml_Object_obj_zoom_Draw_0": line})
            self.assertEqual(dict(unsafe), {}, line)

    def test_drawing_code_that_stops_obj_time_counts(self):
        # obj_time's Post-Draw puts the shared camera back, and its Begin Step does where that didn't run: neither runs
        # while obj_time is deactivated, nor once it is destroyed or turned into another object (obj_ctrl is its parent)
        more = {"gml_GlobalScript_scr_freeze": "function scr_freeze()\n{\n    instance_deactivate_all(true);\n}",
                "gml_Object_obj_pause_Create_0": "instance_deactivate_all(true);"}
        for draw, listed in (("instance_deactivate_all(true);", True), ("instance_deactivate_object(obj_time);", True),
                             ("instance_deactivate_object(obj_ctrl);", True),
                             ("instance_deactivate_object(target);", True),
                             ("instance_deactivate_region(0, 0, 640, 480, false, true);", True),
                             ("instance_deactivate_layer(\"Instances\");", True), ("scr_freeze();", True),
                             ("instance_create(0, 0, obj_pause);", True),
                             ("with (obj_time)\n{\n    instance_deactivate_object(self);\n}", True),
                             ("instance_destroy(obj_time);", True),
                             ("with (obj_time)\n{\n    instance_change(obj_lamp, false);\n}", True),
                             ("instance_deactivate_object(obj_lamp);", False),
                             ("instance_deactivate_object(self);", False), ("instance_destroy(obj_lamp);", False),
                             ("with (obj_time)\n{\n    instance_deactivate_all(true);\n}", False)):
            _, _, unsafe = self.rules(dict(more, gml_Object_obj_a_Draw_0=draw), {"obj_time": "obj_ctrl"})
            self.assertEqual("obj_a" in unsafe, listed, draw)

    def test_obj_time_s_own_call_that_keeps_it_running_is_no_hit(self):
        # instance_deactivate_all(true) keeps the instance that runs it, so obj_time's own leaves obj_time running
        for draw, listed in (("instance_deactivate_all(true);", False), ("instance_deactivate_all(false);", True),
                             ("instance_deactivate_object(self);", True)):
            _, _, unsafe = self.rules({"gml_Object_obj_time_Draw_76": draw})
            self.assertEqual("obj_time" in unsafe, listed, draw)

    def test_an_obj_name_that_the_code_binds_as_a_variable_names_no_object(self):
        # a name with obj_ in front that the game's code binds itself (a local alias, an instance variable that other
        # code or a set by its name gives a value, a parameter, a struct's member) holds what was put into it, not
        # that object: what drawing code does through it counts as for an instance the analysis can't name
        more = {"gml_Object_obj_zoom_Draw_0": "view_camera[0] = cam_zoom;",
                "gml_Object_obj_sun_Other_10": "x = camerax() + 320;",
                "gml_Object_obj_spawn_Create_0": "x = camerax();",
                "gml_Object_obj_b_Create_0": "other.obj_held = obj_spawn;\ndata = {obj_member: 0};\n"
                                             "variable_instance_set(id, \"obj_named\", 0);",
                "gml_GlobalScript_scr_wake":
                "function scr_wake(obj_which)\n{\n    instance_activate_object(obj_which);\n}"}
        for draw, listed in (("var obj_t = obj_zoom;\ninstance_activate_object(obj_t);", True),
                             ("instance_activate_object(obj_held);", True),
                             ("instance_activate_object(obj_named);", True),
                             ("instance_activate_object(obj_member);", True), ("scr_wake(obj_lamp);", True),
                             ("var obj_t = obj_time;\ninstance_deactivate_object(obj_t);", True),
                             ("var obj_t = obj_time;\ninstance_destroy(obj_t);", True),
                             ("var obj_t = obj_sun;\nwith (obj_t)\n{\n    event_user(0);\n}", True),
                             ("var obj_t = obj_spawn;\ninstance_create(0, 0, obj_t);", True),
                             ("instance_activate_object(obj_lamp);", False),
                             ("instance_deactivate_object(obj_lamp);", False),
                             ("instance_destroy(obj_lamp);", False), ("instance_create(0, 0, obj_lamp);", False),
                             ("with (obj_lamp)\n{\n    event_user(0);\n}", False)):
            _, _, unsafe = self.rules(dict(more, gml_Object_obj_a_Draw_0=draw))
            self.assertEqual("obj_a" in unsafe, listed, draw)

    def test_a_view_camera_index_with_brackets_of_its_own_counts(self):
        # the index of view_camera[...] can hold brackets of its own (an element of an array): giving the view
        # another camera that way counts all the same, and reading it still doesn't
        for line, listed in (("view_camera[views[0]] = cam_zoom;", True),
                             ("view_camera[views[k[0]]] = cam_zoom;", True),
                             ("view_camera [views[0]] = cam_zoom;", True),
                             ("var c = view_camera[views[0]];\ndraw_text(0, 0, c);", False),
                             ("if (view_camera[views[0]] == cam_zoom)\n{\n    draw_self();\n}", False)):
            _, _, unsafe = self.rules({"gml_Object_obj_zoom_Draw_0": line})
            self.assertEqual("obj_zoom" in unsafe, listed, line)

    def test_a_set_by_name_binds_the_name_whatever_the_receiver_holds(self):
        # the receiver of variable_instance_set() and the like can hold calls, commas and strings of its own, and the
        # call can go on over lines: the name after it binds all the same, as does struct[$ "name"] with an operator,
        # ++ or --. A name that is not the setter's name argument (a value, a getter's, one in a string or a comment)
        # binds nothing.
        for text, bound in (('variable_instance_set(instance_find(obj_owner, 0), "obj_target", victim);', True),
                            ('variable_struct_set(grid[0, 1], "obj_target", 0);', True),
                            ('struct_set(get_struct("a,b)"), "obj_target", 0);', True),
                            (('variable_instance_set(\n    instance_find(obj_owner, 0),\n'
                              '    "obj_target",\n    0\n);'), True),
                            ('variable_instance_set(id, @"obj_target", 0);', True),
                            ('variable_global_set("obj_target", 0);', True), ('data[$ "obj_target"] = 0;', True),
                            ('data[$ "obj_target"] ??= 0;', True), ('data[$ "obj_target"]++;', True),
                            ('variable_instance_get(instance_find(obj_owner, 0), "obj_target");', False),
                            ('variable_instance_set(instance_find(obj_owner, 0), name, "obj_target");', False),
                            ("show_debug_message(@'variable_instance_set(id, \"obj_target\", 0)');", False),
                            ('// variable_instance_set(id, "obj_target", 0)', False),
                            ('if (data[$ "obj_target"] == 0)\n{\n    x = 1;\n}', False)):
            self.assertEqual("obj_target" in dp.camera_scan.bound_names({"gml_Object_obj_b_Create_0": text}), bound,
                             text)
        # so drawing code that destroys the instance stored that way destroys one the analysis can't name
        _, _, unsafe = self.rules({
            "gml_Object_obj_b_Create_0": 'variable_instance_set(instance_find(obj_owner, 0), "obj_target", victim);',
            "gml_Object_obj_a_Draw_0": "instance_destroy(obj_target);"})
        self.assertIn("obj_a", unsafe)

    def test_a_set_by_name_written_inside_a_string_binds_nothing(self):
        # text inside a string is no code: an accessor write or a setter call written there binds no name, so drawing
        # code that names an object of that name still means the object
        for text, bound in (("show_debug_message('data[$ \"obj_target\"]++;');", False),
                            ("show_debug_message(@'data[$ \"obj_target\"] = 0;');", False),
                            ("show_debug_message('variable_instance_set(id, \"obj_target\", 0)');", False),
                            ('log = "a";\ndata[$ "obj_target"] = 0;', True)):
            self.assertEqual("obj_target" in dp.camera_scan.bound_names({"gml_Object_obj_b_Create_0": text}), bound,
                             text)
        _, _, unsafe = self.rules({"gml_Object_obj_b_Create_0": "show_debug_message('data[$ \"obj_target\"]++;');",
                                   "gml_Object_obj_a_Draw_0": "instance_destroy(obj_target);"})
        self.assertNotIn("obj_a", unsafe)

    def test_user_event_run_through_a_with_block_is_the_target_s(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_layers_Draw_0": "with (obj_sun)\n{\n    event_user(0);\n}",
            "gml_Object_obj_sun_Other_10": "x = camerax() + 320;",
        })
        self.assertIn("obj_layers", unsafe)

    def test_effect_decided_by_a_camera_condition_in_the_same_expression_counts(self):
        _, _, unsafe = self.rules({"gml_Object_obj_g_Draw_0": "wob = (camerax() > 100) ? random(10) : 0;"})
        self.assertIn("obj_g", unsafe)

    def test_a_value_derived_while_drawing_that_logic_reads_counts(self):
        t, _, unsafe = self.rules({
            "gml_Object_obj_d_Draw_0": "camx = camerax();\nhalf = camx / 2;",
            "gml_Object_obj_d_Step_0": "camx = 0;\nif (half > 100)\n{\n    x += 1;\n}",
        })
        self.assertTrue("dro_cam_s()" in t["gml_Object_obj_d_Draw_0"] or "obj_d" in unsafe)

    def test_a_collision_event_is_logic(self):
        t, _, _ = self.rules({
            "gml_Object_obj_c_Draw_0": "spot = camerax();",
            "gml_Object_obj_c_Collision_obj_wall": "x = spot;",
        })
        self.assertIn("dro_cam_s()", t["gml_Object_obj_c_Draw_0"])

    def test_a_script_that_answers_under_a_camera_condition_is_a_camera_read(self):
        _, _, unsafe = self.rules({
            "gml_GlobalScript_scr_on": "function scr_on()\n{\n    if (x < camerax())\n    {\n        return false;\n    }\n    return true;\n}",
            "gml_Object_obj_e_Draw_0": "if (!scr_on())\n{\n    instance_destroy();\n}",
        })
        self.assertIn("obj_e", unsafe)

    def test_a_with_block_over_a_camera_expression_is_a_camera_condition(self):
        _, _, unsafe = self.rules({"gml_Object_obj_wc_Draw_0":
                                   "with (collision_point(camerax(), 0, obj_box, false, true))\n{\n    instance_destroy();\n}"})
        self.assertIn("obj_wc", unsafe)

    def test_user_event_of_an_unknown_instance_while_drawing_counts(self):
        _, _, unsafe = self.rules({"gml_Object_obj_u_Draw_0": "with (target)\n{\n    event_user(10);\n}"})
        self.assertIn("obj_u", unsafe)

    def test_creation_inside_a_script_called_while_drawing_counts(self):
        t, _, unsafe = self.rules({
            "gml_GlobalScript_scr_spawn": "function scr_spawn()\n{\n    instance_create(0, 0, obj_fx);\n}",
            "gml_Object_obj_s_Draw_0": "scr_spawn();",
            "gml_Object_obj_fx_Create_0": "x = camerax();",
        })
        self.assertIn("obj_s", unsafe)

    def test_drawing_code_that_creates_a_listed_object_is_listed(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_legend_Draw_0": "w = instance_create(10, 185, obj_hud);",
            "gml_Object_obj_hud_Draw_0": "x = camerax() + 20;",
        })
        self.assertIn("obj_hud", unsafe)
        self.assertIn("obj_legend", unsafe, "obj_hud would appear after the Pre-Draw check")

    def test_destroy_event_run_by_drawing_code_counts(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_sw_Draw_0": "if (hp <= 0)\n{\n    instance_destroy();\n}",
            "gml_Object_obj_sw_Destroy_0": "instance_create(camerax() + 320, 0, obj_respawn);",
        })
        self.assertIn("obj_sw", unsafe)

    def test_struct_from_a_helper_built_over_several_lines_counts(self):
        _, _, unsafe = self.rules({
            "gml_GlobalScript_scr_cam": "function scr_cam()\n{\n    var c = \n    {\n        x: camera_get_view_x(view_camera[0]),\n        y: 0\n    };\n    return c;\n}",
            "gml_Object_obj_st_Draw_0": "var cam = scr_cam();\nhp = cam.x;\nx = hp;",
        })
        self.assertIn("obj_st", unsafe)

    def test_helper_returning_a_flag_set_under_a_camera_condition_counts(self):
        _, _, unsafe = self.rules({
            "gml_GlobalScript_scr_off": "function scr_off(arg0)\n{\n    _off = 0;\n    if (x > (camerax() + arg0))\n    {\n        _off = 1;\n    }\n    return _off;\n}",
            "gml_Object_obj_of_Draw_0": "if (scr_off(40))\n{\n    instance_destroy();\n}",
        })
        self.assertIn("obj_of", unsafe)

    def test_an_alarm_set_from_the_camera_counts(self):
        _, _, unsafe = self.rules({"gml_Object_obj_al_Draw_0": "if (x < camerax())\n{\n    alarm[0] = 10;\n}"})
        self.assertIn("obj_al", unsafe)

    def test_a_comment_does_not_hide_the_rest_of_an_entry(self):
        t, _, unsafe = self.rules({
            "gml_GlobalScript_scr_apply": "function scr_apply()\n{\n    x = spot;\n}",
            "gml_Object_obj_cm_Draw_0": "spot = camerax(); // where the view starts\nscr_apply();",
        })
        self.assertIn("spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0); // where the view starts",
                      t["gml_Object_obj_cm_Draw_0"], "the script after the comment moves the instance with it")
        self.assertEqual(dict(unsafe), {})

    def test_a_script_that_returns_a_drawn_value_carries_it(self):
        t, _, unsafe = self.rules({
            "gml_GlobalScript_scr_spot": "function scr_spot()\n{\n    var s = spot + 4;\n    return s;\n}",
            "gml_Object_obj_rs_Draw_0": "spot = camerax();",
            "gml_Object_obj_rs_Step_0": "x = scr_spot();",
        })
        self.assertIn("spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0);", t["gml_Object_obj_rs_Draw_0"])
        self.assertEqual(dict(unsafe), {})

    def test_a_local_variable_declared_without_a_value_is_no_instance_variable(self):
        # made up: a drawing script that only computes local variables from what it is given
        script = ("function scr_tiles(arg0)\n{\n    %s\n    if (arg0 < 0)\n    {\n        edge = arg0 - 40;\n    }\n    else\n"
                  "    {\n        edge = arg0;\n    }\n    draw_sprite(spr_a, 0, edge, 0);\n}")
        for declared, listed in (("var edge;", False), ("var row, edge;", False), ("var row;", True)):
            t, _, unsafe = self.rules({
                "gml_GlobalScript_scr_tiles": script % declared,
                "gml_Object_obj_wall_Draw_0": "scr_tiles(camerax());",
            })
            self.assertEqual("obj_wall" in unsafe or "dro_cam_s()" in t["gml_Object_obj_wall_Draw_0"], listed, declared)
        # the declaration does not wash the camera out of a value
        _, _, unsafe = self.rules({"gml_Object_obj_w_Draw_0": "var edge = camerax();\nvar edge;\ninstance_create(edge, 0, obj_b);"})
        self.assertIn("obj_w", unsafe)

    def test_a_camera_value_in_the_target_keeps_it_off(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_slot_Draw_0": "global.slots[floor(camerax() / 40)] = 1;",
            "gml_Object_obj_pick_Draw_0": "var inst = instance_position(camerax() + 20, 0, obj_box);\ninst.lit = 1;",
            "gml_Object_obj_list_Draw_0": "var near = [collision_point(camerax(), 0, obj_box, false, true)];\nnear[0].lit = 1;",
        })
        for obj in ("obj_slot", "obj_pick", "obj_list"):
            self.assertIn(obj, unsafe)

    def test_a_write_into_a_data_structure_is_not_local(self):
        t, _, unsafe = self.rules({"gml_Object_obj_ds_Draw_0": "var m = global.marks;\nm[? \"view\"] = camerax();"})
        self.assertIn("m[? \"view\"] = dro_cam_o(dro_cam_s() ? (camerax()) : 0);", t["gml_Object_obj_ds_Draw_0"])
        self.assertEqual(dict(unsafe), {})

    def test_obj_time_s_own_drawing_code_counts_except_after_the_restore(self):
        _, _, unsafe = self.rules({"gml_Object_obj_time_Draw_0": "x = camerax();"})
        self.assertIn("obj_time", unsafe)
        src = "x = camerax();"
        t, _, unsafe = self.rules({"gml_Object_obj_time_Draw_77": src})
        self.assertEqual(dict(unsafe), {}, "dronline_cam_end() comes first in obj_time's Post-Draw")
        self.assertEqual(t["gml_Object_obj_time_Draw_77"], src)

    def test_create_events_of_instances_made_by_create_events_count(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_top_Draw_0": "instance_create(0, 0, obj_mid);",
            "gml_Object_obj_mid_Create_0": "instance_create(0, 0, obj_low);",
            "gml_Object_obj_low_Create_0": "x = camerax();",
        })
        self.assertIn("obj_top", unsafe)

    def test_a_parent_event_run_through_event_inherited_counts(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_kid_Draw_0": "event_user(0);",
            "gml_Object_obj_kid_Other_10": "event_inherited();\nimage_index = 1;",
            "gml_Object_obj_base_Other_10": "x = camerax();",
        }, {"obj_kid": "obj_base"})
        self.assertIn("obj_kid", unsafe)

    def test_a_line_the_patcher_cannot_rewrite_lists_the_drawing_object(self):
        texts = {
            "gml_Object_obj_maker_Draw_0": "instance_create(0, 0, obj_made);",
            "gml_Object_obj_made_Create_0": "global.spawn_x = camerax();",
        }
        with mock.patch.object(dp.camera_scan, "wrap_line", return_value=None):
            t, _, unsafe = self.rules(texts)
        self.assertIn("obj_maker", unsafe, "obj_made does not exist yet when Pre-Draw checks the list")
        self.assertEqual(t, texts)

    CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "scan_camera_draw.py")

    def run_cli(self, files, parents="obj_v\tobj_base\n", *flags, check=True):
        """tools/scan_camera_draw.py on a folder with these .gml files (and _object_parents.tsv unless None)."""
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                with open(os.path.join(tmp, name + ".gml"), "w", encoding="utf-8") as f:
                    f.write(text + "\n")
            if parents is not None:
                with open(os.path.join(tmp, "_object_parents.tsv"), "w", encoding="utf-8") as f:
                    f.write(parents)
            return subprocess.run([sys.executable, self.CLI, tmp] + list(flags), capture_output=True, text=True,
                                  check=check)

    def test_the_cli_reports_what_the_patcher_does(self):
        out = self.run_cli({"gml_Object_obj_v_Draw_0": "global.spot = camerax(); // view origin\nx = cameray();"}).stdout
        self.assertRegex(out, r"fix\s+store\s+1\b")
        self.assertRegex(out, r"unsafe\s+store\s+2\b")
        self.assertNotIn("PARTIAL", out)
        t, _, unsafe = self.rules({"gml_Object_obj_v_Draw_0": "global.spot = camerax(); // view origin\nx = cameray();"})
        self.assertIn("global.spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0); // view origin",
                      t["gml_Object_obj_v_Draw_0"])
        self.assertIn("obj_v", unsafe)

    def test_the_cli_analyses_the_code_that_the_patcher_builds(self):
        # the patcher puts its own calls in place of the game's before the analysis, and some of them change state
        # where the game's don't (or did under a name the analysis has to know)
        for call in ("game_restart();", "audio_pause_sound(snd);", "audio_sound_pitch(snd, 2);", "draw_self();"):
            files = {"gml_Object_obj_v_Draw_0": "if (camerax() > 40)\n    %s" % call}
            built, _, unsafe = self.rules({n: dp.prepare(n, text)[0] for n, text in files.items()})
            out = self.run_cli(files, "obj_v\tobj_base\n", "--objects").stdout
            self.assertEqual("obj_v" in unsafe, call != "draw_self();", call)
            self.assertEqual("obj_v" in unsafe, re.search(r"^obj_v +\d+:", out, re.M) is not None, (call, out))

    def test_a_replaced_call_still_changes_state_for_the_analysis(self):
        effect = dp.camera_scan.ANY_EFFECT
        checked = 0
        for rx, new in dp.RULES:
            old = re.sub(r"\\b|\(\?.*?\)|\\\(.*", "", rx.pattern)      # the name of the function that it replaces
            self.assertRegex(old, r"^\w+$")
            if effect.search(old + "("):
                checked += 1
                self.assertTrue(effect.search(new), "%s changes state, %s doesn't" % (old, new))
        self.assertGreater(checked, 5)

    def test_the_cli_needs_the_object_parents_like_the_patcher(self):
        files = {"gml_Object_obj_v_Draw_0": "global.spot = camerax();"}
        for parents in (None, "obj_v obj_base\n"):
            r = self.run_cli(files, parents, check=False)
            self.assertNotEqual(r.returncode, 0, repr(parents))
            self.assertNotRegex(r.stdout, r"fix\s+store", "the patcher stops the build: nothing is fixed")
            self.assertIn("object parents", r.stderr)
        out = self.run_cli(files, None, "--partial").stdout
        self.assertRegex(out, r"fix\s+store\s+1\b")
        self.assertIn("PARTIAL ANALYSIS", out)
        self.assertIn("not the patcher's decision", out)
        out = self.run_cli(files, "").stdout     # written whole: no object has a parent
        self.assertRegex(out, r"fix\s+store\s+1\b")
        self.assertNotIn("PARTIAL", out)

    def test_the_cli_counts_an_unsafe_hit_on_a_fixed_line(self):
        out = self.run_cli({"gml_Object_obj_v_Draw_0": "global.spot = (camerax() > 100) ? random(10) : 0;"}).stdout
        self.assertRegex(out, r"fix\s+store\s+1\b")
        self.assertRegex(out, r"unsafe\s+branch\s+1\b")
        self.assertIn("1 lines fixed, 1 with an unsafe hit", out)
        self.assertIn("1 objects keep the own camera off", out)

    def test_a_menu_condition_counts_only_where_the_whole_condition_guarantees_it(self):
        body = "if (%s)\n{\n    instance_create(camerax(), 0, obj_box);\n}"
        for cond in ("(global.menuno == 1) == false", "!(global.menuno == 1)", "ready || global.menuno == 1",
                     "ready or global.menuno == 1", "(global.menuno == 1) ? false : true", "global.menuno != 1",
                     "global.interact == 0"):
            _, _, unsafe = self.rules({"gml_Object_obj_nm_Draw_0": body % cond})
            self.assertIn("obj_nm", unsafe, cond)
        for cond in ("global.menuno == 1", "((global.menuno == 1))", "ready && global.menuno == 1",
                     "global.interact == 5 && ready", "ready and global.fighting", "global.menuno >= 1"):
            _, _, unsafe = self.rules({"gml_Object_obj_nm_Draw_0": body % cond})
            self.assertEqual(dict(unsafe), {}, cond)

    def test_a_menu_value_that_drawing_code_sets_is_no_guarantee(self):
        body = {"gml_Object_obj_mn_Draw_0": "if (global.menuno == 1)\n{\n    instance_create(camerax(), 0, obj_box);\n}"}
        cases = {
            "a Draw event": {"gml_Object_obj_open_Draw_0": "global.menuno = 1;"},
            "a script it calls": {"gml_GlobalScript_scr_open": "function scr_open()\n{\n    global.menuno = 1;\n}",
                                  "gml_Object_obj_open_Draw_0": "scr_open();"},
            "a user event it runs": {"gml_Object_obj_open_Draw_0": "event_user(0);",
                                     "gml_Object_obj_open_Other_10": "global.menuno += 1;"},
            "the Create event of an instance it makes": {"gml_Object_obj_open_Draw_0": "instance_create(0, 0, obj_m);",
                                                         "gml_Object_obj_m_Create_0": "global.menuno = choice;"},
        }
        for how, extra in cases.items():
            _, _, unsafe = self.rules(dict(body, **extra))
            self.assertIn("obj_mn", unsafe, how)
        _, _, unsafe = self.rules({
            "gml_Object_obj_i1_Draw_0": "if (global.fighting == 1)\n{\n    instance_create(camerax(), 0, obj_box);\n}",
            "gml_Object_obj_talk_Draw_0": "event_user(2);",
            "gml_Object_obj_talk_Other_12": "global.fighting = 1;",
        })
        self.assertIn("obj_i1", unsafe)
        for how, extra in {
            "logic, before Pre-Draw": {"gml_Object_obj_open_Step_0": "global.menuno = 1;"},
            "drawing code that runs only while the menu is open already":
                {"gml_Object_obj_open_Draw_0": "if (global.menuno == 1)\n{\n    global.menuno = 2;\n}"},
            "drawing code that closes it": {"gml_Object_obj_open_Draw_0": "global.menuno = 0;"},
        }.items():
            _, _, unsafe = self.rules(dict(body, **extra))
            self.assertEqual(dict(unsafe), {}, how)

    def test_a_menu_value_set_by_name_while_drawing_is_no_guarantee(self):
        body = {"gml_Object_obj_mn_Draw_0": "if (global.menuno == 1)\n{\n    instance_create(camerax(), 0, obj_box);\n}"}
        for line in ('variable_global_set("menuno", 1);', "variable_global_set(which, 1);",
                     'struct_set(global, "menuno", 1);', 'variable_instance_set(global, "menuno", choice);',
                     'scr_later(variable_global_set, "menuno", 1);'):
            _, _, unsafe = self.rules(dict(body, gml_Object_obj_open_Draw_0=line))
            self.assertIn("obj_mn", unsafe, line)
        for line in ('variable_global_set("menuno", 0);', 'variable_global_set("lastroom", 1);',
                     'variable_global_set("menuno", -1); // "menuno", 1'):
            _, _, unsafe = self.rules(dict(body, gml_Object_obj_open_Draw_0=line))
            self.assertEqual(dict(unsafe), {}, line)

    def test_menu_values_set_in_a_chain_are_followed_to_the_end(self):
        # each pass of the analysis can open only the next link: interact 1 makes the code under "== 1" run, which
        # sets 2, and so on; 25 links take more passes than the old limit of 20
        steps = "".join("if (global.interact == %d)\n{\n    global.interact = %d;\n}\n" % (k, k + 1) for k in range(1, 25))
        _, _, unsafe = self.rules({
            "gml_Object_obj_chain_Draw_0": "global.interact = 1;\n" + steps,
            "gml_Object_obj_end_Draw_0": "if (global.interact == 25)\n{\n    instance_create(camerax(), 0, obj_box);\n}",
        })
        self.assertIn("obj_end", unsafe)

    def test_a_helper_that_returns_a_new_instance_changes_state(self):
        _, _, unsafe = self.rules({
            "gml_GlobalScript_scr_spawn_at": "function scr_spawn_at(arg0)\n{\n    return instance_create_layer(arg0, 0, \"Actors\", obj_spawn);\n}",
            "gml_Object_obj_sp_Draw_0": "scr_spawn_at(camerax());",
        })
        self.assertIn("obj_sp", unsafe)

    def test_a_camera_move_that_uses_a_drawn_value_counts(self):
        t, _, unsafe = self.rules({
            "gml_Object_obj_pan_Draw_0": "spot = camerax();",
            "gml_Object_obj_pan_Step_0": "camera_set_view_pos(view_camera[0], spot, 0);",
        })
        self.assertIn("spot = dro_cam_o(dro_cam_s() ? (camerax()) : 0);", t["gml_Object_obj_pan_Draw_0"])
        self.assertEqual(dict(unsafe), {})
        src = "spot = camerax();"
        t, _, unsafe = self.rules({
            "gml_Object_obj_pan_Draw_0": src,
            "gml_Object_obj_pan_Step_0": "camera_set_view_pos(view_camera[0], 100, 0);\nif (spot > 0)\n{\n    fade = 1;\n}",
        })
        self.assertEqual(t["gml_Object_obj_pan_Draw_0"], src, "a camera move that does not use it")
        self.assertEqual(dict(unsafe), {})

    def test_events_run_for_an_object_s_instances_run_its_children_s_versions(self):
        parents = {"obj_kid": "obj_base"}
        _, _, unsafe = self.rules({
            "gml_Object_obj_layers_Draw_0": "with (obj_base)\n{\n    event_user(0);\n}",
            "gml_Object_obj_base_Other_10": "image_index = 0;",
            "gml_Object_obj_kid_Other_10": "x = camerax();",
        }, parents)
        self.assertIn("obj_layers", unsafe)
        _, _, unsafe = self.rules({
            "gml_Object_obj_base_Draw_0": "event_user(1);",
            "gml_Object_obj_kid_Other_11": "x = camerax();",
        }, parents)
        self.assertIn("obj_base", unsafe, "the instance drawing can be a child")
        for code in ("instance_destroy(obj_base);", "with (obj_base)\n{\n    instance_destroy();\n}"):
            _, _, unsafe = self.rules({
                "gml_Object_obj_k_Draw_0": code,
                "gml_Object_obj_kid_Destroy_0": "instance_create(camerax(), 0, obj_respawn);",
            }, parents)
            self.assertIn("obj_k", unsafe, code)

    def test_destroying_an_instance_the_analysis_can_not_name_counts(self):
        for code in ("instance_destroy(victim);", "with (victim)\n{\n    instance_destroy();\n}",
                     "with (obj_a)\n{\n    instance_destroy(other);\n}"):
            _, _, unsafe = self.rules({"gml_Object_obj_kill_Draw_0": code})
            self.assertIn("obj_kill", unsafe, code)
        for code in ("instance_destroy();", "instance_destroy(id);", "instance_destroy(self, false);",
                     "with (obj_fx)\n{\n    instance_destroy();\n}"):
            _, _, unsafe = self.rules({"gml_Object_obj_kill_Draw_0": code})
            self.assertEqual(dict(unsafe), {}, code)

    def test_the_created_object_is_read_from_its_argument(self):
        _, _, unsafe = self.rules({
            "gml_Object_obj_lay_Draw_0": "instance_create_layer(0, 0, \"Actors\", obj_spawn, { related: obj_marker });",
            "gml_Object_obj_spawn_Create_0": "x = camerax();",
        })
        self.assertIn("obj_lay", unsafe)
        for code in ("instance_create_depth(0, 0, depth, spawn_kind);", "w = instance_create(0, 0, choose(obj_a, obj_b));"):
            _, _, unsafe = self.rules({"gml_Object_obj_lay_Draw_0": code})
            self.assertIn("obj_lay", unsafe, code)

    def test_a_script_that_creates_what_its_caller_passes_is_resolved_where_it_is_called(self):
        scripts = {
            "gml_GlobalScript_instance_create": "function instance_create(arg0, arg1, arg2)\n{\n    var myinstance = instance_create_depth(arg0, arg1, object_get_depth(arg2), arg2);\n    return myinstance;\n}",
            "gml_GlobalScript_scr_bullet": "function scr_bullet(arg0, arg1)\n{\n    return instance_create(x, y, arg1);\n}",
            "gml_Object_obj_fxa_Create_0": "x = camerax();",
            "gml_Object_obj_fxb_Create_0": "image_index = 1;",
        }
        _, _, unsafe = self.rules(dict(scripts, gml_Object_obj_ga_Draw_0="scr_bullet(4, obj_fxa);"))
        self.assertIn("obj_ga", unsafe)
        _, _, unsafe = self.rules(dict(scripts, gml_Object_obj_gb_Draw_0="scr_bullet(4, obj_fxb);"))
        self.assertEqual(dict(unsafe), {}, "the other object's Create event is not this call's")

    def test_a_script_called_inside_a_with_block_runs_for_its_instances(self):
        scripts = {
            "gml_GlobalScript_scr_dispatch": "function scr_dispatch()\n{\n    event_user(0);\n}",
            "gml_GlobalScript_scr_relay": "function scr_relay()\n{\n    with (self)\n    {\n        scr_dispatch();\n    }\n}",
            "gml_GlobalScript_scr_kill": "function scr_kill()\n{\n    instance_destroy();\n}",
            "gml_Object_obj_target_Other_10": "x = camerax();",
            "gml_Object_obj_target_Destroy_0": "instance_create(camerax(), 0, obj_respawn);",
        }
        for call in ("scr_dispatch();", "scr_relay();", "scr_kill();"):
            for recv in ("obj_target", "victim"):
                code = "with (%s)\n{\n    %s\n}\ndraw_self();" % (recv, call)
                _, _, unsafe = self.rules(dict(scripts, gml_Object_obj_dr_Draw_0=code))
                self.assertIn("obj_dr", unsafe, code)
        for code in ("scr_dispatch();\nwith (obj_target)\n{\n    image_index = 0;\n}\ndraw_self();", "scr_kill();"):
            _, _, unsafe = self.rules(dict(scripts, gml_Object_obj_dr_Draw_0=code))
            self.assertEqual(dict(unsafe), {}, code)

    def test_a_script_called_in_a_with_expression_runs_for_the_instance_that_runs_the_with(self):
        picks = {
            "gml_GlobalScript_scr_pick": "function scr_pick()\n{\n    event_user(0);\n    return obj_target;\n}",
            "gml_GlobalScript_scr_pick_last": "function scr_pick_last()\n{\n    instance_destroy();\n    return obj_target;\n}",
        }
        top = "with (%s)\n{\n    image_index = 0;\n}\ndraw_self();"
        nested = "with (obj_target)\n{\n    with (%s)\n    {\n        image_index = 0;\n    }\n}\ndraw_self();"
        own = {"gml_Object_obj_dr_Other_10": "x = camerax();",
               "gml_Object_obj_dr_Destroy_0": "instance_create(camerax(), 0, obj_respawn);"}
        target = {"gml_Object_obj_target_Other_10": "x = camerax();",
                  "gml_Object_obj_target_Destroy_0": "instance_create(camerax(), 0, obj_respawn);"}
        for pick in ("scr_pick()", "scr_pick_last()"):
            for events, code in ((own, top % pick), (target, nested % pick)):
                _, _, unsafe = self.rules(dict(picks, gml_Object_obj_dr_Draw_0=code, **events))
                self.assertIn("obj_dr", unsafe, code)
            _, _, unsafe = self.rules(dict(picks, gml_Object_obj_dr_Draw_0=top % pick, **target))
            self.assertEqual(dict(unsafe), {}, "%s runs for obj_dr, not for what it picks" % pick)

    def test_a_parameter_the_script_sets_itself_is_not_only_the_caller_s(self):
        def rules(setting):
            return self.rules({
                "gml_GlobalScript_scr_spawn": "function scr_spawn(arg0)\n{\n%s    instance_create_depth(0, 0, 0, arg0);\n}"
                                              % setting,
                "gml_Object_obj_bad_Create_0": "x = camerax();",
                "gml_Object_obj_safe_Create_0": "image_index = 1;",
                "gml_Object_obj_sd_Draw_0": "scr_spawn(obj_safe);",
            })[2]
        for setting in ("    arg0 = obj_bad;\n", "    var arg0 = obj_bad;\n", "    if (ready)\n        arg0 = obj_bad;\n",
                        "    arg0 = choose(obj_safe, obj_safe2);\n", "    arg0 += 1;\n", "    arg0++;\n"):
            self.assertIn("obj_sd", rules(setting), setting)
        self.assertEqual(dict(rules("")), {}, "a parameter passed on unchanged is the caller's")
        self.assertEqual(dict(rules("    if (arg0 == obj_bad)\n        exit;\n")), {}, "a comparison sets nothing")

    def test_a_parents_file_that_could_not_be_written_stops_the_build(self):
        with self.assertRaises(SystemExit) as stop:
            dp.export_check("PARENTS_FAIL disk full\nEXPORT_OK 3 entries, failed 0\n")
        self.assertIn("disk full", str(stop.exception))
        self.assertIn("other players", str(stop.exception))

    def test_a_function_given_by_an_expression_in_drawing_code_keeps_it_off(self):
        # it could be any function, also one that stores what it reads from the camera
        scripts = {"gml_GlobalScript_scr_a": "function scr_a()\n{\n    global.spot = camerax();\n}",
                   "gml_GlobalScript_scr_run": "function scr_run()\n{\n    script_execute(\"scr_\" + global.name);\n}",
                   "gml_GlobalScript_scr_step": "function scr_step()\n{\n    global.steps[arg0]();\n}",
                   "gml_GlobalScript_scr_label": "function scr_label()\n{\n    // list[0]()\n"
                                                 "    draw_text(0, 0, \"script_execute(k ? a : b), list[0]()\");\n}"}
        for draw, unsafe_too in (("script_execute(k ? scr_a : scr_b);", True), ("script_execute(list[0]);", True),
                                 ("script_execute_ext(asset_get_index(\"scr_a\"), [1]);", True),
                                 ("method_call(k ? f : g, [1]);", True), ("scr_run();", True), ("held();", True),
                                 ("list[0]();", True), ("steps[i][1](2);", True), ("scr_pick()();", True),
                                 ("scr_step(1);", True), ("scr_label();", False),
                                 ("draw_self();", False), ("draw_text(0, 0, \"script_execute(k ? a : b)\");", False),
                                 ("draw_text(list[0], (y + 1) * (z), \"list[0]()\");", False)):
            texts = {"gml_Object_obj_v_Draw_0": draw,
                     "gml_Object_obj_v_Create_0": "held = function()\n{\n    script_execute(k ? scr_a : scr_b);\n};"}
            _, _, unsafe = self.rules({**scripts, **texts})
            self.assertEqual("obj_v" in unsafe, unsafe_too, draw)
        # outside drawing code the shared view is on
        _, _, unsafe = self.rules({**scripts, "gml_Object_obj_v_Step_0": "script_execute(k ? scr_a : scr_b);"})
        self.assertEqual(dict(unsafe), {})

    def test_assignments_are_read_without_backtracking(self):
        cs = dp.camera_scan
        self.assertIsNone(cs.match_assign("A[" + "][" * 50000))
        self.assertIsNone(cs.match_assign("A.A[" + "][" * 50000))
        m = cs.match_assign("a[b[c]][d] += 2;")
        self.assertEqual((m.group("lhs"), m.group("op"), m.group("rhs")), ("a[b[c]][d]", "+=", "2"))
        self.assertEqual(cs.match_assign("var k = i == 1;").group("rhs"), "i == 1")
        self.assertIsNone(cs.match_assign("a == b"))
        self.assertIsNone(cs.match_assign("scr_go(1);"))

    def run_patch(self, analysis_fails=False, parents="obj_hud\tobj_ui\n"):
        """patch() on made-up entries, with UndertaleModTool replaced: the module it writes for import, and what it
        printed. parents: what the export writes to _object_parents.tsv (None: no file)."""
        def fake_utmt(utmt, data, scripts, out=None, env_extra=None):
            if isinstance(scripts, str) and scripts.endswith("export_code.csx"):
                code = env_extra["UTMT_OUT"]
                for name, text in {dp.HOOK_STEP: "global.time += 1;", dp.HOOK_GUI: "draw_set_alpha(1);",
                                   "gml_Object_obj_hud_Draw_0": "x = camerax() + 20;"}.items():
                    with open(os.path.join(code, name + ".gml"), "w", encoding="utf-8") as f:
                        f.write(text + "\n")
                if parents is not None:
                    with open(os.path.join(code, "_object_parents.tsv"), "w", encoding="utf-8") as f:
                        f.write(parents)
                return "EXPORT_OK 3 entries, failed 0\n"
            return "EXT_OK\nIMPORT_OK\n"
        with tempfile.TemporaryDirectory() as tmp:
            dll = os.path.join(tmp, "drnet.dll")
            open(dll, "wb").close()
            os.makedirs(os.path.join(tmp, "out"))
            a = types.SimpleNamespace(utmt="UndertaleModCli.dll", data=os.path.join(tmp, "data.win"),
                                      out=os.path.join(tmp, "out", "data.win"), dll=dll)
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(dp, "run_utmt", fake_utmt))
                if analysis_fails:
                    stack.enter_context(mock.patch.object(dp.camera_scan, "camera_rules",
                                                          side_effect=RuntimeError("made-up failure")))
                printed = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                dp.patch(a, os.path.join(tmp, "work"))
            with open(os.path.join(tmp, "work", "import", dp.MODULE_NAME + ".gml"), encoding="utf-8") as f:
                return f.read(), printed.getvalue()

    def test_a_failed_analysis_keeps_the_own_camera_off(self):
        module, printed = self.run_patch(analysis_fails=True)
        self.assertIn(dp.camera_scan.UNSAFE_ALWAYS.strip(), module)
        self.assertEqual(module.count("function dro_cam_unsafe()"), 1)
        self.assertIn("analysis failed (RuntimeError: made-up failure)", printed)

    def test_a_missing_inheritance_file_stops_the_build(self):
        with self.assertRaises(SystemExit) as stop:
            self.run_patch(parents=None)
        self.assertIn("_object_parents.tsv", str(stop.exception))
        self.assertIn("other players", str(stop.exception))

    def test_a_game_where_no_object_has_a_parent_builds(self):
        module, printed = self.run_patch(parents="")
        self.assertIn('var _names = ["obj_hud"];', module)
        self.assertIn("1 objects keep the own camera off", printed)
        self.assertIn("UndertaleModTool found no object with a parent", printed)
        _, printed = self.run_patch()
        self.assertNotIn("no object with a parent", printed)

    def test_the_patcher_appends_the_generated_list(self):
        module, printed = self.run_patch()
        self.assertIn('var _names = ["obj_hud"];', module)
        self.assertNotIn(dp.camera_scan.UNSAFE_ALWAYS.strip(), module)
        self.assertIn("own camera: 0 lines read the shared camera, 1 objects keep the own camera off", printed)

    def test_module_has_the_helpers_and_not_the_generated_list(self):
        with open(dp.MODULE, encoding="utf-8") as f:
            module = f.read()
        for name in ("dro_cam_s", "dro_cam_o"):
            self.assertIn("function %s(" % name, module)
        # nested wrappers: only the outermost dro_cam_o() puts the own view back
        cam_o = module[module.index("function dro_cam_o("):]
        cam_o = cam_o[:cam_o.index("\n}\n")]
        self.assertIn("global.dro_cam_depth--", cam_o)
        self.assertIn("global.dro_cam_depth == 0", cam_o)
        self.assertIn("dro_cam_unsafe()", module)
        self.assertNotIn("function dro_cam_unsafe", module, "the patcher appends it; a second one would clash")


class CameraHooks(unittest.TestCase):
    def test_creates_missing_events(self):
        t = {}
        dp.camera_hooks(t, {"obj_mk": "obj_base"})
        self.assertEqual(t[dp.HOOK_PREDRAW], "dronline_cam_begin();\n")
        self.assertEqual(t[dp.HOOK_POSTDRAW], "dronline_cam_end();\n")

    def test_a_created_event_runs_the_one_obj_time_inherits(self):
        # without its own event obj_time runs its parent's; the created one must not drop that, camera=shared or not
        t = {}
        dp.camera_hooks(t, {"obj_time": "obj_base"})
        self.assertEqual(t[dp.HOOK_PREDRAW], "dronline_cam_begin();\nevent_inherited();\n")
        self.assertEqual(t[dp.HOOK_POSTDRAW], "dronline_cam_end();\nevent_inherited();\n")

    def test_goes_before_existing_code(self):
        # an exit in the existing event must not skip moving or restoring the shared camera; whether an existing
        # event runs the inherited one is the game's own code's choice
        t = {
            dp.HOOK_PREDRAW: "if (skip)\n    exit;\nshadow_draw();\n",
            dp.HOOK_POSTDRAW: "if (a)\n    exit;\ndraw_x();\n",
        }
        dp.camera_hooks(t, {"obj_time": "obj_base"})
        self.assertEqual(t[dp.HOOK_PREDRAW], "dronline_cam_begin();\nif (skip)\n    exit;\nshadow_draw();\n")
        self.assertEqual(t[dp.HOOK_POSTDRAW], "dronline_cam_end();\nif (a)\n    exit;\ndraw_x();\n")

    @staticmethod
    def module_function(name):
        with open(dp.MODULE, encoding="utf-8") as f:
            module = f.read()
        body = module[module.index("function %s(" % name):]
        return body[:body.index("\nfunction ")]

    def test_an_open_menu_keeps_the_shared_view(self):
        # the analysis lets drawing code under a menu check (camera_scan.MENU_TERM: global.menuno above 0) stay as it
        # is, so the own view must stay off then, whatever global.interact says
        self.assertRegex(self.module_function("dronline_walking"),
                         r"global\.menuno\s*>\s*0\)\s*\n\s*return false;")
        begin = self.module_function("dronline_cam_begin")
        self.assertLess(begin.index("!dronline_walking()"), begin.index("camera_set_view_pos"))

    def test_the_leash_stops_while_a_menu_is_open(self):
        # docs/DESIGN.md: the leash changes positions only while the players walk freely, not while a menu is open
        self.assertRegex(self.module_function("dronline_walking"),
                         r"global\.menuno\s*>\s*0\)\s*\n\s*return false;")
        leash = self.module_function("dronline_leash")
        self.assertRegex(leash, r"var walking = dronline_walking\(\);")
        self.assertRegex(leash, r"var checked = walking && ")
        self.assertLess(leash.index("if (checked && "), leash.index("x = dro_leash_x"))

    def test_the_leash_takes_back_only_a_step_from_a_frame_it_checked(self):
        # a cutscene that moves a character off the screen and gives control back: the step from where the character
        # stood before it is not the player's, so the leash must not take it back. It compares with the position only
        # if it checked this character in the frame before (global.dro_frame - 1), in the same room.
        leash = self.module_function("dronline_leash")
        self.assertRegex(leash, r"if \(checked && dro_leash_frame == global\.dro_frame - 1 && dro_leash_room == room\)")
        self.assertLess(leash.index("if (checked && "), leash.index("x = dro_leash_x"))
        stamp = leash.index("dro_leash_frame = checked ? global.dro_frame : -2;")
        self.assertLess(leash.index("dro_leash_out++"), stamp, "stamped after the checks of this frame")
        self.assertLess(stamp, leash.index("dro_leash_x = x;\n            dro_leash_y = y;\n        }"))
        self.assertRegex(leash, r"dro_leash_frame = -2;", "a new character starts with no checked frame")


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
