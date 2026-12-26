"""Own camera (camera=own): the drawing code that would carry the own view into the game state, and what the patcher
does about it.

With camera=own, obj_time's Pre-Draw moves the view to the local character and its Post-Draw puts the shared camera
back (docs/DESIGN.md, "Players off screen"). The Draw Begin, Draw and Draw End events, the Pre-Draw and Post-Draw
events of other objects (and obj_time's own drawing code, but not its Post-Draw, where the restore comes first), and
the user events and scripts they run, all read the own view in between. That is fine for drawing, but not where the
value reaches the game state, which must be the same on every machine.

analyze() reads every such event line by line (the decompiler's output is regular enough for that) and lists:

  write    a camera is moved, or the view gets another camera (or one is destroyed), or obj_time, whose events put
           the shared camera back, stops (it is deactivated, destroyed or turned into another object)
  store    a value computed from the camera goes into the game state, or goes where the camera decides (an index or
           an instance chosen from it: global.slot[floor(camerax())] = 1)
  branch   state changes only when a condition on the camera holds (for example an object that culls itself when
           off screen and then advances a counter or calls random())

classified by what the state is: position, global, other instance (also any store inside a with-block), a data
structure (a write through an accessor such as m[? key], even through a local variable), a variable that some logic
reads, create, destroy, random, a call, or only drawn (a variable that nothing but drawing code reads, or that the
logic always sets itself before reading it: harmless). Inheritance counts: a parent's Draw event also runs for its
children, so the logic of the parent, its ancestors and its descendants can read what it stores. Everything that
drawing code runs right away is read too, and what it finds there counts for the drawing object, whose presence is what
Pre-Draw checks: the user events it runs (also through with (obj_x); event_user(n) with a number that is not written
out can run any of them), the events it runs through event_perform() (events_run; a run of obj_time's Pre-Draw or
Post-Draw, HOOKED, lists the object), the Destroy and Clean Up events of the instances it destroys (destroyed_objects),
the Pre-Create events (the values of the variable definitions) and the Create events of the instances it creates (and
their parents'), also of a copy (copied_objects), a parent's event through event_inherited(), and so on from each of
those. A script runs for the instance it is called for, so one called inside with (obj_x) runs these for obj_x (also
where those parentheses go on over several lines: with_scan), and one called in the parentheses, as in with
(scr_pick()), for the instance that runs the with. What runs for the instances of an object runs for its children's
too, each in its own version of the event. The object of a new instance is read from its argument (create_targets),
also through scripts that pass their own parameter on (a chain of them to its end), which are resolved where they are
called (unless the script sets that parameter itself). An instance the analysis can't name (other, a variable, also one
named obj_... that the game's code binds itself: is_object) could be any object, so its events can't be looked up: that
puts the object on the list, and so does an event that the analysis can't name. So does code that can deactivate
obj_time (stopped_objects), destroy it or turn it into another object: its Post-Draw and Begin Step, which put the
shared camera back, don't run then. A name read as receiver.name counts only where the receiver can be the object (its
family, other, a variable or an array element). A script or a method that returns a value computed from such a variable
carries it to its caller (returning_scripts). Everything that a call runs further down also decides whether the logic
sets a variable before it reads it (overwritten_first), and a variable that only drawing code reads counts as read by
logic where drawing code copies it into one that logic reads (drawn_only). A declaration of several variables reads as
one per name (statements), and what a for loop's header sets counts too. A static variable keeps what the first call of
its function put there, for whoever calls it later, so a camera value in one keeps the own camera off ("call static":
Body.read). A function made inside other code has local variables of its own (function_scopes). A camera value in a
struct or an array counts for the variable that gets it, also where it goes on over several lines (Body.read). A loop
is read with what its rounds leave for the next one, and one that the camera ends runs as often as the camera says
(Body.scan). A script that returns what a state-changing call gives (return instance_create(...)) changes state, and a
camera value in the arguments of a call that changes state counts also where the script stores something of its own
(Body.calls). What the scripts do is read again until nothing is added (script_info). script_execute(scr_x, ...) reads
as scr_x(...), on the same lines, as do script_execute_ext() and method_call() (direct_calls), and a call whose
arguments go on over several lines is read whole, where it starts (statement, joined_statements: also the camera in its
arguments). The default values of a function's parameters are the first lines of its body (function_lines,
signature_defaults).

A function kept in a variable runs too: a method (f = function() {...}, f = method(inst, function() {...}), and
function f() {...} in an instance's code: declared_function), or a script or method given to a variable (g = scr_x, g =
f, g = method(inst, f), also through other such variables: function_refs), called through its variable, also from the
scripts and functions it calls, and so on. What it makes, destroys and runs counts as above, from the function in the
variable that the call reads (calls_of, local_functions), run for the instance it is bound to, whose variables its
lines set (function_defs). A call through a variable changes state as the function in it does (spawn(camerax()) where
spawn = scr_spawn_at: script_info, held; self.spawn(...) also where a script is called spawn: fields). Where one reads
or moves the camera, that lists the object; for that a method is found by name, whichever object defines it. A function
passed to a script as an argument (a parameter), or kept in an array or a struct, is not followed. Where drawing code
runs one that script_execute() or method_call() gets from an expression (script_execute(k ? a : b)), or one that a
parameter holds (arg0(), or f() after f = arg0: function_refs), its object keeps the own camera off: any function could
run there.

Lines under a condition that holds only while the own camera is off (an open menu, a textbox, a battle: menu_guard) are
harmless, but only where the whole condition guarantees it, and not for a value that code running while the game draws
sets itself (DRAW_SETS, found by repeating the analysis until it adds nothing), by assignment or by its name
(global_sets).

camera_rules() then decides, per line and per object (decide(), which tools/scan_camera_draw.py prints too):

  * a variable read only by logic that never leaves its object (no positions, globals, other instances, new or
    destroyed instances, random numbers, sounds or data structures) may differ between machines: it is the object's
    own business (for example the alpha of the window border) and changes nothing else;
  * a value stored straight from a camera read, into a global, a data structure or a variable that some logic
    reads, is computed from the shared camera instead: the patcher wraps the right-hand side in
    dro_cam_o(dro_cam_s() ? (...) : 0), which puts the shared position back for that expression only (wrap_line;
    a line it can't rewrite counts as below);
  * anything else (positions, new instances, random numbers, camera moves, values that went through local variables
    or scripts first, targets chosen by the camera, state changed under a camera condition) puts the object on a
    list: while one of these objects exists, the own camera stays on the shared view (dro_cam_unsafe(), generated
    here). That is checked in Pre-Draw, so an object whose drawing code creates a listed object, or activates one
    (a deactivated instance doesn't count there), is listed too.

It is deliberately on the cautious side: a hit may be harmless, but a missed one would desync.
"""
import functools
import os
import re
from collections import defaultdict
from itertools import chain

CAM_READ = re.compile(
    r"\b(?:camerax|cameray|cameraxy)\s*\("
    r"|\bcamera_get_view_[xy]\s*\("
    r"|\b__view_get\s*\(\s*e__VW\.(?:XView|YView)\b"
    r"|\bview_[xy]view\b"
)
# a camera moved, or the view given another camera (or one destroyed): the restore in Post-Draw puts back only the
# camera that Pre-Draw moved, and only while the view still shows it, so a camera switched away from while the own
# view is on would keep the own position, and the game could switch back to it later. view_camera[i] = c is read by
# cam_write(), which matches the brackets of the index: one can hold brackets of its own (view_camera[views[0]] = c)
CAM_WRITE = re.compile(
    r"\bcamera_set_view_pos\s*\(|\bcamera_set_view_target\s*\(|\bcamera_destroy\s*\("
    r"|\b__view_set\s*\(\s*e__VW\.(?:XView|YView|Object|Camera)\b"
    r"|\bview_set_camera\s*\("
)
VIEW_CAMERA = re.compile(r"\bview_camera\s*\[")
ASSIGNED = re.compile(r"\s*=(?!=)")
# Not the drawing state (draw_set_*, gpu_set_*, surfaces), and not layer_x()/layer_y(): the game's parallax puts its
# layers where the view is with them, and no logic of Chapter 5 reads the position of a layer that drawing code moves.
BUILTIN_EFFECTS = [
    ("create", r"instance_create\w*|instance_copy|instance_change"),
    ("destroy", r"instance_destroy"),
    ("random", r"random|irandom|random_range|irandom_range|choose|randomi[sz]e|random_set_seed|dro_random\w*"
               r"|dro_irandom\w*|dro_choose|dro_randomize|array_shuffle\w*|ds_list_shuffle"),
    ("call", r"instance_activate\w*|instance_deactivate\w*|event_user|event_perform\w*"
             r"|room_(?:goto|restart|set|instance|add|assign|duplicate)\w*"
             r"|(?:dro_)?game_(?:change|end|restart|save|load|set_speed)\w*"
             r"|ds_(?:list|map|grid|queue|stack|priority)_(?:add|set|replace|delete|clear|insert|destroy|create|sort|copy"
             r"|read|push|pop|enqueue|dequeue|shuffle|change|multiply|mark)\w*"
             r"|array_(?:push|pop|insert|delete|resize|copy|sort|set|\w+_ext\b)\w*"
             r"|audio_play_sound\w*|snd_play\w*|mus_play\w*|snd_stop\w*|audio_stop\w*|dro_aud\w*"
             r"|path_(?:start|end|add|append|assign|change|clear|delete|duplicate|flip|insert|mirror|reverse|rescale"
             r"|rotate|set|shift)\w*|motion_set|motion_add|move_\w+|position_(?:change|destroy)|alarm_set"
             r"|variable_(?:instance|global)_set|(?:variable_)?struct_(?:set|remove)\w*|static_set"
             r"|layer_\w+_(?:x|y|create|destroy)|tilemap_set\w*|mp_(?:grid_(?:add|clear|create|destroy)|linear|potential)\w*"
             r"|(?:object|sprite)_set_\w+|sprite_(?:replace|assign|merge|delete)|camera_set_\w+|call_later|time_source_\w+"
             r"|buffer_(?:write|poke|fill|copy|seek|read|create|delete|resize|load|set)\w*|physics_\w+"
             r"|ini_(?:write|key_delete|section_delete)\w*|file_text_write\w*|(?:dro_)?file_(?:delete|copy|rename)"),
]
BUILTIN_RX = [(k, re.compile(r"\b(?:%s)\s*\(" % rx)) for k, rx in BUILTIN_EFFECTS]
ANY_EFFECT = re.compile(r"\b(?:%s)\s*\(" % "|".join(rx for _, rx in BUILTIN_EFFECTS))
# what the engine itself reads, also where no code does: it moves and animates an instance by its built-in variables,
# and the built-in global ones (room, score, keyboard_lastkey, ...) belong to every object
POSITION = {"x", "y", "xstart", "ystart", "xprevious", "yprevious", "hspeed", "vspeed", "speed", "direction",
            "gravity", "friction", "image_xscale", "image_yscale", "image_angle", "sprite_index", "mask_index",
            "visible", "depth", "solid", "persistent", "image_index", "image_speed", "path_position", "layer",
            "alarm", "timeline_index", "timeline_position", "timeline_running", "timeline_speed", "timeline_loop",
            "path_index", "path_speed", "path_positionprevious", "path_scale", "path_orientation", "path_endaction",
            "gravity_direction", "room", "room_speed", "room_persistent", "room_width", "room_height", "score", "lives",
            "health", "keyboard_key", "keyboard_lastkey", "keyboard_lastchar", "keyboard_string", "mouse_button",
            "mouse_lastbutton"}
ASSIGN_OPS = ("??=", "+=", "-=", "*=", "/=", "%=", "|=", "&=", "^=", "=")
NAME = re.compile(r"[A-Za-z_]\w*")
# an object's name, unless the game's code binds it as a variable (is_object())
OBJ_NAME = re.compile(r"obj_\w+")
# what makes such a name a variable of the game's code (bound_names()): an assignment to it (with var or static in
# front too, to an element of it, with an operator, ++ or --), a catch variable, a struct's member, a set by its name
# (SET_BY_NAME, BIND_BY_KEY), and a function's parameter (after BIND_FUNCTION)
BIND = re.compile(r"(?<!\w)(obj_\w+)(?:\s*\[(?:[^\[\]]|\[[^\[\]]*\])*\])*\s*(?:\?\?|[-+*/%|&^])?=(?!=)"
                  r"|(?<!\w)(obj_\w+)[ \t]*(?:\+\+|--)|(?:\+\+|--)[ \t]*(obj_\w+)\b"
                  r"|\bcatch\s*\(\s*(obj_\w+)|[{,]\s*(obj_\w+)\s*:")
# a setter that takes the variable's name: the first argument of variable_global_set(), the one after the receiver
# for the others. bound_names() reads the arguments with argument_spans(), so a receiver can hold calls and commas of
# its own (variable_instance_set(instance_find(obj_a, 0), "name", ...)).
SET_BY_NAME = re.compile(r"\b(variable_global_set|variable_instance_set|variable_struct_set|struct_set)\s*\(")
# struct[$ "name"] = ..., also with an operator, ++ or --. bound_names() looks for it where the strings are blanked,
# so the same text inside a string is no write, and reads the key (group 1) in the same place of the code as written.
BIND_BY_KEY = re.compile(r"\[\s*\$\s*(@?\"[^\"\n]*\")\s*\](?:\s*(?:\?\?|[-+*/%|&^])?=(?!=)|[ \t]*(?:\+\+|--))")
BIND_FUNCTION = re.compile(r"\bfunction\b[^(\n]*\(")
VAR_KW = re.compile(r"var\s+")
STATIC = re.compile(r"static\s+")
# what the value of a static variable can hold and still be the same whenever its function is called first
CONSTANT = re.compile(r"\bfunction\b.*|\b(?:true|false|undefined)\b")
# the rest of a declaration after a value over several lines: var a = {...}, b = f();
AFTER_LITERAL = re.compile(r"[}\]]\s*,\s*(?=[A-Za-z_]\w*\s*(?:=(?!=)|,|;|$))")
# an accessor writes into a data structure, or through a reference to an array or a struct: never into the variable
ACCESSOR = re.compile(r"\[\s*[?|#@$]")
CONTROL = re.compile(r"^(?:else\s+)?(?:if|while|for|switch|repeat|with|until)\s*\((?P<cond>.*)\)\s*;?$")
BRANCH = re.compile(r"(?:case\b.*|default\s*):$")
ELSE = re.compile(r"else\b")
RETURN = re.compile(r"return\b")
LOOP = re.compile(r"(?:else\s+)?(?:while|for|repeat|with)\b")
CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
# a call, and whether it names an instance (a dot before the name: self.f(), obj_x.f(), a[0].f())
QUALIFIED_CALL = re.compile(r"(\.\s*)?\b([A-Za-z_]\w*)\s*\(")
WORD = re.compile(r"\b[A-Za-z_]\w*\b")
BARE_WORD = re.compile(r"(?<![.\w])[A-Za-z_]\w*\b(?!\s*\.)")
# function name(...): a script at the top of a global script; a function of the instance in an object's event
FUNC_START = re.compile(r"^function\s+([A-Za-z_]\w*)\s*\(")
DRAW_EVENTS = ("Draw_0", "Draw_72", "Draw_73", "Draw_76", "Draw_77")
OBJ_EVENT = re.compile(r"^gml_Object_(?P<obj>.+)_(?P<ev>(?:Create|Destroy|Alarm|Step|Collision|Keyboard|Mouse|Other"
                       r"|Draw|KeyPress|KeyRelease|PreCreate|CleanUp|Gesture|Trigger)_\d+|Collision_\w+)$")
# leaving an object: positions, globals, other instances (dotted or through with), done on a line of logic
ESCAPE = re.compile(
    r"\bwith\s*\("
    r"|^\s*global\.\w+(?:\s*\[[^;]*?\])?\s*(?:=|\+=|-=|\*=|/=|%%=|\|=|&=|\^=)(?!=)"
    r"|^\s*(?:%s)\s*(?:=|\+=|-=|\*=|/=)(?!=)"
    r"|^\s*[A-Za-z_]\w*(?:\s*\[[^;]*?\])?\.\w+(?:\s*\[[^;]*?\])?\s*(?:=|\+=|-=|\*=|/=|%%=|\|=|&=|\^=)(?!=)"
    r"|(?:\+\+|--)\s*(?:global\.|[A-Za-z_]\w*\.)|(?:global\.\w+|[A-Za-z_]\w*\.\w+)\s*(?:\+\+|--)"
    % "|".join(sorted(POSITION) + [r"phy_\w+"]), re.M)
