"""`[[window]]`: the store's mirror of the window rules in Lumi's
`manifest.rs` that `check_manifest` repeats, so a manifest Lumi would refuse
is refused before it is built.

  python3 -m unittest discover -s scripts -p 'test_*.py'
"""

import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish  # noqa: E402

BASE = """
[extension]
id = "dev.you.thing"
name = "Thing"
version = "1.0.0"

[[command]]
name = "open"
label = "Open"

[[window]]
name = "card"
path = "card.html"
{fields}
"""


def check(fields: str) -> None:
    publish.check_manifest("dev.you.thing", tomllib.loads(BASE.format(fields=fields)))


def refusal(fields: str) -> str:
    with unittest.TestCase().assertRaises(SystemExit) as caught:
        check(fields)
    return str(caught.exception.code)


class Overhang(unittest.TestCase):
    def test_a_panel_with_a_material_may_have_one(self):
        check('kind = "panel"\nmaterial = "popover"\noverhang = 240')
        check('kind = "panel"\nmaterial = "clear"\noverhang = 12.5')
        check('kind = "panel"\nmaterial = "hud"\noverhang = 0')

    def test_a_window_or_a_panel_without_glass_has_none(self):
        self.assertIn("only a panel has", refusal("overhang = 240"))
        self.assertIn("needs a material", refusal('kind = "panel"\noverhang = 240'))

    def test_it_is_a_distance(self):
        for wrong in ("-1", '"a lot"', "true"):
            self.assertIn("not a distance", refusal(f'kind = "panel"\nmaterial = "popover"\noverhang = {wrong}'))

    def test_it_may_name_its_sides(self):
        check('kind = "panel"\nmaterial = "popover"\noverhang = { below = 280, left = 280, right = 280 }')
        check('kind = "panel"\nmaterial = "popover"\noverhang = {}')
        refused = refusal('kind = "panel"\nmaterial = "popover"\noverhang = { below = -1 }')
        self.assertIn("overhang below is not a distance", refused)
        refused = refusal('kind = "panel"\nmaterial = "popover"\noverhang = { bottom = 280 }')
        self.assertIn("table of sides", refused)


class Overlay(unittest.TestCase):
    """`manifest.rs`'s overlay rules (Lumi 1.79), as `check_manifest` repeats them."""

    @staticmethod
    def manifest(fields: str, line: str = 'min-lumi-version = "1.79.0"') -> dict:
        return tomllib.loads(BASE.format(fields=fields).replace('version = "1.0.0"', f'version = "1.0.0"\n{line}', 1))

    def check(self, fields: str, line: str = 'min-lumi-version = "1.79.0"') -> None:
        publish.check_manifest("dev.you.thing", self.manifest(fields, line))

    def refusal(self, fields: str, line: str = 'min-lumi-version = "1.79.0"') -> str:
        with self.assertRaises(SystemExit) as caught:
            self.check(fields, line)
        return str(caught.exception.code)

    def test_an_overlay_and_its_own_keys(self):
        self.check('kind = "overlay"')
        self.check('kind = "overlay"\ndisplay = "each"\ncover = "below-menu-bar"\nevent-life-seconds = 30\ncapturable = false')
        self.check('kind = "overlay"\ndisplay = "pointer"\ncover = "display"\nevent-life-seconds = 1\nkeep-alive = true')
        # Said as their defaults, and the chrome switches left on, are not keys it lacks.
        self.check('kind = "overlay"\nresizable = true\nremember-frame = false\nrestore = false\nwidth = 0')

    def test_it_names_1_79_as_its_floor(self):
        self.assertIn('set min-lumi-version to "1.79.0"', self.refusal('kind = "overlay"', line=""))
        self.assertIn('set min-lumi-version to "1.79.0"', self.refusal('kind = "overlay"', line='min-lumi-version = "1.78.0"'))

    def test_every_key_it_would_not_keep_is_refused_by_name(self):
        for fields, key in (
            ('position = "cursor"', "position"),
            ('anchor = { at = "start" }', "anchor"),
            ('scroll = "follow"', "scroll"),
            ("modifier-keys = true", "modifier-keys"),
            ("all-desktops = true", "all-desktops"),
            ('material = "clear"', "material"),
            ('titlebar = "standard"', "titlebar"),
            ("titlebar-height = 40", "titlebar-height"),
            ('app-name = "Glow"', "app-name"),
            ("focus = false", "focus"),
            ("overhang = 10", "overhang"),
            ("click-through = true", "click-through"),
            ("arrow = false", "arrow"),
            ("width = 400", "width"),
            ("height = 300", "height"),
            ("min-width = 200", "min-width"),
            ("min-height = 100", "min-height"),
            ("resizable = false", "resizable"),
            ("maximizable = false", "maximizable"),
            ("minimizable = false", "minimizable"),
            ("remember-frame = true", "remember-frame"),
            ("restore = true", "restore"),
            ("copies = 2", "copies"),
            ("listed = true", "listed"),
        ):
            refused = self.refusal(f'kind = "overlay"\n{fields}')
            self.assertIn(f"sets {key}, which an overlay does not have", refused, fields)

    def test_its_keys_are_an_overlays_alone_and_bounded(self):
        for kind in ("", 'kind = "panel"', 'kind = "window"'):
            for fields, key in (('display = "each"', "display"), ('cover = "display"', "cover"), ("event-life-seconds = 5", "event-life-seconds")):
                self.assertIn(f'sets {key}, which only an overlay (kind = "overlay") has', self.refusal(f"{kind}\n{fields}"))
        for wrong in ("event-life-seconds = 0", "event-life-seconds = 31", 'event-life-seconds = "5"'):
            self.assertIn("stays 1 to 30 seconds", self.refusal(f'kind = "overlay"\n{wrong}'))
        self.assertIn('covers "pointer" or "each"', self.refusal('kind = "overlay"\ndisplay = "all"'))
        self.assertIn('covers "display" or "below-menu-bar"', self.refusal('kind = "overlay"\ncover = "work"'))
        self.assertIn('"window", "panel" or "overlay"', self.refusal('kind = "overlays"'))

    def test_the_hide_row_needs_an_overlay(self):
        floor = 'min-lumi-version = "1.79.0"'
        self.check('kind = "overlay"', line=f"{floor}\noverlay-row = false")
        self.assertIn('needs a window declaring kind = "overlay"', self.refusal('kind = "panel"', line=f"{floor}\noverlay-row = false"))
        self.assertIn("not true or false", self.refusal('kind = "overlay"', line=f'{floor}\noverlay-row = "no"'))


