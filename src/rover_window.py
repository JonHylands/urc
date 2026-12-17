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
from secret import *


TRIGGER_PIN = 15
TRIGGER_CONNECTED_PIN = 16


class RoverWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_root_window()

    def build_root_window(self):
        self.root_window = Window(self.display, "Rover")

        box = Rectangle(Point(0, 0), Point(240, 240))
        main_view = View("Top", box.origin, box.extent)
        self.root_window.add_view(main_view)

        image = VisualJpgImage(box, 'Crawler-240.jpg')
        main_view.add_component(image)

        button = VisualButton(Rectangle(Point(0, 78), Point(160, 80)), '', font_15, Color.LABEL, False)
        main_view.add_component(button)
        button.register_click_handler(self.open_rover_window)

    def open_rover_window(self):
        RoverChooseWindow(self.window_manager, self.display)


class RoverChooseWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_rover_choose_window()
        self.window_manager.push_window(self.choose_window)

    def build_rover_choose_window(self):
        self.choose_window = Window(self.display, 'Rover Choose')

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.choose_window.add_view(top_view)
        self.choose_window.add_view(middle_view)
        self.choose_window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), 'CRAWLER', font_32, True, Color.TITLE)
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
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), "MOTORS", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_motors)

    def clicked_mission(self):
        print('Rover Missions')
        # The missions are the robot's: it lists them (the current URC protocol).
        MissionMenu(self.window_manager, self.display, ROVER_MAC_ADDRESS, 'CRAWLER', self.run_mission)

    def run_mission(self, mission_name, cat):
        print('Run Mission: {} ({})'.format(mission_name, cat))
        RoverRunWindow(self.window_manager, self.display, mission_name, cat)

    def clicked_sensors(self):
        print('Rover Sensors')
        RoverSensorWindow(self.window_manager, self.display)

    def clicked_motors(self):
        print('Rover Motors')
        RoverMotorWindow(self.window_manager, self.display)


