"""Cross-file checks for mistakes that compile fine and only show up in the game.

- Every dro_* function the patcher rewrites game code to, and every hook it inserts, must exist in
  gml/scr_dronline.gml (otherwise the game fails at runtime on the first call).
- Every drnet_* function the GML calls must be exported by native/drnet.c AND registered in
  patcher/utmt/add_extension.csx with the same arguments ("Extension functions must also be in the FUNC
  table"), and a DLL function with more than 4 arguments must take numbers only (docs/DESIGN.md, Pitfalls).
- Every option name the GML passes to drnet_option must be one that drnet.c knows (it ignores the others).
- Every dronline.ini key the GML reads must be in config/dronline.ini.example and in the settings comment at the
  top of gml/scr_dronline.gml (CLAUDE.md).
- dronline_step (and dronline_wait under it) returns true or false on every path: the Begin Step hook is
  `if (dronline_step()) exit;` (true = frozen while waiting for the others).
- Online, the host's session flags (immortal SOUL) are read on the path that runs once dronline_wait reports
  everybody there. The game connects without blocking (drnet_connect_poll), so a read anywhere else never runs
  and immortal=1 silently stays off online.
- A dro_* function that stands in for an engine function with a return value must return a value on every path,
  online too. The game may use the value: Chapter 5's canopy shadows seed the generator with what randomize()
  returns, and an online path that returned nothing crashed both machines in the same frame.
"""
import ast
import inspect
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "patcher"))
import dronline_patch as dp  # noqa: E402


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


GML = read("gml", "scr_dronline.gml")
DRNET_C = read("native", "drnet.c")
EXT_CSX = read("patcher", "utmt", "add_extension.csx")
PATCHER = read("patcher", "dronline_patch.py")
INI_EXAMPLE = read("config", "dronline.ini.example")

GML_FUNCS = set(re.findall(r"^function\s+(\w+)\s*\(", GML, re.M))


def c_exports():
    """name -> list of argument kinds ('D' number, 'S' string) and the return kind."""
    out = {}
    for ret, name, args in re.findall(r"^EXPORT\s+(double|const char \*)\s*(\w+)\s*\(([^)]*)\)", DRNET_C, re.M):
        kinds = []
        for a in args.split(","):
            a = a.strip()
            if not a or a == "void":
                continue
            kinds.append("S" if "char" in a else "D")
        out[name] = ("S" if "char" in ret else "D", kinds)
    return out


def csx_functions():
    out = {}
    for name, types in re.findall(r'^Fn\("(\w+)",\s*([^)]*)\);', EXT_CSX, re.M):
        kinds = [t.strip() for t in types.split(",")]
        out[name] = (kinds[0], kinds[1:])
    return out


class PatcherTargetsExist(unittest.TestCase):
    def test_rewrite_targets_are_defined(self):
        targets = {re.match(r"(\w+)\(", repl).group(1) for _, repl in dp.RULES}
        targets |= {re.match(r"(\w+)\(", repl).group(1) for repl in dp.VAR_RULES.values()}
        targets |= {repl for _, repl in dp.REF_RULES}
        targets |= {re.search(r"(dro_\w+)\(", repl).group(1) for _, repl in dp.SLOT_RULES}
        missing = sorted(t for t in targets if t not in GML_FUNCS)
        self.assertEqual(missing, [], "rewrite rules point at functions missing from gml/scr_dronline.gml")
        for var, repl in dp.VAR_RULES.items():
            out, n = dp.rewrite(var)
            self.assertEqual((out, n), (repl, 1), f"VAR_RULES entry {var!r} is not rewritten by VAR_TOKEN_RX")

    def test_inserted_hooks_are_defined(self):
        called = set(re.findall(r"\b(dronline_\w+)\(", PATCHER))
        generated = {"dro_heart_hooked", "dro_heart_collide_p1"}  # appended to the module by the patcher
        missing = sorted(n for n in called if n not in GML_FUNCS)
        self.assertEqual(missing, [], "patcher inserts calls to functions missing from gml/scr_dronline.gml")
        for name in generated:
            self.assertIn("function " + name, dp.HEART_OFF)
        # immortal SOUL: the guards call module functions, and the patcher appends dro_immortal_hooked
        for name in set(re.findall(r"\b(dro_immortal\w*)\(\)", PATCHER)) - {"dro_immortal_hooked"}:
            self.assertIn(name, GML_FUNCS, "patcher inserts a call to a function missing from gml/scr_dronline.gml")
        self.assertIn("function dro_immortal_hooked", dp.IMMORTAL_OFF)
        self.assertNotIn("dro_immortal_hooked", GML_FUNCS, "the patcher appends it; a second one would clash")
        self.assertIn("function dro_chapter", dp.chapter_gml({})[0])
        self.assertNotIn("dro_chapter", GML_FUNCS, "the patcher appends it; a second one would clash")