class Listed(unittest.TestCase):
    def test_it_is_true_or_false(self):
        check("listed = false")
        check('kind = "panel"\nfocus = false\nlisted = false')
        self.assertIn("not true or false", refusal('listed = "no"'))


class Copies(unittest.TestCase):
    def test_two_to_thirty_two_never_listed(self):
        check('kind = "panel"\ncopies = 16')
        check('copies = 2\nlisted = false')
        for wrong in ("1", "0", "33", "true", '"many"'):
            self.assertIn("copies", refusal(f"copies = {wrong}"))
        self.assertIn("no button", refusal("copies = 2\nlisted = true"))

    def test_no_two_windows_answer_to_one_name(self):
        clash = '\n[[window]]\nname = "card-2"\npath = "card.html"'
        self.assertIn("two windows answer to card-2", refusal("copies = 3" + clash))


class AppName(unittest.TestCase):
    def test_a_window_names_its_menu_bar_in_its_own_words(self):
        check('app-name = "Notes"')
        check('app-name = "  Ghi chú nhanh "')
        check(f'app-name = "{"x" * publish.MAX_APP_NAME}"')

    def test_a_panel_has_none(self):
        self.assertIn("only a window has", refusal('kind = "panel"\napp-name = "Notes"'))

    def test_it_is_one_line_of_something_and_short(self):
        self.assertIn("app-name is empty", refusal('app-name = "  "'))
        self.assertIn("one line", refusal('app-name = "Two\\nlines"'))
        self.assertIn("longer than 32", refusal(f'app-name = "{"x" * (publish.MAX_APP_NAME + 1)}"'))
        self.assertIn("not text", refusal("app-name = 1"))


class WindowButtons(unittest.TestCase):
    def test_a_window_may_keep_close_alone(self):
        check('window-buttons = "close"')
        check('window-buttons = "all"')
        check('window-buttons = "close"\nmaximizable = false\nminimizable = false')

    def test_a_panel_has_no_title_bar_buttons(self):
        self.assertIn("only a window has", refusal('kind = "panel"\nwindow-buttons = "close"'))

    def test_it_is_all_or_close(self):
        for wrong in ('window-buttons = "none"', 'window-buttons = "Close"', "window-buttons = true"):
            self.assertIn('is not "all" or "close"', refusal(wrong), wrong)


class AllDesktops(unittest.TestCase):
    def test_a_panel_of_its_own_says_it(self):
        check('kind = "panel"\nall-desktops = true')
        check('kind = "panel"\nposition = "top-right"\nfocus = false\nall-desktops = false')
        check('kind = "panel"\nall_desktops = true')

    def test_a_window_and_a_tied_panel_have_none(self):
        self.assertIn("only a panel has", refusal("all-desktops = true"))
        self.assertIn("beside the selection", refusal('kind = "panel"\nposition = "selection"\nall-desktops = true'))

    def test_it_is_true_or_false(self):
        self.assertIn("is not true or false", refusal('kind = "panel"\nall-desktops = "yes"'))


class RememberFrame(unittest.TestCase):
    def test_it_is_true_or_false(self):
        check("remember-frame = true")
        self.assertIn("not true or false", refusal('remember-frame = "yes"'))



class KeepAlive(unittest.TestCase):
    # A window's as well as a panel's since Lumi 1.65.
    def test_a_window_or_a_panel_and_one_page(self):
        check('kind = "panel"\nkeep-alive = true')
        check("keep-alive = true")
        self.assertIn("the panel card's keep-alive = 'yes' is not true or false", refusal('kind = "panel"\nkeep-alive = "yes"'))
        self.assertIn("the window card's keep-alive = 'yes' is not true or false", refusal('keep-alive = "yes"'))
        self.assertIn("one panel's — leave copies out", refusal('kind = "panel"\ncopies = 3\nkeep-alive = true'))
        self.assertIn("one window's — leave copies out", refusal("copies = 3\nkeep-alive = true"))


class KeepSites(unittest.TestCase):
    def test_a_kept_page_keeps_its_sites(self):
        check('kind = "panel"\nkeep-alive = true\nkeep-sites = true')
        check("keep-alive = true\nkeep-sites = true")
        check('kind = "panel"\nkeep-sites = false')

    def test_without_keep_alive_it_is_refused(self):
        self.assertIn("needs keep-alive = true", refusal('kind = "panel"\nkeep-sites = true'))
        self.assertIn("needs keep-alive = true", refusal("keep-sites = true"))

    def test_it_is_true_or_false(self):
        self.assertIn("is not true or false", refusal('kind = "panel"\nkeep-alive = true\nkeep-sites = "yes"'))