# checks that hold only while the own camera is off (it moves only while the players walk freely: no menu, textbox,
# cutscene or battle): an open Dark World menu, global.interact other than 0, a battle. menu_guard() accepts a
# condition that is one of these on its own or joined to others by && only.
MENU_TERM = re.compile(
    r"global\.menuno\s*(?:==\s*[1-9]\d*|>=\s*[1-9]\d*|>\s*\d+)"
    r"|global\.interact\s*==\s*(?P<interact>[1-9]\d*)"
    r"|global\.fighting(?:\s*(?:==\s*(?:1|true)|!=\s*(?:0|false)))?"
)
# what drawing code sets itself (filled by analyze()): drawing code runs after obj_time's Pre-Draw moved the view, so
# a check on a value it sets may hold in a later Draw event of the same frame while the own view is on. interact:
# the values it gives global.interact (None for one that is not a constant); menuno, fighting: whether it can give
# global.menuno a value above 0, or global.fighting one other than 0
DRAW_SETS = {"interact": set(), "menuno": False, "fighting": False}
MENU_SET = re.compile(r"\bglobal\.(interact|menuno|fighting)\s*(\+\+|--|\?\?=|[-+*/%|&^]=|=(?!=))\s*([^;\n]*)"
                      r"|(?:\+\+|--)\s*global\.(interact|menuno|fighting)\b")
MENU_GLOBALS = ("interact", "menuno", "fighting")
# a global set by its name: variable_global_set(name, value), and the instance and struct setters on global. A bare
# variable_global_set (not called there) is the function passed on, so it can set any global to anything.
GLOBAL_SETTER = re.compile(r"\bvariable_global_set\b"
                           r"|\b(?:variable_instance_set|variable_struct_set|struct_set)\s*\(\s*global\s*,")
STRING = re.compile(r"@?\"([^\"\\]*)\"|'([^'\\]*)'")
# what each object's drawing code creates and activates ("*": any object), and the parents (filled by analyze(), used
# by decide())
LAST_CREATES = {}
LAST_ACTIVATES = {}
LAST_PARENTS = {}
# the names with obj_ in front that the game's code binds as variables (bound_names(), filled by analyze())
BOUND = set()
SAFE_OPEN = "dro_cam_o(dro_cam_s() ? ("
SAFE_CLOSE = ") : 0)"