class RoverRunWindow:
    """A mission's run screen. The failsafe trigger runs the robot while held:
    released or unplugged, the robot is paused (and the trigger must be released
    once after the screen opens before it can start the robot). Swiping away ends
    the mission."""

    def __init__(self, window_manager, display, mission_name, cat):
        self.window_manager = window_manager
        self.display = display
        self.mission_name = mission_name
        self.connection = LINK.connect(ROVER_MAC_ADDRESS, says_hello=True)
        self.run = MissionRun(self.connection, mission_name, cat, failsafe=True)
        self.trigger_pin = Pin(TRIGGER_PIN, Pin.IN, Pin.PULL_UP)
        self.trigger_connected_pin = Pin(TRIGGER_CONNECTED_PIN, Pin.IN, Pin.PULL_UP)
        self.battery = ADC(Pin(1))
        self.battery.atten(ADC.ATTN_11DB)  # get the full range 0 - 3.3v
        self.urc_voltage = get_battery_level(self.battery)
        self.update_count = 0
        self.window_manager.disable_screensaver()
        self.window_manager.push_window(self.build_window())
        self.read_trigger()
        self.run.start()
        self.update_timer = Timer(1, mode=Timer.PERIODIC, freq=10, callback=self.update)

    def build_window(self):
        self.window = Window(self.display, "{} Run".format(self.mission_name))

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.window.add_view(top_view)
        self.window.add_view(middle_view)
        self.window.add_view(bottom_view)

        self.running_label = VisualLabel(Rectangle(Point(55, 20), Point(75, 20)), 'PAUSED', font_15, False, Color.ALERT_LABEL, Color.BACKGROUND)
        top_view.add_component(self.running_label)

        self.timer_label = VisualLabel(Rectangle(Point(135, 20), Point(50, 20)), '00:00', font_15, False, Color.LABEL, Color.BACKGROUND)
        top_view.add_component(self.timer_label)

        self.gps_label = VisualLabel(Rectangle(Point(0, 40), Point(160, 20)), 'GPS: --', font_15, True, Color.LABEL, Color.BACKGROUND)
        top_view.add_component(self.gps_label)

        self.nav_label = VisualLabel(Rectangle(Point(0, 10), Point(160, 20)), fit(self.display, self.mission_name, font_15, 150), font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.nav_label)

        self.state_label = VisualLabel(Rectangle(Point(0, 30), Point(160, 20)), 'Starting', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.state_label)

        self.target_label = VisualLabel(Rectangle(Point(0, 60), Point(160, 20)), 'No target', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.target_label)

        self.position_label = VisualLabel(Rectangle(Point(0, 80), Point(160, 20)), 'Position: --', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.position_label)

        self.heading_label = VisualLabel(Rectangle(Point(0, 100), Point(160, 20)), 'Heading: --', font_15, True, Color.LABEL, Color.BACKGROUND)
        middle_view.add_component(self.heading_label)

        self.robot_voltage_label = VisualLabel(Rectangle(Point(37, 10), Point(90, 20)), 'Robot --', font_15, False, Color.GOOD_LABEL, Color.BACKGROUND)
        bottom_view.add_component(self.robot_voltage_label)

        self.urc_voltage_label = VisualLabel(Rectangle(Point(127, 10), Point(90, 20)), 'URC --', font_15, False, Color.GOOD_LABEL, Color.BACKGROUND)
        bottom_view.add_component(self.urc_voltage_label)

        self.window.register_about_to_close(self.about_to_close)
        return self.window

    def read_trigger(self):
        # Trigger connected pin: low when the trigger is plugged in. Trigger pin: low when held.
        self.run.set_trigger(self.trigger_connected_pin.value() == 0, self.trigger_pin.value() == 0)

    def update(self, timer):
        LINK.service()
        self.read_trigger()
        self.run.tick()
        self.update_count += 1
        if self.update_count >= 10:
            self.update_count = 0
            self.urc_voltage = get_battery_level(self.battery)
        self.update_window()

    def text(self, label, text):
        label.set_text(fit(self.display, text, font_15, 150))

    def update_window(self):
        run = self.run
        text, kind = run.status()
        self.running_label.set_text(text)
        self.running_label.set_color(Color.GOOD_LABEL if kind == 'good' else Color.ALERT_LABEL)
        self.timer_label.set_text(run.run_time_string())
        sats, fix = run.get('gps_sc'), run.get('gps_sf')
        if sats is None:
            self.text(self.gps_label, 'GPS: --')
        else:
            self.text(self.gps_label, 'GPS sat: {} fix: {}'.format(sats, ['None', 'GPS', 'DGPS'][min(2, max(0, fix or 0))]))
        c = self.connection
        if c.in_control is False:
            self.text(self.nav_label, 'Controlled by')
            self.text(self.state_label, c.controller or 'another URC')
        else:
            nav = run.get('nav')
            self.text(self.nav_label, 'NAV: {}'.format(nav) if nav else self.mission_name)
            state = run.get('state')
            if run.get('obstacle') in (1, '1'):
                state = '{} (obstacle)'.format(state or 'Avoiding')
            self.text(self.state_label, state or ('Waiting for {}'.format('CRAWLER') if not run.linked() else ''))
        pos = run.get('pos')
        t_name, t_pos = run.get('t_name'), run.get('t_pos')
        if t_name and t_pos and pos:
            here = Point(pos[0], pos[1])
            there = Point(t_pos[0], t_pos[1])
            self.text(self.target_label, '{}: {:.1f}m @ {}'.format(t_name, here.distance_to(there), int(here.compass_heading_to(there))))
        else:
            self.text(self.target_label, 'No target')
        self.text(self.position_label, 'Position: {:.1f} @ {:.1f}'.format(pos[0], pos[1]) if pos else 'Position: --')
        heading = run.get('heading')
        self.text(self.heading_label, 'Heading: {} deg'.format(int(heading)) if heading is not None else 'Heading: --')
        rv = run.get('rv')
        self.robot_voltage_label.set_text('Robot {:.1f}v'.format(rv) if rv else 'Robot --')
        self.robot_voltage_label.set_color(self.voltage_color(rv, 3) if rv else Color.LABEL)
        self.urc_voltage_label.set_text('URC {:.2f}v'.format(self.urc_voltage))
        self.urc_voltage_label.set_color(self.voltage_color(self.urc_voltage, 1))

    def voltage_color(self, voltage, cell_count):
        cell_voltage = voltage / cell_count
        if cell_voltage < 3.4:
            return Color.ALERT_LABEL
        if cell_voltage < 3.7:
            return Color.WARNING_LABEL
        return Color.GOOD_LABEL

    def about_to_close(self, window):
        print('Finished Mission: {}'.format(self.mission_name))
        self.update_timer.deinit()
        self.run.end()
        self.connection.close()
        self.window_manager.enable_screensaver()