class SelectionWatch(unittest.TestCase):
    def manifest(self, capabilities: str, line: str):
        return tomllib.loads(
            BASE.replace('version = "1.0.0"', f'version = "1.0.0"\ncapabilities = [{capabilities}]\n{line}').format(fields="")
        )

    def test_hearing_selections_needs_the_permission(self):
        for event in ("selection", "keyboard-selection", "selection-watching"):
            with self.assertRaises(SystemExit) as caught:
                publish.check_manifest("dev.you.thing", self.manifest('"accessibility"', f'events = ["{event}"]'))
            self.assertIn("needs the selection-watch capability", str(caught.exception.code))
            publish.check_manifest("dev.you.thing", self.manifest('"selection-watch"', f'events = ["{event}"]'))

    def test_where_the_switch_starts_needs_the_permission(self):
        publish.check_manifest("dev.you.thing", self.manifest('"selection-watch"', "selection-watch-default = false"))
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.manifest("", "selection-watch-default = false"))
        self.assertIn("needs the selection-watch capability", str(caught.exception.code))
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.manifest('"selection-watch"', 'selection-watch-default = "off"'))
        self.assertIn("is not true or false", str(caught.exception.code))


class TextInput(unittest.TestCase):
    def manifest(self, capabilities: str, line: str = ""):
        return tomllib.loads(
            BASE.replace('version = "1.0.0"', f'version = "1.0.0"\ncapabilities = [{capabilities}]\n{line}').format(fields="")
        )

    def refusal(self, capabilities: str, line: str = "") -> str:
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.manifest(capabilities, line))
        return str(caught.exception.code)

    def test_it_never_stands_beside_a_way_off_the_mac(self):
        for capabilities, named in (('"text-input", "network"', "network"), ('"ai", "text-input"', "ai")):
            self.assertIn(f"text-input cannot be declared with {named}", self.refusal(capabilities))
        publish.check_manifest("dev.you.thing", self.manifest('"text-input", "front-app"', 'events = ["text-input", "text-input-enabled", "front-app"]'))

    def test_its_events_and_switch_need_their_words(self):
        for event, needs in (("text-input", "text-input"), ("text-input-enabled", "text-input"), ("front-app", "front-app")):
            self.assertIn(f"needs the {needs} capability", self.refusal('"menu"', f'events = ["{event}"]'))
        publish.check_manifest("dev.you.thing", self.manifest('"text-input"', "text-input-default = false"))
        self.assertIn("needs the text-input capability", self.refusal("", "text-input-default = false"))
        self.assertIn("is not true or false", self.refusal('"text-input"', 'text-input-default = "off"'))

    def test_focus_areas_need_their_event_a_name_and_one_thing_to_be_told_by(self):
        def said(rule='class = "x"', name="here", events='"focus-area"', floor="1.122.0", capabilities='"focus-area"', table=True):
            text = (
                f'[extension]\nid = "dev.you.thing"\nname = "Thing"\nversion = "1.0.0"\nauthor = "You"\n'
                f'capabilities = [{capabilities}]\nevents = [{events}]\nmin-lumi-version = "{floor}"\n'
            )
            return tomllib.loads(text + (f'[[focus-area]]\nname = "{name}"\n[[focus-area.match]]\n{rule}\n' if table else ""))

        for fine in (said(), said('role = "AXSearchField"'), said('heading = "T"\napps = ["com.you.*", "org.them.app"]')):
            publish.check_focus_areas("dev.you.thing", fine)
        for bad, says in (
            (said(events=""), "add it to events"),
            (said(table=False), "add a [[focus-area]]"),
            (said(name="Here!"), "lowercase"),
            (said(rule=""), "exactly one of"),
            (said('id = "x"\nclass = "y"'), "exactly one of"),
            (said('id = " "'), "empty"),
            (said('heading = "T"'), "text on screen"),
            (said('id = "x"\napps = ["com.*"]'), "not a bundle id"),
            (said('id = "x"\napps = ["*"]'), "not a bundle id"),
            (said(floor="1.121.0"), "1.122.0"),
        ):
            with self.assertRaises(SystemExit) as stopped:
                publish.check_focus_areas("dev.you.thing", bad)
            self.assertIn(says, str(stopped.exception))

    def test_suggestions_need_their_word_table_event_and_marks(self):
        def said(capabilities='"suggestions"', events='"suggest"', floor="1.121.0", table='triggers = ["@"]'):
            text = BASE.replace(
                'version = "1.0.0"',
                f'version = "1.0.0"\ncapabilities = [{capabilities}]\nevents = [{events}]\nmin-lumi-version = "{floor}"',
            ).format(fields="")
            return tomllib.loads(text + (f"\n[suggestions]\n{table}\n" if table else ""))

        for fine in (said(), said(capabilities='"suggestions", "network"'), said(table='triggers = ["@", "#"]\nlayout = "row"'),
                     said(table='triggers = ["@"]\nmarks = "any"'), said(table='triggers = ["@"]\nmarks = [")", "-"]')):
            publish.check_manifest("dev.you.thing", fine)
        for wrong, why in (
            (said(capabilities="", events=""), "needs the suggestions capability"),
            (said(table=""), "add [suggestions] with triggers"),
            (said(table='triggers = ["@"]\nmarks = "some"'), 'marks is "any", or a list'),
            (said(table='triggers = ["@"]\nmarks = ["a"]'), "must be one mark or symbol"),
            (said(table='triggers = ["@"]\nmarks = [")", ")"]'), "twice"),
            (said(table="triggers = []"), "1 to 12 characters"),
            (said(table='triggers = ["a"]'), "one mark or symbol"),
            (said(table='triggers = [" "]'), "one mark or symbol"),
            (said(table='triggers = ["@@"]'), "one mark or symbol"),
            (said(table='triggers = ["@", "@"]'), "twice"),
            (said(table='triggers = ["@"]\nlayout = "grid"'), "is not one Lumi draws"),
            (said(events=""), "add it to events"),
            (said(floor="1.120.0"), "from Lumi 1.121.0"),
        ):
            with self.assertRaises(SystemExit) as caught:
                publish.check_manifest("dev.you.thing", wrong)
            self.assertIn(why, str(caught.exception.code))

    def test_the_sound_stop_row_and_sound_ended_need_the_word(self):
        publish.check_manifest("dev.you.thing", self.manifest('"sound"', 'sound-stop-row = false\nevents = ["sound-ended"]'))
        self.assertIn("needs the sound capability", self.refusal('"menu"', "sound-stop-row = false"))
        self.assertIn("is not true or false", self.refusal('"sound"', 'sound-stop-row = "no"'))
        self.assertIn("needs the sound capability", self.refusal('"menu"', 'events = ["sound-ended"]'))

    def test_the_audio_devices_row_and_event_need_the_word(self):
        publish.check_manifest("dev.you.thing", self.manifest('"audio-devices"', 'audio-devices-row = false\nevents = ["audio-devices"]'))
        self.assertIn("needs the audio-devices capability", self.refusal('"menu"', "audio-devices-row = false"))
        self.assertIn("is not true or false", self.refusal('"audio-devices"', 'audio-devices-row = "no"'))
        self.assertIn("needs the audio-devices capability", self.refusal('"menu"', 'events = ["audio-devices"]'))

    def test_away_needs_its_word_and_its_floor(self):
        self.assertIn("needs the away capability", self.refusal('"menu"', 'events = ["away"]'))
        self.assertIn('set min-lumi-version to "1.81.0"', self.refusal('"away"', 'events = ["away"]'))
        self.assertIn('set min-lumi-version to "1.81.0"', self.refusal('"away"'))
        publish.check_manifest("dev.you.thing", self.manifest('"away"', 'min-lumi-version = "1.81.0"\nevents = ["away"]'))

    def test_audio_output_use_and_a_kept_press_need_their_words_and_their_floor(self):
        self.assertIn("needs the audio-output-use capability", self.refusal('"menu"', 'events = ["audio-output-use"]'))
        self.assertIn("needs the offer capability", self.refusal('"menu"', 'events = ["kept-press"]'))
        self.assertIn('set min-lumi-version to "1.102.0"', self.refusal('"audio-output-use"'))
        self.assertIn('set min-lumi-version to "1.102.0"', self.refusal('"offer"', 'min-lumi-version = "1.101.0"\nevents = ["kept-press"]'))
        publish.check_manifest("dev.you.thing", self.manifest('"audio-output-use", "offer"', 'min-lumi-version = "1.102.0"\nevents = ["audio-output-use", "kept-press"]'))

    def test_hearing_what_was_cut_short_needs_no_capability_but_its_floor(self):
        self.assertIn('set min-lumi-version to "1.103.0"', self.refusal('"menu"', 'min-lumi-version = "1.102.0"\nevents = ["interrupted"]'))
        publish.check_manifest("dev.you.thing", self.manifest('"menu"', 'min-lumi-version = "1.103.0"\nevents = ["interrupted"]'))

    def test_disks_and_scans_need_their_words_and_their_floor(self):
        self.assertIn("needs the volumes capability", self.refusal('"menu"', 'min-lumi-version = "1.106.0"\nevents = ["volumes-changed"]'))
        self.assertIn("needs the file-index capability", self.refusal('"volumes"', 'min-lumi-version = "1.106.0"\nevents = ["scan"]'))
        self.assertIn('set min-lumi-version to "1.106.0"', self.refusal('"volumes"', 'min-lumi-version = "1.105.0"'))
        self.assertIn('set min-lumi-version to "1.106.0"', self.refusal('"file-index"', 'min-lumi-version = "1.105.0"\nevents = ["scan"]'))
        publish.check_manifest("dev.you.thing", self.manifest('"volumes"', 'min-lumi-version = "1.106.0"\nevents = ["volumes-changed"]'))
        # `file-index` brings `volumes`, as Lumi's parse puts it.
        publish.check_manifest("dev.you.thing", self.manifest('"file-index"', 'min-lumi-version = "1.106.0"\nevents = ["volumes-changed", "scan"]'))

    def test_the_menu_bar_item_heading_needs_the_item(self):
        publish.check_manifest("dev.you.thing", self.manifest('"menu-bar-item"', "menu-bar-item-heading = false"))
        self.assertIn("needs the menu-bar-item capability", self.refusal('"menu"', "menu-bar-item-heading = false"))
        self.assertIn("is not true or false", self.refusal('"menu-bar-item"', 'menu-bar-item-heading = "no"'))
        self.assertIn("needs the menu-bar-item capability", self.refusal('"menu"', 'events = ["menu-bar-item-shown"]'))
        publish.check_manifest("dev.you.thing", self.manifest('"menu-bar-item"', "menu-bar-item-settings = false"))
        self.assertIn("needs the menu-bar-item capability", self.refusal('"menu"', "menu-bar-item-settings = false"))
        self.assertIn("is not true or false", self.refusal('"menu-bar-item"', "menu-bar-item-settings = 0"))

    def test_a_right_click_on_the_item_runs_a_declared_command(self):
        publish.check_manifest("dev.you.thing", self.manifest('"menu-bar-item"', 'menu-bar-item-right-click = "open"'))
        self.assertIn("does not declare", self.refusal('"menu-bar-item"', 'menu-bar-item-right-click = "quit"'))
        self.assertIn("needs the menu-bar-item capability", self.refusal('"menu"', 'menu-bar-item-right-click = "open"'))
        self.assertIn("is not a command's name", self.refusal('"menu-bar-item"', "menu-bar-item-right-click = true"))

    def test_only_a_public_source_may_type(self):
        ext = {"capabilities": ["text-input"]}
        publish.check_open_source({"id": "dev.you.thing"}, ext)
        publish.check_open_source({"id": "dev.you.thing", "private": True}, {"capabilities": ["menu"]})
        with self.assertRaises(SystemExit) as caught:
            publish.check_open_source({"id": "dev.you.thing", "private": True}, ext)
        self.assertIn("only an extension whose source is public", str(caught.exception.code))


