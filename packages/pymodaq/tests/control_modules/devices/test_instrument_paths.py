"""Tests for instrument(): paths to an instrument's attributes, and quantities declared from them."""
import functools
import sys

import numpy as np
import pytest

from pymodaq import devices
from pymodaq.control_modules.devices.capabilities import (
    Access, Capabilities, apply_write, control, measurement)
from pymodaq.control_modules.devices.declaration_check import check_device_class
from pymodaq.control_modules.devices.instrument_paths import InstrumentPath, instrument


# ── A driver built like a pymeasure one, without pymeasure ──────────────────


def strict_discrete_set(value, values):
    if value not in values:
        raise ValueError(f'{value!r} is not in {values}')
    return value


def strict_range(value, values):
    if not values[0] <= value <= values[1]:
        raise ValueError(f'{value!r} is not in {values}')
    return value


def strict_discrete_range(value, values, step):
    return strict_range(value, values)


def joined_validators(*validators):
    def validate(value, values):
        for validator, vals in zip(validators, values):
            try:
                return validator(value, vals)
            except (ValueError, TypeError):
                pass
        raise ValueError(f'{value!r} matches none of the joined validators')
    return validate


class DynamicProperty(property):
    """pymeasure's DynamicProperty, as far as the class level goes: a property subclass."""


def pm_control(get_command, set_command, docs, validator=lambda v, vs: v, values=(), map_values=False,
               cast=float, dynamic=False):
    """A property shaped as pymeasure 0.16's ``CommonBase.control`` makes them: the configuration as
    default arguments of fget/fset, the cast in fget's closure."""

    def fget(self, get_command=get_command, values=values, map_values=map_values):
        if get_command is None:
            raise LookupError('Property can not be read.')
        reply = self.replies[get_command]
        try:
            value = cast(reply)
        except ValueError:
            return reply  # pymeasure keeps a reply it cannot cast as a string
        if map_values:
            return next(key for key, mapped in values.items() if mapped == value)
        return value

    def fset(self, value, set_command=set_command, validator=validator, values=values, map_values=map_values):
        if set_command is None:
            raise LookupError('Property can not be set.')
        value = validator(value, values)
        self.written.append(set_command % (values[value] if map_values else value))

    fget.__doc__ = docs
    if dynamic:
        fget.__doc__ += '(dynamic)'
        return DynamicProperty(fget, fset)
    return property(fget, fset)


def pm_setting(set_command, docs, **kwargs):
    return pm_control(None, set_command, docs, **kwargs)


def pm_measurement(get_command, docs, **kwargs):
    return pm_control(get_command, None, docs, **kwargs)


class ChannelCreator:
    """pymeasure's ``Instrument.ChannelCreator``: the channel class is in ``pairs``."""

    def __init__(self, cls, id=None):
        self.pairs = ((cls, id),)
        self.kwargs = {}


class MultiChannelCreator:
    """pymeasure's ``Instrument.MultiChannelCreator``: channels named prefix + id on the instance."""

    def __init__(self, cls, ids, prefix='ch_'):
        self.pairs = [(cls, id) for id in ids]
        self.kwargs = {'prefix': prefix}


class HeaterChannel:
    output = pm_measurement('HTR?', 'Heater output, in percent.')
    setpoint = pm_control('SETP?', 'SETP %g', 'Control the setpoint.')
    heater_range = pm_control('RANGE?', 'RANGE %i', 'Heater range.', validator=strict_discrete_set,
                              values={'off': 0, 'low': 1, 'high': 2}, map_values=True)
    mode = pm_control('MODE?', 'MODE %s', 'Loop mode.', validator=strict_discrete_set,
                      values=['open', 'closed'], cast=str)
    manual_output = pm_control('MOUT?', 'MOUT %g', 'Manual output.', validator=strict_range, values=(0, 100))

    def __init__(self, replies, written):
        self.replies, self.written = replies, written


class Axis:
    position: float  # created in __init__: reached through the annotation

    def __init__(self):
        self.position = 0.0

    def move_to(self, value):
        self.position = value