class RoverSetModeWindow:
    def __init__(self, window_manager, display, mode_callback):
        self.window_manager = window_manager
        self.display = display
        self.mode = 'RC'
        self.mode_callback = mode_callback
        self.build_rover_set_mode_window()
        self.window_manager.push_window(self.choose_window)

    def build_rover_set_mode_window(self):
        self.choose_window = Window(self.display, 'Rover Set Mode')

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.choose_window.add_view(top_view)
        self.choose_window.add_view(middle_view)
        self.choose_window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), 'CRAWLER', font_32, True, Color.TITLE)
        top_view.add_component(label)

        self.mode_label = VisualLabel(Rectangle(Point(0, 10), Point(160, 30)), 'MODE: {}'.format(self.mode), font_25, True, Color.TITLE, Color.BACKGROUND)
        middle_view.add_component(self.mode_label)

        button = VisualButton(Rectangle(Point(0, 60), Point(160, 35)), "RC MODE", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_set_rc_mode)

        button = VisualButton(Rectangle(Point(0, 100), Point(160, 35)), "AUTO MODE", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_set_auto_mode)

        self.choose_window.register_about_to_close(self.about_to_close)

    def clicked_set_rc_mode(self):
        self.mode = 'RC'
        self.mode_label.set_text('MODE: {}'.format(self.mode))

    def clicked_set_auto_mode(self):
        self.mode = 'AUTO'
        self.mode_label.set_text('MODE: {}'.format(self.mode))

    def about_to_close(self, window):
        self.mode_callback(self.mode)


class RoverEditMissionWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_rover_choose_window()
        self.window_manager.push_window(self.choose_window)

    def build_rover_choose_window(self):
        self.choose_window = Window(self.display, 'Rover Edit Mission')

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.choose_window.add_view(top_view)
        self.choose_window.add_view(middle_view)
        self.choose_window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), 'CRAWLER', font_32, True, Color.TITLE)
        top_view.add_component(label)

        button = VisualButton(Rectangle(Point(0, 20), Point(160, 35)), "CONE SETS", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_edit_cone_sets)

        label = VisualLabel(Point(0, 70), 'Max Speed:', font_20, False, Color.LABEL)
        middle_view.add_component(label)

        tens_box = Rectangle(Point(120, 68), Point(20, 24))
        items = [str(x) for x in range(0, 10)]
        tens_roller = VisualRollerList(tens_box, items, font_20, Color.LIST)
        middle_view.add_component(tens_roller)
        ones_box = tens_box.offset_by(Point(25, 0))
        ones_roller = VisualRollerList(ones_box, items, font_20, Color.LIST)
        middle_view.add_component(ones_roller)
        ones_roller.register_click_handler(self.clicked_ones_roller)
        tens_roller.register_click_handler(self.clicked_tens_roller)


    def clicked_tens_roller(self, item):
        print('Chose {} as tens digit'.format(item))

    def clicked_ones_roller(self, item):
        print('Chose {} as ones digit'.format(item))

    def clicked_edit_cone_sets(self):
        RoverTestCanvasWindow(self.window_manager, self.display)


class RoverTestCanvasWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_main_window()
        self.read_gps_locations()
        self.window_manager.push_window(self.canvas_window)

    def build_main_window(self):
        self.canvas_window = Window(self.display, 'Canvas')
        box = Rectangle(Point(0, 0), Point(240, 210))
        main_view = View("Main", box.origin, box.extent)
        self.canvas_window.add_view(main_view)

        self.canvas = VisualCanvas(box, self.draw_canvas)
        self.canvas.register_click_handler(self.click_canvas)
        main_view.add_component(self.canvas)

    def read_gps_locations(self):
        file = io.open('gps-01.json', mode='r')
        map = json.load(file)
        file.close()
        self.cone_names = map['coneNames']
        self.gps_coordinates = []
        for lat, long in map['gpsCoordinates']:
            self.gps_coordinates.append(GpsCoordinate(lat, long))
        self.compute_local_coordinates()

    def compute_local_coordinates(self):
        results = []
        results.append(Point(0, 0))
        # First, calculate local coordinates in world space (meters) for each gps coordinate
        # bearing_to and distance_to are relative to the source location, so we keep adding
        # the new delta to the last point to get the new point
        for index in range(0, len(self.gps_coordinates) - 1):
            first = self.gps_coordinates[index]
            second = self.gps_coordinates[index + 1]
            distance = first.distance_to(second)
            bearing = first.bearing_to(second)
            new_location = Point.r_degrees(distance, bearing + 90) + results[-1]
            results.append(new_location)
        # Find a rectangle that ecompasses all the points
        box = Rectangle.encompassing(results)
        e = max(box.width(), box.height())
        # Figure out the scale factor needed to put all the points into a 160 x 160 box
        self.scale_factor = 160.0 / e
        # Turn the rectangle into a square
        box = Rectangle.center_extent(box.center(), Point(e, e))
        # Scale the square, so it is now in screen coordinates instead of world coordinates
        box = box.scale_by(self.scale_factor)
        # Take each world point, scale it and offset it to screen coordinates
        points = [Point(each.x * self.scale_factor, each.y * self.scale_factor) - box.origin for each in results]
        # Flip the y-value since the screen is positive down
        points = [Point(int(each.x), int(160 - each.y)) for each in points]
        # Offset the points so they are centered on the screen, still inside the 160 x 160 box
        inner_box = Rectangle(Point(0, 0), Point(160, 160)).center_in(Rectangle(Point(0, 0), Point(240, 240)))
        self.local_coordinates = [each + inner_box.origin for each in points]

    def draw_canvas(self, display, display_box):
        self.display.clear_screen()
        self.draw_grid(display, display_box)
        last_point = None
        for point in self.local_coordinates:
            if last_point is not None:
                self.display.screen.line(last_point.x, last_point.y, point.x, point.y, Color.WARNING_LABEL.as565())
            last_point = point
        for name, point in zip(self.cone_names, self.local_coordinates):
            self.display.screen.fill_circle(point.x, point.y, 12, Color.LABEL.as565())
            width = self.display.text_width(name, font_20) // 2
            self.display.screen.write(font_20, name, point.x - width, point.y - (font_20.HEIGHT // 2) + 2, 
                                      Color.BACKGROUND.as565(), Color.LABEL.as565())

    def draw_grid(self, display, display_box):
        origin = self.local_coordinates[0]
        space = 100 * self.scale_factor
        height = 240
        width = 240
        for i in range(-2, 2):
            display.screen.vline(origin.x + i, 0, height, M_GREY.as565())
        for i in range(-2, 2):
            display.screen.hline(0, origin.y + i, height, M_GREY.as565())
        x = origin.x + space
        while x < width:
            display.screen.vline(int(x), 0, height, M_GREY.as565())
            x += space
        x = origin.x - space
        while x > 0:
            display.screen.vline(int(x), 0, height, M_GREY.as565())
            x -= space
        y = origin.y + space
        while y < height:
            display.screen.hline(0, int(y), width, M_GREY.as565())
            y += space
        y = origin.y - space
        while y > 0:
            display.screen.hline(0, int(y), width, M_GREY.as565())
            y -= space

    def click_canvas(self, touch_point):
        self.canvas.redraw()


class RoverEditConeSetWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_main_window()

    def build_main_window(self):
        cone_sets = [
            RoverConeSet('Start', 'BC#1'),
            RoverConeSet('Start', 'BC#2'),
            RoverConeSet('Start', 'Finish'),
            RoverConeSet('BC#1', 'BC#2'),
            RoverConeSet('BC#2', 'BC#1'),
            RoverConeSet('BC#1', 'Finish'),
            RoverConeSet('BC#2', 'Finish')
        ]
        windows = []
        for cone_set in cone_sets:
            windows.append(self.build_window_for_cone_set(cone_set))
        chain = WindowChain('Cone Set Chooser', windows)
        self.window_manager.push_window_chain(chain)

    def build_window_for_cone_set(self, cone_set):
        window = Window(self.display, 'Cone Set: {}'.format(cone_set))

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 120))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        window.add_view(top_view)
        window.add_view(middle_view)
        window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), 'CRAWLER', font_32, True, Color.TITLE)
        top_view.add_component(label)

        label = VisualLabel(Point(0, 20), cone_set.name(), font_20, True, Color.LABEL)
        middle_view.add_component(label)

        button_y = 60
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), "INCLUDE", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_include, cone_set)

        button_y += 40
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), "EXCLUDE", font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_exclude, cone_set)

        return window