class Held(unittest.TestCase):
    """A held command (`hold = true`, Lumi 1.79) names 1.79.0 as its floor —
    an older Lumi would run it once, on the press — and declares no param
    under the key Lumi's own `hold` goes in."""

    def manifest(self, extension: str, command: str):
        return tomllib.loads(
            BASE.replace('version = "1.0.0"', f'version = "1.0.0"\n{extension}')
            .replace('label = "Open"', f'label = "Open"\n{command}')
            .format(fields="")
        )

    def refusal(self, extension: str, command: str) -> str:
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.manifest(extension, command))
        return str(caught.exception.code)

    def test_a_held_command_names_its_floor(self):
        publish.check_manifest("dev.you.thing", self.manifest('min-lumi-version = "1.79.0"', "hold = true"))
        publish.check_manifest("dev.you.thing", self.manifest('min-lumi-version = "1.80.2"', "hold = true"))
        self.assertIn("set min-lumi-version", self.refusal('min-lumi-version = "1.77.0"', "hold = true"))
        # 1.78.0 shipped without held commands.
        self.assertIn("set min-lumi-version", self.refusal('min-lumi-version = "1.78.0"', "hold = true"))
        self.assertIn("set min-lumi-version", self.refusal("", "hold = true"))
        # Not held, no floor is asked.
        publish.check_manifest("dev.you.thing", self.manifest("", "hold = false"))

    def test_hold_is_true_or_false_and_shadows_no_param(self):
        self.assertIn("is not true or false", self.refusal('min-lumi-version = "1.79.0"', 'hold = "yes"'))
        shadow = 'hold = true\n\n[[command.params]]\nname = "hold"\nlabel = "Hold"\nkind = "text"'
        self.assertIn("give the param another name", self.refusal('min-lumi-version = "1.79.0"', shadow))

    def test_held_after_ms_is_a_held_commands_within_its_bounds(self):
        floor = 'min-lumi-version = "1.79.0"'
        publish.check_manifest("dev.you.thing", self.manifest(floor, "hold = true\nheld-after-ms = 300"))
        self.assertIn("needs hold = true", self.refusal(floor, "held-after-ms = 300"))
        for said in ("99", "2001", '"300"', "true"):
            self.assertIn("is not between 100 and 2000", self.refusal(floor, f"hold = true\nheld-after-ms = {said}"))