class Driver:
    output_1 = ChannelCreator(HeaterChannel, 1)
    axis: Axis  # created in __init__: reached through the annotation

    def __init__(self, **replies):
        self.replies, self.written = replies, []
        self.output_1 = HeaterChannel(self.replies, self.written)
        self.axis = Axis()
        self.trigger = 'internal'
        self._label = 'LS'

    def get_trigger(self):
        return self.trigger

    def set_trigger(self, value):
        self.trigger = value

    @property
    def label(self):
        """The front panel label."""
        return self._label

    @label.setter
    def label(self, value):
        self._label = value


class Device(devices.Device):
    controller = instrument(Driver)

    heater_output = measurement(controller.output_1.output, units='%')
    setpoint = control(controller.output_1.setpoint, units='K', lo=0)
    heater_range = control(controller.output_1.heater_range)
    trigger = control(values=['internal', 'external'], get=controller.get_trigger, set=controller.set_trigger)
    position = control(units='mm', get=controller.axis.position, set=controller.axis.move_to)

    def open(self, settings=None):
        self.controller = Driver(**{'HTR?': '42.5', 'SETP?': '12.5', 'RANGE?': '2'})

    def close(self):
        pass


def opened() -> Device:
    device = Device()
    device.open()
    return device


# ── Paths ───────────────────────────────────────────────────────────────────


class TestPaths:

    def test_the_root_takes_the_name_it_is_assigned_to(self):
        assert Device.controller.path == 'controller'

    def test_a_channel_creator_leads_into_its_channel_class(self):
        assert isinstance(Device.controller.output_1, InstrumentPath)
        assert Device.controller.output_1.path == 'controller.output_1'

    def test_an_annotation_leads_into_its_class(self):
        assert isinstance(Device.controller.axis, InstrumentPath)

    def test_a_path_to_a_property_or_a_method(self):
        assert Device.controller.output_1.setpoint.path == 'controller.output_1.setpoint'
        assert Device.controller.get_trigger.is_method

    def test_an_attribute_created_in_init_needs_an_annotation(self):
        class Plain:
            def __init__(self):
                self.speed = 1.0
        with pytest.raises(AttributeError, match='needs an annotation'):
            instrument(Plain).speed

    def test_string_annotations_resolve_one_by_one(self):
        # built with type(): a class body annotated with a name never defined is what flake8 flags (F821)
        Holder = type('Holder', (), {'__module__': __name__,
                                     '__annotations__': {'axis': 'Axis', 'other': 'NotDefinedAnywhere'}})
        assert instrument(Holder).axis.position.path == 'instrument(Holder).axis.position'
        assert instrument(Holder).other.readable  # read and written, but not walked into
        with pytest.raises(AttributeError, match="annotation 'NotDefinedAnywhere'"):
            instrument(Holder).other.speed

    @pytest.mark.skipif(sys.version_info < (3, 14), reason='unquoted names not defined only work lazily, 3.14+')
    def test_an_unquoted_annotation_not_defined_is_kept_as_its_name(self):
        namespace = {}
        exec('class Holder:\n    other: NotDefinedAnywhere\n', namespace)
        with pytest.raises(AttributeError, match="annotation 'NotDefinedAnywhere'"):
            instrument(namespace['Holder']).other.speed

    def test_an_annotated_attribute_is_read_and_assigned(self):
        device = opened()
        Device.controller.axis.position(device, 4.0)
        assert Device.controller.axis.position(device) == 4.0 == device.controller.axis.position

    def test_a_typo_raises_when_the_class_body_runs(self):
        with pytest.raises(AttributeError, match=r"output_1\.setpiont: HeaterChannel has no attribute"):
            class Broken:
                controller = instrument(Driver)
                setpoint = control(controller.output_1.setpiont)

    def test_a_multi_channel_creators_channels_are_named_prefix_and_id(self):
        class Multi:
            channels = MultiChannelCreator(HeaterChannel, ('A', 'B'))
        assert instrument(Multi).ch_B.setpoint.path == 'instrument(Multi).ch_B.setpoint'
        with pytest.raises(AttributeError, match=r'name one of its channels: .*\.ch_A, .*\.ch_B'):
            instrument(Multi).channels
        with pytest.raises(AttributeError, match='has no attribute'):
            instrument(Multi).ch_C

    def test_reading_the_instrument_before_open_says_where_it_comes_from(self):
        with pytest.raises(AttributeError, match='assigned in open'):
            Device().controller

    def test_open_assigns_the_instrument_over_the_declaration(self):
        assert isinstance(opened().controller, Driver)

    def test_an_explicit_attr_names_an_unassigned_root(self):
        driver = instrument(Driver, attr='driver')
        device = type('Plain', (), {})()
        device.driver = Driver()
        assert driver.get_trigger(device) == 'internal'

    def test_an_unassigned_root_without_attr_raises_on_use(self):
        trigger = instrument(Driver).get_trigger
        with pytest.raises(AttributeError, match='not assigned'):
            trigger(type('Plain', (), {})())

    def test_instrument_takes_a_class(self):
        with pytest.raises(TypeError):
            instrument(Driver())


