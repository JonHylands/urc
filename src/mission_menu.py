#
#   mission_menu.py - a robot's missions, as the robot describes them (the current
#   URC protocol): its categories, then a category's missions, then RUN.
#
#   MissionMenu(window_manager, display, mac, title, accent, run) pushes an "asking"
#   screen, then, when the robot answers, a chain of category screens (swipe between
#   them); OPEN shows that category's missions, RUN calls run(mission_name, cat).
#   If another URC has the robot, the screen says who, with TAKE CONTROL.
#

from util import *
from window import *
from machine import Timer
from telemetry import LINK
from robot_session import MissionCatalog
import NotoSans_15 as font_15
import NotoSans_20 as font_20
import NotoSans_25 as font_25
import NotoSans_32 as font_32

MENU_TIMER = 3      # 0: screensaver, 1: run screens, 2: the admin screen's battery


def fit(display, text, font, width):
    """text, cut to fit width pixels."""
    text = str(text)
    if display.text_width(text, font) <= width:
        return text
    while text and display.text_width(text + '..', font) > width:
        text = text[:-1]
    return text + '..'


def wrap(display, text, font, width, max_lines):
    """text as lines that fit width pixels; the last one cut if there's more."""
    words = str(text).split()
    lines = []
    line = ''
    for word in words:
        trial = word if not line else line + ' ' + word
        if display.text_width(trial, font) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        line = word
        if len(lines) == max_lines:
            break
    if line and len(lines) < max_lines:
        lines.append(line)
    if len(lines) == max_lines and ' '.join(lines) != ' '.join(words):
        lines[-1] = fit(display, lines[-1] + ' ...', font, width)
    return [fit(display, l, font, width) for l in lines]


def frame(display, name, title):
    """A window with the usual three views: (window, top, middle, bottom)."""
    window = Window(display, name)
    top = View("Top", Point(0, 0), Point(240, 58))
    middle = View("Middle", Point(40, 58), Point(160, 124))
    bottom = View("Bottom", Point(0, 182), Point(240, 58))
    window.add_view(top)
    window.add_view(middle)
    window.add_view(bottom)
    top.add_component(VisualLabel(Point(0, 20), title, font_32, True, Color.TITLE))
    return window, top, middle, bottom


