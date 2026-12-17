from util import *
from window import *
from telemetry import LINK
from robot_session import MissionRun
from mission_menu import MissionMenu, fit
import NotoSans_15 as font_15
import NotoSans_20 as font_20
import NotoSans_25 as font_25
import NotoSans_32 as font_32
from machine import Pin, Timer, ADC
import json
from secret import *
from util_windows import *


class RozWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_root_window()

    def build_root_window(self):
        self.root_window = Window(self.display, "Roz")

        box = Rectangle(Point(0, 0), Point(240, 240))
        main_view = View("Top", box.origin, box.extent)
        self.root_window.add_view(main_view)

        image = VisualJpgImage(box, 'RozRobot-240.jpg')
        main_view.add_component(image)

        # No Draw (invisible) button
        button = VisualButton(Rectangle(Point(0, 78), Point(160, 80)), '', font_15, Color.LABEL, False)
        main_view.add_component(button)
        button.register_click_handler(self.open_rover_window)

    def open_rover_window(self):
        RozChooseWindow(self.window_manager, self.display)


class RozChooseWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_rover_choose_window()
        self.window_manager.push_window(self.choose_window)

    def build_rover_choose_window(self):
        self.choose_window = Window(self.display, 'Roz Choose')

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.choose_window.add_view(top_view)
        self.choose_window.add_view(middle_view)
        self.choose_window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), 'ROZ', font_32, True, Color.TITLE)
        top_view.add_component(label)

        button_y = 20
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), "MISSION", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_mission)

        button_y += 40
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), "SENSORS", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_sensors)

        button_y += 40
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), "SERVOS", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_servos)

    def clicked_mission(self):
        print('Roz Missions')
        # The missions are Roz's: it lists them (the current URC protocol).
        MissionMenu(self.window_manager, self.display, ROZ_MAC_ADDRESS, 'ROZ', self.run_mission)

    def run_mission(self, mission_name, cat):
        print('Run Mission: {} ({})'.format(mission_name, cat))
        RozRunMissionWindow(self.window_manager, self.display, mission_name, cat)

    def clicked_sensors(self):
        print('Roz Sensors')
        NumericEntryWindow(self.window_manager, self.display, self.value_callback, 1.23)
        # RozSensorWindow(self.window_manager, self.display)

    def value_callback(self, value):
        print('Numeric value: {}'.format(value))

    def clicked_servos(self):
        print('Roz Servos')
        # RozMotorWindow(self.window_manager, self.display)