# What the replaced engine functions return (checked against YoYoGames/GameMaker-Manual). A new rewrite rule must
# be added to one of the sets, so that someone decides whether the game can use its result.
RETURNS_VALUE = {
    "keyboard_check", "keyboard_check_pressed", "keyboard_check_released", "keyboard_check_direct",
    "gamepad_button_check", "gamepad_button_check_pressed", "gamepad_button_check_released", "gamepad_axis_value",
    "gamepad_is_connected", "gamepad_get_device_count", "randomize", "randomise", "get_timer", "ini_read_real",
    "audio_play_sound", "audio_play_sound_on", "audio_sound_get_track_position", "audio_is_playing", "audio_is_paused",
    "mouse_check_button", "mouse_check_button_pressed", "mouse_check_button_released", "mouse_wheel_up",
    "mouse_wheel_down", "window_mouse_get_x", "window_mouse_get_y", "device_mouse_x", "device_mouse_y",
    "device_mouse_x_to_gui", "device_mouse_y_to_gui",
    "device_mouse_check_button", "device_mouse_check_button_pressed", "device_mouse_check_button_released",
    "audio_sound_length", "audio_destroy_stream", "video_get_status", "video_get_position", "video_get_duration",
    "ds_map_find_value",            # only ds_map_find_value(async_load, "type")
    "scr_get_video_ini_value",      # the game's own script
    "file_exists", "file_delete", "file_text_open_read", "file_text_open_write",
}
RETURNS_NOTHING = {
    "keyboard_clear", "io_clear", "game_change", "game_restart", "audio_sound_set_track_position",
    "audio_sound_pitch", "audio_pause_sound", "audio_resume_sound", "audio_stop_sound", "audio_stop_all",
    "audio_pause_all", "audio_resume_all", "video_open", "video_close", "video_pause", "video_resume",
    "ini_open", "file_copy",
}


def without_comments(code):
    """GML without its comments, strings kept: a line that is commented out must not pass for code."""
    return dp.SKIP_RX.sub(lambda m: m.group(0) if m.group(0)[0] in '"@' else "", code)


def gml_body(name):
    """The body of a GML function without its comments, from its opening brace to the matching closing one."""
    m = re.search(rf"^function\s+{re.escape(name)}\s*\([^)]*\)\s*\{{", GML, re.M)
    if not m:
        return None
    depth, i, n = 1, m.end(), len(GML)
    while depth and i < n:
        c = GML[i]
        if c == '"':
            i += 1
            while i < n and GML[i] != '"':
                i += 2 if GML[i] == "\\" else 1
        elif GML.startswith("//", i):
            nl = GML.find("\n", i + 2)
            i = n if nl < 0 else nl
        elif GML.startswith("/*", i):
            stop = GML.find("*/", i + 2)
            i = n if stop < 0 else stop + 1
        else:
            depth += {"{": 1, "}": -1}.get(c, 0)
        i += 1
    return without_comments(GML[m.end():i - 1]) if depth == 0 else None


def rule_pairs():
    """(engine function, dro_* function) for every rewrite rule. The slot rules replace the same keyboard functions,
    also inside the game's wrapper (sunkus_kb_check)."""
    pairs = [(re.match(r"\\b(\w+)", rx.pattern).group(1), re.match(r"(\w+)\(", repl).group(1)) for rx, repl in dp.RULES]
    return pairs + [(re.match(r"\\b(?:sunkus_kb|keyboard)(_\w+)", rx.pattern).group(1).join(("keyboard", "")),
                     re.search(r"(dro_\w+)\(", repl).group(1)) for rx, repl in dp.SLOT_RULES]