class MissionMenu:

    def __init__(self, window_manager, display, mac, title, run):
        self.window_manager = window_manager
        self.display = display
        self.title = title
        self.run = run
        self.connection = LINK.connect(mac, says_hello=True)
        self.catalog = MissionCatalog(self.connection)
        self.cat = None                 # waiting for this category's missions (None: the categories)
        self.shown = None               # what the waiting screen shows
        self.waiting = None
        self.timer = None
        self.catalog.ask_categories()
        self.show_waiting('Asking {}...'.format(title))
        self.start_timer()

    # -- the timer: the link, and the catalog's answers --

    def start_timer(self):
        if self.timer is None:
            self.timer = Timer(MENU_TIMER, mode=Timer.PERIODIC, freq=10, callback=self.update)

    def stop(self):
        if self.timer is not None:
            self.timer.deinit()
            self.timer = None
        self.connection.close()

    def update(self, timer):
        LINK.service()
        self.catalog.tick()
        state = self.catalog.state
        if state == 'ready':
            self.answered()
        elif state != self.shown and self.waiting is not None:
            self.show_state(state)

    def answered(self):
        self.catalog.state = 'idle'
        categories = self.catalog.categories or []
        missions = self.catalog.missions.get(self.cat, []) if self.cat is not None else None
        self.stop()                     # quiet until the next question (or a run screen opens its own)
        if self.waiting is not None:
            self.waiting = None         # first, so popping it isn't taken for a swipe away
            self.window_manager.pop_window()
        if missions is None:
            self.push_categories(categories)
        else:
            self.push_missions(self.cat, missions)

    # -- the waiting screen --

    def show_waiting(self, text):
        window, top, middle, bottom = frame(self.display, 'Asking', self.title)
        self.message = [VisualLabel(Point(0, 10 + 22 * i), '', font_15, True, Color.LABEL, Color.BACKGROUND)
                        for i in range(3)]
        for label in self.message:
            middle.add_component(label)
        self.action = VisualButton(Rectangle(Point(0, 80), Point(160, 35)), 'TRY AGAIN', font_25, Color.BUTTON)
        middle.add_component(self.action)
        self.action.register_click_handler(self.clicked_action)
        window.register_about_to_close(self.closed_waiting)
        self.waiting = window
        self.window_manager.push_window(window)
        self.set_message(text)
        self.shown = 'asking'

    def set_message(self, text):
        lines = wrap(self.display, text, font_15, 156, 3)
        for i, label in enumerate(self.message):
            label.set_text(lines[i] if i < len(lines) else '')

    def show_state(self, state):
        self.shown = state
        c = self.connection
        if state == 'no answer':
            self.set_message('No answer from {}. Is it on?'.format(self.title))
            self.action.text = 'TRY AGAIN'
        elif state == 'no control':
            self.set_message('{} is controlled by {}.'.format(self.title, c.controller or 'another URC'))
            self.action.text = 'TAKE CONTROL'
        elif state == 'asking control':
            self.set_message('Asking {} for control...'.format(c.controller or 'the other URC'))
        else:
            self.set_message('Asking {}...'.format(self.title))
        self.action.view.redraw(self.action)

    def clicked_action(self):
        self.reopen()
        state = self.catalog.state
        if state == 'no control':
            self.catalog.take_control()
        elif state in ('no answer', 'idle'):
            if self.cat is None:
                self.catalog.ask_categories()
            else:
                self.catalog.ask_missions(self.cat)
            self.show_state('asking')

    def closed_waiting(self, window):
        # Swiped away while waiting: give up (an answer that comes later is ignored).
        if self.waiting is window:
            self.waiting = None
            self.stop()

    # -- categories and missions --

    def push_categories(self, categories):
        if not categories:
            self.show_waiting('{} has no missions.'.format(self.title))
            return
        windows = []
        for category in categories:
            name = category.get('name', '?')
            window, top, middle, bottom = frame(self.display, 'Category: ' + name, self.title)
            middle.add_component(VisualLabel(Point(0, 0), fit(self.display, name, font_20, 160), font_20, True, Color.LABEL))
            for i, line in enumerate(wrap(self.display, category.get('desc', ''), font_15, 156, 2)):
                middle.add_component(VisualLabel(Point(0, 28 + 20 * i), line, font_15, True, Color.LABEL))
            button = VisualButton(Rectangle(Point(0, 80), Point(160, 35)), 'OPEN', font_25, Color.BUTTON)
            middle.add_component(button)
            button.register_click_handler(self.clicked_category, name)
            windows.append(window)
        self.window_manager.push_window_chain(WindowChain('Categories', windows))

    def reopen(self):
        if self.timer is None:
            self.connection = LINK.connect(self.connection.mac, says_hello=True)
            self.catalog = MissionCatalog(self.connection)
            self.start_timer()

    def clicked_category(self, cat):
        self.cat = cat
        self.reopen()
        self.catalog.ask_missions(cat)
        self.show_waiting('Asking for {}...'.format(cat))

    def push_missions(self, cat, missions):
        if not missions:
            self.show_waiting('No missions in {}.'.format(cat))
            return
        windows = []
        for mission in missions:
            name = mission.get('name', '?')
            window, top, middle, bottom = frame(self.display, 'Mission: ' + name, self.title)
            middle.add_component(VisualLabel(Point(0, 0), fit(self.display, name, font_20, 160), font_20, True, Color.LABEL))
            for i, line in enumerate(wrap(self.display, mission.get('desc', ''), font_15, 156, 2)):
                middle.add_component(VisualLabel(Point(0, 28 + 20 * i), line, font_15, True, Color.LABEL))
            button = VisualButton(Rectangle(Point(0, 80), Point(160, 35)), 'RUN', font_25, Color.BUTTON)
            middle.add_component(button)
            button.register_click_handler(self.clicked_run, (name, cat))
            windows.append(window)
        self.window_manager.push_window_chain(WindowChain('Missions', windows))

    def clicked_run(self, name_and_cat):
        # The run screen opens its own connection; the menu's goes quiet until it's needed again.
        self.stop()
        self.run(name_and_cat[0], name_and_cat[1])