class Ai(unittest.TestCase):
    def test_it_is_a_capability_lumi_offers(self):
        publish.check_manifest("dev.you.thing", tomllib.loads(
            BASE.replace('version = "1.0.0"', 'version = "1.0.0"\ncapabilities = ["ai"]').format(fields="")
        ))


class Preload(unittest.TestCase):
    GRANTED =BASE.replace('version = "1.0.0"', 'version = "1.0.0"\ncapabilities = ["preload"]')

    def granted(self, fields: str) -> None:
        publish.check_manifest("dev.you.thing", tomllib.loads(self.GRANTED.format(fields=fields)))

    # A window's as well as a panel's since Lumi 1.65.
    def test_a_kept_window_or_panel_with_its_permission(self):
        self.granted('kind = "panel"\nkeep-alive = true\npreload = true')
        self.granted("keep-alive = true\npreload = true")
        check('kind = "panel"\npreload = false')
        check("preload = false")
        self.assertIn("the panel card asks to be loaded ahead, which needs keep-alive", refusal('kind = "panel"\npreload = true'))
        self.assertIn("the window card asks to be loaded ahead, which needs keep-alive", refusal("preload = true"))
        self.assertIn("needs the preload capability", refusal('kind = "panel"\nkeep-alive = true\npreload = true'))
        self.assertIn("needs the preload capability", refusal("keep-alive = true\npreload = true"))

    def test_its_event_needs_the_permission(self):
        heard = BASE.replace('version = "1.0.0"', 'version = "1.0.0"\nevents = ["preload-enabled"]')
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", tomllib.loads(heard.format(fields="")))
        self.assertIn("needs the preload capability", str(caught.exception.code))
        both = heard.replace("events =", 'capabilities = ["preload"]\nevents =')
        publish.check_manifest("dev.you.thing", tomllib.loads(both.format(fields="")))

    def test_where_the_switch_starts_needs_the_permission(self):
        starts = lambda capabilities, line: tomllib.loads(
            BASE.replace('version = "1.0.0"', f'version = "1.0.0"\ncapabilities = [{capabilities}]\n{line}').format(fields="")
        )
        publish.check_manifest("dev.you.thing", starts('"preload"', "preload-default = false"))
        publish.check_manifest("dev.you.thing", starts('"preload"', "preload-default = true"))
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", starts("", "preload-default = false"))
        self.assertIn("needs the preload capability", str(caught.exception.code))
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", starts('"preload"', 'preload-default = "off"'))
        self.assertIn("is not true or false", str(caught.exception.code))