# ── Calling an attribute: get= and set= ─────────────────────────────────────


class TestCalls:

    def test_a_property_is_read_and_written_on_the_sub_object(self):
        device = opened()
        setpoint = Device.controller.output_1.setpoint
        assert setpoint(device) == 12.5
        setpoint(device, 3)
        assert device.controller.written == ['SETP 3']

    def test_a_method_is_called_with_the_value(self):
        device = opened()
        Device.controller.set_trigger(device, 'external')
        assert Device.controller.get_trigger(device) == 'external'

    def test_a_reply_that_is_not_a_number_raises(self):
        device = opened()
        device.controller.replies['SETP?'] = ''
        with pytest.raises(ValueError, match="controller.output_1.setpoint: the instrument answered ''"):
            Device.controller.output_1.setpoint(device)

    def test_a_string_property_may_answer_a_string(self):
        device = opened()
        device.controller.replies['MODE?'] = 'closed'
        assert Device.controller.output_1.mode(device) == 'closed'

    def test_a_mapped_property_answers_its_key(self):
        assert Device.controller.output_1.heater_range(opened()) == 'high'


# ── What a pymeasure property declares ──────────────────────────────────────


class TestDeclared:

    def test_a_map_values_dict_gives_its_keys(self):
        assert Device.controller.output_1.heater_range.declared()['values'] == ['off', 'low', 'high']

    def test_a_discrete_set_validator_gives_its_values(self):
        assert Device.controller.output_1.mode.declared()['values'] == ['open', 'closed']

    def test_a_range_validator_gives_lo_and_hi(self):
        declared = Device.controller.output_1.manual_output.declared()
        assert (declared['lo'], declared['hi']) == (0, 100)

    def test_the_docstring_gives_the_docs(self):
        assert Device.controller.output_1.setpoint.declared() == {'docs': 'Control the setpoint.'}

    def test_a_map_values_list_gives_its_values(self):
        class Channel:
            mode = pm_control('M?', 'M %d', 'Mode.', values=['dc', 'ac'], map_values=True)
        assert instrument(Channel).mode.declared()['values'] == ['dc', 'ac']

    def test_numpy_values_become_plain_values(self):
        class Channel:
            delay = pm_control('D?', 'D %g', 'Delay.', validator=strict_discrete_set,
                               values=np.arange(0, 0.3, 0.1))
        values = instrument(Channel).delay.declared()['values']
        assert values == pytest.approx([0, 0.1, 0.2]) and type(values[0]) is float

    def test_a_set_of_values_gives_them_sorted(self):
        class Channel:
            rate = pm_control('R?', 'R %g', 'Rate.', validator=strict_discrete_set, values={2.0, 0.5, 1.0})
        assert instrument(Channel).rate.declared()['values'] == [0.5, 1.0, 2.0]

    def test_a_partial_discrete_range_gives_lo_and_hi(self):
        class Channel:
            points = pm_control('P?', 'P %d', 'Points.', values=range(2, 1602),
                                validator=functools.partial(strict_discrete_range, step=1))
        declared = instrument(Channel).points.declared()
        assert (declared['lo'], declared['hi']) == (2, 1601)

    def test_joined_discrete_sets_give_all_their_values(self):
        class Channel:
            shape = pm_control('S?', 'S %s', 'Shape.', cast=str, values=[['SIN', 'SQU'], ['RAMP', 'SIN']],
                               validator=joined_validators(strict_discrete_set, strict_discrete_set))
            level = pm_control('L?', 'L %s', 'Level.', values=[['MIN', 'MAX'], (0, 10)],
                               validator=joined_validators(strict_discrete_set, strict_range))
        assert instrument(Channel).shape.declared()['values'] == ['SIN', 'SQU', 'RAMP']
        assert instrument(Channel).level.declared() == {'docs': 'Level.'}  # a set joined with a range: no domain

    def test_a_dynamic_property_uses_what_its_class_sets(self):
        class Source:
            voltage = pm_control('V?', 'V %g', 'Voltage.', validator=strict_range, values=(0, 10), dynamic=True)

        class BigSource(Source):
            voltage_values = (0, 60)

        assert instrument(Source).voltage.declared() == {'docs': 'Voltage.', 'lo': 0, 'hi': 10}
        assert instrument(BigSource).voltage.declared() == {'docs': 'Voltage.', 'lo': 0, 'hi': 60}

    @pytest.mark.parametrize('values', [float, None, 3, 'abc', np.array([]), {}])
    def test_values_that_are_no_collection_give_no_domain(self, values):
        class Channel:
            odd = pm_control('O?', 'O %s', 'Odd.', validator=strict_discrete_set, values=values)
        assert instrument(Channel).odd.declared() == {'docs': 'Odd.'}

    def test_a_plain_property_and_a_method_declare_nothing(self):
        assert Device.controller.label.declared() == {}
        assert Device.controller.get_trigger.declared() == {}

    def test_readable_and_writable(self):
        assert Device.controller.output_1.setpoint.writable
        assert Device.controller.output_1.output.readable
        assert not Device.controller.output_1.output.writable
        assert Device.controller.label.writable
        assert not Device.controller.get_trigger.readable


