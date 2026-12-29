"""Tests for DeviceWindow: the widget built from capabilities, over a real device thread."""
from __future__ import annotations

import numpy as np
import pytest
from pymodaq_data.data import DataRaw
from qtpy import QtWidgets

from qtpy.QtCore import Property, Signal

from pymodaq.control_modules.devices import controller
from pymodaq.control_modules.devices.capabilities import STORED, Action, control, measurement
from pymodaq.control_modules.devices.instrument_paths import instrument
from pymodaq.control_modules.devices.controller import SETTLE_POLL_MS
from pymodaq.control_modules.devices.gui.device_window import (
    DeviceWindow, SLIDER_WIDTH, DEFAULT_GRAB_PERIOD_MS, _viewer_type)
from pymodaq.control_modules.devices.gui.utils import _led_states
from pymodaq_gui.plotting.data_viewers.base import ViewersEnum
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device


def led_color(state: str) -> str:
    """The LED colour of a state, in the theme applied now"""
    return dict(_led_states())[state]


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([2.5]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class _ArrayReading:
    """Like _Reading, but 'spectrum' is a real 4-element array, not every channel collapsing to
    the same single-element placeholder - needed to tell a Viewer0D/Viewer1D mismatch apart from
    a scalar simply being read into the wrong one."""

    def __init__(self, names):
        self._arrays = {name: (np.arange(4.0) if name == 'spectrum' else np.array([2.5])) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Camera(Device):
    params: list = []
    temperature = measurement(units='K')
    status = measurement(values=['idle', 'running'])
    exposure = control(units='ms', lo=1, hi=1000, epsilon=0.1)
    trigger = control(values=['internal', 'external'])

    def __init__(self):
        self.written = []

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return _Reading(names)

    def write(self, name, value):
        self.written.append((name, value))


class _Sensor:
    kelvin: float

    def __init__(self, kelvin):
        self.kelvin = kelvin


class _TwoInputs:
    """A driver whose inputs are created in __init__: reached through its annotations, strings here."""
    input_A: _Sensor
    input_B: _Sensor

    def __init__(self):
        self.input_A, self.input_B = _Sensor(296.6), _Sensor(4.21)


@pytest.fixture
def registry():
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


def make_module(registry, qtbot, hardware_class=Camera, controller_id=0, initialize=False):
    """Build a DeviceWindow for *hardware_class* and register it with qtbot - the setup every
    fixture/test below needs. With initialize=True (most fixtures), also opens the device and
    waits for it to connect."""
    key = DeviceKey(hardware_class=hardware_class, controller_id=controller_id)
    widget = DeviceWindow(key, hardware_class, registry=registry)
    qtbot.addWidget(widget)
    if initialize:
        widget.initialize()
        qtbot.waitUntil(lambda: widget.controller.connected, timeout=2000)
    return widget


@pytest.fixture
def module(registry, qtbot):
    widget = make_module(registry, qtbot)
    yield widget
    widget.release()


class TestLayout:

    def test_the_instrument_bar_heads_the_rows_in_the_device_dock(self, module):
        """As the Dashboard shows a device in its own dock: its bar, then one toolbar per quantity, in a dock of
        the window's DockArea"""
        assert module.channels_dock in module.dockarea.docks.values()
        bar = module.get_toolbar('instrument')
        assert module.rows_block.layout.indexOf(bar) == 0
        for name in ('temperature', 'status', 'exposure', 'trigger'):
            assert module.has_toolbar(name)
            assert module.rows_block.layout.indexOf(module.get_toolbar(name)) > 0

    def test_value_widgets_follow_the_declaration(self, module):
        spin = module._value_widgets['exposure']
        assert isinstance(spin, QtWidgets.QDoubleSpinBox)
        assert spin.minimum() == 1 and spin.maximum() == 1000
        assert spin.suffix() == ' ms'
        assert isinstance(module._value_widgets['trigger'], QtWidgets.QComboBox)

    def test_every_measurement_has_a_display(self, module):
        assert set(module._displays) == {'temperature', 'status'}

    def test_a_shape_past_2d_is_rejected_at_construction(self, registry, qtbot):
        """Quantity itself places no limit on dimensionality (see test_capabilities.py) - this
        module is the one consumer that currently only has Viewer0D/Viewer1D/Viewer2D wired up,
        so it's the one that has to reject it, and it does so now, building the row, rather than
        later as an uncaught ViewerError deep inside a Qt paint callback the first time Show Graph
        is clicked."""
        class HyperCam(Device):
            params: list = []
            cube = measurement(shape=(4, 4, 3), label='Cube')

            def open(self, settings):
                pass

            def read(self, names):
                raise NotImplementedError

            def close(self):
                pass

        with pytest.raises(ValueError, match='Viewer0D/Viewer1D/Viewer2D'):
            make_module(registry, qtbot, HyperCam, 26)

    def test_status_starts_closed(self, module):
        assert module.status_label.text() == 'not open'

    def test_rows_start_disabled_but_their_settings(self, module):
        """_write/_read/_run_action only check _attached, not whether the device has ever actually
        opened - a click that reaches the device thread too early just silently no-ops there
        (_when_open), with no feedback that it did nothing. Disabled from construction means it
        can never reach that in the first place. A row's settings can be set while closed."""
        assert not module.get_action('temperature_read').isEnabled()
        assert not module.get_action('snap_all').isEnabled()
        assert not module.get_action('grab_all').isEnabled()
        assert module.get_action('temperature_settings').isEnabled()


class TestDevice:

    def test_initialize_opens_the_device(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.status_label.text().startswith('open'), timeout=2000)

    def test_rows_enable_on_connect_and_disable_on_close(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.get_action('temperature_read').isEnabled(), timeout=2000)
        assert module.get_action('grab_all').isEnabled()
        module.get_action('ini').trigger()  # unchecks it: closes the device again
        qtbot.waitUntil(lambda: not module.get_action('temperature_read').isEnabled(), timeout=2000)
        assert not module.get_action('grab_all').isEnabled()

    def test_a_spin_edit_writes_the_device(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        spin = module._value_widgets['exposure']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        plugin = module.controller.thread._plugin
        qtbot.waitUntil(lambda: plugin.written == [('exposure', 20.0)], timeout=2000)

    def test_a_device_write_updates_the_widget_without_writing_back(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.controller.exposure = 50.0
        plugin = module.controller.thread._plugin
        qtbot.waitUntil(lambda: module._value_widgets['exposure'].value() == 50.0, timeout=2000)
        assert plugin.written == [('exposure', 50.0)]

    def test_read_button_shows_the_value(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('temperature_read').trigger()
        qtbot.waitUntil(lambda: module._displays['temperature'].text() == '2.5 K', timeout=2000)

    def test_a_get_backed_control_shows_its_real_value_on_connect(self, registry, qtbot):
        """gain's plugin-side default (7.0) differs from the spinbox's own construction default
        (0.0) - without the fix, the widget would show 0.0 until a write confirmation corrected
        it, which nothing here ever triggers either."""
        class GetScope(Camera):
            gain = control(units='dB', lo=0, hi=20, get=STORED)

            def __init__(self):
                super().__init__()
                self.gain = 7.0

        widget = make_module(registry, qtbot, GetScope, 25, initialize=True)
        qtbot.waitUntil(lambda: widget._value_widgets['gain'].value() == 7.0, timeout=2000)
        widget.release()


class TestRelease:

    def test_release_detaches_from_the_registry(self, registry, qtbot):
        key = DeviceKey(hardware_class=Camera, controller_id=3)
        widget = make_module(registry, qtbot, Camera, 3)
        assert registry.is_known(key)
        widget.release()
        assert not registry.is_known(key)

    def test_closing_the_widget_releases_it(self, registry, qtbot):
        key = DeviceKey(hardware_class=Camera, controller_id=4)
        widget = make_module(registry, qtbot, Camera, 4)
        widget.close()
        assert not registry.is_known(key)

    def test_a_widget_edit_after_release_is_ignored(self, registry, qtbot):
        widget = make_module(registry, qtbot, Camera, 5)
        spin = widget._value_widgets['exposure']
        widget.release()
        spin.setValue(20.0)
        spin.editingFinished.emit()  # no controller left to write to


class TestViews:

    @pytest.fixture
    def module(self, registry, qtbot):
        """Open: Show Graph, as every action of a row but its name, LED and source, is disabled while closed"""
        widget = make_module(registry, qtbot, initialize=True)
        yield widget
        widget.release()

    @pytest.fixture
    def scope(self, registry, qtbot):
        class Scope(Camera):
            spectrum = measurement(shape=(4,))

            def read(self, names):
                return _ArrayReading(names)

        widget = make_module(registry, qtbot, Scope, 21, initialize=True)
        yield widget
        widget.release()

    def test_a_control_has_no_graph(self, module):
        assert not module.has_action('exposure_show_graph')
        assert module.has_action('temperature_show_graph')

    def test_show_graph_opens_a_view_without_polling(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('temperature_show_graph').trigger()
        assert not module._views['temperature'].isHidden()
        assert 'temperature' not in module.controller._polled

    def test_a_read_fills_the_trace(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('temperature_show_graph').trigger()
        module.get_action('temperature_read').trigger()
        history = module._viewers['temperature'].view.data_displayer._data
        qtbot.waitUntil(lambda: history.size == 1, timeout=2000)
        assert module._displays['temperature'].text() == '2.5 K'

    def test_a_scalar_measurement_gets_a_viewer0d(self, module):
        from pymodaq_gui.plotting.data_viewers.viewer0D import Viewer0D
        module.get_action('temperature_show_graph').trigger()
        assert isinstance(module._viewers['temperature'], Viewer0D)

    def test_an_array_measurement_gets_a_viewer1d(self, scope):
        from pymodaq_gui.plotting.data_viewers.viewer1D import Viewer1D
        scope.get_action('spectrum_show_graph').trigger()
        assert isinstance(scope._viewers['spectrum'], Viewer1D)

    def test_an_array_read_reaches_the_viewer1d_with_its_real_shape(self, scope, qtbot):
        scope.get_action('spectrum_show_graph').trigger()
        scope.get_action('spectrum_read').trigger()
        qtbot.waitUntil(lambda: scope._viewers['spectrum']._raw_data is not None, timeout=2000)
        assert scope._viewers['spectrum']._raw_data.shape == (4,)

    @pytest.fixture
    def multi_curve_scope(self, registry, qtbot):
        class MultiCurveScope(Camera):
            # get= returns an already-built DataRaw instead of a plain array: the two labels and
            # the fact that there are two curves at all come entirely from this return value, not
            # from any declaration on the measurement itself.
            channels = measurement(shape=(4,), get=lambda plugin: DataRaw(
                'channels', data=[np.arange(4.0), np.arange(4.0) * 2], labels=['ch_a', 'ch_b']))

        widget = make_module(registry, qtbot, MultiCurveScope, 22, initialize=True)
        yield widget
        widget.release()

    def test_a_multi_curve_measurement_still_gets_one_viewer1d(self, multi_curve_scope):
        from pymodaq_gui.plotting.data_viewers.viewer1D import Viewer1D
        multi_curve_scope.get_action('channels_show_graph').trigger()
        assert isinstance(multi_curve_scope._viewers['channels'], Viewer1D)

    def test_a_dataraw_returned_by_get_reaches_the_viewer_as_is(self, multi_curve_scope):
        """get= returning a DataRaw directly is passed straight through to the viewer - the two
        labeled curves are exactly what the plugin's own return value says, nothing declared on
        the measurement needed to know in advance that there would be two of them."""
        multi_curve_scope.get_action('channels_show_graph').trigger()
        captured = []
        multi_curve_scope._viewers['channels'].show_data = captured.append
        multi_curve_scope._quantity_viewers['channels'].show_reading(DataRaw(
            'channels', data=[np.arange(4.0), np.arange(4.0) * 2], labels=['ch_a', 'ch_b']))
        raw_data = captured[0]
        assert raw_data.labels == ['ch_a', 'ch_b']
        assert len(raw_data) == 2
        assert np.array_equal(raw_data.data[0], np.arange(4.0))
        assert np.array_equal(raw_data.data[1], np.arange(4.0) * 2)

    def test_several_curves_show_nothing_and_their_shape_in_the_tooltip(self, multi_curve_scope, qtbot):
        """As a DAQ_Viewer's toolbar shows nothing of its data: the view does; the shape only on demand"""
        multi_curve_scope.get_action('channels_read').trigger()
        display = multi_curve_scope._displays['channels']
        qtbot.waitUntil(lambda: display.text() != '-', timeout=2000)
        assert display.text() == ''
        assert display.toolTip() == '2 channels (ch_a, ch_b), each 4 pts'

    def test_several_scalars_show_nothing_and_their_shape_in_the_tooltip(self, registry, qtbot):
        """A multi-channel reading of scalars (a temperature controller's inputs): no values in the row"""
        class Inputs(Camera):
            inputs = measurement(units='K', get=lambda plugin: DataRaw(
                'inputs', data=[np.array([296.6]), np.array([4.21])], labels=['input_A', 'input_B']))

        widget = make_module(registry, qtbot, Inputs, 27, initialize=True)
        widget.get_action('inputs_read').trigger()
        display = widget._displays['inputs']
        qtbot.waitUntil(lambda: display.text() != '-', timeout=2000)
        assert display.text() == ''
        assert display.toolTip() == '2 channels (input_A, input_B), each a scalar'
        widget.release()

    def test_a_group_of_instrument_paths_is_one_multi_channel_reading(self, registry, qtbot):
        """measurement([...]) of two drivers' attributes: read through the device thread as one reading"""
        class Inputs(Camera):
            controller = instrument(_TwoInputs)
            inputs = measurement([controller.input_A.kelvin, controller.input_B.kelvin], units='K')

            def open(self, settings):
                super().open(settings)
                self.controller = _TwoInputs()

        widget = make_module(registry, qtbot, Inputs, 28, initialize=True)
        widget.get_action('inputs_read').trigger()
        display = widget._displays['inputs']
        qtbot.waitUntil(lambda: display.text() != '-', timeout=2000)
        assert display.toolTip() == '2 channels (input_A, input_B), each a scalar'
        widget.release()

    def test_an_array_shows_nothing_and_its_shape_in_the_tooltip(self, scope, qtbot):
        scope.get_action('spectrum_read').trigger()
        qtbot.waitUntil(lambda: scope._displays['spectrum'].text() != '-', timeout=2000)
        assert scope._displays['spectrum'].text() == ''
        assert scope._displays['spectrum'].toolTip() == '4 pts'

    @pytest.fixture
    def camera_scope(self, registry, qtbot):
        class CameraScope(Camera):
            frame = measurement(shape=(4, 4), get=lambda plugin: np.arange(16.0).reshape(4, 4))

        widget = make_module(registry, qtbot, CameraScope, 23, initialize=True)
        yield widget
        widget.release()

    def test_a_2d_measurement_gets_a_viewer2d(self, camera_scope):
        from pymodaq_gui.plotting.data_viewers.viewer2D import Viewer2D
        camera_scope.get_action('frame_show_graph').trigger()
        assert isinstance(camera_scope._viewers['frame'], Viewer2D)

    def test_a_2d_reading_reaches_the_viewer2d_with_its_real_shape(self, camera_scope):
        """Calls show_reading directly with a real 2D array, instead of going through the cross-
        thread subscribe/read round trip a real Grab/Snap/Read click would: that queued delivery
        races against this environment's offscreen Qt platform and pyqtgraph's (outdated here)
        Viewer2D/HistogramLUT in a way that intermittently segfaults the whole test process - same
        plugin, same data, not reliably reproducible by anything in this change, and not worth
        risking an unrelated contributor's whole test run chasing further. What's actually under
        test here - that QuantityViewer.show_reading's 2D branch builds the right DataRaw and hands it to the
        viewer - needs none of that: it is a plain, synchronous method, exercised exactly as
        thoroughly by calling it directly.
        """
        camera_scope.get_action('frame_show_graph').trigger()
        captured = []
        camera_scope._viewers['frame'].show_data = captured.append
        camera_scope._quantity_viewers['frame'].show_reading(np.arange(16.0).reshape(4, 4))
        raw_data = captured[0]
        assert raw_data.shape == (4, 4)
        assert np.array_equal(raw_data.data[0], np.arange(16.0).reshape(4, 4))

    def test_closing_the_view_unchecks_show_graph(self, module, qtbot):
        module.get_action('temperature_show_graph').trigger()
        module._views['temperature'].close()
        assert not module.get_action('temperature_show_graph').isChecked()

    def test_a_view_listens_only_while_shown(self, module):
        module.get_action('temperature_show_graph').trigger()
        assert module._quantity_viewers['temperature'].listening
        module.get_action('temperature_show_graph').trigger()
        assert not module._quantity_viewers['temperature'].listening
        module.get_action('temperature_show_graph').trigger()
        module._views['temperature'].close()
        assert not module._quantity_viewers['temperature'].listening

    def test_a_plain_scalar_value_reaches_the_viewer_without_crashing(self, registry, qtbot):
        """A plain Python/numpy scalar - not pre-wrapped in an array - is what a get= returning
        a plain float gives: np.asarray()-ing it alone gives a 0-d array, which DataWithAxes rejects
        outright ("non-empty list of non-empty numpy arrays"). Regression test for that -
        QuantityViewer.show_reading uses np.atleast_1d instead, same as Channel._emit already does.
        """
        class ScalarGetScope(Camera):
            level = measurement(units='V', get=lambda plugin: 0.0)  # a plain float

        widget = make_module(registry, qtbot, ScalarGetScope, 24, initialize=True)
        widget.get_action('level_show_graph').trigger()
        widget.get_action('level_read').trigger()
        history = widget._viewers['level'].view.data_displayer._data
        qtbot.waitUntil(lambda: history.size == 1, timeout=2000)
        widget.release()


class TestGrab:

    @pytest.fixture
    def scope(self, registry, qtbot):
        class Scope(Camera):
            spectrum = measurement(shape=(4,))

        widget = make_module(registry, qtbot, Scope, 7, initialize=True)
        yield widget
        widget.release()

    def test_grab_polls_the_array_while_checked(self, scope, qtbot):
        scope.get_action('spectrum_grab').trigger()
        assert 'spectrum' in scope.controller._polled
        qtbot.waitUntil(lambda: scope._displays['spectrum'].text() != '-', timeout=2000)

    def test_unchecking_grab_stops_the_poll(self, scope):
        scope.get_action('spectrum_grab').trigger()
        scope.get_action('spectrum_grab').trigger()
        assert 'spectrum' not in scope.controller._polled

    def test_closing_the_device_unchecks_grab(self, scope, qtbot):
        scope.get_action('spectrum_grab').trigger()
        scope.get_action('ini').trigger()  # Ini. toggles the device closed
        qtbot.waitUntil(lambda: not scope.controller.connected, timeout=2000)
        assert not scope.get_action('spectrum_grab').isChecked()

    def test_reopening_with_ini_restarts_the_grab_and_checks_its_button_again(self, scope, qtbot):
        """Ini. off unchecks Grab while the device is closed; Ini. on resumes the grab, and the
        button must say so again - not poll behind a button showing unchecked."""
        scope.get_action('spectrum_grab').trigger()
        scope.get_action('ini').trigger()  # close
        qtbot.waitUntil(lambda: not scope.controller.connected, timeout=2000)
        assert not scope.get_action('spectrum_grab').isChecked()
        scope.get_action('ini').trigger()  # open again
        qtbot.waitUntil(lambda: 'spectrum' in scope.controller._polled, timeout=2000)
        assert scope.get_action('spectrum_grab').isChecked()

    def test_grab_restarts_when_the_device_reopens(self, scope, qtbot):
        scope.get_action('spectrum_grab').trigger()
        scope.controller.thread.close_hardware()
        qtbot.waitUntil(lambda: not scope.controller.connected, timeout=2000)
        scope.controller.thread.ini_hardware()
        qtbot.waitUntil(lambda: 'spectrum' in scope.controller._polled, timeout=2000)

    def test_grab_polls_at_the_configured_default_period(self, scope, qtbot):
        # scope was built without an explicit grab_period_ms - it should fall back to
        # config_template.toml's [device_window] grab_period_ms, not a hardcoded literal.
        scope.get_action('spectrum_grab').trigger()
        assert scope.controller._polled['spectrum'].period_ms == DEFAULT_GRAB_PERIOD_MS


class TestConfigDefaults:
    """DEFAULT_GRAB_PERIOD_MS comes from config_template.toml's [device_window] section, not a
    hardcoded literal - but stays a plain module global so this file's other tests can keep
    monkeypatching it directly. The settle settings are Controller's (test_controller.py)."""

    def test_grab_period_comes_from_config(self):
        from pymodaq_utils.config import GlobalConfig as Config
        config = Config()
        assert DEFAULT_GRAB_PERIOD_MS == config('pymodaq', 'device_window', 'grab_period_ms')

    def test_a_module_built_without_grab_period_ms_uses_the_config_default(self, registry, qtbot):
        widget = make_module(registry, qtbot, Camera, 701)
        assert widget._grab_period_ms == DEFAULT_GRAB_PERIOD_MS
        widget.release()


class TestInstrumentToolbar:

    def test_ini_opens_and_closes_the_device(self, module, qtbot):
        module.get_action('ini').trigger()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        assert module.get_action('ini').isChecked()
        module.get_action('ini').trigger()
        qtbot.waitUntil(lambda: not module.controller.connected, timeout=2000)
        assert not module.get_action('ini').isChecked()

    def test_settings_button_toggles_the_settings_dock(self, module, qtbot):
        """In the Settings dock by default (config settings_as_popup = false), as a control module's settings"""
        module.show()
        module.get_action('show_settings').trigger()
        assert module.settings_panel.widget in module.settings_dock.widgets
        assert module.settings_panel.widget.isVisible()
        assert not module.settings_dock.isHidden()
        module.get_action('show_settings').trigger()
        assert not module.settings_panel.widget.isVisible()
        assert module.settings_dock.isHidden()

    def test_closing_the_settings_panel_unchecks_settings(self, module):
        module.show()
        module.get_action('show_settings').trigger()
        module.settings_panel.widget.sig_close.emit()
        assert not module.get_action('show_settings').isChecked()
        assert not module.settings_panel.widget.isVisible()


class TestRows:

    def test_the_rows_fit_a_narrow_window(self, module):
        """As in a compact dock: nothing of what stays on the rows is ever out of the window"""
        block = module.rows_block
        rows = [row.toolbar for row in block.rows]
        block.widget.resize(2000, 300)
        block._fitter.fit()
        full = max(row.sizeHint().width() for row in rows)
        narrowest = block.widget.minimumWidth()
        assert 0 < narrowest < full
        block.widget.width = lambda: narrowest  # what the layout would give it
        block._fitter.fit()
        assert max(row.sizeHint().width() for row in rows) <= narrowest

    def test_what_the_user_chose_for_a_row_is_saved_under_its_device(self, module):
        from pymodaq_utils.config import GlobalConfig
        button = module._row_of('temperature').acquisition_button
        for mode in ('snap', 'grab'):
            button.set_mode(mode)
            key = f'{module.title}/temperature'
            assert GlobalConfig()('pymodaq', 'viewer', 'acquisition_mode', key) == mode


class TestCollectiveActions:

    def test_grab_all_grabs_every_row_and_stops_them(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('grab_all').trigger()
        assert {'temperature', 'status'} <= module._grabbing
        assert {'temperature', 'status'} <= set(module.controller._polled)
        module.get_action('grab_all').trigger()
        assert not module._grabbing

    def test_the_button_for_all_rows_stops_the_one_grabbing(self, module, qtbot):
        """Whatever its mode, and without changing it"""
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        button = module.instrument.acquisition_button
        button.set_mode('snap')
        module.get_action('temperature_grab').trigger()
        assert module.get_action('grab_all').isChecked()
        button.click()
        assert not module._grabbing and not module.get_action('grab_all').isChecked()
        assert button.mode == 'snap'

    def test_snap_all_reads_every_row_once(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('snap_all').trigger()
        qtbot.waitUntil(lambda: module._displays['temperature'].text() == '2.5 K'
                        and module._displays['status'].text() == '2.5', timeout=2000)
        assert not module._grabbing

    def test_closing_the_device_unchecks_grab_all(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('grab_all').trigger()
        module.get_action('ini').trigger()
        qtbot.waitUntil(lambda: not module.controller.connected, timeout=2000)
        assert not module.get_action('grab_all').isChecked()


class TestQuantitySettings:

    def test_the_row_gear_shows_its_wait_time_and_timeout(self, module):
        module.show()
        module.get_action('temperature_settings').trigger()
        settings = module._quantity_settings['temperature']
        assert settings.widget.isVisible()
        assert settings.widget in module.settings_dock.widgets
        assert settings.entry('wait_time').value() == DEFAULT_GRAB_PERIOD_MS
        assert settings.entry('timeout').value() == module.controller.timeout('temperature')
        module.get_action('temperature_settings').trigger()
        assert not settings.widget.isVisible()

    def test_a_control_with_a_readback_has_its_epsilon_in_its_units(self, registry, qtbot):
        class Stage(Camera):
            z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True)

        module = make_module(registry, qtbot, Stage, 28)
        module.get_action('z_settings').trigger()
        epsilon = module._quantity_settings['z'].entry('epsilon')
        assert epsilon.value() == 0.5 and epsilon.opts['suffix'] == 'mm'
        epsilon.setValue(0.01)
        controller = module.controller
        assert controller.epsilon('z') == 0.01
        other = make_module(registry, qtbot, Stage, 28)  # shares the controller
        module.release()
        assert controller.epsilon('z') == 0.01  # kept: the controller's, which the other window shows too
        other.release()

    def test_a_control_without_a_readback_has_no_epsilon(self, module):
        module.get_action('exposure_settings').trigger()
        assert 'epsilon' not in module._quantity_settings['exposure'].tree.names

    def test_each_timeout_is_named_for_what_it_bounds(self, registry, qtbot):
        """A flat list (a control's Bounds the only group); a control's timeout is its move's (or write's),
        a measurement's its read's"""
        class Stage(Camera):
            z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True)

        module = make_module(registry, qtbot, Stage, 29)
        for name in ('z', 'exposure', 'temperature'):
            module.get_action(f'{name}_settings').trigger()
        titles = {name: [child.title() for child in settings.tree.children()]
                  for name, settings in module._quantity_settings.items()}
        assert titles == {'z': ['Bounds', 'Epsilon:', 'Settle timeout (s):', 'Wait time (ms):'],
                          'exposure': ['Bounds', 'Write timeout (s):', 'Wait time (ms):'],
                          'temperature': ['Read timeout (s):', 'Wait time (ms):']}
        assert 'readback reaching it within epsilon' in module._quantity_settings['z'].entry('timeout').opts['tip']
        module.release()

    def test_the_row_gear_differs_from_the_device_settings(self, module):
        assert module.get_action('temperature_settings').icon().cacheKey() != \
            module.get_action('show_settings').icon().cacheKey()

    def test_closing_its_panel_unchecks_the_gear(self, module):
        module.show()
        module.get_action('temperature_settings').trigger()
        module._quantity_settings['temperature'].widget.sig_close.emit()
        assert not module.get_action('temperature_settings').isChecked()

    def test_the_wait_time_is_the_grab_period(self, module, qtbot):
        module.get_action('temperature_settings').trigger()
        module._quantity_settings['temperature'].entry('wait_time').setValue(50)
        assert module._rows['temperature'].grab_period_ms == 50
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('temperature_grab').trigger()
        assert module.controller._polled['temperature'].period_ms == 50

    def test_the_timeout_reaches_the_controller_and_is_kept_on_release(self, registry, qtbot):
        module = make_module(registry, qtbot)
        controller = module.controller
        default = controller.default_timeout('temperature')
        module.get_action('temperature_settings').trigger()
        timeout = module._quantity_settings['temperature'].entry('timeout')
        timeout.setValue(default + 3)
        assert controller.timeout('temperature') == default + 3
        timeout.setValue(default)
        assert 'temperature' not in controller._timeout_overrides  # its default typed back: follows it again
        timeout.setValue(default + 3)
        other = make_module(registry, qtbot)  # shares the controller: keeps it open past the first's release
        module.release()
        assert controller.timeout('temperature') == default + 3  # not reset: the other window relies on it
        other.release()

    def test_a_control_s_gear_has_its_bounds(self, module):
        module.get_action('exposure_settings').trigger()
        bounds = module._quantity_settings['exposure'].tree.child('bounds')
        assert (bounds.child('lo').value(), bounds.child('hi').value()) == (1, 1000)
        bounds.child('hi').setValue(500.0)
        bounds.child('on').setValue(True)
        assert module.controller.bounds('exposure') == (1, 500.0)
        assert module._rows['exposure'].value_widgets['exposure'].maximum() == 500.0  # the row follows


class TestReadActions:

    def test_a_discrete_measurement_can_be_read(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('status_read').trigger()
        qtbot.waitUntil(lambda: module._displays['status'].text() == '2.5', timeout=2000)  # Camera returns 2.5 for every name

    def test_an_array_can_be_read_once(self, registry, qtbot):
        class Scope(Camera):
            spectrum = measurement(shape=(4,))

        widget = make_module(registry, qtbot, Scope, 9, initialize=True)
        widget.get_action('spectrum_read').trigger()
        qtbot.waitUntil(lambda: widget._displays['spectrum'].text() != '-', timeout=2000)
        widget.release()


class TestCaptions:

    def test_the_label_is_shown_and_the_name_is_kept(self, registry, qtbot):
        class Labelled(Camera):
            temperature = measurement(units='K', label='Sensor temperature')

        widget = make_module(registry, qtbot, Labelled, 8)
        assert widget.controller.capabilities.measurements[0].name == 'temperature'
        assert 'SENSOR TEMPERATURE' in [l.text() for l in widget.get_toolbar('temperature').findChildren(QtWidgets.QLabel)]
        widget.release()

    def test_without_a_label_the_name_is_made_readable(self, module):
        assert 'TEMPERATURE' in [l.text() for l in module.get_toolbar('temperature').findChildren(QtWidgets.QLabel)]


class TestSettings:

    def test_an_edit_in_the_settings_dock_reaches_the_plugin(self, registry, qtbot):
        class Gained(Camera):
            params = [{'name': 'gain', 'type': 'float', 'value': 1.0}]

            def __init__(self):
                super().__init__()
                self.committed = []

            def commit_settings(self, param):
                self.committed.append((param.name(), param.value()))

        widget = make_module(registry, qtbot, Gained, 6, initialize=True)
        widget.controller.settings.child('gain').setValue(3.0)
        plugin = widget.controller.thread._plugin
        qtbot.waitUntil(lambda: ('gain', 3.0) in plugin.committed, timeout=2000)
        widget.release()

    def test_a_device_driven_change_updates_the_dock_widget(self, registry, qtbot):
        """Guards against blocking the Parameter's signals on the GUI side, which would also silence the dock."""
        class Gained(Camera):
            params = [{'name': 'gain', 'type': 'float', 'value': 1.0}]

        widget = make_module(registry, qtbot, Gained, 7, initialize=True)
        widget.controller.thread._plugin_settings.child('gain').setValue(9.0)  # as the plugin would, on its own
        qtbot.waitUntil(lambda: widget.controller.settings.child('gain').value() == 9.0, timeout=2000)
        item = next(iter(widget.controller.settings.child('gain').items))
        assert item.widget.value() == 9.0  # the dock's own widget refreshed, not just the model
        widget.release()


class TestChannelLeds:

    def led(self, module, name):
        return module._led_color(name).name()

    def test_leds_are_grey_while_the_device_is_closed(self, module):
        assert self.led(module, 'temperature') == led_color('closed')

    def test_leds_are_green_when_the_device_is_open(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        assert self.led(module, 'temperature') == module._led_color('temperature').name() != led_color('closed')
        assert self.led(module, 'exposure') == led_color('idle')

    def test_a_grabbed_channel_is_blue(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        module.get_action('temperature_grab').trigger()
        assert self.led(module, 'temperature') == led_color('active')

    def test_a_rejected_write_turns_the_led_red_until_the_next_good_write(self, registry, qtbot):
        class Faulty(Camera):
            def write(self, name, value):
                if value == 'external':
                    raise RuntimeError('link down')
                super().write(name, value)

        widget = make_module(registry, qtbot, Faulty, 10, initialize=True)
        combo = widget._value_widgets['trigger']
        combo.setCurrentIndex(1)
        combo.activated.emit(1)  # 'external' is rejected
        qtbot.waitUntil(lambda: self.led(widget, 'trigger') == led_color('rejected'), timeout=2000)
        assert 'link down' in widget.status_label.text()
        combo.setCurrentIndex(0)
        combo.activated.emit(0)  # 'internal' is accepted
        qtbot.waitUntil(lambda: self.led(widget, 'trigger') == led_color('idle'), timeout=2000)
        widget.release()


class TestSlider:

    @pytest.fixture
    def stage(self, registry, qtbot):
        class Axis(Camera):
            x = control(units='mm', lo=0, hi=50, ui_add=('slider',))

        widget = make_module(registry, qtbot, Axis, 11, initialize=True)
        yield widget
        widget.release()

    def test_releasing_the_slider_writes_its_value_in_the_range(self, stage, qtbot):
        slider = stage._sliders['x']
        slider.setValue(500)  # half of the 0 to 50 mm range
        slider.sliderReleased.emit()
        plugin = stage.controller.thread._plugin
        qtbot.waitUntil(lambda: ('x', 25.0) in plugin.written, timeout=2000)  # setValue and release both write

    def test_a_device_write_moves_the_slider_without_writing_back(self, stage, qtbot):
        plugin = stage.controller.thread._plugin
        stage.controller.x = 10.0
        qtbot.waitUntil(lambda: stage._sliders['x'].value() == 200, timeout=2000)
        assert plugin.written == [('x', 10.0)]

    def test_a_slider_has_a_channel_row_with_the_same_columns(self, stage):
        area = stage.rows_block.widget
        area.width = lambda: 5000  # what the layout would give it: enough not to narrow the slider
        stage.rows_block.realign()
        assert stage._sliders['x'].width() == SLIDER_WIDTH

    def test_a_degenerate_range_does_not_divide_by_zero(self, registry, qtbot):
        """lo == hi passes Quantity._validate() (only lo > hi is rejected) - set_slider used to
        divide by (hi - lo) unconditionally, raising ZeroDivisionError the first time a confirmed
        value reached the slider."""
        class Fixed(Camera):
            x = control(units='mm', lo=5.0, hi=5.0, ui_add=('slider',))

        widget = make_module(registry, qtbot, Fixed, 12, initialize=True)
        widget.controller.x = 5.0  # must not raise
        qtbot.waitUntil(lambda: widget._sliders['x'].value() == 0, timeout=2000)
        widget.release()


class TestToggle:

    @pytest.fixture
    def powered(self, registry, qtbot):
        class Switch(Camera):
            powered = control(values=['off', 'on'], widget='toggle')

        widget = make_module(registry, qtbot, Switch, 13, initialize=True)
        yield widget
        widget.release()

    def test_a_toggle_opts_into_a_checkable_button_instead_of_a_selector(self, powered):
        button = powered._value_widgets['powered']
        assert isinstance(button, QtWidgets.QPushButton)
        assert button.isCheckable()
        assert button.text() == 'off'

    def test_clicking_the_button_writes_the_second_value(self, powered, qtbot):
        button = powered._value_widgets['powered']
        button.setChecked(True)
        plugin = powered.controller.thread._plugin
        qtbot.waitUntil(lambda: plugin.written == [('powered', 'on')], timeout=2000)
        assert button.text() == 'on'

    def test_a_device_write_updates_the_button_without_writing_back(self, powered, qtbot):
        plugin = powered.controller.thread._plugin
        powered.controller.powered = 'on'
        qtbot.waitUntil(lambda: powered._value_widgets['powered'].isChecked(), timeout=2000)
        assert powered._value_widgets['powered'].text() == 'on'
        assert plugin.written == [('powered', 'on')]  # the programmatic update did not write again


class _FancySpinBox(QtWidgets.QDoubleSpinBox):
    """A drop-in QDoubleSpinBox subclass - same standard property/signal, just a styling hook a
    plugin author might use for e.g. fancy colors. Stands in for widget_class='s intended use case."""


class _FancyToggle(QtWidgets.QPushButton):
    """Same idea as _FancySpinBox, for the 'toggle' representation."""


class _BareSelector(QtWidgets.QWidget):
    """Has the 'selector' representation's property/signal ('currentIndex'/'activated') but not
    addItems - a widget_class that passes the generic property/signal check and would otherwise
    only fail later, inside _add_representation's own unconditional addItems() call."""
    activated = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_index = 0

    def _get_current_index(self):
        return self._current_index

    def _set_current_index(self, value):
        self._current_index = value

    currentIndex = Property(int, _get_current_index, _set_current_index)


class _BareToggle(QtWidgets.QWidget):
    """Same idea as _BareSelector, for 'toggle': has 'checked'/'toggled' but not setCheckable."""
    toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._checked = False

    def _get_checked(self):
        return self._checked

    def _set_checked(self, value):
        self._checked = value

    checked = Property(bool, _get_checked, _set_checked)


class TestWidgetClass:
    """widget_class= substitutes the Qt class built for a control's representation, as long as it
    exposes the property/signal that representation needs - checked here (not in capabilities.py,
    which stays Qt-free) since only here is there an actual Qt instance to check."""

    @pytest.fixture
    def module(self, registry, qtbot):
        class Instrument(Camera):
            exposure = control(units='ms', lo=1, hi=1000, widget_class=_FancySpinBox)
            powered = control(values=['off', 'on'], widget='toggle', widget_class=_FancyToggle)

        widget = make_module(registry, qtbot, Instrument, 22, initialize=True)
        yield widget
        widget.release()

    def test_the_declared_class_is_built_for_the_value_representation(self, module):
        assert isinstance(module._value_widgets['exposure'], _FancySpinBox)

    def test_the_declared_class_is_built_for_the_toggle_representation(self, module):
        assert isinstance(module._value_widgets['powered'], _FancyToggle)

    def test_a_custom_spinbox_still_writes_on_editing_finished(self, module, qtbot):
        spin = module._value_widgets['exposure']
        spin.setValue(321.0)
        spin.editingFinished.emit()
        plugin = module.controller.thread._plugin
        qtbot.waitUntil(lambda: plugin.written == [('exposure', 321.0)], timeout=2000)

    def test_a_custom_spinbox_still_follows_a_confirmed_device_value(self, module, qtbot):
        module.controller.exposure = 55.0
        qtbot.waitUntil(lambda: module._value_widgets['exposure'].value() == 55.0, timeout=2000)

    def test_a_custom_toggle_still_updates_its_own_text_optimistically(self, module):
        button = module._value_widgets['powered']
        button.setChecked(True)
        assert button.text() == 'on'

    def test_missing_the_needed_property_raises_at_build_time(self, registry, qtbot):
        class Instrument(Camera):
            exposure = control(units='ms', lo=1, hi=1000, widget_class=QtWidgets.QLabel)

        with pytest.raises(ValueError, match="has no 'value' property"):
            make_module(registry, qtbot, Instrument, 23)

    def test_missing_the_needed_signal_raises_at_build_time(self, registry, qtbot):
        class Instrument(Camera):
            # QSlider has a 'value' property but no 'editingFinished' signal.
            exposure = control(units='ms', lo=1, hi=1000, widget_class=QtWidgets.QSlider)

        with pytest.raises(ValueError, match="has no 'editingFinished' signal"):
            make_module(registry, qtbot, Instrument, 24)

    def test_missing_addItems_raises_for_a_selector(self, registry, qtbot):
        """_BareSelector has the generic property/signal the old check alone verified
        ('currentIndex'/'activated') but not addItems, which _add_representation calls
        unconditionally right after for a 'selector' - the old check passed this, then
        AttributeError'd a moment later with no mention of quantity.name or the real gap."""
        class Instrument(Camera):
            trigger = control(values=['internal', 'external'], widget_class=_BareSelector)

        with pytest.raises(ValueError, match='has no addItems method'):
            make_module(registry, qtbot, Instrument, 25)

    def test_missing_setCheckable_raises_for_a_toggle(self, registry, qtbot):
        """Same idea as above, for 'toggle': _BareToggle has 'checked'/'toggled' but not
        setCheckable."""
        class Instrument(Camera):
            powered = control(values=['off', 'on'], widget='toggle', widget_class=_BareToggle)

        with pytest.raises(ValueError, match='has no setCheckable method'):
            make_module(registry, qtbot, Instrument, 26)


class TestReadbackRows:

    @pytest.fixture
    def axis(self, registry, qtbot):
        class Axis(Camera):
            x = control(units='mm', lo=0, hi=50, readback='temperature')
            temperature = measurement(units='mm')  # a readback reports in its control's units

        widget = make_module(registry, qtbot, Axis, 12, initialize=True)
        yield widget
        widget.release()

    def test_the_readback_is_in_its_controls_row(self, axis):
        assert not axis.has_toolbar('temperature')
        assert axis.has_toolbar('x')
        assert axis.has_action('temperature_grab')

    def test_the_readback_display_follows_its_reading(self, axis, qtbot):
        axis.get_action('temperature_read').trigger()
        qtbot.waitUntil(lambda: axis._displays['temperature'].text() == '2.5 mm', timeout=2000)

    def test_the_led_of_the_row_turns_blue_when_the_readback_is_grabbed(self, axis):
        axis.get_action('temperature_grab').trigger()
        assert axis._led_color('x').name() == led_color('active')

    def test_the_led_widget_itself_refreshes_not_just_the_colour_lookup(self, axis):
        # _refresh_led is called with the readback's own name here, not the row: it must still
        # find and repaint the row's MultistateLED, not just leave _led_state correct on paper.
        axis.get_action('temperature_grab').trigger()
        led = axis._leds['x']
        assert led.get_state() == 'active'


class _Values:
    """A reading holding the given arrays, one per channel."""

    def __init__(self, arrays):
        self._arrays = arrays

    def get_data_from_name(self, name):
        return self._arrays[name]


class TestNamedReadback:

    def test_a_named_readback_is_read_through_the_device(self, registry, qtbot):
        class Stage(Device):
            params: list = []
            z = control(units='mm', lo=0, hi=10, readback='my_z_readback')
            my_z_readback = measurement(units='mm')
            readings = {'my_z_readback': 4.5}

            def open(self, settings):
                pass

            def close(self):
                pass

            def read(self, names):
                return _Values({name: np.array([self.readings[name]]) for name in names})

            def write(self, name, value):
                pass

        widget = make_module(registry, qtbot, Stage, 13)
        assert widget.has_action('my_z_readback_read')  # the readback is in the z row
        widget.initialize()
        qtbot.waitUntil(lambda: widget.controller.connected, timeout=2000)
        widget.get_action('my_z_readback_read').trigger()
        qtbot.waitUntil(lambda: widget._displays['my_z_readback'].text() == '4.5 mm', timeout=2000)
        widget.release()


class SettlingStage(Camera):
    """A control whose readback trails the target until advance() is called: real settling, not instant."""

    z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True)

    def __init__(self):
        super().__init__()
        self._position = 0.0
        self.target = None

    def write(self, name, value):
        super().write(name, value)
        if name == 'z':
            self.target = value  # the device accepts the move at once; getting there takes longer

    def read(self, names):
        arrays = {}
        for name in names:
            arrays[name] = np.array([self._position]) if name == 'z_readback' else np.array([2.5])
        return _Values(arrays)

    def advance(self):
        """Simulates the device reaching the target, as if polled motion had caught up."""
        if self.target is not None:
            self._position = self.target


class TestSettle:
    """A control with a readback and an epsilon stays pending until the readback reaches the target."""

    @pytest.fixture
    def stage(self, registry, qtbot):
        widget = make_module(registry, qtbot, SettlingStage, 14, initialize=True)
        yield widget
        widget.release()

    def test_a_plain_write_without_readback_and_epsilon_clears_at_once(self, module, qtbot):
        # Camera.exposure has no readback: nothing to settle towards, so write_done is enough (unchanged
        # behaviour, kept here so a regression in controller.settles() shows up in both directions).
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        spin = module._value_widgets['exposure']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: module._led_color('exposure').name() == led_color('idle'), timeout=2000)

    def test_led_stays_orange_after_write_done_until_the_readback_settles(self, stage, qtbot):
        plugin = stage.controller.thread._plugin
        spin = stage._value_widgets['z']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: plugin.target == 20.0, timeout=2000)  # the write reached the plugin
        assert stage._led_color('z').name() == led_color('pending')  # but the readback hasn't moved
        plugin.advance()  # now it has
        qtbot.waitUntil(lambda: stage._led_color('z').name() == led_color('idle'), timeout=3000)

    def test_a_rejected_write_cancels_the_settle_watch(self, registry, qtbot):
        class Faulty(SettlingStage):
            def write(self, name, value):
                raise RuntimeError('stalled')

        widget = make_module(registry, qtbot, Faulty, 15, initialize=True)
        spin = widget._value_widgets['z']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: widget._led_color('z').name() == led_color('rejected'), timeout=2000)
        assert 'z' not in widget.controller._settle_timers
        widget.release()

    def test_a_pending_settle_does_not_survive_a_disconnect(self, registry, qtbot):
        # a write/settle in flight when the device drops is cleared: nothing is left to ever confirm
        # or fail it, so it would otherwise stay pending/rejected forever, even after reconnecting.
        widget = make_module(registry, qtbot, SettlingStage, 16, initialize=True)
        spin = widget._value_widgets['z']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: 'z' in widget._pending, timeout=2000)  # pending, readback hasn't moved
        widget.controller.thread.close_hardware()
        qtbot.waitUntil(lambda: not widget.controller.connected, timeout=2000)
        assert 'z' not in widget._pending
        assert 'z' not in widget._failed
        widget.controller.thread.ini_hardware()
        qtbot.waitUntil(lambda: widget.controller.connected, timeout=2000)
        assert widget._led_color('z').name() == led_color('idle')  # idle again, not stuck
        widget.release()


class TestOwnedByAnotherOwner:
    """While an extension drives a quantity, the window's own edits/reads/grabs on it are refused:
    the row turns rejected, the status line names the owner, nothing reaches the plugin."""

    @pytest.fixture
    def camera(self, registry, qtbot):
        widget = make_module(registry, qtbot, Camera, 60, initialize=True)
        yield widget
        widget.release()

    def test_an_edit_of_a_claimed_control_is_refused_and_undone(self, camera, qtbot):
        spin = camera._value_widgets['exposure']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: camera.controller.exposure == 20.0, timeout=2000)
        camera.controller.claim(['exposure'], 'Scan')
        spin.setValue(50.0)
        spin.editingFinished.emit()
        assert 'driven by Scan' in camera.status_label.text()
        assert camera._led_color('exposure').name() == led_color('rejected')
        assert spin.value() == 20.0  # back to the confirmed value
        qtbot.wait(100)
        assert camera.controller.thread._plugin.written == [('exposure', 20.0)]

    def test_a_read_of_a_claimed_measurement_is_refused(self, camera):
        camera.controller.claim(['temperature'], 'Scan')
        camera.get_action('temperature_read').trigger()
        assert 'driven by Scan' in camera.status_label.text()
        assert 'temperature' not in camera._reading

    def test_a_grab_of_a_claimed_measurement_is_refused_and_unchecked(self, camera):
        camera.controller.claim(['temperature'], 'Scan')
        camera.get_action('temperature_grab').trigger()
        assert 'driven by Scan' in camera.status_label.text()
        assert not camera.get_action('temperature_grab').isChecked()
        assert 'temperature' not in camera._grabbing
        assert 'temperature' not in camera.controller._polled

    def test_a_running_grab_blocks_a_claim(self, camera):
        camera.get_action('temperature_grab').trigger()
        with pytest.raises(controller.OwnershipError, match='acquired'):
            camera.controller.claim(['temperature'], 'Scan')
        assert camera.get_action('temperature_grab').isChecked()

    def test_a_grab_claimed_while_the_device_was_closed_stays_unchecked_on_reopen(self, camera, qtbot):
        camera.get_action('temperature_grab').trigger()
        camera.get_action('ini').trigger()  # close
        qtbot.waitUntil(lambda: not camera.controller.connected, timeout=2000)
        camera.controller.claim(['temperature'], 'Scan')  # a run claims it meanwhile
        camera.get_action('ini').trigger()  # open again: the grab cannot resume
        qtbot.waitUntil(lambda: camera.controller.connected, timeout=2000)
        assert not camera.get_action('temperature_grab').isChecked()
        assert 'temperature' not in camera._grabbing
        assert 'driven by Scan' in camera.status_label.text()

    def test_a_forced_claim_stops_the_grab_and_unchecks_it(self, camera):
        camera.get_action('temperature_grab').trigger()
        camera.controller.claim(['temperature'], 'Scan', force=True)
        assert not camera.get_action('temperature_grab').isChecked()
        assert 'temperature' not in camera._grabbing

    def test_released_quantities_work_again(self, camera, qtbot):
        with camera.controller.claim(['exposure'], 'Scan'):
            pass
        spin = camera._value_widgets['exposure']
        spin.setValue(30.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: camera.controller.exposure == 30.0, timeout=2000)


class TestWriteTimeout:
    """The write-timeout mechanism itself lives in Controller (test_controller.py), so a script
    gets the same guarantee a widget does; this only checks the GUI reacts to it like any other
    write_failed - no DeviceWindow-specific handling needed."""

    def test_a_write_with_no_response_turns_the_row_rejected(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller, 'WRITE_TIMEOUT_S', 0.05)
        widget = make_module(registry, qtbot, Camera, 17, initialize=True)
        # Simulate the answer never reaching the Controller at all, not the device refusing.
        # Disconnects Controller's own outgoing signal, not one owned by the hardware-thread
        # object, from the wrong thread.
        widget.controller.write_requested.disconnect(widget.controller.thread.request_write)
        spin = widget._value_widgets['exposure']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: 'exposure' in widget._failed, timeout=2000)
        assert 'exposure' not in widget._pending
        assert widget._led_color('exposure').name() == led_color('rejected')
        widget.release()


class TestReadFailure:

    def test_a_read_failure_turns_the_row_rejected(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        plugin = module.controller.thread._plugin
        plugin.read = lambda names: (_ for _ in ()).throw(RuntimeError('bus error'))
        module.get_action('temperature_read').trigger()
        qtbot.waitUntil(lambda: 'temperature' in module._failed, timeout=2000)
        assert module._led_color('temperature').name() == led_color('rejected')

    def test_a_recovered_read_clears_the_rejected_state(self, module, qtbot):
        module.initialize()
        qtbot.waitUntil(lambda: module.controller.connected, timeout=2000)
        plugin = module.controller.thread._plugin
        good_read = plugin.read
        plugin.read = lambda names: (_ for _ in ()).throw(RuntimeError('bus error'))
        module.get_action('temperature_read').trigger()
        qtbot.waitUntil(lambda: 'temperature' in module._failed, timeout=2000)
        plugin.read = good_read
        module.get_action('temperature_read').trigger()
        qtbot.waitUntil(lambda: 'temperature' not in module._failed, timeout=2000)
        assert module._led_color('temperature').name() == led_color('idle')


class StoppableAxis(Camera):
    z = control(units='mm', lo=0, hi=50, stop=lambda plugin: plugin.stop_calls.append(True))

    def __init__(self):
        super().__init__()
        self.stop_calls = []


class TestStopButton:
    """stop is opt-in: only a control that declares a stop callback gets the button."""

    def test_a_control_without_a_stop_callback_has_no_stop_action(self, module):
        assert not module.has_action('exposure_stop')

    def test_a_control_with_a_stop_callback_gets_one(self, registry, qtbot):
        widget = make_module(registry, qtbot, StoppableAxis, 16)
        assert widget.has_action('z_stop')
        widget.initialize()
        qtbot.waitUntil(lambda: widget.controller.connected, timeout=2000)
        plugin = widget.controller.thread._plugin
        widget.get_action('z_stop').trigger()
        qtbot.waitUntil(lambda: plugin.stop_calls == [True], timeout=2000)
        widget.release()


class StoppableSettlingStage(SettlingStage):
    """Like SettlingStage, but z's stop freezes the target at the current position and reports it
    back - the stage example's real pattern, exercised together with settling."""

    z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True, stop=lambda plugin: plugin._freeze())

    def _freeze(self):
        self.target = self._position
        return self.target


class FailingStopStage(SettlingStage):
    """z's stop always raises, as a real hardware refusal would."""

    z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True,
               stop=lambda plugin: (_ for _ in ()).throw(RuntimeError('refused')))


class TestStopConfirmation:
    """A row's pending/rejected state clears for stop only once it is confirmed to have run, not
    optimistically when the button is clicked - a real hardware refusal must not look like success."""

    def test_a_failing_stop_does_not_clear_the_pending_state(self, registry, qtbot):
        widget = make_module(registry, qtbot, FailingStopStage, 28, initialize=True)
        spin = widget._value_widgets['z']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: 'z' in widget._pending, timeout=2000)  # accepted, now settling (orange)
        widget.get_action('z_stop').trigger()
        qtbot.wait(300)  # give the (failing) stop every chance to run and report back
        assert 'z' in widget._pending  # the callback raised: must not look like a successful stop
        assert widget._led_color('z').name() != led_color('idle')
        widget.release()

    def test_a_successful_stop_clears_the_pending_state_once_confirmed(self, registry, qtbot):
        widget = make_module(registry, qtbot, StoppableSettlingStage, 29, initialize=True)
        plugin = widget.controller.thread._plugin
        spin = widget._value_widgets['z']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: 'z' in widget._pending, timeout=2000)  # accepted, now settling (orange)
        plugin._position = 7.0  # the axis is partway there when stop is pressed
        widget.get_action('z_stop').trigger()
        qtbot.waitUntil(lambda: 'z' not in widget._pending, timeout=2000)
        assert widget._led_color('z').name() == led_color('idle')

    def test_a_successful_stop_updates_the_spinbox_to_the_frozen_position(self, registry, qtbot):
        widget = make_module(registry, qtbot, StoppableSettlingStage, 30, initialize=True)
        plugin = widget.controller.thread._plugin
        spin = widget._value_widgets['z']
        spin.setValue(20.0)
        spin.editingFinished.emit()
        qtbot.waitUntil(lambda: 'z' in widget._pending, timeout=2000)
        plugin._position = 7.0
        widget.get_action('z_stop').trigger()
        qtbot.waitUntil(lambda: spin.value() == 7.0, timeout=2000)  # not left at the stale 20.0


class HomableAxis(Camera):
    z = control(units='mm', lo=0, hi=50, actions={'home': lambda plugin: plugin.home_calls.append(True)})

    def __init__(self):
        super().__init__()
        self.home_calls = []


class TestCustomAction:
    """A control's one declared action, under its own name, not just 'stop'."""

    def test_the_button_is_named_and_labelled_after_the_action(self, registry, qtbot):
        widget = make_module(registry, qtbot, HomableAxis, 17)
        assert widget.has_action('z_home')
        assert widget.get_action('z_home').text() == 'Home'
        widget.release()

    def test_clicking_it_calls_the_action(self, registry, qtbot):
        widget = make_module(registry, qtbot, HomableAxis, 18, initialize=True)
        plugin = widget.controller.thread._plugin
        widget.get_action('z_home').trigger()
        qtbot.waitUntil(lambda: plugin.home_calls == [True], timeout=2000)
        widget.release()


class MeasurementWithAction(Camera):
    temperature = measurement(units='K', actions={'take_background': lambda plugin: plugin.bkg_calls.append(True)})

    def __init__(self):
        super().__init__()
        self.bkg_calls = []


class CheckableAction(Camera):
    temperature = measurement(units='K', actions={
        'subtract_bkg': Action(lambda plugin, checked: plugin.toggle_calls.append(checked), checkable=True),
    })

    def __init__(self):
        super().__init__()
        self.toggle_calls = []


class TestActionOnAMeasurement:
    """An action isn't control-specific: a measurement can declare one too (e.g. a spectrum's
    background capture), and a checkable one reports which way it flipped."""

    def test_a_measurement_can_have_an_action_button(self, registry, qtbot):
        widget = make_module(registry, qtbot, MeasurementWithAction, 30)
        assert widget.has_action('temperature_take_background')
        widget.release()

    def test_clicking_a_measurements_action_calls_it(self, registry, qtbot):
        widget = make_module(registry, qtbot, MeasurementWithAction, 31, initialize=True)
        plugin = widget.controller.thread._plugin
        widget.get_action('temperature_take_background').trigger()
        qtbot.waitUntil(lambda: plugin.bkg_calls == [True], timeout=2000)
        widget.release()

    def test_a_checkable_action_reports_the_new_checked_state_each_click(self, registry, qtbot):
        widget = make_module(registry, qtbot, CheckableAction, 32, initialize=True)
        plugin = widget.controller.thread._plugin
        button = widget.get_action('temperature_subtract_bkg')
        assert button.isCheckable()
        button.trigger()  # checks it
        qtbot.waitUntil(lambda: plugin.toggle_calls == [True], timeout=2000)
        button.trigger()  # unchecks it
        qtbot.waitUntil(lambda: plugin.toggle_calls == [True, False], timeout=2000)
        widget.release()


class StageWithEnable(Camera):
    x = control(units='mm', lo=0, hi=50)
    x_enable = control(values=['disabled', 'enabled'], merge_into='x',
                       set=lambda plugin, value: plugin.enable_writes.append(value))

    def __init__(self):
        super().__init__()
        self.enable_writes = []


class StageWithTwoEnables(Camera):
    x = control(units='mm', lo=0, hi=50, actions={'enable': lambda plugin: None})
    enable = control(values=['off', 'on'], merge_into='x')


def test_a_declared_action_may_have_the_name_of_a_merged_control(registry, qtbot):
    widget = make_module(registry, qtbot, StageWithTwoEnables, 19)
    assert widget.has_action('x_enable') and widget.has_action('enable_merged')
    widget.release()


class TestMergedAction:
    """merge_into: a binary control rendered as a checkable action in another control's own row."""

    @pytest.fixture
    def stage(self, registry, qtbot):
        widget = make_module(registry, qtbot, StageWithEnable, 19, initialize=True)
        yield widget
        widget.release()

    def test_the_merged_control_has_no_row_of_its_own(self, stage):
        assert not stage.has_toolbar('x_enable')
        assert stage.has_toolbar('x')

    def test_it_renders_as_a_checkable_action_on_the_hosts_row(self, stage):
        action = stage.get_action('x_enable_merged')
        assert action.isCheckable()
        assert not action.isChecked()

    def test_triggering_it_writes_the_merged_controls_second_value(self, stage, qtbot):
        plugin = stage.controller.thread._plugin
        stage.get_action('x_enable_merged').trigger()
        qtbot.waitUntil(lambda: plugin.enable_writes == ['enabled'], timeout=2000)

    def test_a_device_write_updates_the_action_without_writing_back(self, stage, qtbot):
        plugin = stage.controller.thread._plugin
        stage.controller.x_enable = 'enabled'
        qtbot.waitUntil(lambda: stage.get_action('x_enable_merged').isChecked(), timeout=2000)
        assert plugin.enable_writes == ['enabled']  # the programmatic update did not write again

class StageWithFailingEnable(Camera):
    x = control(units='mm', lo=0, hi=50)
    x_enable = control(values=['disabled', 'enabled'], merge_into='x',
                       set=lambda plugin, value: (_ for _ in ()).throw(RuntimeError('nope')))


class TestMergedActionFailure:

    def test_a_rejected_merged_write_turns_the_hosts_row_red(self, registry, qtbot):
        widget = make_module(registry, qtbot, StageWithFailingEnable, 20, initialize=True)
        widget.get_action('x_enable_merged').trigger()
        qtbot.waitUntil(lambda: widget._led_color('x').name() == led_color('rejected'), timeout=2000)
        widget.release()


class CameraWithChannelEnable(Camera):
    temperature_enable = control(values=['disabled', 'enabled'], merge_into='temperature',
                                 set=lambda plugin, value: plugin.enable_writes.append(value))

    def __init__(self):
        super().__init__()
        self.enable_writes = []


class TestMergedActionOnAMeasurement:
    """merge_into isn't control-only either: a channel's enable rides along its own row the same
    way an axis's enable does - the write still goes through the control's own set, only where the
    button is drawn changes."""

    @pytest.fixture
    def camera(self, registry, qtbot):
        widget = make_module(registry, qtbot, CameraWithChannelEnable, 33, initialize=True)
        yield widget
        widget.release()

    def test_the_merged_control_has_no_row_of_its_own(self, camera):
        assert not camera.has_toolbar('temperature_enable')
        assert camera.has_toolbar('temperature')

    def test_triggering_it_writes_the_merged_controls_second_value(self, camera, qtbot):
        plugin = camera.controller.thread._plugin
        camera.get_action('temperature_enable_merged').trigger()
        qtbot.waitUntil(lambda: plugin.enable_writes == ['enabled'], timeout=2000)


class TestWidgetSync:
    """A quantity shown by several widgets (value spinbox, slider, ...) all stay in sync with one write."""

    @pytest.fixture
    def axis(self, registry, qtbot):
        class Axis(Camera):
            x = control(units='mm', lo=0, hi=50, ui_add=('slider',))

        widget = make_module(registry, qtbot, Axis, 22, initialize=True)
        yield widget
        widget.release()

    def test_a_device_write_updates_both_the_spinbox_and_the_slider(self, axis, qtbot):
        axis.controller.x = 25.0
        qtbot.waitUntil(lambda: axis._value_widgets['x'].value() == 25.0, timeout=2000)
        assert axis._sliders['x'].value() == 500  # half of the 0-50 mm range

    def test_writing_through_the_slider_updates_the_spinbox_too(self, axis, qtbot):
        axis._sliders['x'].setValue(200)  # 20% of 0-50 mm
        axis._sliders['x'].sliderReleased.emit()
        qtbot.waitUntil(lambda: axis._value_widgets['x'].value() == 10.0, timeout=2000)

    def test_a_write_from_the_controller_updates_both_widgets_too(self, axis, qtbot):
        axis._value_widgets['x'].setValue(25.0)
        axis._value_widgets['x'].editingFinished.emit()
        qtbot.waitUntil(lambda: axis._sliders['x'].value() == 500, timeout=2000)
        axis.controller.x = 10.0
        qtbot.waitUntil(lambda: axis._value_widgets['x'].value() == 10.0, timeout=2000)
        assert axis._sliders['x'].value() == 200


@pytest.mark.parametrize('shape, viewer', [
    ((1,), ViewersEnum.Viewer0D), ((256,), ViewersEnum.Viewer1D), ((None,), ViewersEnum.Viewer1D),
    ((32, 32), ViewersEnum.Viewer2D), ((None, None), ViewersEnum.Viewer2D),
])
def test_the_viewer_follows_the_quantitys_dim(shape, viewer):
    assert _viewer_type(measurement(shape=shape)) is viewer
class TestSettingBackedControl:
    """A setting=-backed control's value lives in the Settings dock's own Parameter - a toolbar
    write, a dock edit, or the plugin itself changing it must all keep the toolbar and the dock
    in sync with each other, through whichever of the three actually happened."""

    def test_the_toolbar_shows_the_real_value_on_connect(self, registry, qtbot):
        """A setting=-backed control has no get=, so _sync_initial_value reads its settings entry
        instead: the widget shows the entry's 'value': 42, not its construction default (0)."""
        class Stage(Camera):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 42.0}]
            setpoint = control(setting='setpoint')

        widget = make_module(registry, qtbot, Stage, 29, initialize=True)
        qtbot.waitUntil(lambda: widget._value_widgets['setpoint'].value() == 42.0, timeout=2000)
        widget.release()

    def test_a_toolbar_write_reaches_the_dock(self, registry, qtbot):
        class Stage(Camera):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0}]
            setpoint = control(setting='setpoint')

        widget = make_module(registry, qtbot, Stage, 30, initialize=True)
        widget._value_widgets['setpoint'].setValue(42.0)
        widget._value_widgets['setpoint'].editingFinished.emit()
        qtbot.waitUntil(lambda: widget.controller.settings.child('setpoint').value() == 42.0, timeout=2000)
        widget.release()

    def test_a_dock_edit_reaches_the_toolbar(self, registry, qtbot):
        class Stage(Camera):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0}]
            setpoint = control(setting='setpoint')

        widget = make_module(registry, qtbot, Stage, 31, initialize=True)
        widget.controller.settings.child('setpoint').setValue(42.0)
        qtbot.waitUntil(lambda: widget._value_widgets['setpoint'].value() == 42.0, timeout=2000)
        widget.release()

    def test_a_plugin_driven_change_reaches_the_toolbar_too(self, registry, qtbot):
        class Stage(Camera):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0}]
            setpoint = control(setting='setpoint')

        widget = make_module(registry, qtbot, Stage, 32, initialize=True)
        widget.controller.thread._plugin_settings.child('setpoint').setValue(42.0)  # as the plugin would, on its own
        qtbot.waitUntil(lambda: widget._value_widgets['setpoint'].value() == 42.0, timeout=2000)
        widget.release()

    def test_a_plain_settings_dock_edit_is_unaffected(self, registry, qtbot):
        """A 'value' change on a param that backs no declared quantity keeps going through the
        plain update_settings/commit_settings path."""
        class Stage(Camera):
            params = [{'name': 'gain', 'type': 'float', 'value': 1.0}]

            def __init__(self):
                super().__init__()
                self.committed = []

            def commit_settings(self, param):
                self.committed.append((param.name(), param.value()))

        widget = make_module(registry, qtbot, Stage, 33, initialize=True)
        widget.controller.settings.child('gain').setValue(3.0)
        plugin = widget.controller.thread._plugin
        qtbot.waitUntil(lambda: ('gain', 3.0) in plugin.committed, timeout=2000)
        widget.release()

    def test_a_discrete_control_selector_live_refreshes_from_the_plugins_own_limits(self, registry, qtbot):
        class Stage(Camera):
            params = [{'name': 'mode', 'type': 'list', 'limits': ['internal', 'external'], 'value': 'internal'}]
            mode = control(setting='mode')

        widget = make_module(registry, qtbot, Stage, 34, initialize=True)
        widget.controller.thread._plugin_settings.child('mode').setLimits(['internal', 'external', 'burst'])
        qtbot.waitUntil(
            lambda: [widget._value_widgets['mode'].itemText(i)
                     for i in range(widget._value_widgets['mode'].count())] ==
                    ['internal', 'external', 'burst'],
            timeout=2000)
        widget.release()

    def test_a_value_spinbox_follows_the_plugins_own_range(self, registry, qtbot):
        class Stage(Camera):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0}]
            setpoint = control(setting='setpoint')

        widget = make_module(registry, qtbot, Stage, 36, initialize=True)
        widget.controller.thread._plugin_settings.child('setpoint').setLimits((0, 500))
        qtbot.waitUntil(lambda: widget._value_widgets['setpoint'].maximum() == 500, timeout=2000)
        widget.release()

    def test_a_value_spinbox_follows_a_new_suffix(self, registry, qtbot):
        """param_from_q(..., update_units=True) changes the suffix: the value is now in that unit"""
        from pymodaq_data import Q_
        from pymodaq_gui.parameter.utils import param_from_q

        class Stage(Camera):
            params = [{'name': 'exposure', 'type': 'float', 'limits': [0, 1000], 'value': 10., 'suffix': 'ms'}]
            exposure = control(setting='exposure', units='ms')

        widget = make_module(registry, qtbot, Stage, 37, initialize=True)
        assert widget._value_widgets['exposure'].suffix() == ' ms'
        param_from_q(Q_(0.02, 's'), widget.controller.thread._plugin_settings.child('exposure'), update_units=True)
        qtbot.waitUntil(lambda: widget._value_widgets['exposure'].suffix() == ' s', timeout=2000)
        widget.release()

    def test_a_pid_shaped_setpoint_and_readback_settle_correctly(self, registry, qtbot):
        """The PID scenario: a setpoint control and a temperature
        measurement, both setting=-backed, living as siblings in one settings group. The
        temperature measurement's plugin-side updates (simulating a real sensor loop) feed the
        same settle watch (Controller's) any other readback would, unaffected by setting=/push=
        underneath - a one-shot read, never a wait on anything. Named 'actual_temperature', not
        'temperature' - Camera already declares a plain 'temperature' measurement, which would
        otherwise collide with the readback name: an existing measurement of that name wins over
        the settings entry, and this test covers the settings-entry case."""
        class PidStage(Camera):
            params = [{'name': 'group', 'type': 'group', 'children': [
                {'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0},
                {'name': 'actual_temperature', 'type': 'float', 'value': 0},
            ]}]
            setpoint = control(setting='setpoint', readback='actual_temperature', epsilon=0.5)

        widget = make_module(registry, qtbot, PidStage, 35, initialize=True)
        widget._value_widgets['setpoint'].setValue(50.0)
        widget._value_widgets['setpoint'].editingFinished.emit()
        qtbot.waitUntil(lambda: 'setpoint' in widget._pending, timeout=2000)  # pending until settled
        widget.controller.thread._plugin_settings.child('group', 'actual_temperature').setValue(50.2)
        qtbot.waitUntil(lambda: 'setpoint' not in widget._pending, timeout=SETTLE_POLL_MS * 5)
        assert 'setpoint' not in widget._failed
        widget.release()

    def test_the_settle_target_is_the_confirmed_value_not_the_requested_one(self, registry, qtbot):
        """An 'int' entry confirms 20 for a requested 20.7: a readback reaching 20 has arrived, it
        must not wait for 20.7 until the settle timeout turns the row red."""
        class IntStage(Camera):
            params = [{'name': 'step', 'type': 'int', 'limits': [0, 100], 'value': 0},
                      {'name': 'step_position', 'type': 'float', 'value': 0.0}]
            step = control(setting='step', readback='step_position', epsilon=0.1)

        widget = make_module(registry, qtbot, IntStage, 36, initialize=True)
        widget._write('step', 20.7)  # straight through the GUI's write path, no spinbox rounding first
        qtbot.waitUntil(lambda: widget.controller.step == 20, timeout=2000)  # confirmed, truncated
        widget.controller.thread._plugin_settings.child('step_position').setValue(20.0)
        qtbot.waitUntil(lambda: 'step' not in widget._pending, timeout=SETTLE_POLL_MS * 5)
        assert 'step' not in widget._failed
        widget.release()

    def test_a_setpoint_the_plugin_changes_itself_settles_instead_of_failing(self, registry, qtbot, monkeypatch):
        """The plugin moving its own setting=-backed setpoint emits written with no write request
        behind it: the settle watch must compare against that value, not time out with no target."""
        monkeypatch.setattr(controller, 'SETTLE_TIMEOUT_S', 0.5)

        class PidStage(Camera):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0.0},
                      {'name': 'actual_temperature', 'type': 'float', 'value': 0.0}]
            setpoint = control(setting='setpoint', readback='actual_temperature', epsilon=0.5)

        widget = make_module(registry, qtbot, PidStage, 37, initialize=True)
        settings = widget.controller.thread._plugin_settings
        with qtbot.waitSignal(widget.controller.written, timeout=2000):
            settings.child('setpoint').setValue(40.0)
        settings.child('actual_temperature').setValue(40.2)
        qtbot.wait(800)  # past the patched settle timeout
        assert 'setpoint' not in widget._failed
        widget.release()


