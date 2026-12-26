.. _device_plugins:

Device plugins
==============

.. warning::

   Device plugins are **experimental**: names and behaviour may still change. The ``DAQ_Move`` and ``DAQ_Viewer``
   plugins (see :ref:`instrument_plugin_doc`) stay supported, and both kinds work side by side in a Dashboard and in a scan.

A device plugin describes a whole instrument in **one class**: what can be set, what can be read, and how. PyMoDAQ builds
the user interface from it, runs it in its own thread, and offers each of its quantities to the scans and the other
extensions. Prefer it to a ``DAQ_Move`` or a ``DAQ_Viewer`` when the instrument both sets and measures, or has several
quantities behind one connection: a temperature controller, a source-meter, a multi-axis stage.

This page writes one for a made-up oven, **Acme**, that needs no hardware. Its code is tested: the files below are written
to a package and run by PyMoDAQ's test suite.

1. Keep the instrument behind a small driver
--------------------------------------------

The communication belongs to a driver class: the Python library of the manufacturer, a pymeasure instrument, or your own.
The plugin only translates between it and PyMoDAQ. Here is the one of the oven:

.. code-block:: python
   :caption: pymodaq_plugins_acme/hardware/acme_oven.py

   """Stands for the Python driver of an oven (here: made up, it needs no hardware)."""
   import time


   class AcmeOven:
       def __init__(self, port: str):
           if port == 'COM9':
               raise ConnectionError(f'no oven on {port}')
           self.setpoint = self._temperature = 293.0  # K
           self.speed = 20.0  # K/s
           self.heater = 'off'
           self._last = time.monotonic()

       def read_temperature(self) -> float:
           now = time.monotonic()
           step = self.speed * (now - self._last) if self.heater == 'on' else 0.0
           self._last = now
           self._temperature += max(-step, min(step, self.setpoint - self._temperature))
           return self._temperature

       def read_power(self) -> float:
           return 100.0 if abs(self.setpoint - self.read_temperature()) > 0.1 else 5.0

       def close(self):
           pass

2. Write the device
-------------------