# ── control() and measurement() from a path ────────────────────────────────


class TestQuantities:

    def test_the_property_answers_reads_and_writes(self):
        device = opened()
        caps = Capabilities.from_device(Device)
        assert caps.control('setpoint').get(device) == 12.5
        apply_write(device, caps, 'setpoint', 4)
        assert device.controller.written == ['SETP 4']
        assert device.setpoint == 4  # the unconditional storage still happens

    def test_the_domain_and_docs_come_from_the_property(self):
        assert Device.heater_range.values == ['off', 'low', 'high']
        assert Device.setpoint.docs == 'Control the setpoint.'
        assert Device.heater_output.access is Access.MEASUREMENT

    def test_a_domain_the_property_does_not_declare_may_be_declared(self):
        assert Device.setpoint.lo == 0

    def test_a_domain_declared_twice_raises(self):
        with pytest.raises(ValueError, match='already declares its values'):
            control(Device.controller.output_1.heater_range, values=['off', 'low'])
        with pytest.raises(ValueError, match='already declares its range'):
            control(Device.controller.output_1.manual_output, hi=50)

    def test_explicit_docs_win(self):
        assert control(Device.controller.output_1.setpoint, docs='Mine').docs == 'Mine'

    @pytest.mark.parametrize('keyword', ['get', 'set', 'pre_set', 'post_set'])
    def test_the_path_is_exclusive_with_get_set_and_hooks(self, keyword):
        with pytest.raises(ValueError, match=f'{keyword}='):
            control(Device.controller.output_1.setpoint, **{keyword: lambda *args: None})

    def test_the_path_is_exclusive_with_setting(self):
        with pytest.raises(ValueError, match='setting='):
            measurement(Device.controller.output_1.output, setting='x')

    def test_a_read_only_property_cannot_be_a_control(self):
        with pytest.raises(ValueError, match='cannot be written'):
            control(Device.controller.output_1.output)

    def test_a_write_only_property_is_a_control_read_from_the_last_value_written(self):
        class Channel:
            trigger = pm_setting('TRIG %s', 'Trigger.', validator=strict_discrete_set, values=['int', 'ext'])

            def __init__(self):
                self.replies, self.written = {}, []

        class Source:
            controller = instrument(Channel)
            trigger = control(controller.trigger)

        device = Source()
        device.controller = Channel()
        caps = Capabilities.from_device(Source)
        assert Source.trigger.values == ['int', 'ext']
        apply_write(device, caps, 'trigger', 'ext')
        assert device.controller.written == ['TRIG ext']
        assert caps.control('trigger').get(device) == 'ext'
        with pytest.raises(ValueError, match='write-only'):
            measurement(Source.controller.trigger)

    def test_a_writable_property_can_be_a_measurement(self):
        assert measurement(Device.controller.output_1.setpoint).get is not None

    def test_a_method_is_not_a_quantity_source(self):
        with pytest.raises(TypeError, match='get= or set='):
            control(Device.controller.get_trigger)

    def test_anything_else_is_not_a_quantity_source(self):
        with pytest.raises(TypeError, match='instrument'):
            control(lambda device: 0)
        with pytest.raises(TypeError, match='instrument'):
            control(Device.controller)

    def test_an_annotated_attribute_is_a_quantity_source(self):
        class Stage:
            controller = instrument(Driver)
            position = control(controller.axis.position, units='mm')
        device = Stage()
        device.controller = Driver()
        caps = Capabilities.from_device(Stage)
        apply_write(device, caps, 'position', 1.5)
        assert caps.control('position').get(device) == 1.5

    def test_methods_and_sub_object_attributes_through_get_and_set(self):
        device = opened()
        caps = Capabilities.from_device(Device)
        apply_write(device, caps, 'trigger', 'external')
        assert caps.control('trigger').get(device) == 'external'
        apply_write(device, caps, 'position', 2.5)
        assert caps.control('position').get(device) == 2.5

    def test_the_device_class_passes_its_checks(self):
        check_device_class(Device)

    def test_the_path_is_not_serialized(self):
        assert 'get' not in Device.setpoint.to_dict() and 'set' not in Device.setpoint.to_dict()