def var_pairs():
    """(built-in variable, dro_* function) for every rewritten variable: a variable always has a value."""
    return [(var, re.match(r"(\w+)\(", repl).group(1)) for var, repl in dp.VAR_RULES.items()]


class ReturnValues(unittest.TestCase):
    def test_every_replaced_function_is_classified(self):
        self.assertEqual(RETURNS_VALUE & RETURNS_NOTHING, set(), "a function cannot be in both return-value sets")
        for engine, _ in rule_pairs():
            with self.subTest(engine=engine):
                self.assertIn(engine, RETURNS_VALUE | RETURNS_NOTHING,
                              "add it to RETURNS_VALUE or RETURNS_NOTHING (does the engine function return a value?)")

    def test_stand_ins_return_a_value_on_every_path(self):
        for engine, dro in rule_pairs() + var_pairs():
            if engine not in RETURNS_VALUE and engine not in dp.VAR_RULES:
                continue
            with self.subTest(engine=engine, stand_in=dro):
                body = gml_body(dro)
                self.assertIsNotNone(body, "function missing from gml/scr_dronline.gml")
                self.assertNotRegex(body, r"\breturn\s*;", "a bare return gives the game undefined")
                last = [line.strip() for line in body.strip().splitlines()
                        if line.strip() and not line.strip().startswith("//")][-1]
                self.assertRegex(last, r"^return\s+\S", "the function can end without a return: the game gets undefined")

    def test_frozen_flag_is_returned_on_every_path(self):
        # the patcher's Begin Step hook is `if (dronline_step()) exit;`: a bare return there gives `if` undefined
        self.assertIn('"if (dronline_step())', PATCHER)
        for name in ("dronline_step", "dronline_wait"):
            with self.subTest(function=name):
                body = gml_body(name)
                self.assertIsNotNone(body, "function missing from gml/scr_dronline.gml")
                self.assertNotRegex(body, r"\breturn\s*;", "a bare return gives the hook undefined")
                last = [line.strip() for line in body.strip().splitlines()
                        if line.strip() and not line.strip().startswith("//")][-1]
                self.assertRegex(last, r"^return\s+(true|false);")

    def test_session_flags_are_read_when_the_wait_ends(self):
        self.assertNotRegex(GML, r"\bdrnet_connect\s*\(", "the game connects without blocking (drnet_connect_poll)")
        step = gml_body("dronline_step")
        wait = step.index("dronline_wait()")
        session = step.find("drnet_session()", wait)
        self.assertGreater(session, wait, "dronline_step must read drnet_session() after dronline_wait() is done")
        self.assertIn("global.dro_immortal =", step[session:], "the host's flags must set global.dro_immortal")

    def test_session_files(self):
        """Every stand-in for a file function goes through dro_save_name, a client's folder is set before the network
        starts, and the files are compared before the frozen game goes on."""
        for fn in dp.FILE_FUNCS:
            body = gml_body("dro_" + fn)
            self.assertIsNotNone(body, fn)
            args = 2 if fn == "file_copy" else 1
            self.assertEqual(len(re.findall(rf"\b{fn}\((?:dro_save_name\(\w+\)(?:, )?)+\)", body)), 1, fn)
            self.assertEqual(body.count("dro_save_name("), args, fn)
        self.assertEqual(re.findall(r"function (\w+)", "".join(
            f for f in re.split(r"(?=^function )", without_comments(GML), flags=re.M) if re.search(r"dro_save_dir = (?!\"\")", f))),
            ["dronline_files_begin"], "only this function may switch to the session's files")
        init = gml_body("dronline_init")
        self.assertLess(init.index("dronline_files_begin("), init.index("drnet_start("))
        wait = gml_body("dronline_wait")
        self.assertLess(wait.index("dronline_files_agree("), wait.index("instance_activate_all("))
        self.assertIn("return global.dro_save_dir + _name;", gml_body("dro_save_name"))
        self.assertRegex(wait, r"differ = dronline_files_agree\(\);\s*if \(differ != \"\"\)", "its answer must count")
        # each setting is one flag, one key in the mod's file and one global: the mod's own pairs
        keys = re.findall(r'"([A-Z0-9_]+)"', gml_body("dronline_files_settings"))
        agree = gml_body("dronline_files_agree")
        names = re.findall(r'"(\w+)"', re.search(r"var vars = \[([^\]]*)\]", agree).group(1))
        self.assertEqual(list(zip(keys, names)), [
            ("OLD_RHYTHM", "oldrhythmgame"), ("EASIER_BOSS", "easierBoss"), ("SHARE_INV", "shareInv"),
            ("PREF_RALSEI", "prefRalsei"), ("P2_FEATHER_INVERT", "p2FeatherInvert"),
            ("P3_FEATHER_INVERT", "p3FeatherInvert")])
        # what is compared: the seed twice (4 bits for the message, and in the hash of the saves), dr.ini in any order
        for part in ("(host >> 15) & 15) != ((mine >> 15) & 15", "(host >> 19) != (mine >> 19)",
                     "((host >> 14) & 1) != ((mine >> 14) & 1)"):
            self.assertIn(part, agree)
        # what the client takes over is read back from the file, because the game reads it again with every loaded save
        self.assertLess(agree.index("ini_write_real("), agree.index("dronline_files_settings_bits() != ((host >> 8) & 63)"))
        self.assertLess(agree.index('ini_write_string("LANG"'), agree.index("dronline_files_lang() !="))
        self.assertEqual(gml_body("dronline_files_flags").count("string(global.dro_seed)"), 2)
        self.assertLess(gml_body("dronline_files_dr_ini").index("array_sort("),
                        gml_body("dronline_files_dr_ini").rindex("md5_string_utf8("))

    def test_first_copy_never_touches_what_is_there(self):
        seed, copy = gml_body("dronline_files_seed"), gml_body("dronline_files_copy")
        self.assertEqual(re.findall(r"file_delete\((\w+)\)", seed), ["mark", "test"])
        self.assertEqual(re.findall(r"file_delete\((\w+)\)", copy), ["part", "to"])
        self.assertIn('var to = _dir + _name;\n    var part = _dir + "dronline_copying.tmp";', copy)
        # the mod's own files in the folder: names that nobody else uses there
        self.assertEqual(re.findall(r'= _dir \+ "([^"]*)"', seed + copy),
                         ["dronline_write_test.tmp", "dronline_copying.tmp"])
        # only a file that this copy made itself may be replaced
        self.assertIn("if (made != there)\n            return 0;", copy)
        # stopped at any point, the next start finds a missing file, never a wrong one or one it takes for somebody else's
        steps = ["made != there", "file_copy(_name, part)", "md5_file(part) != own", "file_delete(to)",
                 "if (file_exists(to))\n            return -1;", "ini_write_string(", "if (noted != own)\n            return -1;",
                 "file_rename(part, to)"]
        self.assertEqual(steps, sorted(steps, key=copy.index))
        # the hash is read back from the mark's file, not from the memory of the ini that is still open
        self.assertRegex(copy, r'ini_write_string\("copied", _name, own\);\s*ini_close\(\);\s*ini_open\(_mark\);\s*'
                               r'var noted = ini_read_string\("copied", _name, ""\);\s*ini_close\(\);\s*if \(noted != own\)')
        # an old file that could not be replaced is a failure, not a copy
        self.assertRegex(copy, r'var now = file_exists\(to\) \? md5_file\(to\) : "";\s*return \(now == own\) \? 1 : -1;\s*$')
        # the mark goes only after a pass that found nothing to copy, so the folder holds one state of the saves
        self.assertRegex(seed, r"for \(var turn = 0; copied > 0; turn\+\+\)")
        self.assertLess(seed.index("copied += did"), seed.index("file_delete(mark)"))
        self.assertRegex(seed, r'file_delete\(mark\);\s*if \(file_exists\(mark\)\)\s*return "',
                         "with the mark left behind, the next start would copy into the session's progress")
        self.assertLess(seed.index("dronline_files_write_test(mark)"), seed.index("directory_create("),
                        "without the mark an empty folder would count as finished")

    def test_the_patcher_uses_the_file_check(self):
        # from the syntax tree: the text of a call also stands in a comment or in a string
        steps = [s for s in ast.parse(inspect.getsource(dp.patch)).body[0].body if isinstance(s, (ast.Assign, ast.Expr))]
        self.assertIn("file_check(texts)", [ast.unparse(s.value) for s in steps])
        module = [s.value for s in steps if isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "module"]
        self.assertIn("number_gml", [n.id for v in module for n in ast.walk(v) if isinstance(n, ast.Name)])

    def test_the_video_ends_in_the_same_frame_everywhere(self):
        # The end of the video must come from the lockstep clock on every machine: never from the runner's own
        # video_end, and also where the video never started (Proton), so the start is sent before the end.
        self.assertIn("dronline_video_step();", gml_body("dronline_step"))
        step = gml_body("dronline_video_step")
        self.assertLess(step.index('"video_start"'), step.index('"video_end"'))
        self.assertIn("event_perform(ev_other, ev_async_social)", step)
        for real in ("video_get_status", "video_get_position", "video_get_duration", "async_load"):
            self.assertNotRegex(step, r"\b" + real + r"\b", "the end of the video must not depend on this PC's player")
        event = gml_body("dro_async_type")
        online = event[event.index("if (!dronline_ready())"):]
        self.assertRegex(online, r'if \(t == "video_end"\)\s*\{[^}]*return "";')


