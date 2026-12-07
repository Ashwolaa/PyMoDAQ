import pytest

from pymodaq_gui.utils.widgets.multistate_led import MultistateLED, LedState, DEFAULT_STATES
from pymodaq_gui.utils.status_palette import StatusPalette, Status


class TestLedState:
    """LedState / Status are StrEnum: members must stay interchangeable with plain strings."""

    def test_led_state_equals_plain_strings(self):
        assert LedState.FALSE == 'False'
        assert LedState.TRUE == 'True'
        assert [n for n, _ in DEFAULT_STATES] == ['False', 'True']

    def test_status_equals_plain_strings(self):
        assert list(Status) == ['off', 'idle', 'running', 'warning', 'error', 'critical']


class TestMultistateLEDEnumInterop:

    def test_set_get_state_mix_enum_and_string(self, qapp):
        led = MultistateLED()
        assert led.get_state() == 'False'
        led.set_state(LedState.TRUE)
        assert led.get_state() == 'True'
        led.set_state('false')
        assert led.get_state() == LedState.FALSE

    def test_invalid_state_still_raises(self, qapp):
        led = MultistateLED()
        with pytest.raises(ValueError):
            led.set_state('not_a_state')

    def test_status_palette_states_drive_led(self, qapp):
        led = MultistateLED(states=StatusPalette.subset(Status.OFF, Status.IDLE, Status.ERROR))
        assert led.state_names() == ['off', 'idle', 'error']
        led.set_state(Status.IDLE)
        assert led.get_state() == 'idle'


class TestMultistateLEDDefaultColours:

    def test_default_states_stay_hex_fallbacks(self):
        assert [(str(n), c) for n, c in DEFAULT_STATES] == [('False', '#c80000'), ('True', '#00b400')]

    @pytest.mark.parametrize('theme', ['catppuccin_latte', 'catppuccin_mocha'])
    def test_default_colours_come_from_status_palette(self, qapp, theme):
        import qt_themes
        from qtpy import QtGui
        previous, palette = qt_themes.get_theme(), QtGui.QPalette(qapp.palette())
        qt_themes.set_theme(theme, style=None)
        try:
            colors = dict(MultistateLED()._states)
            assert colors[LedState.FALSE] == StatusPalette.color(Status.CRITICAL)
            assert colors[LedState.TRUE] == StatusPalette.color(Status.IDLE)
        finally:
            qt_themes.set_theme(previous, style=None)
            qapp.setPalette(palette)

    def test_default_colours_follow_theme_change(self, qapp):
        import qt_themes
        from qtpy import QtGui
        previous, palette = qt_themes.get_theme(), QtGui.QPalette(qapp.palette())
        try:
            qt_themes.set_theme('catppuccin_latte', style=None)
            light = dict(MultistateLED()._states)[LedState.TRUE]
            qt_themes.set_theme('catppuccin_mocha', style=None)
            dark = dict(MultistateLED()._states)[LedState.TRUE]
        finally:
            qt_themes.set_theme(previous, style=None)
            qapp.setPalette(palette)
        assert light != dark

    def test_fallback_when_palette_has_no_theme(self, qapp, monkeypatch):
        import pymodaq_gui.utils.status_palette as sp

        def broken():
            raise RuntimeError('no theme')

        monkeypatch.setattr(sp.qt_themes, 'get_theme', broken)
        colors = dict(MultistateLED()._states)
        assert colors[LedState.FALSE].name() == '#c80000'
        assert colors[LedState.TRUE].name() == '#00b400'

    def test_explicit_states_are_untouched(self, qapp):
        led = MultistateLED(states=[('a', '#112233')])
        assert led._states[0][1].name() == '#112233'