.. code-block:: python
   :caption: pymodaq_plugins_acme/devices/oven.py

   from pymodaq.devices import Device, control, measurement

   from pymodaq_plugins_acme.hardware.acme_oven import AcmeOven


   class Oven(Device):
       """The Acme oven: a setpoint, the temperature reached and the heating power"""

       params = [
           {'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
           {'title': 'Speed:', 'name': 'speed', 'type': 'float', 'value': 20.0, 'limits': (1, 50), 'suffix': 'K/s'},
       ]

       heater = control(values=['off', 'on'], set='set_heater')
       setpoint = control(units='K', lo=280, hi=500, epsilon=0.5, readback='temperature', stop='hold')
       temperature = measurement(units='K')
       power = measurement(units='W')

       def __init__(self):
           self.oven = None

       def open(self, settings):
           self.oven = AcmeOven(settings['port'])
           self.oven.speed = settings['speed']

       def close(self):
           if self.oven is not None:  # open() may have failed before making it
               self.oven.close()
               self.oven = None

       def read(self, names):
           readers = {'temperature': self.oven.read_temperature, 'power': self.oven.read_power}
           return {name: readers[name]() for name in names}

       def write(self, name, value):  # only the setpoint gets here: the heater has its own set=
           self.oven.setpoint = value

       def set_heater(self, value):
           self.oven.heater = value

       def hold(self):
           """Stop: stay at the temperature reached"""
           self.oven.setpoint = self.oven.read_temperature()

       def commit_settings(self, param):
           if param.name() == 'speed':
               self.oven.speed = param.value()

What this says to PyMoDAQ:

* a ``control`` can be set and a ``measurement`` can only be read. The name of the attribute is the name of the quantity;
* the ``setpoint`` accepts 280 to 500 K: a value outside is refused before it reaches the plugin;
* its ``readback`` is the measurement telling where the oven really is. A move is finished once the temperature is within
  ``epsilon`` of the setpoint, and a scan waits for it;
* ``stop`` gives the setpoint a Stop button, calling ``hold()``;
* the ``heater`` takes one of two values. ``set='set_heater'`` names the method that writes it.

What the class defines
----------------------

===================================== =====================================================================================
``open(self, settings)``              Mandatory. Connect to the instrument.
``close(self)``                       Mandatory. Disconnect from it (``pass`` if there is nothing to close). It is also
                                      called when ``open()`` failed.
``read(self, names)``                 Mandatory if a measurement has no other way to be read. Return a dictionary with one
                                      reading per name: a number, an array, or a ``DataRaw`` with its own axes.
``write(self, name, value)``          Mandatory if a control has no other way to be written. It tells the instrument and
                                      returns, without waiting for the end of a move.
``commit_settings(self, param)``      Optional. A setting was changed by the user.
``params``                            Optional. The settings, as in the other plugins.
===================================== =====================================================================================

These names are reserved: no quantity can have one of them. Neither can it be named ``push_reading``.

All the methods run in the thread of the device, one at a time, so a slow instrument does not freeze the interface. To say
that something failed, **raise an exception**: its message is shown to the user. Do not catch it to print it.

A setting marked ``'connection': True`` says how to reach the instrument (a port, an address). It is saved with the
experiment and used when the device opens. The other settings can be changed at any time.

3. Declare it in the package
----------------------------

Start from the `plugin template <https://github.com/PyMoDAQ/pymodaq_plugins_template>`_ (see :ref:`new_plugin`), then list
the device in the ``pyproject.toml`` of the package, one line per device:

.. code-block:: toml

   [tool.pymodaq.devices]
   acme_oven = "pymodaq_plugins_acme.devices.oven:Oven"

Install the package from its folder, and again each time you change this table::

    pip install -e .

4. Check it, then try it
------------------------

From the folder of the package::

    check_plugin

It lists what PyMoDAQ would refuse in the declarations (see :ref:`check_plugin_command`): a missing method, a
misspelled name, a control that nothing writes. The device is refused for the same reasons when it is added.

Then open the device in a window of its own, without a Dashboard::

    device_window

Choose ``acme_oven`` in the list and press *Ini.*. Turn the heater on, write a setpoint, and follow the temperature with
*Grab* and *Show Graph*. To see how an error looks, close the device, set its port to ``COM9`` in its settings and open it
again.

In a Dashboard, *Add…* in the *Experiment* dock adds the device to the experiment. Its quantities can then be scanned and
recorded.

5. Test it without hardware
---------------------------

A device is a plain class, so it can be tested without a window. ``apply_write`` writes a control as PyMoDAQ does, and
``make_plugin_settings`` builds the settings given to ``open()``:

.. code-block:: python
   :caption: tests/test_oven.py

   import pytest

   from pymodaq.control_modules.devices.capabilities import apply_write
   from pymodaq.control_modules.devices.declaration_check import check_device_class
   from pymodaq.control_modules.devices.device_thread import make_plugin_settings
   from pymodaq.devices import Capabilities

   from pymodaq_plugins_acme.devices.oven import Oven

   CAPABILITIES = Capabilities.from_device(Oven)


   @pytest.fixture
   def oven():
       device = Oven()
       device.open(make_plugin_settings(Oven))
       yield device
       device.close()


   def test_the_declarations_are_sound():
       check_device_class(Oven)


   def test_every_measurement_is_read(oven):
       names = [quantity.name for quantity in CAPABILITIES.measurements]
       assert set(oven.read(names)) == {'temperature', 'power'}


   def test_the_controls_reach_the_instrument(oven):
       apply_write(oven, CAPABILITIES, 'heater', 'on')
       apply_write(oven, CAPABILITIES, 'setpoint', 300.0)
       assert (oven.oven.heater, oven.oven.setpoint) == ('on', 300.0)


   def test_a_failed_opening_can_be_closed():
       device = Oven()
       settings = make_plugin_settings(Oven)
       settings['port'] = 'COM9'
       with pytest.raises(ConnectionError):
           device.open(settings)
       device.close()

Ways to read and write a quantity
---------------------------------

``read()`` and ``write()`` are enough for any instrument. The other ways save code:

============================ ==============================================================================================
``get='method'``             The method reads this quantity alone, instead of ``read()``.
``set='method'``             The method writes this control, instead of ``write()``.
``get=STORED``               The control keeps its last value and nothing else happens: the plugin uses ``self.<name>``
                             itself, for instance in its next ``read()``. Without it, a control that nothing writes is
                             refused.
``setting='name'``           The quantity is an entry of ``params``, with its limits.
``push=True``                The plugin sends the readings of this measurement itself, with
                             ``self.push_reading(name, reading)``, from any thread: for an instrument that calls back.
``readback=True``            Makes the measurement ``<name>_readback``, answered by ``read()``, instead of naming one you
                             declared.
``shape=(None,)``            A spectrum of unknown length; ``(480, 640)`` for an image.
============================ ==============================================================================================

With a `pymeasure <https://pymeasure.readthedocs.io>`_ driver, a quantity can be given its property directly, with its
values or its range and its documentation:

.. code-block:: python

   from pymodaq.devices import Device, control, instrument, measurement
   from pymeasure.instruments.lakeshore import LakeShore331


   class TemperatureController(Device):
       controller = instrument(LakeShore331)  # the driver, made in open()

       setpoint = control(controller.output_1.setpoint, units='K', lo=0)
       heater = control(controller.output_1.range)
       temperature = measurement(controller.input_A.kelvin, units='K')

       def open(self, settings):
           self.controller = LakeShore331('GPIB::12')

       def close(self):
           self.controller.adapter.close()

The files ``device_window_*_example.py`` of the folder ``packages/pymodaq/examples`` of the PyMoDAQ repository show these
ways one by one, each in a window you can try.