class ExtensionMatchesDll(unittest.TestCase):
    def test_gml_calls_are_registered_and_exported(self):
        used = set(re.findall(r"\b(drnet_\w+)\s*\(", GML))
        exports, registered = c_exports(), csx_functions()
        self.assertEqual(sorted(used - exports.keys()), [], "GML calls drnet functions that drnet.c does not export")
        self.assertEqual(sorted(used - registered.keys()), [], "GML calls drnet functions missing from add_extension.csx")

    def test_signatures_match(self):
        exports, registered = c_exports(), csx_functions()
        for name, sig in registered.items():
            with self.subTest(name=name):
                self.assertIn(name, exports, "registered in add_extension.csx but not exported by drnet.c")
                self.assertEqual(sig, exports[name], "return/argument types differ between drnet.c and add_extension.csx")

    def test_more_than_four_arguments_are_numbers(self):
        for name, (_, args) in csx_functions().items():
            if len(args) > 4:
                with self.subTest(name=name):
                    self.assertTrue(all(a == "D" for a in args),
                                    "GameMaker refuses DLL functions with more than 4 arguments unless all are numbers")


class SettingsMatch(unittest.TestCase):
    def test_drnet_options_are_known_to_the_dll(self):
        used = set(re.findall(r'\bdrnet_option\(\s*"(\w+)"', GML))
        body = DRNET_C[DRNET_C.index("EXPORT double drnet_option("):]
        body = body[:body.index("\n}\n")]
        known = set(re.findall(r'!strcmp\(name, "(\w+)"\)', body))
        self.assertTrue(used, "no drnet_option calls found in the GML")
        self.assertEqual(sorted(used - known), [], "the GML sets options that drnet.c silently ignores")

    def test_ini_keys_are_documented(self):
        keys = set(re.findall(r'\bini_read_(?:string|real)\(\s*"online"\s*,\s*"(\w+)"', GML))
        header = GML[:GML.index("function ")]
        self.assertGreater(len(keys), 10, "the [online] keys were not found in the GML")
        for key in sorted(keys):
            with self.subTest(key=key):
                self.assertRegex(INI_EXAMPLE, r"(?m)^;?\s*%s=" % key, "missing from config/dronline.ini.example")
                self.assertRegex(header, r"(?m)^//\s+%s\s*=" % key, "missing from the settings comment in scr_dronline.gml")


if __name__ == "__main__":
    unittest.main()