class OtherCamera(Camera):
    """A second device, to switch to"""
    gain = control(lo=0, hi=10)


class TestDeviceSelector:
    """As a DAQ_Move's or DAQ_Viewer's plugin selector: the installed devices, chosen while the device is closed"""

    @pytest.fixture
    def installed(self, monkeypatch):
        """Two installed devices, and one whose package does not import"""
        from pymodaq.control_modules.devices import discovery
        from pymodaq.control_modules.devices.gui import device_window
        entries = {'camera': discovery.DeviceEntry('camera', f'{Camera.__module__}:{Camera.__qualname__}'),
                   'other': discovery.DeviceEntry('other', f'{OtherCamera.__module__}:OtherCamera'),
                   'broken': discovery.DeviceEntry('broken', 'nowhere:Nothing')}
        classes = {'camera': Camera, 'other': OtherCamera}
        loaded = []

        def load(name):
            loaded.append(name)
            if name not in classes:
                raise ImportError('No module named nowhere')
            return classes[name]

        monkeypatch.setattr(device_window, 'get_device_entries', lambda: entries)
        monkeypatch.setattr(device_window, 'load_device_class', load)
        return loaded

    def test_with_no_device_it_shows_the_selector_only(self, installed, registry, qtbot):
        window = DeviceWindow(registry=registry)
        qtbot.addWidget(window)
        assert window.device_name == '' and window.controller is None
        assert window.windowTitle() == 'Device'
        assert window.device_names == ['broken', 'camera', 'other']
        assert window.selector.currentText() == 'Choose a device...'
        assert not window.has_toolbar('instrument')
        window.initialize()  # nothing to open: nothing happens
        assert installed == []  # nothing imported until chosen

    def test_choosing_a_device_shows_it(self, installed, registry, qtbot):
        window = DeviceWindow(registry=registry)
        qtbot.addWidget(window)
        assert window.choose_device('camera')
        assert installed == ['camera']
        assert window.device_name == 'camera' and window.windowTitle() == 'Camera'
        assert window.has_toolbar('temperature') and window.has_action('ini')
        assert window.selector.currentText() == 'camera'
        assert window.instrument.toolbar.isAncestorOf(window.selector)  # before Ini., as a DAQ_Move's
        window.release()

    def test_a_class_given_is_selected_under_its_installed_name(self, installed, registry, qtbot):
        window = make_module(registry, qtbot)
        assert window.device_name == 'camera' and window.selector.currentText() == 'camera'
        window.release()

    def test_a_class_not_installed_is_listed_under_its_class_name(self, registry, qtbot):
        window = make_module(registry, qtbot)  # Camera is no installed device here
        assert window.device_name == 'Camera' and 'Camera' in window.device_names
        window.release()

    def test_switching_lets_go_of_the_device_shown(self, installed, registry, qtbot):
        window = make_module(registry, qtbot)
        window.show()
        old_key = window._key
        window.get_action('temperature_show_graph').trigger()
        window.get_action('temperature_settings').trigger()
        window.get_action('show_settings').trigger()
        assert window.choose_device('other')
        assert registry.ref_count(old_key) == 0  # detached: the device closed with its last module
        assert window.has_toolbar('gain') and window.has_toolbar('temperature')
        assert window._views == {} and window._quantity_settings == {}
        assert window.settings_dock.isHidden()
        assert not window.get_action('show_settings').isChecked()
        window.release()

    def test_the_selector_is_disabled_while_the_device_is_open(self, installed, registry, qtbot):
        window = make_module(registry, qtbot, initialize=True)
        assert not window.selector.isEnabled()
        assert not window.choose_device('other')  # refused, as the selector would be
        assert window.device_name == 'camera'
        window.get_action('ini').trigger()
        qtbot.waitUntil(lambda: window.selector.isEnabled(), timeout=2000)
        window.release()

    def test_a_device_that_cannot_be_imported_leaves_the_window_as_it_is(self, installed, registry, qtbot):
        window = make_module(registry, qtbot)
        assert not window.choose_device('broken')
        assert window.device_name == 'camera' and window.selector.currentText() == 'camera'
        assert 'broken could not be loaded' in window.status_label.text()
        window.release()

    def test_releasing_shows_no_device(self, installed, registry, qtbot):
        window = make_module(registry, qtbot)
        key = window._key
        window.release()
        assert registry.ref_count(key) == 0
        assert window.device_name == '' and window.windowTitle() == 'Device'
        assert window.selector.currentText() == 'Choose a device...'
        window.release()  # twice: nothing more

    def test_the_launcher_is_a_console_script(self):
        import tomllib
        from pathlib import Path
        pyproject = Path(__file__).parents[4] / 'pyproject.toml'
        scripts = tomllib.loads(pyproject.read_text())['project']['scripts']
        assert scripts['device_window'] == 'pymodaq.control_modules.devices.gui.device_window:main'