def call_args(expr, upto=None):
    """(name, argument text) for every call in an expression (that starts before position `upto`, where given), with
    nested parentheses matched."""
    out = []
    for m in CALL.finditer(expr):
        if upto is not None and m.start() >= upto:
            break
        depth, i = 0, m.end() - 1
        start = i + 1
        while i < len(expr):
            if expr[i] == "(":
                depth += 1
            elif expr[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        out.append((m.group(1), expr[start:i]))
    return out


def callee(expr, end):
    """What a call whose name ends at `end` runs, as written: f, inst.f, list[i].f, scr_near(a, b).f."""
    k, depth = end, 0
    while k and (depth or expr[k - 1] in "_.)]" or expr[k - 1].isalnum()):
        depth += (expr[k - 1] in ")]") - (expr[k - 1] in "([")
        k -= 1
    return expr[k:end]


def cam_write(s):
    """Whether the line moves a camera or gives the view another camera (CAM_WRITE), also through view_camera[i] = c
    with any index: the brackets are matched, so an index that holds brackets of its own counts too."""
    if CAM_WRITE.search(s):
        return True
    for m in VIEW_CAMERA.finditer(s):
        depth, k = 1, m.end()
        while k < len(s) and depth:
            depth += (s[k] == "[") - (s[k] == "]")
            k += 1
        if depth == 0 and ASSIGNED.match(s, k):
            return True
    return False


def call_keys(expr):
    """(name, key) for every call in an expression, where key is what script_info() has its summary under: the name,
    or "." + name for a call that names an instance (self.f(), obj_x.f()), which reads that instance's variable also
    where a script has the name (a bare f() calls the script)."""
    return [(m.group(2), "." + m.group(2) if m.group(1) else m.group(2)) for m in QUALIFIED_CALL.finditer(expr)]


def split_top(text, sep=","):
    """The parts of `text` between top-level `sep` characters (outside parentheses, brackets and braces)."""
    parts, depth, start = [], 0, 0
    for i, c in enumerate(text):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def unwrap(expr):
    """The expression without parentheses around the whole of it: ((a == 1)) -> a == 1, but (a) == (b) stays."""
    e = expr.strip()
    while e.startswith("(") and e.endswith(")"):
        depth = 0
        for k, c in enumerate(e):
            depth += (c == "(") - (c == ")")
            if depth == 0 and k < len(e) - 1:
                return e
        e = e[1:-1].strip()
    return e


def top_level_and(cond):
    """The parts of a condition joined by && (or `and`) at its top level; None when anything else joins parts there
    (||, or, ^^, xor, ?:), since then no single part has to hold."""
    c = unwrap(cond)
    parts, depth, start, i = [], 0, 0, 0
    while i < len(c):
        ch = c[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0:
            if c.startswith("&&", i):
                parts.append(c[start:i])
                i += 2
                start = i
                continue
            if c.startswith("||", i) or c.startswith("^^", i) or ch == "?":
                return None
            w = re.match(r"(and|or|xor)\b", c[i:]) if i == 0 or not (c[i - 1].isalnum() or c[i - 1] == "_") \
                else None
            if w:
                if w.group(1) != "and":
                    return None
                parts.append(c[start:i])
                i += 3
                start = i
                continue
        i += 1
    parts.append(c[start:])
    return [p.strip() for p in parts]


def menu_guard(cond):
    """True when a condition holds only while the own camera is off: one of its parts joined by && is a MENU_TERM
    (nothing negates or compares it further), for a value that no drawing code sets (DRAW_SETS)."""
    for part in top_level_and(cond) or ():
        m = MENU_TERM.fullmatch(unwrap(part))
        if not m:
            continue
        if m.group(0).startswith("global.menuno") and DRAW_SETS["menuno"]:
            continue
        if m.group(0).startswith("global.fighting") and DRAW_SETS["fighting"]:
            continue
        if m.group("interact") and ({m.group("interact"), None} & DRAW_SETS["interact"]):
            continue
        return True
    return False


def close_paren(text, i):
    """The position of the ) that closes the ( at text[i], or the end of the text when it ends first."""
    depth = 0
    for k in range(i, len(text)):
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return len(text)


def argument_spans(plain, start):
    """The arguments of the call whose ( is at plain[start], split at its top-level commas (split_top()), and where
    each one stands. `plain` has its strings blanked (strip_strings()), so a comma or a bracket inside a string
    doesn't split anything, and the same span of the code with its strings kept gives a string argument as it is
    written."""
    end = close_paren(plain, start)
    args, spans, pos = split_top(plain[start + 1:end]), [], start + 1
    for a in args:
        spans.append((pos, pos + len(a)))
        pos += len(a) + 1
    return args, spans


def global_sets(line):
    """(name, value) for every global that this line sets through a function (GLOBAL_SETTER), as far as it is one of
    MENU_GLOBALS: the name is None where the line doesn't name the global with a string (it can be any of them), and
    the value None where it can't be read (a function passed on)."""
    plain = strip_strings(line)     # same positions as the line, up to a // comment
    out = []
    for m in GLOBAL_SETTER.finditer(plain):
        start = plain.find("(", m.start())
        if m.group(0) == "variable_global_set" and (start < 0 or plain[m.end():start].strip()):
            out.append((None, None))
            continue
        skip = 0 if m.group(0) == "variable_global_set" else 1
        args, spans = argument_spans(plain, start)
        value = args[skip + 1].strip() if len(args) > skip + 1 else None
        lit = STRING.fullmatch(line[spans[skip][0]:spans[skip][1]].strip()) if len(args) > skip else None
        if lit is None:
            out.append((None, value))
        elif (lit.group(1) or lit.group(2)) in MENU_GLOBALS:
            out.append((lit.group(1) or lit.group(2), value))
    return out


def note_menu_sets(text):
    """Adds to DRAW_SETS what this code, which runs while the game draws, sets: by assignment, or through a function
    that sets a global by its name (global_sets, which needs the code with its strings); True when that added
    anything."""
    before = (set(DRAW_SETS["interact"]), DRAW_SETS["menuno"], DRAW_SETS["fighting"])

    def note(name, value):
        const = None
        if value is not None and re.fullmatch(r"-?\d+", value):
            const = int(value)
        elif value in ("true", "false"):
            const = int(value == "true")
        if name == "interact":
            DRAW_SETS["interact"].add(None if const is None else str(const))
        elif name == "menuno":
            DRAW_SETS["menuno"] |= const is None or const > 0
        else:
            DRAW_SETS["fighting"] |= const != 0
    for m in MENU_SET.finditer(strip_strings(text)):
        note(m.group(1) or m.group(4), m.group(3).strip() if m.group(2) == "=" else None)
    for line in text.split("\n"):
        for name, value in global_sets(line):
            for n in (name,) if name else MENU_GLOBALS:
                note(n, value)
    return before != (DRAW_SETS["interact"], DRAW_SETS["menuno"], DRAW_SETS["fighting"])


def strip_strings(text):
    """Blank out string literals and // comments, so names inside them don't count. Every other character keeps its
    place. A comment and an unclosed string end at the end of their line: whole entries go through here too."""
    out, q, i = [], None, 0
    while i < len(text):
        c = text[i]
        if c == "\n":
            q = None
            out.append(c)
        elif q:
            if c == "\\" and i + 1 < len(text) and text[i + 1] != "\n":
                out.append("  ")
                i += 2
                continue
            out.append(c if c == q else " ")
            if c == q:
                q = None
        elif c in "\"'":
            q = c
            out.append(c)
        elif text.startswith("//", i):
            end = text.find("\n", i)
            if end < 0:
                break
            i = end
            continue
        else:
            out.append(c)
        i += 1
    return "".join(out)


def strip_comments(text):
    """The code without its // comments, its strings kept as they are (strip_strings() blanks those too): with no
    comment left, strip_strings() of the result keeps every character in its place."""
    out, q, i = [], None, 0
    while i < len(text):
        c = text[i]
        if c == "\n":
            q = None
        elif q:
            if c == "\\" and i + 1 < len(text) and text[i + 1] != "\n":
                out.append(text[i:i + 2])
                i += 2
                continue
            if c == q:
                q = None
        elif c in "\"'":
            q = c
        elif text.startswith("//", i):
            end = text.find("\n", i)
            if end < 0:
                break
            i = end
            continue
        out.append(c)
        i += 1
    return "".join(out)


def declarations(s):
    """The statement as one declaration per name: var a, b = f(1, 2), c = b; gives var a, var b = f(1, 2) and var c = b,
    in the order they run (static ones too). Anything else is given back as it is."""
    d = DECLARED.match(s)
    names = [part.strip() for part in split_top(d.group(2))] if d else ()
    return [d.group(1) + " " + part for part in names if part] if len(names) > 1 else [s]


def statements(lines):
    """For each line (without its strings), its statements, stripped: a declaration as one per name (declarations()),
    also what comes after a value over several lines (var a = {...}, b = f(); where } is on a line of its own). Not
    where a parenthesis of the declaration is still open: there such a line belongs to the parameters of a function
    or to the arguments of a call."""
    out = []
    opened = []     # the declarations that can still go on: [indentation, parentheses left open, var or static]
    for line in lines:
        s = line.strip()
        ind = len(line) - len(line.lstrip(" "))
        parts = [s]
        while s and opened and (ind < opened[-1][0] or (ind == opened[-1][0] and s[0] not in "{}[]" and
                                                        not opened[-1][1])):
            opened.pop()
        if s and opened:
            here = ind == opened[-1][0] and not opened[-1][1]
            m = AFTER_LITERAL.match(s) if here else None
            opened[-1][1] += s.count("(") - s.count(")")
            if m:
                parts = declarations(opened[-1][2] + s[m.end():])
            elif here and s[0] in "}]":
                opened.pop()
        kw = VAR_KW.match(s) or STATIC.match(s)
        if kw:
            parts = declarations(s)
            opened.append([ind, s.count("(") - s.count(")"), kw.group(0)])
        out.append(parts)
    return out


class Assignment:
    """One `[var ]target op value[;]` line, read by match_assign: group() and span() for var, lhs, op and rhs, as a
    regular expression's match gives them."""

    def __init__(self, s, spans):
        self.s, self.spans = s, spans

    def group(self, name):
        a, b = self.spans[name]
        return None if a < 0 else self.s[a:b]

    def span(self, name):
        return self.spans[name]


def match_assign(s):
    """Reads `[var ]target op value[;]` from the start of s, or gives None (a comparison, a call, anything else).
    The target is a name followed by indexes and .name parts; brackets are matched, so nested indexes work. A scan
    from left to right instead of one regular expression, which would backtrack exponentially over consecutive
    indexes on a line that turns out not to be an assignment."""
    spans = {"var": (-1, -1)}
    i = 0
    m = VAR_KW.match(s)
    if m:
        spans["var"] = (0, m.end())
        i = m.end()
    m = NAME.match(s, i)
    if not m:
        return None
    start, i = i, m.end()
    while i < len(s):
        j = i
        while j < len(s) and s[j] in " \t":
            j += 1
        if j < len(s) and s[j] == "[":
            depth = 0
            while j < len(s):
                if s[j] == "[":
                    depth += 1
                elif s[j] == "]":
                    depth -= 1
                    if depth == 0:
                        break
                elif s[j] == ";":
                    return None
                j += 1
            if j >= len(s):
                return None
            i = j + 1
        elif s[i] == "." and NAME.match(s, i + 1):
            i = NAME.match(s, i + 1).end()
        else:
            break
    spans["lhs"] = (start, i)
    while i < len(s) and s[i] in " \t":
        i += 1
    op = next((o for o in ASSIGN_OPS if s.startswith(o, i)), None)
    if op is None or s.startswith("=", i + len(op)):
        return None
    spans["op"] = (i, i + len(op))
    i += len(op)
    while i < len(s) and s[i] in " \t":
        i += 1
    end = len(s.rstrip())
    if end > i and s[end - 1] == ";":
        end -= 1
    spans["rhs"] = (i, max(i, end))
    return Assignment(s, spans)


def match_step(s):
    """A ++ or -- statement (global.slot[i + 1]++), read like match_assign() reads target += 1, or None."""
    t = s.rstrip("; ")
    t = t[2:] if t.startswith(("++", "--")) else t[:-2] if t.endswith(("++", "--")) else ""
    m = match_assign(t.strip() + " += 1")
    return m if m and m.group("rhs") == "1" else None


def outside_index(target):
    """The target without what its brackets hold: a.b[c.d].e -> a.b[].e"""
    out, depth = [], 0
    for c in target:
        if c == "[":
            if depth == 0:
                out.append(c)
            depth += 1
        elif c == "]":
            depth = max(0, depth - 1)
            if depth == 0:
                out.append(c)
        elif depth == 0:
            out.append(c)
    return "".join(out)


def match_call_field(s):
    """instance_find(obj_x, 0).hp = 1, also op=, ++ and an index: (the call, the rest as match_assign() or match_step()
    reads it with `other` for the instance that the call gives), or ("", None)."""
    step = s[:2] if s.startswith(("++", "--")) else ""
    depth, cut = 0, 0
    for i, c in enumerate(s):
        depth += (c in "([") - (c in ")]")
        if c == "=" and depth == 0:
            break
        if c == ")" and depth == 0 and s[i + 1:i + 2] in (".", "["):
            cut = i + 1
    rest = step + ("other" if s[cut:cut + 1] == "." else "other.it") + s[cut:]
    m = (match_assign(rest) or match_step(rest)) if cut else None
    return (s[len(step):cut], m) if m else ("", None)


def place(target):
    """What decides where the target is: its indexes, and what stands before its last .name (not that name itself:
    global.row is one place, whatever a local variable row holds)."""
    depth, at = 0, -1
    for i, c in enumerate(target):
        depth += (c == "[") - (c == "]")
        if c == "." and depth == 0:
            at = i
    if at < 0:
        return target[len(_base(target)):]
    return target[:at] + re.sub(r"^\.\s*\w+", "", target[at:])


def writes_field(target):
    """True when the target writes a variable of some instance or struct (a .name part outside the brackets)."""
    return "." in outside_index(target)


def signature_end(lines, i):
    """The line where the parameter list of the function that starts on line i closes: default values can go on over
    several lines (arg1 = {x: 0, y: 0} as a struct over four)."""
    p = strip_strings(lines[i])
    m = FUNC_OPEN.search(p)
    k = i
    if m:
        depth = paren_depth(p[m.end() - 1:])
        while depth > 0 and k + 1 < len(lines):
            k += 1
            depth += paren_depth(lines[k])
    return k


def parameters(lines, i):
    """The names of the parameters of the function that starts on line i."""
    sig = strip_strings("\n".join(lines[i:signature_end(lines, i) + 1]))
    m = FUNC_OPEN.search(sig)
    names = split_top(sig[m.end():close_paren(sig, m.end() - 1)]) if m else ()
    return [n.group(0) for n in (NAME.match(p.strip()) for p in names) if n]


# a parameter with a default value: arg1 = 0
DEFAULT = re.compile(r"\s*([A-Za-z_]\w*)\s*=(?!=)(.*)", re.S)


def signature_defaults(lines, i):
    """The default values in the parameter list of the function that starts on line i, its first line included, each
    as name = value; on one line: a call that leaves the parameter out runs it, at the start of the function. A value
    keeps its strings (variable_global_set("menuno", 1) names the global it sets) and loses its // comments."""
    raw = strip_comments("\n".join(lines[i:signature_end(lines, i) + 1]))
    sig = strip_strings(raw)    # every character in its place, since raw has no comment left
    m = FUNC_OPEN.search(sig)
    out, pos = [], m.end() if m else 0
    for part in split_top(sig[m.end():close_paren(sig, m.end() - 1)]) if m else ():
        d = DEFAULT.match(part)
        if d:
            value = raw[pos + d.start(2):pos + len(part)]
            out.append("%s = %s;" % (d.group(1), " ".join(t.strip() for t in value.split("\n")).strip()))
        pos += len(part) + 1
    return out


def function_lines(lines, i, end):
    """The lines of the function that starts on line i and ends on line `end`, as the analysis reads them: its body
    after the parameter list, with the default values (signature_defaults()) as its first lines, where they run."""
    body = lines[signature_end(lines, i) + 1:end + 1]
    defaults = signature_defaults(lines, i)
    if not defaults or not body:
        return body
    at = 1 if body[0].strip() == "{" else 0
    ind = " " * (len(body[0]) - len(body[0].lstrip(" ")) + 4 * at)
    return body[:at] + [ind + d for d in defaults] + body[at:]


def split_functions(texts):
    """name -> (entry, parameters, body lines) for every top-level function of the global scripts. The body lines
    start with its default values (function_lines()), which a call that leaves a parameter out runs."""
    funcs = {}
    for entry, text in texts.items():
        if not entry.startswith("gml_GlobalScript_"):
            continue
        lines = text.split("\n")
        i = 0
        while i < len(lines):
            m = FUNC_START.match(lines[i])
            if not m:
                i += 1
                continue
            k = signature_end(lines, i)
            j = k + 1
            while j < len(lines) and lines[j] != "}":
                j += 1
            funcs[m.group(1)] = (entry, parameters(lines, i), function_lines(lines, i, j - 1))
            i = j + 1
    return funcs


class Region:
    """An open control region of Body.read(): its indentation, whether it runs by a camera condition (cam), and for a
    loop the number of its line (loop; 0 for a switch, None for any other). tainted is its function's set of local
    variables that hold a camera value, before what of it was there where the region begins, and cleared what a line
    in it gave a new value: that counts down to the region's end, or to its next branch (join())."""

    def __init__(self, ind, cam, loop, tainted):
        self.ind, self.cam, self.loop, self.tainted = ind, cam, loop, tainted
        self.before, self.cleared = frozenset(tainted), set()

    def join(self):
        """The other ways through the region did not run the lines that gave these a new value."""
        self.tainted |= self.cleared
        self.cleared.clear()


class Body:
    """One event or function, scanned line by line; a statement that goes on over lines as one, on its first line
    (joined_statements(): the arguments of a call are read whole, where the call starts), and a declaration of several
    variables as one per name (statements()).
    hits: (kind, line, target, text, via, direct); direct = the value comes straight from a camera read on that
    line (not through a local variable, a script's own stores or a camera condition), so wrapping the line's
    right-hand side in the shared camera is enough."""

    def __init__(self, lines, params, info, source=None, returning=()):
        # line number -> the lines joined into it
        self.lines, self.spans = joined_statements([strip_strings(l.rstrip()) for l in lines])
        self.params = set(params)
        self.info = info
        # what taints: the camera (default), or with `source` the names of instance variables that hold a value
        # computed from it (var_escapes), read by logic where the camera itself is the shared one; then `returning`
        # names the scripts and methods, and the variables holding one, that return a value computed from those
        self.source = source or CAM_READ
        self.var_mode = source is not None
        self.returning = set(returning)
        self.hits = []
        self.menu_lines = set()  # lines that run only while a menu, textbox, cutscene or battle is on
        self.cam_vars = set()    # instance variables this body sets from the camera or under a camera condition
        self.reads = self.writes = self.effects = self.returns = False

    def fn(self, name, key):
        return self.info.get(name, {}).get(key)

    def is_cam(self, expr, tainted):
        if self.source.search(expr) or any(w in tainted for w in WORD.findall(expr)):
            return True
        if self.var_mode:
            return any(n in self.returning for n in CALL.findall(expr))
        return any(self.fn(k, "returns") for _, k in call_keys(expr))

    def effect_calls(self, expr):
        """(kind, name, key) for every call on the line that changes state: key is what info has a script or a
        function kept in a variable under (call_keys()), None for a built-in function."""
        out = []
        for kind, rx in BUILTIN_RX:
            for m in rx.finditer(expr):
                out.append((kind, m.group(0).rstrip("( "), None))
        for name, key in call_keys(expr):
            if self.fn(key, "effects"):
                out.append(("call", name, key))
        return out

    def calls(self, n, s, expr, tainted, under):
        for name, key in call_keys(expr):
            # only the direct callee is named: a chain through recursive scripts would grow without end
            for kind, _, target, _, _, _ in (self.fn(key, "stores") or ()) if not self.var_mode else ():
                self.hits.append((kind, n, target, s, name, False))
        args = {}
        for name, text in call_args(expr):
            args.setdefault(name, []).append(text)
        # the camera can also choose which function runs (f = k ? scr_x : scr_y) or for which instance (inst.f())
        for m in CALL.finditer(expr):
            args[m.group(1)].append(callee(expr, m.end(1)))
        # a camera value that decides inside the expression (?:, &&, ||) whether a call runs gates that call
        gated = bool(re.search(r"\?|&&|\|\||\band\b|\bor\b", expr)) and self.is_cam(expr, tainted)
        under = under or gated
        for kind, name, key in self.effect_calls(expr):
            # also where the callee stores something itself (its stores above): scr_spawn_at(camerax()) makes its
            # instance where the camera is, however harmless what the script keeps for itself.
            # The camera has to reach this call's own arguments: draw_text(xx, y, f(z)) does not hand xx to f
            texts = args.get(name, [expr])
            arg_cam = any(self.is_cam(t, tainted) for t in texts)
            if under:
                self.hits.append(("branch", n, kind if kind != "call" else "call " + name, s, "", False))
            elif arg_cam:
                self.hits.append(("store", n, kind if kind != "call" else "call " + name, s, "", False))

    def scan(self):
        """Reads the body, again until nothing is added for the later rounds of its loops: what a round leaves in a
        local variable is there when the next one starts, and a loop that ends by the camera (break, exit, until)
        runs all its lines more or less often by it."""
        rounds = {}     # line of a loop -> (the local variables tainted by a round, [ends by the camera])
        while self.read(rounds):
            self.hits, self.menu_lines, self.cam_vars = [], set(), set()
            self.reads = self.writes = self.effects = self.returns = False
        return self

    def read(self, rounds):
        """One pass over the lines. True when it added to `rounds` (scan())."""
        args = {"argument", "argument_count"} | {"argument%d" % k for k in range(16)}
        # each function has its own local variables, also one made inside this code: scope -> (local, tainted)
        scope = function_scopes(self.lines)
        frames = {0: (args | self.params, set())}
        grew = False
        ctl = []                 # open control regions (Region)

        def region(cam, loop):
            """Opens a region on this line; a loop's round begins with what the round before leaves tainted."""
            names, ended = rounds.setdefault(n, (set(), [])) if loop else ((), ())
            tainted.update(names)
            ctl.append(Region(ind, cam or bool(ended), n if loop else loop, tainted))
            return ctl[-1]

        def close():
            """Closes the innermost region. True when a loop's round leaves something new for the next one."""
            r = ctl.pop()
            r.join()
            if not r.loop or r.tainted - r.before <= rounds[r.loop][0]:
                return False
            rounds[r.loop][0].update(r.tainted - r.before)
            return True

        def clear(name):
            """A new value for a local variable, not from the camera: for the rest of the region it is in."""
            if name in tainted:
                tainted.discard(name)
                if ctl and ctl[-1].tainted is tainted:
                    ctl[-1].cleared.add(name)

        def ends():
            """The camera decides how often the loops around this line run: the innermost for a break (none where it
            leaves a switch), all of this function for an exit or a return. True when that is new."""
            around = [r.loop for r in ctl if r.loop is not None and r.tainted is tainted]
            new = [x for x in (around[-1:] if s.startswith("break") else around) if x and not rounds[x][1]]
            for x in new:
                rounds[x][1].append(True)
            return bool(new)

        rest = False             # an exit under a camera condition: everything after it depends on that condition
        menu = []                # open menu-only regions (indent): the own camera is off whenever they run
        withs = []               # open with-blocks (indent): their assignments write other instances
        # scope -> (indent, what a camera value in it does) while inside a struct or an array over several lines
        literals = {}
        statics = set()          # (scope, name) of the static variables
        for n, line, s in [(n, line, s) for n, (line, parts) in enumerate(zip(self.lines, statements(self.lines)), 1)
                           for s in parts]:
            if not s:
                continue
            if scope[n - 1] not in frames:
                frames[scope[n - 1]] = (args | set(parameters(self.lines, scope[n - 1] - 1)), set())
            local, tainted = frames[scope[n - 1]]
            ind = len(line) - len(line.lstrip(" "))
            loop = None
            while ctl and (ind < ctl[-1].ind or (ind == ctl[-1].ind and s not in ("{", "}")
                                                 and not ELSE.match(s))):
                loop = ctl[-1].loop
                grew |= close()
            if ctl and (ind == ctl[-1].ind and ELSE.match(s) or BRANCH.match(s)):
                ctl[-1].join()
            while menu and (ind < menu[-1] or (ind == menu[-1] and s not in ("{", "}"))):
                menu.pop()
            while withs and (ind < withs[-1] or (ind == withs[-1] and s not in ("{", "}"))):
                withs.pop()
            in_menu = bool(menu)
            nxt = self.lines[n].strip() if n < len(self.lines) else ""
            under = rest or any(r.cam for r in ctl)
            keys = call_keys(s)
            if CAM_READ.search(s) or any(self.fn(k, "reads") for _, k in keys):
                self.reads = True
            if cam_write(s) or any(self.fn(k, "writes") for _, k in keys):
                self.writes = True
                via = next((c for c, k in keys if self.fn(k, "writes")), "")
                # following variables (var_escapes), a camera move counts where it uses one or runs under a
                # condition on one: it moves the shared camera, which every machine reads
                if not self.var_mode or under or self.is_cam(s, tainted):
                    self.hits.append(("write", n, "camera", s, via, False))
            if in_menu:
                self.menu_lines.add(n)
                self.menu_lines.update(self.spans.get(n, ()))
            if s == "do":
                region(False, True)
                continue
            m = CONTROL.match(s)
            if m:
                cond = m.group("cond")
                header = []
                for k, part in enumerate(split_top(cond, ";") if s.startswith("for") else ()):
                    # what the header of a for loop sets, in its first and its last part
                    for d in declarations(part.strip()) if k != 1 else ():
                        a = match_assign(d) or match_step(d)
                        if a and a.group("var"):
                            local.add(_base(a.group("lhs")))
                        if a and k == 0 and a.group("op") == "=" and a.group("lhs") in local:
                            # it runs before the condition is read: i = 0 there gives i a new value
                            if not self.is_cam(a.group("rhs"), tainted):
                                clear(a.group("lhs"))
                        if a:
                            header.append(a.group("lhs"))
                r = region(self.is_cam(cond, tainted),
                           True if LOOP.match(s) else 0 if s.startswith("switch") else None)
                # a while or a for loop reads its condition again with what a round leaves
                again = re.match(r"(?:else\s+)?(?:while|for|until)\b", s)
                r.cam = r.cam or bool(again) and self.is_cam(cond, tainted)
                cam = r.cam
                if cam and s.startswith("until") and loop and not rounds[loop][1]:
                    rounds[loop][1].append(True)
                    grew = True
                for target in dict.fromkeys(header):
                    # what the header leaves in its variables depends on every part of it
                    if _base(target) in local and not writes_field(target):
                        if cam or under:
                            tainted.add(_base(target))
                        continue
                    self.effects = True
                    if cam or under:
                        if withs and not writes_field(target) and not target.startswith("global."):
                            target = "other." + target
                        self.hits.append(("branch", n, target, s, "", False))
                if s.startswith("with") and not re.match(r"^\s*(?:self|id)\s*$", cond):
                    withs.append(ind)
                # only an if whose whole condition guarantees the menu (not else if, a loop or a with-block)
                if s.startswith("if") and menu_guard(cond):
                    menu.append(ind)
                if self.effect_calls(cond):
                    self.effects = True
                # a loop's condition, and the last part of a for loop, run as often as its rounds
                often = under or bool(again) and r.cam
                for k, part in enumerate(split_top(cond, ";") if s.startswith("for") else [cond]):
                    self.calls(n, s, part, tainted, under if k == 0 and s.startswith("for") else often)
                continue
            if s.rstrip(";") in ("continue", "break") and under:
                rest = True
                grew |= s.startswith("break") and ends()
                continue
            if s.rstrip(";") == "exit" or RETURN.match(s):
                # a script returns a camera value when it returns one, answers under a camera condition, or
                # returns an instance variable it set from the camera (instance variables count as bare names)
                if RETURN.match(s) and (self.is_cam(s[6:], tainted) or under or
                                        any(w in self.cam_vars for w in BARE_WORD.findall(s[6:]))):
                    self.returns = True
                if under:
                    rest = True
                    grew |= ends()
                    self.hits.append(("branch", n, "exit", s, "", False))
                if RETURN.match(s):
                    # return instance_create(px, 0, obj_x): the script changes state with what its caller passes
                    if self.effect_calls(s[6:]):
                        self.effects = True
                    self.calls(n, s, s[6:], tainted, under)
                    if s[6:].strip() in ("{", "[") or (not s[6:].strip() and nxt in ("{", "[")):
                        literals[scope[n - 1]] = (ind, None)
                continue
            literal = literals.get(scope[n - 1])
            if literal and (ind > literal[0] or (ind == literal[0] and s[0] in "{[}]")):
                if self.is_cam(s, tainted) or (literal[1] is None and
                                               any(w in self.cam_vars for w in BARE_WORD.findall(s))):
                    if literal[1] is None:
                        self.returns = True
                    elif isinstance(literal[1], str):
                        tainted.add(literal[1])
                    elif literal[1] not in self.hits:
                        self.hits.append(literal[1])
                        self.cam_vars.add(_base(literal[1][2]))
                if self.effect_calls(s):
                    self.effects = True
                self.calls(n, s, s, tainted, under)
                if ind == literal[0] and s[0] in "}]":
                    del literals[scope[n - 1]]
                continue
            literals.pop(scope[n - 1], None)
            d = DECLARED.match(s)
            if d and NAME.fullmatch(d.group(2)):
                # var left; without a value: later assignments to it set a local variable. Its taint stays as it is.
                if d.group(1) == "var":
                    local.add(d.group(2))
                else:
                    statics.add((scope[n - 1], d.group(2)))
                continue
            static = STATIC.match(s)
            m = match_assign(s[static.end():] if static else s)
            step = None if m else match_step(s)     # its value stays its own: only the target or a branch counts
            m, call = m or step, ""
            if not m and (")." in s or ")[" in s):
                call, m = match_call_field(s)       # what the call gives is another instance, chosen by its arguments
            opens = m and (m.group("rhs").rstrip().endswith(("{", "[")) or
                           (not m.group("rhs").strip() and nxt in ("{", "[")))
            if m:
                lhs, rhs, op = m.group("lhs"), m.group("rhs"), m.group("op")
                base = _base(lhs)
                tail = lhs[len(base):]
                field = writes_field(lhs)
                accessor = bool(ACCESSOR.search(lhs))
                cam = self.is_cam(rhs, tainted) or (op != "=" and not step and self.is_cam(lhs, tainted))
                # the target itself can depend on the camera: an index (global.slot[floor(camerax())] = 1) or the
                # instance written to (inst.x = 1, where inst was found at the camera). Computing the value from
                # the shared camera does not change where it goes, so such a line is never just wrapped.
                tgt = self.is_cam(place(lhs), tainted) or self.is_cam(call, tainted)
                if self.effect_calls(rhs) or self.effect_calls(tail):
                    self.effects = True
                self.calls(n, s, rhs, tainted, under)
                if call:
                    self.calls(n, s, call, tainted, under)
                if CALL.search(tail):
                    self.calls(n, s, ACCESSOR.sub("[", tail), tainted, under)
                if static:
                    statics.add((scope[n - 1], base))
                    if not opens and not NAME.search(CONSTANT.sub("", rhs)):
                        continue
                elif (m.group("var") or (base in local and not field)) and not accessor:
                    local.add(base)
                    if opens:
                        literals[scope[n - 1]] = (ind, base)
                    if cam or tgt or under:
                        tainted.add(base)
                    elif op == "=" and "[" not in lhs and not opens:
                        # inside a branch or a loop only down to its end: the other path keeps the camera's value.
                        # A literal over several lines can still read the old value: s = { k: s.k }
                        clear(base)
                    continue
                self.effects = True
                if (cam or tgt or under) and not field and not accessor and not withs:
                    self.cam_vars.add(base)
                target = lhs if not withs or field or lhs.startswith("global.") else "other." + lhs
                if (scope[n - 1], base) in statics and not field and not accessor:
                    target = "call static"      # kept for whoever calls the function later
                if opens:
                    literals[scope[n - 1]] = (ind, ("store", n, target, s, "", False))
                if cam or tgt or under:
                    direct = (cam and not tgt and not under and not any(w in tainted for w in WORD.findall(rhs))
                              and not (op != "=" and self.is_cam(lhs, tainted))
                              and s.endswith(";") and ";" not in s[:-1] and n not in self.spans)
                    self.hits.append(("store" if cam or tgt else "branch", n, target, s, "", direct))
                continue
            if self.effect_calls(s):
                self.effects = True
            self.calls(n, s, s, tainted, under)
        while ctl:
            grew |= close()
        return grew


def script_info(funcs, held=(), fields=()):
    """Fixpoint over the scripts: which ones read or move the camera, return a value computed from it, change state,
    and what camera-derived state they store themselves (in the caller's scope). `held` names the variables whose call
    runs a function that changes state (analyze()): a call of one changes state like a call of such a script.
    `fields` the same for a call that names an instance (self.f(), obj_x.f()), which reads the variable also where a
    script has that name: under "." + name (call_keys()).
    The scripts are read again until nothing is added, with no limit on the passes: a pass only adds (a flag, or a
    store by kind, target and callee), and each one that is not the last adds something, of which the scripts' code
    holds only so many. So this always ends, and only where every summary is complete (a chain of scripts can take
    a pass per script)."""
    info = {name: {"reads": False, "writes": False, "effects": False, "returns": False, "stores": []}
            for name in funcs}
    for name in held:
        info.setdefault(name, {"reads": False, "writes": False, "effects": True, "returns": False, "stores": []})
    for name in fields:
        info["." + name] = {"reads": False, "writes": False, "effects": True, "returns": False, "stores": []}
    known = {name: set() for name in funcs}     # (kind, target, via) of the stores in info
    changed = True
    while changed:
        changed = False
        for name, (_, params, lines) in funcs.items():
            b = Body(lines, params, info).scan()
            for h in b.hits:
                key = (h[0], h[2], h[4])
                if h[2] != "exit" and key not in known[name]:
                    known[name].add(key)
                    info[name]["stores"].append(h)
                    changed = True
            new = {"reads": b.reads, "writes": b.writes, "effects": b.effects or b.writes, "returns": b.returns}
            for k, v in new.items():
                if v and not info[name][k]:
                    info[name][k] = True
                    changed = True
    return info


def family(obj, parents, children):
    """The object, its ancestors and its descendants: whose logic can see what this object's events store."""
    out, todo = {obj}, [obj]
    p = parents.get(obj)
    while p and p not in out:
        out.add(p)
        p = parents.get(p)
    while todo:
        o = todo.pop()
        for c in children.get(o, ()):
            if c not in out:
                out.add(c)
                todo.append(c)
    return out


def value_lines(lines, i):
    """The lines after line i that belong to a struct or an array that it gives a variable (without their strings)."""
    s = strip_strings(lines[i]).rstrip()
    k, ind = i + 1, len(s) - len(s.lstrip(" "))
    if s.endswith(("{", "[", "=")):
        while k < len(lines) and (lines[k].strip() in ("", "{", "[") or
                                  len(lines[k]) - len(lines[k].lstrip(" ")) > ind):
            k += 1
    return strip_strings("\n".join(lines[i + 1:k]))


def overwritten_first(name, bodies, runs):
    """True when every body that uses `name` sets it first: its first line that mentions the name, or calls code that
    does, is an unconditional assignment at the top of the body (indentation 0; also the first part of a for loop's
    header) whose value does not read the name. Then a value that drawing code leaves in it never reaches that logic.
    runs(call, field) gives the words of everything that a call runs, also further down (analyze())."""
    rx = re.compile(r"\b%s\b" % re.escape(name))

    def uses(text):
        return bool(rx.search(text)) or any(name in w for call in call_pairs(text) for w in runs(*call))

    for lines in bodies:
        for i, line in enumerate(lines):
            t = strip_strings(line.rstrip())
            if not t.strip() or not uses(t):
                continue
            c = CONTROL.match(t) if t.startswith("for") else None
            m = match_assign(split_top(c.group("cond"), ";")[0].strip() if c else t.strip())
            if (len(t) - len(t.lstrip(" "))) == 0 and m and not m.group("var") and m.group("op") == "=" \
                    and m.group("lhs") == name and not uses(m.group("rhs")) and not uses(value_lines(lines, i)):
                break
            return False
    return True


def returning_scripts(names, rx, info, scripts):
    """The names whose call returns a value computed from the instance variables `names`: scripts (they run in the
    caller's scope, so they read the caller's variables), also through other such calls; the methods (functions kept
    in variables, not followed) whose bodies mention one of the names or make such a call; and the variables that hold
    one of these. scripts = (funcs, words, script_calls, method_words, method_calls, refs)."""
    if not scripts:
        return set()
    funcs, words, script_calls, method_words, method_calls, refs = scripts
    out = set()
    fresh = {m for m, w in method_words.items() if w & names}
    todo = {f for f in funcs if words[f] & names}
    while True:
        out |= fresh
        # a script that calls one of them can return its value too (looked at again if it was before)
        todo |= {f for f in funcs if script_calls[f] & fresh and f not in out}
        new = {f for f in sorted(todo)
               if Body(funcs[f][2], funcs[f][1], info, source=rx, returning=out).scan().returns}
        new |= {m for m, c in method_calls.items() if c & fresh}
        new |= {v for v, held in refs.items() if any(t in fresh for _, t in held)}
        fresh, todo = new - out, set()
        if not fresh:
            return out


def var_escapes(seeds, bodies, info, dotted, grown=None, scripts=None):
    """True when an instance variable in `seeds` (holding a value computed from the camera) can reach state outside
    its object through `bodies` (all events of the object's family and the scripts they call, which run in the
    object's scope): a position, a global, another instance, a new or destroyed instance, random numbers, a sound, a
    data structure, a camera move that uses it, or a call that changes state with it. Variables assigned from it are
    followed, and so are the values of scripts that return it (`scripts`, see returning_scripts)."""
    names = set(seeds)
    for _ in range(20):
        if names & dotted:
            return True
        rx = re.compile(r"\b(?:%s)\b" % "|".join(sorted(re.escape(v) for v in names)))
        returning = returning_scripts(names, rx, info, scripts)
        grew = False
        for lines in bodies:
            b = Body(lines, (), info, source=rx, returning=returning).scan()
            for kind, n, target, s, via, direct in b.hits:
                if target == "exit":
                    continue
                base = _base(target)
                if target.startswith(("global.", "call ")) or target in ("create", "destroy", "random", "camera") \
                        or writes_field(target) or ACCESSOR.search(target) or engine_reads(base):
                    return True
                if base not in names:
                    names.add(base)
                    grew = True
        if not grew:
            if grown is not None:
                grown.update(names)
            return False
    return True


def analyze(texts, parents=None):
    """[(label, entry, object, [(kind, line, what, text, via, direct)])] for every Draw-time event with a hit, where
    `what` is the class of the state it reaches (see the module docstring)."""
    parents = parents or {}
    children = defaultdict(set)
    for c, p in parents.items():
        children[p].add(c)
    DRAW_SETS["interact"] = set()
    DRAW_SETS["menuno"] = DRAW_SETS["fighting"] = False
    BOUND.clear()
    BOUND.update(bound_names(texts))
    # script_execute(scr_x, a) reads as scr_x(a) from here on (the line numbers stay; the patcher changes the code it
    # was given, not this copy)
    texts = {e: direct_calls(t) for e, t in texts.items()}
    funcs = split_functions(texts)
    script_names = {name: set(CALL.findall(strip_strings("\n".join(lines)))) for name, (_, _, lines) in funcs.items()}
    calls = {name: names & set(funcs) for name, names in script_names.items()}
    words = {name: set(WORD.findall(strip_strings("\n".join(lines)))) for name, (_, _, lines) in funcs.items()}
    func_escapes = {name: bool(ESCAPE.search(strip_strings("\n".join(lines)))
                               or ANY_EFFECT.search(strip_strings("\n".join(lines))))
                    for name, (_, _, lines) in funcs.items()}

    def closure(names):
        seen, todo = set(), list(names)
        while todo:
            f = todo.pop()
            if f not in seen and f in funcs:
                seen.add(f)
                todo.extend(calls[f])
        return seen

    methods = method_bodies(texts)
    method_set = set(methods)
    # the calls in each script and method, and whether they name an instance (calls_of)
    script_pairs = {name: call_pairs(strip_strings("\n".join(lines))) for name, (_, _, lines) in funcs.items()}
    method_pairs = {m: call_pairs(strip_strings("\n".join("\n".join(b) for b in bodies)))
                    for m, bodies in methods.items()}
    refs, handed = function_refs(texts, method_set, set(funcs))
    reached_cache = {}

    def reached(name, field=False, either=False):
        """What a call of `name` runs, as far as the analysis reads it only in part: ("method", m) for a method (a
        function kept in a variable) and ("ref", s) for a script called through a variable (refs), also further down,
        through the scripts and methods that those call; ("script", s) for a script called by its name on the way.
        field: the call names an instance (self.f(), obj_x.f()), so it reads the variable even where a script has
        that name; either: such a call counts for that script as well."""
        key = (name, field, either)
        if key not in reached_cache:
            out, seen, todo = set(), set(), [(name, field)]
            while todo:
                n, fld = todo.pop()
                if (n, fld) in seen:
                    continue
                seen.add((n, fld))
                if n in funcs and (either or not fld):
                    out.add(("script", n))
                    todo.extend(script_pairs[n])
                    if not fld:
                        continue
                if n in method_set:
                    out.add(("method", n))
                    todo.extend(method_pairs[n])
                for kind, t in refs.get(n, ()):
                    out.add(("ref" if kind == "script" else "method", t))
                    todo.extend(script_pairs[t] if kind == "script" else method_pairs[t])
            reached_cache[key] = out
        return reached_cache[key]

    method_words = {name: set(WORD.findall(strip_strings("\n".join("\n".join(b) for b in bodies))))
                    for name, bodies in methods.items()}

    def run_words(name, field):
        """The words of each function that a call of `name` runs (reached(); field: the call names an instance)."""
        return [method_words[t] if kind == "method" else words[t] for kind, t in reached(name, field, True)]

    def scripts_run(text):
        """The scripts that the calls in this code run, also through variables, methods and other scripts."""
        return {t for name, field in call_pairs(text) for kind, t in reached(name, field, True) if kind != "method"}

    def changes(name, field, info, method_scans):
        """A call of `name` runs a function that changes state (reached(); field: the call names an instance)."""
        return any(any(s.effects or s.writes for s in method_scans[t]) if kind == "method" else info[t]["effects"]
                   for kind, t in reached(name, field))

    # A call of a variable whose function changes state (a method, or a script given to it) changes state too, like a
    # call of such a script: spawn(camerax()) where spawn = scr_spawn_at. So does a script or a method that makes such
    # a call: script_info() and the methods are read again until nothing is added (held). A call that names an
    # instance (self.spawn(...)) reads the variable also where a script has that name (fields).
    holders = sorted(method_set | set(refs))
    held, fields = set(), set()
    while True:
        info = script_info(funcs, held, fields)
        method_scans = {m: [Body(b, (), info).scan() for b in bodies] for m, bodies in methods.items()}
        grown = {n for n in holders if n not in funcs and changes(n, False, info, method_scans)}
        grown_fields = {n for n in holders if changes(n, True, info, method_scans)}
        if grown <= held and grown_fields <= fields:
            break
        held |= grown
        fields |= grown_fields

    # For what a function kept in a variable makes, destroys and runs, whose variable it is matters too: by name alone,
    # every object's method of a common name (clean_up) would count for each object that calls its own.
    fdefs = function_defs(texts, set(funcs))
    functions_cache = {}

    def functions(name, obj):
        """(lines, runs_for) for the bodies that a call of `name`, a variable that holds a function, can run when the
        call reads that variable of an instance of obj (None: one the analysis can't name): the functions put into the
        variable of obj's family (family(): its ancestors' and descendants' too) or of any instance (function_defs:
        owner None), also through other variables (name = g: g of the instance that function_defs gives, and name =
        self.g the variable g also where a script has that name); every function of that name where obj is None.
        runs_for is the instance the body runs for, as function_defs binds it: VAR, the instance whose variable the
        call reads; CALLER, the one that makes the call (a script given to a variable runs like a call of it, unless
        method() binds it, and so does a function declared as function name(...) in an instance's code); an object;
        or "?" where the analysis can't name it. A function bound to the instance whose variable it is runs, where the
        analysis can't name that instance, for one of the object whose code made it (the owner), where that is
        named."""
        key = (name, obj)
        if key not in functions_cache:
            # (variable, whose variable it is, what an outer method() binds it to), the instances as the call sees them
            out, todo, seen = [], [(name, VAR, None)], set()
            while todo:
                item = todo.pop()
                if item in seen:
                    continue
                seen.add(item)
                n, holder, bound = item
                o = obj if holder == VAR else (None if holder == "?" else holder)
                fam = family(o, parents, children) if o else None
                for owner, kind, value in fdefs.get(n, ()):
                    if fam is not None and owner is not None and owner not in fam:
                        continue    # another object's own variable
                    if kind == "body" or (value[0] in funcs and not value[3]):
                        # a method, or a script: that runs for its caller, unless method() binds it
                        if kind == "body":
                            body, b = value
                        else:
                            body, b = script_lines[value[0]], value[2] or CALLER
                        if bound:
                            run = bound
                        elif b != VAR:
                            run = b
                        else:
                            run = holder if o else (owner or "?")
                        out.append((body, run))
                    else:
                        other, h, b = value[:3]
                        todo.append((other, holder if h == VAR else h, bound or (holder if b == VAR else b)))
            functions_cache[key] = out
        return functions_cache[key]
    # scripts that make an instance of an object their caller passes (the game's instance_create is one): the
    # argument positions, so that a call names the object. Read again until nothing is added, with no limit on the
    # passes (each one that is not the last adds a position, and there are only so many), so a chain of such scripts
    # is followed to its end, however long
    wrappers = {f: set() for f in funcs}
    grew = True
    while grew:
        grew = False
        for f, (_, params, lines) in funcs.items():
            for r in create_targets("\n".join(lines), params, wrappers):
                if isinstance(r, int) and r not in wrappers[f]:
                    wrappers[f].add(r)
                    grew = True

    obj_entries = defaultdict(list)   # object -> all its code entries
    for entry in texts:
        m = OBJ_EVENT.match(entry)
        if m:
            obj_entries[m.group("obj")].append(entry)
    logic = defaultdict(set)     # object -> names its non-Draw events and their scripts use
    escapes = defaultdict(bool)  # object -> its logic changes state outside the object
    dotted_by = defaultdict(set)  # name -> what it is read through as receiver.name outside drawing
    for entry, text in texts.items():
        m = OBJ_EVENT.match(entry)
        if m and m.group("ev").startswith("Draw_"):
            continue
        t = "\n".join(strip_strings(l) for l in text.split("\n"))
        for recv, name in DOT_READ.findall(t):
            dotted_by[name].add(recv or "?")
        if m:
            obj = m.group("obj")
            fs = scripts_run(t)
            logic[obj].update(WORD.findall(t))
            for f in fs:
                logic[obj].update(words[f])
            if ESCAPE.search(t) or ANY_EFFECT.search(t) or any(func_escapes[f] for f in fs):
                escapes[obj] = True
    LAST_PARENTS.clear()
    LAST_PARENTS.update(parents)
    reach_cache, runs_cache, made_in = {}, {}, {}
    script_lines = {f: [strip_strings(line) for line in lines] for f, (_, _, lines) in funcs.items()}

    def reach_parts(entry):
        """The code that runs with this entry: its lines outside menu-only regions (the own camera is off while they
        run), and the scripts those lines call."""
        if entry not in reach_cache:
            lines = texts[entry].split("\n")
            menu_lines = Body(lines, (), info).scan().menu_lines
            raw = [line for k, line in enumerate(lines, 1) if k not in menu_lines]
            live = "\n".join(strip_strings(line) for line in raw)
            # the same lines with their strings too (note_menu_sets reads variable_global_set("menuno", ...))
            reach_cache[entry] = (live, sorted(closure(set(CALL.findall(live)) & set(funcs))), "\n".join(raw))
        return reach_cache[entry][:2]

    def reach_of(entry):
        live, fs = reach_parts(entry)
        return "\n".join([live] + ["\n".join(script_lines[f]) for f in fs])

    def runs_any(code):
        """Whether the code calls a function that could be any: one given by an expression or held by a parameter
        (DISPATCH), or by a variable that got it from one of these (handed). A bare call of a script's name runs the
        script, unless the function it is in has a local variable of that name: then what that holds, read as any."""
        calls = [(k, *c) for k, line in enumerate(code.split("\n")) for c in QUALIFIED_CALL.findall(line)]
        if DISPATCH.search(code) or any(name in handed and (dot or name not in funcs) for _, dot, name in calls):
            return True
        shadowed = [(k, name) for k, dot, name in calls if not dot and name in funcs]
        scope, declared, _ = local_functions(code.split("\n")) if shadowed else ((), (), ())
        return any((scope[k], name) in declared for k, name in shadowed)

    @functools.lru_cache(None)
    def script_runs_any(f):
        return runs_any("\n".join(script_lines[f]))

    def runs_of(entry):
        """(events run, destroyed instances, made objects, copies, activated objects, stopped instances, whether it
        runs a function that could be any: runs_any()) of the entry's code (reach_parts), with each script and each
        function kept in a variable that it calls read for the instance it runs for (receivers(), functions()), not as
        the entry's own code: events_run(),
        destroyed_objects(), the objects whose instances it makes (create_targets), "?" for one it can't name,
        copied_objects(), activated_objects() and stopped_objects(). An object that a script's parameter names is
        decided where the script is called; one that a parameter of a function kept in a variable names can't be."""
        if entry not in runs_cache:
            live, fs = reach_parts(entry)
            m = OBJ_EVENT.match(entry)
            followed = []
            pairs = receivers(live, script_lines, functions, m.group("obj") if m else None, followed)
            made = {"?" if isinstance(r, int) else r for r in create_targets(live, (), wrappers)}
            any_function = runs_any(live) or any(script_runs_any(f) for f in fs)
            for kind, x in followed:
                any_function = any_function or (script_runs_any(x) if kind == "script" else runs_any("\n".join(x)))
                if kind == "script":
                    if x not in made_in:
                        made_in[x] = {r for r in create_targets("\n".join(funcs[x][2]), funcs[x][1], wrappers)
                                      if not isinstance(r, int)}
                    made |= made_in[x]
                else:
                    made |= {"?" if isinstance(r, int) else r for r in create_targets("\n".join(x), (), wrappers)}
            runs_cache[entry] = (events_run(pairs), destroyed_objects(pairs), made, copied_objects(pairs),
                                 activated_objects(pairs), stopped_objects(pairs), any_function)
        return runs_cache[entry]

    def chain_of(o):
        out = []
        while o and o not in out:
            out.append(o)
            o = parents.get(o)
        return out

    def creation(o):
        """The entries that make an instance of o: Pre-Create (the values of the object's variable definitions, set
        before Create runs) and Create, its own and its ancestors'."""
        return [e for ev in ("PreCreate_0", "Create_0") for e in ("gml_Object_%s_%s" % (c, ev) for c in chain_of(o))
                if e in texts]

    def event_entry(o, ev):
        """The entry that runs event `ev` for an instance of o: its own, or the nearest ancestor's."""
        return next((e for e in ("gml_Object_%s_%s" % (c, ev) for c in chain_of(o)) if e in texts), None)

    def event_entries(o, ev):
        """The entries that run event `ev` (events_run()) for an instance of o: "Other_user" stands for every user
        event, "Type_*" for every event of that type that o or an ancestor has."""
        if ev == "Other_user":
            evs = ["Other_%d" % k for k in range(10, 26)]
        elif ev.endswith("_*"):
            evs = sorted({OBJ_EVENT.match(e).group("ev") for c in chain_of(o) for e in obj_entries.get(c, ())
                          if OBJ_EVENT.match(e).group("ev").startswith(ev[:-1])})
        else:
            evs = [ev]
        return [e for e in (event_entry(o, v) for v in evs) if e]

    def below(o):
        """o and its descendants: what runs for the instances of o (with (o), instance_destroy(o), or the code's own
        instance, which can be a child) runs for its children's instances too, each in its own version."""
        out, todo = [], [o]
        while todo:
            c = todo.pop(0)
            if c not in out:
                out.append(c)
                todo.extend(sorted(children.get(c, ())))
        return out

    def traverse():
        """(events, unknown): the Draw-time events and everything they run right away, as (label, entry, owner:
        whose variables the code writes, trigger: whose presence), and per (drawing object, UNNAMED, ANY_FUNCTION,
        HOOK_RUN or TIME_OFF) what lists it with no line of its own to show, as (kind, what, where): instances and
        events it can't name, functions given by an expression or a parameter, runs of obj_time's Pre-Draw or Post-Draw
        (HOOKED), where the patcher's calls move the camera, and code that stops obj_time (stopped_objects(), or
        destroys it), whose events put the shared camera back. Fills LAST_CREATES and LAST_ACTIVATES."""
        events, unknown = [], defaultdict(list)
        LAST_CREATES.clear()
        LAST_ACTIVATES.clear()
        reach_cache.clear()
        runs_cache.clear()
        time_chain = chain_of("obj_time")   # what names obj_time's instance: obj_time and its ancestors
        for entry in sorted(texts):
            m = OBJ_EVENT.match(entry)
            if not m or m.group("ev") not in DRAW_EVENTS:
                continue
            obj = m.group("obj")
            if obj == "obj_time" and m.group("ev") == "Draw_77":
                continue    # the patcher puts dronline_cam_end() first in it, so the rest runs with the shared view
            events.append((entry, entry, obj, obj))
            # what this drawing code runs right away, inside it, and so on (also through the scripts and the functions
            # kept in variables that it calls): the events it runs (event_user(), event_perform(); also through
            # with (obj_x)), the Destroy and Clean Up events of instances it destroys (also of one that changes with
            # instance_change(obj, true)), the Pre-Create and Create events of instances it creates (creation()), also
            # of copies (instance_copy(true) copies the instance that runs it), and a parent's event through
            # event_inherited(). What they find counts for this object, whose presence is checked in Pre-Draw. An
            # instance or an event that the analysis can't name puts this object on the list. So does a run of
            # obj_time's Pre-Draw or Post-Draw: the patcher's calls there would move the view to the own camera or back
            # in the middle of drawing, or after the restore in Post-Draw, so that it stays on the own camera into the
            # next step. And so does code that can deactivate obj_time, destroy it or turn it into another object: the
            # shared camera comes back in obj_time's Post-Draw (and in its Begin Step where that didn't run), and
            # neither runs then.
            src = entry[len("gml_Object_"):]
            made_all, activated_all = set(), set()
            todo, seen = [(entry, obj)], {(entry, obj)}

            def add(e, how, owner):
                if e and (e, owner) not in seen:
                    seen.add((e, owner))
                    events.append(("%s (%s %s)" % (e, how, src), e, owner, obj))
                    todo.append((e, owner))
            while todo:
                cur, owner = todo.pop(0)
                run, destroyed, made_here, copied, activated, stopped, any_function = runs_of(cur)
                activated_all |= activated
                if any_function:
                    unknown[(obj, ANY_FUNCTION)].append(("store", "call event",
                                                         "a function given by an expression (%s)" % cur))
                # an instance the code can't name that it destroys is listed below anyway
                for target, spared in sorted(stopped | {(t, False) for t in destroyed if t != "?"}, key=str):
                    t = target or owner
                    # instance_deactivate_all(true) keeps the instance that runs it: obj_time's own keeps obj_time
                    kept = spared is not False and (spared or owner) == "obj_time"
                    if (t in ("*", "?") or t in time_chain) and not kept:
                        unknown[(obj, TIME_OFF)].append(("write", "camera", "obj_time stopped with %s (%s)" % (
                            "any instance" if t == "*" else "an instance" if t == "?" else t, cur)))
                for target, ev in sorted(run, key=str):
                    if target == "?" or ev == "?":
                        unknown[(obj, UNNAMED)].append(("store", "call event", "%s of %s (%s)" % (
                            "an event it can't name" if ev == "?" else ev,
                            "an instance" if target == "?" else target or "its own instance", cur)))
                        continue
                    objs = below(target or owner)
                    # obj_time's version of the event, also where a child inherits it
                    if any("obj_time" in chain_of(o) for o in objs) and (ev in HOOKED or ev == "Draw_*"):
                        unknown[(obj, HOOK_RUN)].append(("write", "camera", "%s of %s (%s)" % (
                            ev, target or "its own instance", cur)))
                        continue
                    if ev in HOOKED:
                        continue    # another object's own drawing code, which is read for its object anyway
                    for o in objs:
                        for e in event_entries(o, ev):
                            add(e, "run from", target or owner)
                for target in sorted(destroyed, key=str):
                    if target == "?":
                        unknown[(obj, UNNAMED)].append(("store", "destroy",
                                                        "the Destroy event of an instance (%s)" % cur))
                        continue
                    for o in below(target or owner):
                        for ev in ("Destroy_0", "CleanUp_0"):
                            add(event_entry(o, ev), "destroyed from", target or owner)
                for made in sorted(made_here):
                    if made == "?":
                        unknown[(obj, UNNAMED)].append(("store", "create", "an instance of an object (%s)" % cur))
                        continue
                    made_all.add(made)
                    for e in creation(made):
                        add(e, "created from", made)
                for target, create in sorted(copied, key=str):
                    if target == "?":
                        unknown[(obj, UNNAMED)].append(("store", "create", "a copy of an instance (%s)" % cur))
                        continue
                    # a copy of an instance of target (or of owner): its object, or a child's
                    for o in below(target or owner):
                        made_all.add(o)
                        for e in creation(o) if create else ():
                            add(e, "copied from", o)
                mc = OBJ_EVENT.match(cur)
                if cur != entry and mc and INHERITED.search(reach_of(cur)):
                    parent = parents.get(mc.group("obj"))
                    if parent:
                        add(event_entry(parent, mc.group("ev")), "inherited, run from", owner)
            LAST_CREATES.setdefault(obj, set()).update(made_all)
            LAST_ACTIVATES.setdefault(obj, set()).update(activated_all)
        return events, unknown

    # Code that runs while the game draws can set the values that the menu conditions check (DRAW_SETS), and then a
    # condition on such a value is no guarantee: its lines run, which can reach more code, which can set more. Start
    # from nothing and repeat until nothing is added. Lines under a condition that still holds only while the own
    # camera is off don't count: they run only while it is off. No limit on the passes: each one that is not the last
    # adds something, and there is only so much to add (the constants the code gives global.interact, "any value",
    # and two flags), so this always ends, and it ends only where the analysis is complete.
    while True:
        events, unknown_targets = traverse()
        grew = False
        runs = set()
        for e in sorted({e for _, e, _, _ in events}):
            live, fs = reach_parts(e)
            grew |= note_menu_sets(reach_cache[e][2])
            for f in fs:
                grew |= note_menu_sets("\n".join(funcs[f][2]))
            # the methods it runs and the scripts it calls through variables, also from those and from its scripts
            for name, field in call_pairs(live):
                runs |= reached(name, field)
        for kind, t in sorted(runs):
            for b in methods[t] if kind == "method" else [funcs[t][2]]:
                grew |= note_menu_sets("\n".join(b))
        if not grew:
            break
    objects = set(obj_entries) | set(parents) | set(parents.values())

    def dotted_for(fam):
        """Names that code outside drawing reads through a receiver that can be this family: one of its names, or
        anything that is not a known object name (other, a variable holding an instance, an array element)."""
        out = set()
        for name, recvs in dotted_by.items():
            if any(r in fam or (r not in objects and r not in ("global",)) for r in recvs):
                out.add(name)
        return out

    drawn_cache = {}
    draw_bodies_cache = {}

    def methods_run(text, fam):
        """The bodies of the methods in the family's variables that the calls in this code run, also further down."""
        names = {t for name, field in call_pairs(text) for kind, t in reached(name, field, True) if kind == "method"}
        found = [body for t in sorted(names) for o in sorted(fam) for body, _ in functions(t, o)]
        return list({id(body): body for body in found}.values())

    def draw_bodies_of(fam, entry):
        """The family's drawing code, this entry included, and the scripts and methods it calls (they run in its
        scope; a method's text can stand in the Create event)."""
        key = (frozenset(fam), entry)
        if key not in draw_bodies_cache:
            ents = [e for o in fam for e in obj_entries.get(o, ())
                    if OBJ_EVENT.match(e).group("ev").startswith("Draw_")]
            if entry not in ents:
                ents.append(entry)
            live = "\n".join(strip_strings(texts[e]) for e in ents)
            draw_bodies_cache[key] = [texts[e].split("\n") for e in ents] + \
                [funcs[f][2] for f in sorted(scripts_run(live))] + methods_run(live, fam)
        return draw_bodies_cache[key]

    def drawn_only(name, fam, entry):
        """The family's logic doesn't read `name`, or sets it before it does (overwritten_first), and its drawing code,
        this entry included, does not carry it into the state either (for example a transition that later moves Kris
        to a position it stored), also not through another variable that the logic reads."""
        key = (frozenset(fam), name, entry)
        if key not in drawn_cache:
            ents = [e for o in fam for e in obj_entries.get(o, ())]
            logic_bodies = [texts[e].split("\n") for e in ents
                            if e != entry and not OBJ_EVENT.match(e).group("ev").startswith("Draw_")]
            derived = set()
            ok = overwritten_first(name, logic_bodies, run_words) and \
                not var_escapes({name}, draw_bodies_of(fam, entry), info, set(), derived, scripts=scripts)
            # names that drawing code fills from it must not reach logic either (unless logic sets them first too)
            fam_logic = set().union(*(logic.get(o, set()) for o in fam))
            dot = dotted_for(fam)
            for d in derived - {name}:
                if d in dot or (d in fam_logic and not overwritten_first(d, logic_bodies, run_words)):
                    ok = False
                    break
            drawn_cache[key] = ok
        return drawn_cache[key]

    # method -> whether a body reads or moves the camera
    method_cam = {name: any(s.reads or s.writes for s in scans) for name, scans in method_scans.items()}

    def runs_cam(name, field=False):
        """A call of `name` runs a function that the analysis does not follow and whose body reads or moves the
        camera: a method, or a script called through a variable (reached(); field: the call names an instance)."""
        return any(method_cam[t] if kind == "method" else info[t]["reads"] or info[t]["writes"]
                   for kind, t in reached(name, field) if kind != "script")

    scripts = (funcs, words, script_names, method_words, {m: {c for c, _ in p} for m, p in method_pairs.items()}, refs)
    entry_hits = {}

    def hits_of(entry):
        """The hits of one entry and its menu-only lines (the same for every object whose drawing code runs it)."""
        if entry not in entry_hits:
            b = Body(texts[entry].split("\n"), (), info).scan()
            # a call that runs a method (a function kept in a variable) or a script through a variable, here or in
            # the scripts and methods it calls, whose body reads or moves the camera: such functions are not
            # followed, so the object counts as unsafe (a move made while the own view is on would be undone by the
            # restore in Post-Draw on this machine only)
            for n, line in enumerate(texts[entry].split("\n"), 1):
                t = strip_strings(line)
                for name in sorted({c for c, _, field in calls_of(t, None) if runs_cam(c, field)}):
                    b.hits.append(("store", n, "call " + name, t.strip(), "method", False))
            entry_hits[entry] = (b.hits, b.menu_lines)
        return entry_hits[entry]

    out = []
    bodies_of = {}
    kept = {}
    dotted_cache = {}
    for label, entry, owner, obj in events:
        entry_found, menu_lines = hits_of(entry)
        if not entry_found:
            continue
        fam = family(owner, parents, children)
        fam_logic = set().union(*(logic.get(o, set()) for o in fam))
        fk = frozenset(fam)
        if fk not in dotted_cache:
            dotted_cache[fk] = dotted_for(fam)
        dotted = dotted_cache[fk]
        hits = []
        for kind, n, target, s, via, direct in entry_found:
            what = classify(target, fam_logic, dotted)
            if what == "only drawn" and not drawn_only(_base(target), fam, entry):
                what = "read by logic"      # drawing code turns it into state later, or copies it for the logic
            if n in menu_lines and what not in ("only drawn", "exit"):
                what = "menu only"
            elif what == "read by logic" and _base(target) not in dotted and drawn_only(_base(target), fam, entry):
                what = "only drawn"
            elif what == "read by logic":
                key = (frozenset(fam), _base(target))
                if key not in kept:
                    if fk not in bodies_of:
                        ents = [e for o in fam for e in obj_entries.get(o, ())]
                        fs = set().union(*(scripts_run(strip_strings(texts[e])) for e in ents))
                        bodies_of[fk] = [texts[e].split("\n") for e in ents] + [funcs[f][2] for f in sorted(fs)]
                    kept[key] = not var_escapes({_base(target)}, bodies_of[fk], info, dotted, scripts=scripts)
                if kept[key]:
                    what = "kept in object"
            hits.append((kind, n, what, s, via, direct))
        out.append((label, entry, obj, hits))
    for (obj, label), why in sorted(unknown_targets.items()):
        out.append((label % obj, "", obj, [(kind, 0, what, w, "", False) for kind, what, w in why]))
    return out, funcs, info


DOT_READ = re.compile(r"(?:\b([A-Za-z_]\w*)|\])\s*\.\s*([A-Za-z_]\w*)")
INHERITED = re.compile(r"\bevent_inherited\s*\(")
# the labels of what lists a drawing object with no line of its own to show (analyze(), traverse())
UNNAMED = "(instances the analysis can't name, used while %s draws)"
ANY_FUNCTION = "(a function given by an expression, which could be any, run while %s draws)"
HOOK_RUN = "(obj_time's Pre-Draw or Post-Draw, where the patcher moves the camera, run while %s draws)"
TIME_OFF = "(obj_time, whose Post-Draw and Begin Step put the shared camera back, stopped while %s draws)"


# a method made on the line: name = function(...) {...}, or name = method(inst, function(...) {...}), bound to inst
METHOD_DEF = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*(?:method\s*\((?P<bind>.*?),\s*)?function\b")
# a function given as an argument inside method(inst, function(...) {...}), bound to inst
METHOD_ARG = re.compile(r"\bmethod\s*\((?P<bind>.*?),\s*function\b")
# script_execute(f, ... with a function given by name, also the variable of an instance (self.f, a[i].f)
SCRIPT_EXECUTE = re.compile(r"\b(?:script_execute(?:_ext)?|method_call)\s*\(\s*"
                            r"((?:[A-Za-z_]\w*(?:\[(?:[^][\"'\n]|\[[^][\"'\n]*\])*\])*\s*\.\s*)*[A-Za-z_]\w*)"
                            r"\s*(?:,\s*|(?=\)))")
# a function given by an expression: what direct_calls() leaves of them, script_execute(k ? a : b), and a call straight
# from an array or from what another call returns, list[0]() and pick()(), or through a parameter (PARAM), arg0(), which
# script_execute(arg0) reads as too
DISPATCH = re.compile(r"\b(?:script_execute(?:_ext)?|method_call)\s*\(|[\])]\s*\(|(?<![.\w])arg(?:ument)?\d+\s*\(")
METHOD_WRAP = re.compile(r"method\s*\((.*)\)")
# a parameter of the function the line is in (the decompiler names them arg0, arg1, ...): it holds what the caller
# passes, which the analysis does not follow, and is no variable that other code shares
PARAM = re.compile(r"arg(?:ument)?\d+")


def direct_calls(text):
    """The code with script_execute(scr_x, a, b) written as scr_x(a, b), the call that it makes (script_execute_ext()
    and method_call() pass an array, which stands for the first argument here: scr_x([a, b])); script_execute(self.f)
    is self.f(). A line break inside what it replaces stays, so that every line keeps its number: the patcher fixes
    the lines by their numbers."""
    return SCRIPT_EXECUTE.sub(lambda m: re.sub(r"\s*\.\s*", ".", m.group(1)) + "(" + "\n" * m.group(0).count("\n"), text)


def function_values(value, bind=None):
    """(bind, value) for each function that the expression can give: itself, or the operands of a ?? b and the branches
    of k ? a : b (not k), also nested; for method(inst, f) it is f, with inst as bind (the outermost one binds it).
    The decompiler writes ? and : on the line where the part before them ends."""
    whole = unwrap(value).replace("??", "\0")
    parts = split_top(whole, "?")   # what stands right before a ? is a condition
    given = [v for k, part in enumerate(parts, 1) for branch in split_top(part, ":")[:None if k == len(parts) else -1]
             for v in split_top(branch, "\0")]
    if given != [whole]:
        return [x for v in given for x in function_values(v, bind)]
    w = METHOD_WRAP.fullmatch(whole)
    args = split_top(w.group(1).replace("\0", "??")) if w else ()
    if len(args) == 2:
        return function_values(args[1], args[0] if bind is None else bind)
    return [(bind, whole.replace("\0", "??"))]


# a value that flat() leaves as an element of something: list[0], or read with a built-in function
ELEMENT = re.compile(r"[A-Za-z_][\w.#%]*#|(?:variable_\w+|struct|array|ds_[a-z]+)_(?:get|find_value|pop)%|asset_get_index%")


def flat(expr):
    """The expression with # for each [...] and % for each (...) in it: a#.f for a[i].f, pick%# for pick(k)[0]."""
    e, n = re.sub(r"\s*\.\s*", ".", expr.strip()), 1
    while n:
        e, k = re.subn(r"\([^][()]*\)", "%", e)
        e, n = re.subn(r"\[[^][()]*\]", "#", e)
        n += k
    return e


def named_value(value):
    """(receiver, name) of the variable or script that a value (function_values()) names, the receiver as flat() gives
    it, None for a bare name. (None, "") where it can be any function: a parameter, an ELEMENT, a function made there, or
    a bracket that closes on a later line (an index, a call, an array), where other branches of a choice can follow. None
    for the rest: a constant, a calculation, or what a call returns, in the game mostly a number or an instance."""
    v = flat(value)
    m = re.fullmatch(r"(?:([A-Za-z_][\w.#%]*)\.)?([A-Za-z_]\w*)", v)
    if m and not PARAM.fullmatch(v):
        return m.groups()
    return (None, "") if m or re.search(r"[(\[]", v) or FUNC_OPEN.match(value) or ELEMENT.fullmatch(v) else None


def function_refs(texts, methods, scripts):
    """(refs, handed). refs: name -> the functions that a variable of that name can hold, ("method", m) of `methods`
    and ("script", s) of `scripts`: one given a function by a plain assignment (f = shake, self.f = obj.shake,
    f = method(self, shake)), also one of several (f = k ? shake : scr_x: function_values()) and through other such
    variables (g = f). By name, like the methods themselves (method_bodies). A value that names an instance
    (self.shake, obj.shake) is that instance's variable, also where a script has the name; a bare one can be the
    script. A parameter (arg0, arg1, ...) holds what the caller passes, which is not followed, and is not shared with
    other functions' parameters of that name; that is the bare name only: self.arg0 and inst.arg0 are instance
    variables like any other. handed: the names of the variables that can hold any function, also through others: one
    that a parameter or an array gives (f = arg0, f = arg0 ?? scr_x, f = list[0]), or one made inside a choice
    (named_value())."""
    given, handed = defaultdict(set), set()
    for text in texts.values():
        for s in chain.from_iterable(statements([strip_strings(line) for line in text.split("\n")])):
            m = match_assign(s)
            lhs = flat(m.group("lhs")) if m and m.group("op") == "=" else "#"
            name = lhs.split(".")[-1]
            if "#" in name or PARAM.fullmatch(lhs):
                continue
            for _, value in function_values(m.group("rhs")):
                via, held = named_value(value) or (None, None)
                if held:
                    given[name].add((held, via is not None))
                elif held is not None and not METHOD_DEF.search(s):
                    handed.add(name)
    refs = {}
    grew = True
    while grew:
        grew = False
        for name, values in given.items():
            new = set()
            for v, field in values:
                if v in scripts and not field:
                    new.add(("script", v))
                if v in methods:
                    new.add(("method", v))
                new |= refs.get(v, set())
            if new - refs.get(name, set()):
                refs[name] = refs.get(name, set()) | new
                grew = True
            if name not in handed and any(v in handed for v, _ in values):
                handed.add(name)
                grew = True
    return refs, handed


def function_end(lines, i):
    """The last line of the function that starts on line i (name = function(...), function name(...), one given as an
    argument): after its parameter list (signature_end()), the lines down to its closing brace, which the decompiler
    puts at the line's own depth (the opening one stands there too)."""
    ind = len(lines[i]) - len(lines[i].lstrip(" "))
    end = signature_end(lines, i)
    for line in lines[end + 1:]:
        if line.strip() and (len(line) - len(line.lstrip(" "))) <= ind and line.strip() != "{":
            break
        end += 1
    return end


def method_body(lines, i):
    """The lines of the function that starts on line i, as the analysis reads them: its body down to its last line
    (function_end()), with its default values first (function_lines())."""
    return function_lines(lines, i, function_end(lines, i))


# function name(...) on a line of its own
NAMED_FUNC = re.compile(r"^\s*function\s+([A-Za-z_]\w*)\s*\(")


def declared_function(entry, line):
    """The name that this line of the code entry declares a function under with function name(...) in an instance's
    code: an object's event, or inside a function. There the instance keeps the function in its variable of that
    name, bound to no instance, so that it runs for whoever calls it, like a script. None for any other line, and for
    a script (function name(...) at the top of a global script, split_functions())."""
    m = NAMED_FUNC.match(strip_strings(line))
    if not m or (entry.startswith("gml_GlobalScript_") and FUNC_START.match(line)):
        return None
    return m.group(1)


def method_bodies(texts):
    """name -> list of bodies (lines) of every function that code keeps in a variable of that name: name =
    function(...) {...} (also inside method(inst, ...)), and function name(...) {...} in an instance's code
    (declared_function()), in any code entry (split_functions sees only the scripts)."""
    out = defaultdict(list)
    for entry, text in texts.items():
        lines = text.split("\n")
        for i, line in enumerate(lines):
            m = METHOD_DEF.search(strip_strings(line))
            name = m.group(1) if m else declared_function(entry, line)
            if name:
                out[name].append(method_body(lines, i))
    return out


# the instance whose variable a call of a function kept in a variable reads, and the one that makes the call (see
# function_defs() and calls_of())
VAR, CALLER = "<the variable's instance>", "<the caller>"


def method_binding(arg, lhs, own, made):
    """What method(arg, f) on a line that puts it into the variable lhs (its parts, see function_defs()) binds f to:
    made, the self of that line, for self, id or undefined; VAR for inst.f = method(inst.id, f), the instance whose
    variable it is; the object for obj_x; "?" for an instance the analysis can't name."""
    b = re.sub(r"\s+", "", unwrap(arg))
    if b in ("self", "id", "undefined"):
        return made
    if not own and b in (".".join(lhs[:-1]), ".".join(lhs[:-1]) + ".id"):
        return VAR
    return b if is_object(b) else "?"


def function_defs(texts, scripts):
    """name -> [(owner, kind, value)] for every function that code puts into a variable of that name: what a call of
    the variable can run, and for which instance. The owner is the object whose instances get the variable: the object
    whose event code sets name or self.name, or declares function name(...), outside any with-block, the object of
    with (obj_x) or of obj_x.name; None
    where it can be any instance's (a script, which runs for its caller; other.name, inst.name, global.name; a
    with-block over an instance the analysis can't name). A method runs for the instance that was self where it was
    made, wherever it is called from (it is bound to that one), method(inst, f) binds f to inst (also self or
    undefined: the self of that line), and a script runs for the instance that calls it. So:
      ("body", (lines, bound)) for a method made there (name = function(...) {...}; its lines without their strings),
        bound to VAR, the instance whose variable it is (name = ..., self.name = ...: the same one), or else to the
        instance whose code makes it (obj_x.name = ..., other.name = ...): its object, "?" where the analysis can't
        name it; one made inside method(inst, function(...) {...}) is bound to what method() binds it to, and one
        declared as function name(...) in an instance's code (declared_function()) to CALLER: it runs for its caller;
      ("ref", (other, holder, bound, field)) for a function given by another name (name = scr_x, name = g, name =
        obj_x.g, name = method(inst, g)): a script, or the function in the variable `other` of holder (VAR, an object,
        "?"), bound None where it keeps its own binding, otherwise what method() binds it to (VAR, an object, "?");
        field: the value names an instance (self.g, obj_x.g), so it is that instance's variable also where a script
        has that name, and a bare g is the script.
    Kept only where the value can be a function (`scripts`, or a variable that holds one, also through other
    variables). The lines of a function made in the code (a method, or one given as an argument) run, wherever it is
    called from, for the instance it is bound to, so what they put into variables goes to that instance's: a method
    made by obj_a as method(obj_b, function() {...}) sets obj_b's, and one bound to an instance the analysis can't
    name sets any instance's (owner None)."""
    found = defaultdict(list)

    def instance(bound, lhs, own, here):
        # the instance a function bound to `bound` (VAR, an object, "?") runs for, as `here` names instances
        if bound == VAR:
            return here if own else (lhs[0] if len(lhs) == 2 and is_object(lhs[0]) else None)
        return None if bound == "?" else bound

    def walk(entry, lines, base):
        # base: the instance this code runs for outside its with-blocks (an object, or None: any instance)
        skip = -1
        parts = statements([strip_strings(line) for line in lines])
        for i, recv, plain in [(i, recv, s) for i, _, recv in with_scan(lines) for s in parts[i]]:
            if i <= skip:
                continue    # the lines of a function made above, read for the instance it runs for
            here = base if recv is None else (None if recv == "?" else recv)   # the instance the line runs for
            named = declared_function(entry, lines[i])
            if named:
                # function name(...): the variable of the line's instance, with a function that runs for its caller
                body = method_body(lines, i)
                skip = function_end(lines, i)
                walk(entry, body, None)
                found[named].append((here, "body", ([strip_strings(x) for x in body], CALLER)))
                continue
            d = METHOD_DEF.search(plain)
            a = lhs = None
            if d:
                lhs = re.sub(r"\s+", "", plain[:d.end(1)])
                lhs = lhs.split(".") if "." in lhs else [d.group(1)]     # var f = function: the line's own
            else:
                a = match_assign(plain)
                if a and a.group("op") == "=" and "#" not in flat(a.group("lhs")).split(".")[-1]:
                    lhs = flat(a.group("lhs")).split(".")
            own = lhs is not None and (len(lhs) == 1 or (len(lhs) == 2 and lhs[0] == "self"))  # the line's instance's
            made = VAR if own else (here or "?")     # self where the line runs
            bound = body = None
            if d or FUNC_OPEN.search(plain):
                body = method_body(lines, i)
                skip = function_end(lines, i)
                if d:
                    bound = made if d.group("bind") is None else method_binding(d.group("bind"), lhs, own, made)
                else:   # given as an argument: bound to the line's instance, unless method() binds it
                    b = METHOD_ARG.search(plain)
                    bound = (here or "?") if b is None else method_binding(b.group("bind"), ["_"], True, here or "?")
                walk(entry, body, instance(bound, lhs, own, here))
            if lhs is None or (len(lhs) == 1 and PARAM.fullmatch(lhs[0])):
                continue
            owner = here if own else (lhs[0] if len(lhs) == 2 and is_object(lhs[0]) else None)
            if d:
                found[lhs[-1]].append((owner, "body", ([strip_strings(x) for x in body], bound)))
                continue
            for bind, value in function_values(a.group("rhs")):
                via, name = named_value(value) or (None, "")
                if name:
                    bound = None if bind is None else method_binding(bind, lhs, own, made)
                    holder = made if via in (None, "self") else (via if is_object(via) else "?")
                    found[lhs[-1]].append((owner, "ref", (name, holder, bound, via is not None)))
    for entry, text in texts.items():
        m = OBJ_EVENT.match(entry)
        walk(entry, text.split("\n"), m.group("obj") if m else None)

    def script(v):
        # a script given by its bare name: a value that names an instance is that instance's variable
        return v[0] in scripts and not v[3]
    # keep what can hold a function: a method, a script, or a variable given one of those (and so on)
    holds = {n for n, defs in found.items() if any(k == "body" for _, k, _ in defs)}
    grew = True
    while grew:
        grew = False
        for n, defs in found.items():
            if n not in holds and any(k == "ref" and (script(v) or v[0] in holds) for _, k, v in defs):
                holds.add(n)
                grew = True
    return {n: [d for d in defs if d[1] == "body" or script(d[2]) or d[2][0] in holds]
            for n, defs in found.items() if n in holds}


WITH_LINE = re.compile(r"^with\s*\((.*)\)\s*$")


def with_scan(lines, recv=None):
    """(index, line, receiver) for the non-empty lines of this code (stripped), where the receiver is the instance the
    line runs for: recv outside any with-block, the object inside with (obj_x), and "?" inside a with-block over an
    instance the code can't name. The with line itself runs for the enclosing receiver; only its block runs for the
    target. The with line is read without its strings and a // comment after it (the line yielded keeps them), and
    where its parentheses go on over several lines, with the lines that close them, which run for the enclosing
    receiver too (with ( with obj_x on the next line and ) on the one after)."""
    withs = []
    head = None     # (indentation, text so far) of a with line whose parentheses are still open
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        ind = len(line) - len(line.lstrip(" "))
        while head is None and withs and (ind < withs[-1][0] or (ind == withs[-1][0] and s not in ("{", "}"))):
            withs.pop()
        cur = withs[-1][1] if withs else recv
        yield i, s, cur
        plain = strip_strings(s).rstrip()
        if head is not None:
            head = (head[0], head[1] + " " + plain.strip())
        elif re.match(r"with\s*\(", plain):
            head = (ind, plain)
        else:
            continue
        if paren_depth(head[1]) > 0:
            continue
        m = WITH_LINE.match(head[1])
        if m:
            t = instance_target(m.group(1))
            withs.append((head[0], cur if t is None else t))    # self inside a with-block
        head = None


def calls_of(s, cur):
    """(name, via, qualified) for the calls on this line, where via is the instance whose variable the call reads, for
    a function kept in a variable: cur (the instance the line runs for, see with_scan) for name(...) and
    self.name(...), the object for obj_x.name(...), and "?" for any other (other.name(...), inst.name(...),
    a[0].name(...)). qualified: the call names an instance (self.name(...) too), so it reads that instance's variable
    even where a script has the same name; a bare name(...) calls the script of that name, if there is one."""
    out = []
    for m in CALL.finditer(s):
        before = re.sub(r"\s*\.\s*", ".", s[:m.start()].rstrip())
        if not before.endswith("."):
            out.append((m.group(1), cur, False))
            continue
        p = re.search(r"(?<![.\w])([A-Za-z_]\w*)\.$", before)
        word = p.group(1) if p else ""
        out.append((m.group(1), cur if word == "self" else (word if is_object(word) else "?"), True))
    return out


def call_pairs(text):
    """(name, qualified) for the calls in this code (calls_of)."""
    return {(name, q) for line in text.split("\n") for name, _, q in calls_of(line, None)}


# a line that starts a function: name = function(...), one given as an argument (scr_x(function() {...})), and
# function name(...)
FUNC_OPEN = re.compile(r"\bfunction\b\s*(?:[A-Za-z_]\w*\s*)?\(")
DECLARED = re.compile(r"^(var|static)\s+(.*?)\s*;?$")
# a local variable given no binding by method(): the function in it keeps its own (see local_functions())
UNBOUND = "<unbound>"


def function_scopes(lines):
    """For each line, the function it is in: 0 for the code itself, k + 1 for the function that starts on line k
    (FUNC_OPEN; its body as method_body() reads it), the innermost one. Each function has its own local variables:
    one made inside another does not see the outer one's (GML has no closures)."""
    scope = [0] * len(lines)
    for k, line in enumerate(lines):
        if "function" in line and FUNC_OPEN.search(strip_strings(line)):
            for j in range(k + 1, function_end(lines, k) + 1):
                scope[j] = k + 1
    return scope


def local_binding(arg, cur):
    """What method(arg, f) binds f to, for a local variable: cur, the instance the line runs for (with_scan), for self,
    id or undefined; the object for obj_x; "?" for an instance the analysis can't name."""
    b = re.sub(r"\s+", "", unwrap(arg))
    if b in ("self", "id", "undefined"):
        return cur
    return b if is_object(b) else "?"


def local_functions(lines, recv=None):
    """(scope, declared, defs) for the local variables of this code: scope as function_scopes() gives it, declared
    the (scope, name) of every variable declared with var, and defs (scope, name) -> what code in that function puts
    into such a variable that can be a function, read like function_defs() reads it, with the instances as with_scan
    gives them (from recv): ("body", lines, bound) for a function made there (var f = function(...) {...}), bound to
    the instance its line runs for, or to what method() binds it to; ("ref", other, holder, bound, bare) for one given
    by another name (var f = scr_x, var f = g, var f = obj_x.g, var f = method(inst, g), or one of several, as in
    function_values()): `other` of holder (bare: no instance before it, so it can be another local variable or a
    script), bound UNBOUND where it keeps its own binding. A local variable is read before the instance
    variable or the script of its name, also inside a with-block: it belongs to the function, not to an instance."""
    scope = function_scopes(lines)
    declared = set()
    parts = statements([strip_strings(line) for line in lines])
    for k, s in [(k, s) for k, ss in enumerate(parts) for s in ss]:
        n = NAME.match(s, VAR_KW.match(s).end()) if VAR_KW.match(s) else None
        if n:
            declared.add((scope[k], n.group(0)))
    defs = defaultdict(list)
    if not declared:
        return scope, declared, defs
    for i, cur, plain in [(i, cur, s) for i, _, cur in with_scan(lines, recv) for s in parts[i]]:
        d = METHOD_DEF.search(plain)
        a = None if d else match_assign(plain)
        if d:
            target, name = plain[:d.end(1)], d.group(1)
        elif a and a.group("op") == "=" and "[" not in a.group("lhs"):
            target, name = a.group("lhs"), a.group("lhs").strip()
        else:
            continue
        if re.sub(r"^\s*var\s+", "", target).strip() != name or (scope[i], name) not in declared:
            continue    # an instance's variable
        if d:
            bound = cur if d.group("bind") is None else local_binding(d.group("bind"), cur)
            defs[(scope[i], name)].append(("body", [strip_strings(x) for x in method_body(lines, i)], bound))
            continue
        for bind, value in function_values(a.group("rhs")):
            via, held = named_value(value) or (None, "")
            if held:
                bound = UNBOUND if bind is None else local_binding(bind, cur)
                holder = cur if via in (None, "self") else (via if is_object(via) else "?")
                defs[(scope[i], name)].append(("ref", held, holder, bound, via is None))
    return scope, declared, defs


def paren_depth(line):
    return strip_strings(line).count("(") - strip_strings(line).count(")")


def open_calls(line):
    """How many parentheses this line (without its strings) leaves open, outside the parameter list of a function
    made on it (which signature_end() follows)."""
    m = FUNC_OPEN.search(line) if "function" in line else None
    if not m:
        return line.count("(") - line.count(")")
    head, rest = line[:m.start()], line[close_paren(line, m.end() - 1) + 1:]
    return head.count("(") - head.count(")") + rest.count("(") - rest.count(")")


def joined_statements(lines):
    """The lines (without their strings) with each statement that leaves a call open joined into its first line, after
    line breaks (the arguments of a call can go on over several lines), and the lines it took left empty, so that
    every line keeps its number; and line number -> the numbers of the lines joined into it. The body of a function
    made on the way stays where it is: it runs when the function is called, and its lines are read on their own."""
    out, spans = list(lines), {}
    for i in range(len(out)):
        if out[i].count("(") <= out[i].count(")"):
            continue
        depth = open_calls(out[i])
        k = function_end(out, i) if depth > 0 and FUNC_OPEN.search(out[i]) else i
        taken = []
        while depth > 0 and k + 1 < len(out):
            k += 1
            taken.append(k)
            depth += open_calls(out[k])
            if depth > 0 and FUNC_OPEN.search(out[k]):
                k = function_end(out, k)
        if taken:
            out[i] = " ".join([out[i].rstrip()] + [out[k].strip() for k in taken])
            for k in taken:
                out[k] = ""
            spans[i + 1] = [k + 1 for k in taken]
    return out, spans


def statement(lines, i):
    """Line i (stripped) and, where it leaves a call open, the lines that close it, after line breaks: the arguments
    of a call can go on over several lines."""
    s = lines[i].strip()
    depth, k = paren_depth(s), i
    while depth > 0 and k + 1 < len(lines):
        k += 1
        s += "\n" + lines[k].strip()
        depth += paren_depth(lines[k])
    return s


def receivers(text, scripts=None, functions=None, own=None, followed=None):
    """(receiver, statement) for the lines of this code and of the scripts it calls (scripts: name -> lines), where
    the receiver is the instance the line runs for (with_scan): None for the code's own instance, so a script called
    in with (scr_pick()) runs for it, not for what it picks; the statement is the line, with the lines that close a
    call it leaves open after line breaks (statement()). A script runs for the instance that calls it, so a call
    inside with (obj_x) reads the script for obj_x; each script is read once per receiver. functions(name, obj),
    where given, are the (lines, runs_for) of the functions that a call of a variable can run when it reads that
    variable of an instance of obj (own for the code's own instance, None for one the analysis can't name; calls_of
    says whose variable a call reads): they are read the same way, for the instance that runs_for gives (VAR: the one
    whose variable the call reads, CALLER: the one that calls). A call of a local variable reads the function that
    the code puts there (local_functions), whatever the with-block around the call: it runs for the instance it is
    bound to (a script, as always, for the caller, unless method() binds it). A call that names an instance
    (self.f(), obj_x.f()) reads that instance's variable, also where a script has that name (calls_of). followed,
    where given, gets ("script", name) and ("function", lines) for every one read."""
    out, todo, seen = [], [(text.split("\n"), None)], set()

    def follow(key, body, run, what):
        if key not in seen:
            seen.add(key)
            todo.append((body, run))
            if followed is not None:
                followed.append(what)

    def instance_functions(name, holder, cur, bound):
        # the functions in the variable `name` of holder (an instance as with_scan gives them), run for the
        # instance they are bound to, unless an outer method() binds them (bound)
        if (name, holder, cur, bound) in seen:
            return
        seen.add((name, holder, cur, bound))
        for body, run in functions(name, own if holder is None else (None if holder == "?" else holder)):
            r = holder if run == VAR else (cur if run == CALLER else run)
            todo.append((body, r if bound is UNBOUND else bound))
            if followed is not None:
                followed.append(("function", body))

    while todo:
        lines, recv = todo.pop()
        scope, declared, defs = local_functions(lines, recv)
        # the functions made in this code that a call of a local variable runs, per (def, instance): each is inside
        # this code, so following them ends
        made_here = set()
        for i, s, cur in with_scan(lines, recv):
            out.append((cur, statement(lines, i)))
            for name, via, qualified in calls_of(s, cur):
                if not qualified and (scope[i], name) in declared:
                    # a local variable: what the code put there, through other local variables too
                    walk, done = [(name, UNBOUND)], set()
                    while walk:
                        n, outer = walk.pop()
                        if (n, outer) in done:
                            continue
                        done.add((n, outer))
                        for k, d in enumerate(defs.get((scope[i], n), ())):
                            bound = d[-1] if d[0] == "body" else d[3]
                            bound = bound if outer is UNBOUND else outer   # the outermost method() binds it
                            if d[0] == "body":
                                if (scope[i], n, k, bound) not in made_here:
                                    made_here.add((scope[i], n, k, bound))
                                    todo.append((d[1], bound))
                                    if followed is not None:
                                        followed.append(("function", d[1]))
                                continue
                            _, other, holder, _, bare = d
                            if bare and (scope[i], other) in declared:
                                walk.append((other, bound))
                            elif bare and scripts and other in scripts:
                                run = cur if bound is UNBOUND else bound
                                follow((other, run, run), scripts[other], run, ("script", other))
                            elif functions is not None:
                                instance_functions(other, holder, cur, bound)
                    continue
                if scripts and name in scripts and not qualified:
                    follow((name, via, cur), scripts[name], cur, ("script", name))
                elif functions is not None:
                    instance_functions(name, via, cur, UNBOUND)
    return out


# event_perform(type, number) runs one event of the instance: the event types and the numbers the constants stand for,
# as the exported code names the events (Other_10 is user event 0: event_user(0))
PERFORM_TYPES = dict({"ev_create": "Create", "ev_destroy": "Destroy", "ev_alarm": "Alarm", "ev_step": "Step",
                      "ev_other": "Other", "ev_draw": "Draw", "ev_cleanup": "CleanUp"},
                     **{"0": "Create", "1": "Destroy", "2": "Alarm", "3": "Step", "7": "Other", "8": "Draw",
                        "12": "CleanUp"})
PERFORM_NUMBERS = dict({"ev_step_normal": 0, "ev_step_begin": 1, "ev_step_end": 2, "ev_outside": 0, "ev_boundary": 1,
                        "ev_game_start": 2, "ev_game_end": 3, "ev_room_start": 4, "ev_room_end": 5,
                        "ev_animation_end": 7, "ev_end_of_path": 8, "ev_draw_normal": 0, "ev_gui": 64,
                        "ev_draw_begin": 72, "ev_draw_end": 73, "ev_gui_begin": 74, "ev_gui_end": 75,
                        "ev_draw_pre": 76, "ev_draw_post": 77}, **{"ev_user%d" % k: 10 + k for k in range(16)})


def first_line_calls(s):
    """call_args() of a statement (receivers()) for the calls that start on its first line, with their whole
    arguments: the later lines are there only to close them."""
    end = s.find("\n")
    return call_args(s, None if end < 0 else end)


# obj_time's Pre-Draw and Post-Draw, where the patcher puts the own camera's calls (dronline_patch.camera_hooks)
HOOKED = ("Draw_76", "Draw_77")


def events_run(pairs):
    """(receiver, event) for every event that these statements (receivers()) run through event_user() and
    event_perform(): the event as the exported code names it (Other_10 for event_user(0)), "Other_user" for
    event_user() with a number that is not written out (any user event), "Type_*" for any event of a type, and "?"
    for an event the analysis can't name. A drawing event run that way is left out: it is the instance's own drawing
    code, which the analysis reads for that instance's object anyway, and the instance exists while it runs. Not so
    Pre-Draw and Post-Draw (HOOKED): obj_time's run the own camera's calls that the patcher puts there."""
    out = set()
    for recv, s in pairs:
        for name, args in first_line_calls(s):
            parts = [unwrap(a) for a in split_top(args)]
            if name == "event_user":
                n = parts[0]
                out.add((recv, "Other_%d" % (10 + int(n)) if re.fullmatch(r"\d+", n) else "Other_user"))
            elif name == "event_perform":
                kind = PERFORM_TYPES.get(parts[0])
                n = parts[1] if len(parts) > 1 else ""
                n = str(PERFORM_NUMBERS[n]) if n in PERFORM_NUMBERS else n
                if kind is None:
                    out.add((recv, "?"))
                elif not re.fullmatch(r"\d+", n):
                    out.add((recv, kind + "_*"))
                elif "%s_%s" % (kind, n) not in DRAW_EVENTS or "%s_%s" % (kind, n) in HOOKED:
                    out.add((recv, "%s_%s" % (kind, n)))
            elif name.startswith("event_perform_"):
                out.add((recv, "?"))    # another object's event, or an asynchronous one
    return out


def obj_literal(code, span):
    """The name with obj_ in front that the string literal at `span` of `code` (with its strings) spells, or None."""
    lit = STRING.fullmatch(code[span[0]:span[1]].strip())
    return lit.group(1) if lit and lit.group(1) and OBJ_NAME.fullmatch(lit.group(1)) else None


def bound_names(texts):
    """The names with obj_ in front that the game's code binds as variables (BIND, SET_BY_NAME, BIND_BY_KEY, and the
    parameters of its functions, anonymous ones too), anywhere in it: one object's code can set a variable that
    another's reads (other.obj_x = ..., then obj_x in the code of that instance), so a name bound anywhere counts
    everywhere. Text inside a string binds nothing: the calls and accessors are looked for where the strings are
    blanked, and only the name they set is read from the code as written."""
    out = set()
    for text in texts.values():
        code = strip_strings(text)
        out.update(n for m in BIND.finditer(code) for n in m.groups() if n)
        if '"obj_' in text:
            kept = strip_comments(text)     # the strings kept, for the names
            plain = strip_strings(kept)     # in the same places, the strings blanked, for the code around them
            spans = [m.span(1) for m in BIND_BY_KEY.finditer(plain)]
            for m in SET_BY_NAME.finditer(plain):
                args, arg_spans = argument_spans(plain, m.end() - 1)
                skip = 0 if m.group(1) == "variable_global_set" else 1
                if len(args) > skip:
                    spans.append(arg_spans[skip])
            out.update(n for n in (obj_literal(kept, s) for s in spans) if n)
        for m in BIND_FUNCTION.finditer(code):
            depth, k = 1, m.end()
            while k < len(code) and depth:
                depth += (code[k] == "(") - (code[k] == ")")
                k += 1
            for part in split_top(code[m.end():k - 1]):
                p = re.match(r"\s*(obj_\w+)", part)
                if p:
                    out.add(p.group(1))
    return out


def is_object(name):
    """Whether `name` names an object: obj_ and the rest, and not a name that the game's code binds as a variable
    (BOUND), which holds what was put into it (an instance, another object, a number), not that object."""
    return bool(OBJ_NAME.fullmatch(name)) and name not in BOUND


def instance_target(expr):
    """What with (...) or instance_destroy(...) applies to: an object name, None for the instance itself (self, id)
    and "?" for an instance the code can't name (a variable, also one with obj_ in front that the code binds itself:
    is_object(); other, an expression)."""
    e = unwrap(expr)
    if is_object(e):
        return e
    return None if e in ("self", "id", "") else "?"


def destroyed_objects(pairs):
    """The objects whose instances these statements (receivers()) destroy: None for the code's own instance
    (instance_destroy(), also of self or id, outside a with-block), the object named in with (obj_x) or
    instance_destroy(obj_x), and "?" for an instance the code can't name, whose Destroy event can't be looked up.
    instance_change(obj, true) counts for the instance that runs it: its Destroy and Clean Up events run before it
    becomes an instance of obj (not with instance_change(obj, false))."""
    out = set()
    for recv, s in pairs:
        for name, args in first_line_calls(s):
            if name == "instance_destroy":
                tgt = instance_target(split_top(args)[0])
                out.add(recv if tgt is None else tgt)
            elif name == "instance_change":
                parts = split_top(args)
                if len(parts) < 2 or unwrap(parts[1]) not in ("false", "0"):
                    out.add(recv)
    return out


def copied_objects(pairs):
    """(receiver, create) for every instance_copy() in these statements (receivers()): the copy is an instance of the
    object of the instance that makes it (None for the code's own instance, an object, "?" for one the code can't
    name), and create says whether it runs its Create event (not with instance_copy(false))."""
    out = set()
    for recv, s in pairs:
        for name, args in first_line_calls(s):
            if name == "instance_copy":
                out.add((recv, unwrap(split_top(args)[0]) not in ("false", "0")))
    return out


def activated_objects(pairs):
    """The objects whose deactivated instances these statements (receivers()) activate: the object named in
    instance_activate_object(obj_x), "*" for any (instance_activate_all(), the region and layer ones, an instance
    the code can't name)."""
    out = set()
    for _, s in pairs:
        for name, args in first_line_calls(s):
            if name == "instance_activate_object":
                tgt = instance_target(split_top(args)[0])
                if tgt is not None:     # its own instance, which is active while it runs
                    out.add("*" if tgt == "?" else tgt)
            elif name.startswith("instance_activate_"):
                out.add("*")
    return out


def stopped_objects(pairs):
    """(target, spared) for every call in these statements (receivers()) that can deactivate an instance or turn it
    into an instance of another object, so that its own events no longer run: target is the object named in
    instance_deactivate_object(obj_x), the receiver (None for the code's own instance, "?" for one the code can't
    name) for instance_deactivate_object(self) and for instance_change() (whatever its second argument), "?" for an
    instance named some other way, and "*" for any (instance_deactivate_all(), instance_deactivate_region() and
    instance_deactivate_layer(): any instance can be in the region or on the layer); spared is the receiver that stays
    active where the call keeps the instance that runs it (instance_deactivate_all(true) and the region one with its
    notme argument true), False where none does."""
    out = set()
    for recv, s in pairs:
        for name, args in first_line_calls(s):
            parts = [unwrap(a) for a in split_top(args)]
            if name == "instance_deactivate_object":
                tgt = instance_target(parts[0])
                out.add((recv if tgt is None else tgt, False))
            elif name in ("instance_deactivate_all", "instance_deactivate_region", "instance_deactivate_layer"):
                notme = {"instance_deactivate_all": 0, "instance_deactivate_region": 5}.get(name)
                keep = notme is not None and len(parts) > notme and parts[notme] in ("true", "1")
                out.add(("*", recv if keep else False))
            elif name == "instance_change":
                out.add((recv, False))
    return out


# where the object is among the arguments: instance_create (a script in the game), instance_create_depth and
# instance_create_layer (a struct after it sets variables), instance_change
CREATE_ARG = {"instance_create": 2, "instance_create_depth": 3, "instance_create_layer": 3, "instance_change": 0}


def create_targets(text, params=(), wrappers=None):
    """What the instance_create*() and instance_change() calls in this code make, and the calls to scripts that make
    an instance of an object passed to them (wrappers: script -> those argument positions, see analyze()): object
    names, "?" for an object the code can't name, and for an object that one of `params` names, its position (the
    caller decides it). A parameter that the code sets itself is not only the caller's: the objects it is set to
    count too, and "?" where it is set to anything else."""
    wrappers = wrappers or {}
    pindex = {}
    for i, p in enumerate(params):
        pindex[p] = i
    for i in range(16):
        pindex.setdefault("argument%d" % i, i)
        pindex.setdefault("argument[%d]" % i, i)
    text = strip_strings(text)
    sets = defaultdict(set)     # parameter position -> what the code sets it to
    for line in text.split("\n"):
        s = line.strip()
        a = match_assign(s) if "=" in s else None
        lhs = re.sub(r"\s+", "", a.group("lhs")) if a else None
        if lhs in pindex:
            v = re.sub(r"\s+", "", unwrap(a.group("rhs")))
            sets[pindex[lhs]].add(v if a.group("op") == "=" and is_object(v) else "?")
        if "++" in s or "--" in s:
            for x, y in re.findall(r"(?:\+\+|--)([A-Za-z_]\w*(?:\[\d+\])?)|([A-Za-z_]\w*(?:\[\d+\])?)(?:\+\+|--)",
                                   re.sub(r"\s+", "", s)):
                if (x or y) in pindex:
                    sets[pindex[x or y]].add("?")
    out = set()
    for name, args in call_args(text):
        positions = set(wrappers.get(name, ()))
        if name in CREATE_ARG:
            positions.add(CREATE_ARG[name])
        if not positions:
            if name.startswith("instance_create") and name not in wrappers:
                out.add("?")    # a function the analysis doesn't know
            continue
        parts = split_top(args)
        for k in sorted(positions):
            a = re.sub(r"\s+", "", unwrap(parts[k])) if k < len(parts) else ""
            if is_object(a):
                out.add(a)
            elif a in pindex:
                i = pindex[a]
                out |= sets[i] if "?" in sets[i] else sets[i] | {i}
            else:
                out.add("?")
    return out


def _base(target):
    return re.split(r"[\s\[.]", target, 1)[0]


def engine_reads(name):
    """Whether the engine reads this variable itself (POSITION, and the physics ones)."""
    return name in POSITION or name.startswith("phy_")


def classify(target, logic, dotted):
    if target in ("create", "destroy", "random", "exit", "camera") or target.startswith("call "):
        return target
    if target.startswith("global."):
        return "global"
    if writes_field(target):
        return "other instance"
    if ACCESSOR.search(target):
        return "data structure"
    base = _base(target)
    if engine_reads(base):
        return "position"
    if base in logic or base in dotted:
        return "read by logic"
    return "only drawn"


HARMLESS = ("only drawn", "exit", "kept in object", "menu only")
FIXABLE = ("global", "read by logic", "data structure")


def decide(report, texts):
    """(fixes, unsafe): fixes = {entry: set of line numbers whose right-hand side gets the shared camera},
    unsafe = {object: [reasons]} for the objects that keep the own camera off while they exist. A line counts as
    fixed only where wrap_line can rewrite it in `texts` (the code the patcher changes); a line it can't rewrite
    keeps the own camera off for the object whose drawing code runs it, like any other hit. The patcher and
    tools/scan_camera_draw.py both decide here."""
    fixes = defaultdict(set)
    unsafe = defaultdict(list)
    for label, entry, obj, hits in report:
        src = texts[entry].split("\n") if entry in texts else []
        where = label.split(" ")[0]
        where = where[len("gml_Object_"):] if where.startswith("gml_Object_") else label
        for kind, n, what, s, via, direct in hits:
            if what in HARMLESS:
                continue
            if kind == "store" and what in FIXABLE and direct and not via:
                if 0 < n <= len(src) and wrap_line(src[n - 1]) is not None:
                    fixes[entry].add(n)
                    continue
                unsafe[obj].append("store %s line %d (%s) could not be rewritten" % (what, n, where))
                continue
            unsafe[obj].append("%s %s line %d (%s%s)" % (kind, what, n, where, " via " + via if via else ""))

    # dro_cam_unsafe() is checked once, in Pre-Draw, where a deactivated instance doesn't count: an object whose
    # drawing code creates a listed object, or activates one (instance_activate_object() of it or of an ancestor, or
    # any object at all), would bring it in after that check, so it is listed too (until nothing more is added)
    def listed(o):
        seen = set()
        while o and o not in seen:
            if o in unsafe:
                return True
            seen.add(o)
            o = LAST_PARENTS.get(o)
        return False
    children = defaultdict(set)
    for c, p in LAST_PARENTS.items():
        children[p].add(c)

    def any_listed_below(o):
        todo, seen = [o], set()
        while todo:
            c = todo.pop()
            if c not in seen:
                seen.add(c)
                if listed(c):
                    return True
                todo.extend(children.get(c, ()))
        return False
    grew = True
    while grew:
        grew = False
        for obj in sorted(set(LAST_CREATES) | set(LAST_ACTIVATES)):
            if obj in unsafe:
                continue
            hit = next((x for x in sorted(LAST_CREATES.get(obj, ())) if listed(x)), None)
            if hit:
                unsafe[obj].append("its drawing code creates %s, which is on the list" % hit)
                grew = True
                continue
            acts = LAST_ACTIVATES.get(obj, set())
            hit = next((x for x in sorted(acts - {"*"}) if any_listed_below(x)), None)
            if hit is None and "*" in acts and unsafe:
                hit = "instances of any object"
            if hit:
                unsafe[obj].append("its drawing code activates %s, which can be on the list" % hit)
                grew = True
    return fixes, unsafe


def wrap_line(line):
    """`target op value; // note` -> `target op dro_cam_o(dro_cam_s() ? (value) : 0); // note`, keeping the
    indentation and a comment at the end; None for anything but one plain assignment on the line. The line is read
    with its strings blanked out (strip_strings keeps every other character in place), so a ; or = inside a string
    does not count."""
    code = line.rstrip()
    plain = strip_strings(code)            # ends where a // comment starts
    code, note = code[:len(plain)].rstrip(), code[len(plain):]
    plain = plain.rstrip()
    ind = len(code) - len(code.lstrip(" "))
    m = match_assign(plain[ind:])
    if not m or m.group("var") or not plain.endswith(";") or ";" in plain[:-1]:
        return None
    (ls, le), (os_, oe), (rs, re_) = m.span("lhs"), m.span("op"), m.span("rhs")
    body = code[ind:]
    return "%s%s %s %s%s%s;%s" % (code[:ind], body[ls:le], body[os_:oe], SAFE_OPEN, body[rs:re_], SAFE_CLOSE,
                                  " " + note if note else "")


def unsafe_gml(names):
    """dro_cam_unsafe(): true while an object exists whose drawing code would carry the own view into the game
    state (the list is computed by the patcher for this build)."""
    lst = ", ".join('"%s"' % n for n in sorted(names))
    return """
// Generated by the patcher (patcher/camera_scan.py) for this build: the objects whose drawing code would carry the
// own view into the game state. While one of them exists, camera=own keeps the shared view.
function dro_cam_unsafe()
{
    if (!variable_global_exists("dro_cam_unsafe_list"))
    {
        global.dro_cam_unsafe_list = [];
        var _names = [%s];
        for (var _i = 0; _i < array_length(_names); _i++)
        {
            var _o = asset_get_index(_names[_i]);
            if (_o >= 0)
                array_push(global.dro_cam_unsafe_list, _o);
        }
    }
    var _l = global.dro_cam_unsafe_list;
    for (var _j = 0; _j < array_length(_l); _j++)
    {
        if (instance_exists(_l[_j]))
            return true;
    }
    return false;
}
""" % lst


UNSAFE_ALWAYS = """
// Generated by the patcher: the own camera's analysis failed for this build, so camera=own keeps the shared view.
function dro_cam_unsafe()
{
    return true;
}
"""


def camera_rules(texts, parents=None):
    """Applies the shared-camera fixes to texts in place and returns (GML to append to the module, note, unsafe)."""
    report, _, _ = analyze(texts, parents)
    fixes, unsafe = decide(report, texts)
    fixed = 0
    for entry, lines in fixes.items():
        src = texts[entry].split("\n")
        for n in sorted(lines):
            src[n - 1] = wrap_line(src[n - 1])
            fixed += 1
        texts[entry] = "\n".join(src)
    note = "%d lines read the shared camera, %d objects keep the own camera off while they exist" % (fixed, len(unsafe))
    return unsafe_gml(unsafe.keys()), note, unsafe


def load_folder(folder):
    texts = {}
    for f in sorted(os.listdir(folder)):
        if f.endswith(".gml"):
            with open(os.path.join(folder, f), encoding="utf-8", errors="replace") as fh:
                texts[f[:-4]] = fh.read()
    return texts


def read_parents(path, strict=False):
    """object -> parent, from the _object_parents.tsv that patcher/utmt/export_code.csx writes. It writes the file
    whole or not at all (under a temporary name, then renamed), so an empty one is a game where no object has a
    parent. strict (the patcher): a missing or unreadable file, or a line that is not object<TAB>parent, raises, and
    the patcher stops instead of trusting half an analysis (whose data.win would also differ from the other players'
    builds). Otherwise (the CLI) such a file gives what could be read."""
    parents = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) == 2 and parts[0] and parts[1]:
                    parents[parts[0]] = parts[1]
                elif strict and line.strip():
                    raise ValueError("%s: unexpected line %r" % (os.path.basename(path), line[:80]))
    except (OSError, UnicodeDecodeError):
        if strict:
            raise
    return parents