class RozRunMissionWindow:
    """A mission's run screen: tap the middle to pause or resume; swipe away to end it."""

    def __init__(self, window_manager, display, mission_name, cat=None):
        self.window_manager = window_manager
        self.display = display
        self.mission_name = mission_name
        self.connection = LINK.connect(ROZ_MAC_ADDRESS, says_hello=True)
        self.run = MissionRun(self.connection, mission_name, cat, failsafe=False)
        self.battery = ADC(Pin(1))
        self.battery.atten(ADC.ATTN_11DB)  # get the full range 0 - 3.3v
        self.urc_voltage = get_battery_level(self.battery)
        self.update_count = 0
        self.build_main_window()
        self.window_manager.push_window(self.main_window)
        self.window_manager.disable_screensaver()
        self.run.start()
        self.update_timer = Timer(1, mode=Timer.PERIODIC, freq=10, callback=self.update)

    def build_main_window(self):
        self.main_window = Window(self.display, "{} Run".format(self.mission_name))

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.main_window.add_view(top_view)
        self.main_window.add_view(middle_view)
        self.main_window.add_view(bottom_view)

        self.running_label = VisualLabel(Rectangle(Point(55, 20), Point(75, 20)), 'PAUSED', font_15, False, Color.ALERT_LABEL, Color.BACKGROUND)
        top_view.add_component(self.running_label)

        self.timer_label = VisualLabel(Rectangle(Point(135, 20), Point(50, 20)), '00:00', font_15, False, Color.LABEL, Color.BACKGROUND)
        top_view.add_component(self.timer_label)

        self.obstacle_label = VisualLabel(Rectangle(Point(0, 40), Point(160, 20)), 'Obstacles: ---', font_15, True, Color.LABEL, Color.BACKGROUND)
        top_view.add_component(self.obstacle_label)

        self.nav_label = VisualLabel(Rectangle(Point(0, 10), Point(160, 20)), fit(self.display, self.mission_name, font_15, 150), font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.nav_label)

        self.target_name_label = VisualLabel(Rectangle(Point(0, 35), Point(160, 20)), 'No Target', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.target_name_label)

        self.target_pos_label = VisualLabel(Rectangle(Point(0, 55), Point(160, 20)), '', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.target_pos_label)

        self.position_label = VisualLabel(Rectangle(Point(0, 80), Point(160, 20)), 'Position: --', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.position_label)

        self.heading_label = VisualLabel(Rectangle(Point(0, 100), Point(160, 20)), 'Heading: --', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.heading_label)

        self.robot_voltage_label = VisualLabel(Rectangle(Point(37, 10), Point(90, 20)), 'Robot --', font_15, False, Color.GOOD_LABEL, Color.BACKGROUND)
        bottom_view.add_component(self.robot_voltage_label)

        self.urc_voltage_label = VisualLabel(Rectangle(Point(127, 10), Point(90, 20)), 'URC --', font_15, False, Color.GOOD_LABEL, Color.BACKGROUND)
        bottom_view.add_component(self.urc_voltage_label)

        # No Draw (invisible) button
        button = VisualButton(Rectangle(Point(0, 0), Point(160, 124)), '', font_15, Color.LABEL, False)
        middle_view.add_component(button)
        button.register_click_handler(self.pause_toggle)

        self.main_window.register_about_to_close(self.about_to_close)

    def pause_toggle(self):
        self.run.toggle()

    def text(self, label, text):
        label.set_text(fit(self.display, text, font_15, 150))

    def update_window(self):
        run = self.run
        text, kind = run.status()
        self.running_label.set_text(text)
        self.running_label.set_color(Color.GOOD_LABEL if kind == 'good' else Color.ALERT_LABEL)
        self.timer_label.set_text(run.run_time_string())
        self.text(self.obstacle_label, 'Obstacles: {}'.format(run.get('obstacle', '---')))
        c = self.connection
        if c.in_control is False:
            self.text(self.nav_label, 'Controlled by')
            self.text(self.target_name_label, c.controller or 'another URC')
        else:
            nav = run.get('nav')
            self.text(self.nav_label, 'NAV: {}'.format(nav) if nav else self.mission_name)
            self.text(self.target_name_label, run.get('t_name') or 'No Target')
        pos, t_pos = run.get('pos'), run.get('t_pos')
        if run.get('t_name') and pos and t_pos:
            here, there = Point(pos[0], pos[1]), Point(t_pos[0], t_pos[1])
            self.text(self.target_pos_label, '{:.0f}mm @ {} deg'.format(here.distance_to(there), int(here.compass_heading_to(there))))
        else:
            self.text(self.target_pos_label, '')
        self.text(self.position_label, 'Position: {:.0f} @ {:.0f}'.format(pos[0], pos[1]) if pos else 'Position: --')
        heading = run.get('heading')
        self.text(self.heading_label, 'Heading: {:.1f} deg'.format(heading) if heading is not None else 'Heading: --')
        rv = run.get('rv')
        self.robot_voltage_label.set_text('Robot {:.1f}v'.format(rv) if rv else 'Robot --')
        self.robot_voltage_label.set_color(self.voltage_color(rv, 3) if rv else Color.LABEL)
        self.urc_voltage_label.set_text('URC {:.2f}v'.format(self.urc_voltage))
        self.urc_voltage_label.set_color(self.voltage_color(self.urc_voltage, 1))

    def update(self, timer):
        LINK.service()
        self.run.tick()
        self.update_count += 1
        if self.update_count >= 10:
            self.update_count = 0
            self.urc_voltage = get_battery_level(self.battery)
        self.update_window()

    def voltage_color(self, voltage, cell_count):
        cell_voltage = voltage / cell_count
        if cell_voltage < 3.4:
            return Color.ALERT_LABEL
        if cell_voltage < 3.7:
            return Color.WARNING_LABEL
        return Color.GOOD_LABEL

    def about_to_close(self, window):
        print('Finished Mission: {}'.format(window.name))
        self.update_timer.deinit()
        self.run.end()
        self.connection.close()
        self.window_manager.enable_screensaver()