# ── Several paths in one measurement ───────────────────────────────────────


class Meter:
    """Four inputs, each a channel with the same properties, and two readings on one channel."""
    input_A = ChannelCreator(HeaterChannel, 'A')
    input_B = ChannelCreator(HeaterChannel, 'B')

    def __init__(self):
        self.input_A = HeaterChannel({'HTR?': '1.5', 'SETP?': '10'}, [])
        self.input_B = HeaterChannel({'HTR?': '2.5', 'SETP?': '20'}, [])


class MeterDevice(devices.Device):
    controller = instrument(Meter)
    outputs = measurement([controller.input_A.output, controller.input_B.output], units='%')
    # a comprehension in a class body sees the class's names in its first for clause only
    built = measurement([channel.output for channel in (controller.input_A, controller.input_B)], units='%')
    named = measurement({'sample': controller.input_A.output, 'shield': controller.input_B.output}, units='%')
    mixed = measurement((controller.input_A.output, controller.input_A.setpoint))

    def open(self, settings=None):
        self.controller = Meter()

    def close(self):
        pass


def opened_meter() -> MeterDevice:
    device = MeterDevice()
    device.open()
    return device


class TestGroups:

    def test_one_reading_with_one_curve_per_path(self):
        reading = Capabilities.from_device(MeterDevice).measurements[0].get(opened_meter())
        assert reading.name == 'outputs' and reading.units == '%'
        assert [array.tolist() for array in reading.data] == [[1.5], [2.5]]

    def test_labels_are_where_the_paths_differ(self):
        caps = {q.name: q for q in Capabilities.from_device(MeterDevice).measurements}
        device = opened_meter()
        assert caps['outputs'].get(device).labels == ['input_A', 'input_B']
        assert caps['built'].get(device).labels == ['input_A', 'input_B']
        assert caps['mixed'].get(device).labels == ['output', 'setpoint']

    def test_a_dict_names_the_curves(self):
        reading = Capabilities.from_device(MeterDevice).measurements[2].get(opened_meter())
        assert reading.labels == ['sample', 'shield']

    def test_a_group_is_read_on_its_own(self):
        assert MeterDevice.outputs.get is not None  # not through read()
        check_device_class(MeterDevice)

    def test_a_failing_path_fails_the_reading(self):
        device = opened_meter()
        device.controller.input_B.replies['HTR?'] = ''
        with pytest.raises(ValueError, match='input_B.output: the instrument answered'):
            Capabilities.from_device(MeterDevice).measurements[0].get(device)

    def test_a_group_is_a_measurement_only(self):
        with pytest.raises(TypeError, match='only a measurement'):
            control([MeterDevice.controller.input_A.setpoint, MeterDevice.controller.input_B.setpoint])

    @pytest.mark.parametrize('keyword', ['values', 'get', 'setting'])
    def test_a_group_takes_no_values_get_or_setting(self, keyword):
        with pytest.raises(ValueError, match=f'{keyword}='):
            measurement([MeterDevice.controller.input_A.output], **{keyword: ['a', 'b'] if keyword == 'values'
                                                                    else 'x'})

    def test_an_empty_or_odd_group_raises(self):
        with pytest.raises(ValueError, match='empty'):
            measurement([])
        with pytest.raises(TypeError, match='instrument'):
            measurement([MeterDevice.controller.input_A.output, 3])
        with pytest.raises(TypeError, match='method'):
            measurement([Device.controller.get_trigger])

    def test_the_same_path_twice_raises(self):
        with pytest.raises(ValueError, match='twice'):
            measurement([MeterDevice.controller.input_A.output, MeterDevice.controller.input_A.output])

    def test_a_group_is_not_serialized_beyond_its_fields(self):
        assert 'get' not in MeterDevice.outputs.to_dict()