class LongestRecording(unittest.TestCase):
    """`longest-recording-minutes`: Lumi's `manifest.rs` refuses it without
    a live source to record and outside 1 to 480 minutes, and so does the
    store, so a package Lumi would refuse is never built."""

    def starts(self, capabilities: str, line: str) -> dict:
        return tomllib.loads(
            BASE.replace('version = "1.0.0"', f'version = "1.0.0"\ncapabilities = [{capabilities}]\n{line}').format(fields="")
        )

    def test_a_live_source_starts_it_inside_its_bounds(self):
        live = '"microphone", "keep-audio"'
        for minutes in (1, 120, 480):
            publish.check_manifest("dev.you.thing", self.starts(live, f"longest-recording-minutes = {minutes}"))
        publish.check_manifest("dev.you.thing", self.starts('"system-audio", "keep-audio"', "longest-recording-minutes = 120"))
        publish.check_manifest("dev.you.thing", self.starts(live, ""))

    def test_it_needs_a_live_source(self):
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.starts('"speech"', "longest-recording-minutes = 120"))
        self.assertIn("needs microphone or system-audio", str(caught.exception.code))

    def test_it_is_a_whole_number_of_minutes_inside_its_bounds(self):
        for wild in ("0", "481", "120.5", '"120"', "true"):
            with self.assertRaises(SystemExit) as caught:
                publish.check_manifest("dev.you.thing", self.starts('"microphone", "keep-audio"', f"longest-recording-minutes = {wild}"))
            self.assertIn("it may be 1 to 480 minutes", str(caught.exception.code), wild)


class MicrophoneUse(unittest.TestCase):
    """`microphone-use`, `microphone-sites` and `offer` (Lumi 1.65): the
    words Lumi's `manifest.rs` takes, its event under its own word, and the
    site reader only beside the set it reads from — same sentences."""

    def starts(self, capabilities: str, line: str = "") -> dict:
        return tomllib.loads(
            BASE.replace('version = "1.0.0"', f'version = "1.0.0"\ncapabilities = [{capabilities}]\n{line}').format(fields="")
        )

    def test_the_words_and_the_event_are_taken(self):
        publish.check_manifest("dev.you.thing", self.starts('"microphone-use"', 'events = ["microphone-use"]'))
        publish.check_manifest("dev.you.thing", self.starts('"microphone-use", "microphone-sites", "offer"'))

    def test_the_event_needs_its_word(self):
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.starts('"speech", "microphone"', 'events = ["microphone-use"]'))
        self.assertIn("needs the microphone-use capability", str(caught.exception.code))

    def test_the_site_reader_stands_beside_the_set(self):
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", self.starts('"microphone-sites"'))
        self.assertIn("declare microphone-use beside it", str(caught.exception.code))


if __name__ == "__main__":
    unittest.main()


class BesideTheSelection(unittest.TestCase):
    """`position = "selection"` (Lumi 1.47): a panel's word, with no place of
    its own — `manifest.rs`'s refusals, same sentence."""

    def test_a_panel_may_open_beside_the_selection(self):
        check('kind = "panel"\nposition = "selection"')
        check('kind = "panel"\nposition = "selection"\nfocus = false')

    def test_a_window_may_not(self):
        self.assertIn("only a panel has", refusal('position = "selection"'))

    def test_it_says_where_beside_it_in_words(self):
        check('kind = "panel"\nposition = "selection"\nanchor = { at = "end", side = "below" }')
        check('kind = "panel"\nposition = "selection"\nanchor = { side = "pointer" }')
        check('kind = "panel"\nposition = "selection"\nanchor = {}')
        self.assertIn("stands at", refusal('kind = "panel"\nposition = "selection"\nanchor = { at = "middle" }'))
        self.assertIn('"above", "below" or "pointer"', refusal('kind = "panel"\nposition = "selection"\nanchor = { side = "left" }'))
        self.assertIn("a table of at and side", refusal('kind = "panel"\nposition = "selection"\nanchor = { gap = 4 }'))
        self.assertIn('only a panel at position = "selection"', refusal('kind = "panel"\nposition = "top-right"\nanchor = { at = "end" }'))

    def test_it_says_what_a_scroll_does_in_words(self):
        check('kind = "panel"\nposition = "selection"\nfocus = false\nscroll = "follow"')
        check('kind = "panel"\nposition = "selection"\nscroll = "hide"')
        self.assertIn('"hide" or "follow"', refusal('kind = "panel"\nposition = "selection"\nscroll = "stay"'))
        self.assertIn('only a panel at position = "selection"', refusal('kind = "panel"\nposition = "top-right"\nscroll = "follow"'))

    def test_it_has_no_place_of_its_own(self):
        for key in ("remember-frame = true", "restore = true", "copies = 4"):
            refused = refusal(f'kind = "panel"\nposition = "selection"\n{key}')
            self.assertIn("opens beside the selection", refused)


ITEM_BASE = """
[extension]
id = "dev.you.thing"
name = "Thing"
version = "1.0.0"
capabilities = ["menu-bar-item"]

[[command]]
name = "open"
label = "Open"

[[window]]
name = "card"
path = "card.html"
kind = "panel"
position = "menu-bar-item"
{fields}
"""