class RoverConeSet:
    def __init__(self, start_cone, finish_cone):
        self.start_cone = start_cone
        self.finish_cone = finish_cone

    def name(self):
        return '{} -> {}'.format(self.start_cone, self.finish_cone)


class RoverSensorWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.window = Window(self.display, "Sensors")

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 124))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        self.window.add_view(top_view)
        self.window.add_view(middle_view)
        self.window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), "Sensors", font_32, True, Color.TITLE)
        top_view.add_component(label)

        box = Rectangle(Point(0, 0), Point(160, 124))
        items = ['Obstacle', 'Laser', 'IMU', 'GPS']
        self.vlist = VisualList(box, items, font_25, Color.LIST)
        middle_view.add_component(self.vlist)
        self.vlist.register_click_handler(self.list_click)

        text_height = font_25.HEIGHT
        width = self.display.text_width("CHOOSE", font_25) + 10
        x = self.display.SCREEN_WIDTH // 2 - (width // 2)
        button = VisualButton(Rectangle(Point(x, 5), Point(width, text_height + 4)), "CHOOSE", font_25, Color.BUTTON)
        bottom_view.add_component(button)
        button.register_click_handler(self.button_click)
        self.window_manager.push_window(self.window)

    def button_click(self):
        print('CHOOSE button clicked on Sensor Window')

    def list_click(self, item):
        print('Chose {} from Sensor list'.format(item))


class RoverMotorWindow:
    def __init__(self, window_manager, display):
        self.window_manager = window_manager
        self.display = display
        self.build_main_window()

    def build_main_window(self):
        names = ['Main', 'Steering', 'R/C']
        windows = []
        for name in names:
            windows.append(self.build_window_for_motor(name))
        chain = WindowChain('Motor Chooser', windows)
        self.window_manager.push_window_chain(chain)

    def build_window_for_motor(self, motor_name):
        window = Window(self.display, 'Motor: {}'.format(motor_name))

        top_view = View("Top", Point(0, 0), Point(240, 58))
        middle_view = View("Middle", Point(40,58), Point(160, 120))
        bottom_view = View("Bottom", Point(0, 182), Point(240, 58))

        window.add_view(top_view)
        window.add_view(middle_view)
        window.add_view(bottom_view)

        label = VisualLabel(Point(0, 20), 'ROVER', font_32, True, Color.TITLE)
        top_view.add_component(label)

        label = VisualLabel(Point(0, 20), 'Motor: {}'.format(motor_name), font_25, True, Color.LABEL)
        middle_view.add_component(label)

        button_y = 60
        button = VisualButton(Rectangle(Point(0, button_y), Point(160, 35)), 'TEST', font_25, Color.BUTTON)
        middle_view.add_component(button)
        button.register_click_handler(self.clicked_test_motor, motor_name)

        return window

    def clicked_test_motor(self, motor_name):
        if motor_name == 'Main':
            self.test_main_motor()
        elif motor_name == 'Steering':
            self.test_steering()
        elif motor_name == 'R/C':
            self.test_rc_mode()
        else:
            print('Unknown motor type: {}'.format(motor_name))

    def test_main_motor(self):
        print('Test Main Motor')

    def test_steering(self):
        print('Test Steering')

    def test_rc_mode(self):
        print('Test R/C Mode')