# ── The real pymeasure, when installed: its internals are what this reads ───


class TestRealPymeasure:

    def test_a_pymeasure_driver_reads_as_the_fake_one(self):
        pytest.importorskip('pymeasure')
        from pymeasure.adapters import ProtocolAdapter
        from pymeasure.instruments import Channel as PymeasureChannel, Instrument
        from pymeasure.instruments.validators import strict_discrete_set as discrete, strict_range as range_

        class Heater(PymeasureChannel):
            setpoint = Instrument.control('SETP? {ch}', 'SETP {ch},%g', 'The setpoint.')
            heater_range = Instrument.control('RANGE?', 'RANGE %i', 'Range.', validator=discrete,
                                              values={'off': 0, 'on': 1}, map_values=True)
            output = Instrument.measurement('HTR?', 'Output.')
            mout = Instrument.control('MOUT?', 'MOUT %g', 'Manual.', validator=range_, values=(0, 100))

        class Real(Instrument):
            output_1 = Instrument.ChannelCreator(Heater, 1)

        class RealDevice:
            controller = instrument(Real)
            setpoint = control(controller.output_1.setpoint, units='K')
            heater_range = control(controller.output_1.heater_range)
            output = measurement(controller.output_1.output)
            mout = control(controller.output_1.mout)

        assert RealDevice.heater_range.values == ['off', 'on']
        assert (RealDevice.mout.lo, RealDevice.mout.hi) == (0, 100)
        assert RealDevice.setpoint.docs == 'The setpoint.'
        with pytest.raises(ValueError, match='cannot be written'):
            control(RealDevice.controller.output_1.output)

        device = RealDevice()
        device.controller = Real(ProtocolAdapter([('SETP 1,3', None), ('SETP? 1', '3'), ('SETP? 1', '')]),
                                 'fake', includeSCPI=False)
        caps = Capabilities.from_device(RealDevice)
        apply_write(device, caps, 'setpoint', 3)
        assert caps.control('setpoint').get(device) == 3
        with pytest.raises(ValueError, match='not a number'):
            caps.control('setpoint').get(device)

    def test_dynamic_properties_multi_channels_and_settings_of_the_real_pymeasure(self):
        pytest.importorskip('pymeasure')
        from pymeasure.instruments import Channel as PymeasureChannel, Instrument
        from pymeasure.instruments.validators import strict_discrete_set as discrete, strict_range as range_

        class Output(PymeasureChannel):
            voltage = Instrument.control('V{ch}?', 'V{ch} %g', 'Voltage.', validator=range_, values=(0, 10),
                                         dynamic=True)
            trigger = Instrument.setting('TRIG{ch} %s', 'Trigger.', validator=discrete, values=['INT', 'EXT'])

        class BigOutput(Output):
            voltage_values = (0, 60)

        class Supply(Instrument):
            channels = Instrument.MultiChannelCreator((Output, BigOutput), ('A', 'B'))

        controller = instrument(Supply, attr='controller')
        assert (control(controller.ch_A.voltage).hi, control(controller.ch_B.voltage).hi) == (10, 60)
        assert control(controller.ch_B.voltage).docs == 'Voltage.'
        assert control(controller.ch_A.trigger).values == ['INT', 'EXT']