def under_item(fields: str) -> None:
    publish.check_manifest("dev.you.thing", tomllib.loads(ITEM_BASE.format(fields=fields)))


def under_item_refusal(fields: str) -> str:
    with unittest.TestCase().assertRaises(SystemExit) as caught:
        under_item(fields)
    return str(caught.exception.code)


class UnderTheMenuBarItem(unittest.TestCase):
    """`position = "menu-bar-item"` (Lumi 1.61): a panel's word that needs
    the item's capability, one per extension, an edge for its anchor and
    never a side, and no place of its own — `manifest.rs`'s refusals, same
    sentences."""

    def test_a_panel_may_open_under_the_item(self):
        under_item("")
        under_item("focus = false")
        under_item('material = "popover"\nkeep-alive = true')

    def test_it_needs_the_items_capability(self):
        self.assertIn("needs the menu-bar-item capability", refusal('kind = "panel"\nposition = "menu-bar-item"'))

    def test_a_window_may_not(self):
        self.assertIn("only a panel has", refusal('position = "menu-bar-item"'))

    def test_its_anchor_is_an_edge_and_never_a_side(self):
        under_item('anchor = { at = "center" }')
        under_item('anchor = { at = "end" }')
        under_item("anchor = {}")
        self.assertIn("always goes below the item", under_item_refusal('anchor = { side = "above" }'))
        self.assertIn("always goes below the item", under_item_refusal('anchor = { at = "end", side = "below" }'))
        self.assertIn("under the menu bar item stands at", under_item_refusal('anchor = { at = "middle" }'))

    def test_it_has_no_place_of_its_own(self):
        for key in ("remember-frame = true", "restore = true", "copies = 4"):
            self.assertIn("under the extension's item in the menu bar", under_item_refusal(key))

    def test_the_selections_keys_stay_the_selections(self):
        self.assertIn('only a panel at position = "selection"', under_item_refusal('scroll = "follow"'))

    def test_it_may_point_an_arrow_cut_into_its_glass(self):
        under_item('material = "popover"\narrow = true')
        under_item('material = "hud"\narrow = false')
        self.assertIn("cut into its glass", under_item_refusal("arrow = true"))
        self.assertIn("cut into its glass", under_item_refusal('material = "clear"\narrow = true'))
        self.assertIn("leave overhang out", under_item_refusal('material = "popover"\narrow = true\noverhang = 40'))
        self.assertIn("is not true or false", under_item_refusal('material = "popover"\narrow = "yes"'))
        self.assertIn('only a panel at position = "menu-bar-item"', refusal('kind = "panel"\nmaterial = "popover"\narrow = true'))

    def test_one_item_opens_one_panel(self):
        second = '\n[[window]]\nname = "other"\npath = "other.html"\nkind = "panel"\nposition = "menu-bar-item"'
        self.assertIn("both open under the extension's item", under_item_refusal(second))


BESIDE_BASE = """
[extension]
id = "dev.you.thing"
name = "Thing"
version = "1.0.0"

[[command]]
name = "open"
label = "Open"

[[window]]
name = "pill"
path = "pill.html"
kind = "panel"
position = "bottom-right"

[[window]]
name = "menu"
path = "menu.html"
kind = "panel"
position = "window"
{fields}
"""


def beside_pill(fields: str) -> None:
    publish.check_manifest("dev.you.thing", tomllib.loads(BESIDE_BASE.format(fields=fields)))


def beside_pill_refusal(fields: str) -> str:
    with unittest.TestCase().assertRaises(SystemExit) as caught:
        beside_pill(fields)
    return str(caught.exception.code)


class BesideAnotherWindow(unittest.TestCase):
    """`position = "window"` (Lumi 1.66): a panel's word that names another
    window the manifest declares and never itself, an edge and above or
    below for its anchor, and no place of its own — `manifest.rs`'s
    refusals, same sentences."""

    def test_a_panel_may_stand_beside_another_window(self):
        beside_pill('anchor = { window = "pill" }')
        beside_pill('anchor = { window = "pill", at = "end", side = "above" }')
        beside_pill('anchor = { window = "pill", at = "center", side = "below" }\nfocus = false')

    def test_it_may_name_a_window_with_copies_by_its_declarations_name(self):
        """Lumi 1.76: beside whichever copy's page asked for it."""
        cards = BESIDE_BASE.format(fields='anchor = {{ window = "{beside}" }}').replace(
            'position = "bottom-right"', 'position = "bottom-right"\ncopies = 3'
        )
        for beside in ("pill", "pill-2"):
            publish.check_manifest("dev.you.thing", tomllib.loads(cards.format(beside=beside)))
        for nothing in ("pill-9", "pills"):
            with self.assertRaises(SystemExit) as caught:
                publish.check_manifest("dev.you.thing", tomllib.loads(cards.format(beside=nothing)))
            self.assertIn("declares no window as", str(caught.exception.code))
        self.assertIn("declares no window as", beside_pill_refusal('anchor = { window = "pill-1" }'))

    def test_it_names_a_window_the_manifest_declares_and_not_itself(self):
        self.assertIn("names none", beside_pill_refusal(""))
        self.assertIn("names none", beside_pill_refusal('anchor = { at = "end" }'))
        self.assertIn("declares no window as", beside_pill_refusal('anchor = { window = "nope" }'))
        self.assertIn("beside itself", beside_pill_refusal('anchor = { window = "menu" }'))

    def test_it_goes_above_or_below(self):
        self.assertIn('goes "above", "below", "trailing" or "leading"', beside_pill_refusal('anchor = { window = "pill", side = "pointer" }'))
        self.assertIn("beside a window stands at", beside_pill_refusal('anchor = { window = "pill", at = "middle" }'))

    def test_it_may_stand_across_it_from_lumi_1_90(self):
        """Lumi 1.90: to its right or left, a submenu beside its menu — and
        beside a panel as beside any window. An older Lumi refuses both
        words, so the manifest names 1.90.0; an arrow never points across."""
        floored = BESIDE_BASE.replace('version = "1.0.0"', 'version = "1.0.0"\nmin-lumi-version = "1.90.0"')
        for side in ("trailing", "leading"):
            fields = f'anchor = {{ window = "pill", at = "start", side = "{side}", follow = true }}\nfocus = false'
            publish.check_manifest("dev.you.thing", tomllib.loads(floored.format(fields=fields)))
            self.assertIn('set min-lumi-version to "1.90.0"', beside_pill_refusal(fields))
        self.assertIn('goes "above", "below", "trailing" or "leading"', beside_pill_refusal('anchor = { window = "pill", side = "right" }'))
        arrowed = 'anchor = { window = "pill", side = "trailing" }\nmaterial = "popover"\narrow = true'
        with self.assertRaises(SystemExit) as caught:
            publish.check_manifest("dev.you.thing", tomllib.loads(floored.format(fields=arrowed)))
        self.assertIn("leave arrow out", str(caught.exception.code))
        # Beside the selection, still above, below or the pointer's side.
        self.assertIn('"above", "below" or "pointer"', refusal('kind = "panel"\nposition = "selection"\nanchor = { side = "trailing" }'))

    def test_it_may_stand_beside_whichever_of_several_asked_from_lumi_1_93(self):
        """Lumi 1.93: `anchor = { window = ["a", "b"] }` stands the panel
        beside whichever listed window's page asked — each declared, not
        itself, named once. An older Lumi refuses the list, so the manifest
        names 1.93.0."""
        three = BESIDE_BASE.replace('version = "1.0.0"', 'version = "1.0.0"\nmin-lumi-version = "1.93.0"') + (
            '\n[[window]]\nname = "main"\npath = "main.html"\n'
        )
        publish.check_manifest("dev.you.thing", tomllib.loads(three.format(fields='anchor = { window = ["pill", "main"], at = "end", side = "below" }')))
        for fields, said in (
            ('anchor = { window = ["pill", "nope"] }', "declares no window as"),
            ('anchor = { window = ["pill", "menu"] }', "beside itself"),
            ('anchor = { window = ["pill", " "] }', "lists a window with no name"),
            ('anchor = { window = ["pill", "pill"] }', "names 'pill' twice"),
            ("anchor = { window = [] }", "names none"),
        ):
            with self.subTest(fields), self.assertRaises(SystemExit) as caught:
                publish.check_manifest("dev.you.thing", tomllib.loads(three.format(fields=fields)))
            self.assertIn(said, str(caught.exception.code))
        self.assertIn('set min-lumi-version to "1.93.0"', beside_pill_refusal('anchor = { window = ["pill"] }'))
        self.assertIn("only a panel at position", refusal('kind = "panel"\nposition = "selection"\nanchor = { window = ["pill"] }'))

    def test_it_has_no_place_of_its_own(self):
        for key in ("remember-frame = true", "restore = true", "copies = 4"):
            self.assertIn("beside another of the extension's windows", beside_pill_refusal(f'anchor = {{ window = "pill" }}\n{key}'))

    def test_it_may_point_an_arrow_cut_into_its_glass(self):
        beside_pill('anchor = { window = "pill" }\nmaterial = "popover"\narrow = true')
        self.assertIn("cut into its glass", beside_pill_refusal('anchor = { window = "pill" }\narrow = true'))
        self.assertIn("leave overhang out", beside_pill_refusal('anchor = { window = "pill" }\nmaterial = "popover"\narrow = true\noverhang = 10'))

    def test_the_window_is_its_positions_alone(self):
        self.assertIn('only a panel at position = "window"', refusal('kind = "panel"\nposition = "selection"\nanchor = { window = "card" }'))
        self.assertIn("only a panel has", refusal('position = "window"'))

    def test_it_may_follow_its_window_and_only_it(self):
        beside_pill('anchor = { window = "pill", follow = true }')
        beside_pill('anchor = { window = "pill", at = "end", side = "above", follow = false }')
        self.assertIn("follow is true or false", beside_pill_refusal('anchor = { window = "pill", follow = "yes" }'))
        refused = refusal('kind = "panel"\nposition = "selection"\nanchor = { follow = true }')
        self.assertIn('anchor follow, which only a panel at position = "window"', refused)


class PanelFloor(unittest.TestCase):
    """A panel's floor is a panel's (`PANEL_*_MIN`, Lumi 1.47): a one-row
    panel may say how small it can be made; a window keeps its own floor."""

    def test_a_panel_may_be_one_row_tall(self):
        check('kind = "panel"\nwidth = 200\nheight = 36\nmin-height = 32')

    def test_each_kind_is_held_to_its_own_floor(self):
        # A panel 36 tall may not say it can be made 40: 40 is its floor now.
        refused = refusal('kind = "panel"\nwidth = 200\nheight = 36\nmin-height = 40')
        self.assertIn("more than its height", refused)
        # A window holds both up to 180, where neither is more than the other.
        check('width = 200\nheight = 36\nmin-height = 40')
