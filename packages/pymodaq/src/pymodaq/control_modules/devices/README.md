# Devices: declarations, the device thread, the Controller and the GUI

Plugin authors import from `pymodaq.devices` (`Device`, `control`, `measurement`...); the code lives here. What a
plugin must define is stated once, in the docstring of `Device` (section 2).

**Part 1 (sections 1 to 10):** `capabilities.py`, `subscription.py`, `device_thread.py`,
`device_registry.py`, `controller.py` and `data_device.py` - declaring a device's channels, and the
thread/controller plumbing that runs them - plus `discovery.py`, finding the devices of the
installed plugin packages (section 9), and `connection.py`, the connection settings (section 9).

**Part 2 (sections 11 to 20):** `gui/` - `device_window.py`, the pieces (`instrument_bar.py`,
`quantity_row.py`, `quantity_viewer.py`, `utils.py`) and `representations.py`: the GUI layer, a
`QMainWindow` built entirely from a device's declared `Capabilities`, talking to the device only
through `Controller` - never calling the plugin directly, never touching the device thread.

# Part 1: declarations, the device thread and Controller

## 1. Layers and the thread boundary

One device thread per physical device. Everything on the left runs on it; everything on the
right runs on the GUI (or script) thread. The two only ever talk through queued Qt signals - never
a direct call across the line.

```mermaid
flowchart LR
    subgraph HW["Device thread (one QThread per device)"]
        direction TB
        Plugin["Plugin instance<br/><i>open / close / read / write / commit_settings</i>"]
        HT["DeviceThread<br/><i>request_write, request_action,<br/>subscribe, update_settings</i><br/><i>stores plugin.&lt;channel&gt; on every<br/>successful write, always</i>"]
        Plugin <--> HT
    end

    subgraph GUI["GUI / script thread"]
        direction TB
        Reg["DeviceRegistry<br/><i>attach / detach, ref-counts devices,<br/>one Controller shared per device</i>"]
        Ctrl["Controller<br/><i>one property per quantity,<br/>poll / read / read_blocking / run_action,<br/>write &amp; read timeouts, settling,<br/>trigger ownership</i>"]
        HM["(DeviceWindow - see<br/>Part 2)"]
        Reg -. "builds &amp; returns" .-> Ctrl
        Ctrl -. "used by" .-> HM
    end

    HT == "write_done / write_failed<br/>action_done / action_failed<br/>read_failed / new_reading<br/>settings_changed" ==> Ctrl
    Ctrl == "write_requested / action_requested<br/>subscribe_requested / update_settings" ==> HT
```

| Layer | File | Owns | Created by |
|---|---|---|---|
| Declarations | `capabilities.py` | `Quantity`/`Capabilities`/`Action` - pure data, no Qt | class attributes (`measurement()`/`control()`) |
| Subscription | `subscription.py` | one consumer's request for one channel's readings | `Controller.poll`/`read`/`read_blocking` |
| Device thread | `device_thread.py` | the plugin instance, its settings tree, every poll timer | `DeviceRegistry._make_thread`, on first `attach` |
| Registry | `device_registry.py` | one `(thread, Controller)` entry per `DeviceKey`, reference-counted | `DeviceRegistry.get()` (process-wide), or a test's own instance |
| Controller | `controller.py` | the GUI/script-facing signal wiring and one property per quantity | `DeviceRegistry.attach`, on first attach |
| Connection settings | `connection.py` | the params marked `'connection': True` (port, address...): kept in the experiment, left out of the states - pure data, no Qt | the experiment entry, `Dashboard.load_devices`, the state manager |
| Data device | `data_device.py` | the Controller in PyMoDAQ data: writes of `DataActuator` (units, relative, a discrete control by index), done once settled; step reads as `DataWithAxes` | `DataDevice(controller, title)`, by whoever drives a device from outside its widgets (the extensions' `DeviceSource`, the shim's quantity modules) |

`Controller` is deliberately the *only* object anything outside this subpackage is allowed to talk
to. A script can use it exactly the way a GUI would (`Controller.read_blocking` exists for
precisely that: no window, no event loop of its own needed on the caller's side), and several
callers attaching to the same `DeviceKey` share the same `Controller` instance - so its cached
last values, its polling subscriptions and its write/read timeouts are shared state across all of
them, not duplicated per caller.

`DataDevice` is a layer over it, not a second way in: it holds no device state beyond where its own writes
settled, and passes every call, with its owner, to the `Controller`.

## 2. The plugin class, and its lifecycle

A plugin derives from `Device` (`device.py`, imported from `pymodaq.devices`), whose docstring is the one place
stating what it defines and when each method is called:

| | |
|---|---|
| `open(self, settings)`, `close(self)` | mandatory; `close()` is `pass` if there is nothing to close |
| `read(self, names)` | mandatory if a measurement has no `get=`, `setting=` or `push=True` |
| `write(self, name, value)` | mandatory if a control has no `set=`, `setting=` or `get=STORED` |
| `commit_settings(self, param)` | optional |
| `params` | the settings, empty by default |

Those names, and `push_reading`, are reserved: a quantity with one raises when the class is defined. The rest needs
the whole class, which a parent class may leave unfinished: `declaration_check.py` checks it when the device is
attached, and `check_plugin` runs the same checks. It lists every problem at once. A control whose value nothing
receives is one of them: it would show as written with nothing sent to the instrument. `get=STORED` says the plugin
uses the value itself, in its next `read()` for instance. Units pint does not know are only a warning.

A plugin deriving from its instrument's driver too puts the driver first (`class MyPlugin(MyDriver, Device)`).

1. `DeviceRegistry.attach(key, plugin_class, params_state)`. First attach for `key`:
   `check_device_class(plugin_class)` raises if the plugin is not sound (a quantity name clashing with an
   existing `Controller` attribute included), before anything else exists, so this can never fail later once
   the thread is running. `controller_class(plugin_class)` then builds a `Controller` subclass with one
   property per declared quantity.
   `DeviceThread` is created and moved to a new, started `QThread` - the **plugin itself is not
   created yet**. `Controller.__init__` wires every signal in the table below. A later `attach` for
   the same key just bumps a ref-count and returns the same `Controller`.
2. Something calls `QMetaObject.invokeMethod(thread, 'ini_hardware', Qt.QueuedConnection)` (how
   `DeviceWindow` does this). On the device thread: the plugin is constructed, `plugin.open(settings)`
   runs, and on success `hardware_status(True, ...)` is emitted. If `open()` raises, the plugin's
   `close()` is called as well, to release what was already opened, and `hardware_status(False, ...)`
   carries the error of `open()`. The quantities are the class's:
   the `Controller` owns them (see *One owner of the quantities* below).
   Whoever opens or closes it (a bar's **Ini.**, the Instruments panel, a script) calls the `Controller`'s
   `open_device()`/`close_device()`, the only path: `open_failed` says the last opening failed, and
   `about_to_close` is emitted while the device is still open, for every host sharing it to uncheck its grabs. A
   closing is for all of them: there is one connection. A device's key is its plugin class and its controller ID.
3. `detach(key)` drops the ref-count; at zero, `_teardown` closes the controller, calls
   `close_hardware` on the device's own thread (a blocking queued call unless already on that
   thread), then asks the `QThread` to quit and waits for it **unconditionally** - never abandoning
   a thread that might still be running. `DeviceRegistry.get()` also wires `close_all` to the
   application's `aboutToQuit`.

## 3. Signal wiring: `Controller` ↔ `DeviceThread`

Wired once, in `Controller.__init__`:

| Controller → thread (request) | thread → Controller (outcome) |
|---|---|
| `write_requested(name, value)` → `request_write` | `write_done(name, value)` → `written`; `write_failed(name, msg)` → `write_failed` |
| `action_requested(name, action_name, checked)` → `request_action` | `action_done(name, action_name, result)` → `action_done`; `action_failed(name, action_name, msg)` → `action_failed` |
| `subscribe_requested(sub)` → `subscribe` | a poll's reading arrives on `sub.data_ready` directly, not relayed through `Controller`'s own signals |
| `unsubscribe_requested(sub)` → `unsubscribe` | - |
| `settings_update_requested(path, data, change)` → `update_settings`: a dock edit (`'value'`, `'limits'`, `'options'`, `'childAdded'`), or a settings-tree button click (`'activated'`, a toggle's `{'checked': bool}` as *data*), which activates the thread-side button so the plugin's own `sigActivated` handlers run | what those handlers set comes back as `settings_changed` |
| `step_requested(token, names)` → `read_step` | `step_read_done(token, readings, errors, read_time)` → completes that step only (`step_done`) |
| - | `hardware_status(connected, info)` → `device_status`; `error(msg)` → `device_error`; `settings_changed(path, data, change)` → applied in place to `self.settings` |

Every one of these crosses the thread boundary as a queued Qt signal/slot call - never a direct
Python call into the plugin from the `Controller` side, and never a direct call into `Controller`
from the device thread's own code.

## 4. Reading and writing one channel, worked example

For

```python
trigger = control(values=['internal', 'external'], get=STORED)
```

what does `controller.trigger = 'external'` actually do, and what does `controller.trigger` read
back?

```mermaid
sequenceDiagram
    participant Caller as Controller user
    participant C as Controller
    participant T as DeviceThread
    participant P as Plugin

    Caller->>C: controller.trigger = external
    Note over C: write_requested.emit - starts the write timeout watchdog
    C->>T: request_write trigger, external
    Note over T,P: no pre_set or set= declared
    Note over T,P: plugin defines no write for it either
    T->>P: setattr plugin, trigger, external
    Note over T: storage always runs, on success, regardless of dispatch
    T->>C: write_done trigger, external
    C->>Caller: written trigger, external
    Note over C: stops the watchdog

    Caller->>C: value = controller.trigger
    C->>Caller: its last value only
    Note over C: returns Controller.last_value of trigger
    Note over C: no call into the plugin happens here

    Caller->>C: controller.poll trigger, 200
    C->>T: subscribe_requested
    Note over T: get is STORED, resolved at declaration time
    Note over T: to getattr of plugin, trigger
    T->>P: getattr plugin, trigger
    P->>T: external
    T->>C: data_ready external
    Note over C: last value of trigger set to external, new_reading emitted
```

So: **`<channel>` in the write-storage box above is literally the quantity's own name** - here
`plugin.trigger`, set by `DeviceThread.request_write` every time a write to `trigger` succeeds,
regardless of whether `set=`/a plain `write()` also ran. And **`get=STORED` is sugar
resolved in `Capabilities.__post_init__` to `lambda plugin: getattr(plugin, 'trigger')`** -
so a `poll`/`read`/periodic batch asks the plugin for `plugin.trigger` directly, which is exactly
the attribute the unconditional storage above just set. That's the whole trick behind "`trigger`
needs nothing else at all": the write side stores for free, the read side is told to answer from
the same place. The price: what it reads back is the last command sent, never a device reading.
That is right only for a control the device applies exactly and immediately; `STORED` is a named
marker (not `True`) so that a reader of the declaration sees no device access happens.

One nuance worth being explicit about, since it is easy to assume otherwise: **touching the
`Controller` property only ever returns the quantity's *last value*** (`Controller.last_value(name)`:
its last reading or its last confirmed write, whichever arrived last) - it never itself triggers a
live `plugin.trigger` call. Only an explicit `poll`/`read`/`read_step`/`read_blocking`, or a periodic
batch already running, ever calls through `get=`. A freshly-opened device that has never been
read/polled answers `None` until one of those runs once. `last_value(name)` is the same by name: it
works for every quantity, a settings entry made one included (it has no property), raises
`ValueError` for a name that is not a quantity of the device, and is open to anyone while another owner
drives the quantity, since it asks the device nothing.

**Every reading goes the same way.** A poll's, a one-shot read's (Read/Snap, the settle watch's) and a
step's reading becomes the quantity's last value, goes out as `new_reading(name, data, read_time)` and
reaches the quantity's listeners, in one place (`Controller._receive_reading`), whoever triggered it.
`new_reading` is the device-wide form of an `'all'` listener on every quantity, for what follows a whole
device (a row, the Instruments panel); `listen` is for one quantity, with a delivery policy. The one
exception is `read_blocking`: its answer arrives on the device thread, for its caller only.

## 5. Writing a value: every dispatch, side by side

A write's *mechanism* (how the value reaches the device, if anything device-specific happens at
all) is independent from storage (what ends up readable afterwards). Storage is unconditional,
mechanism picks **at most one** of:

| Dispatch | What `request_write` does | Plugin needs |
|---|---|---|
| nothing declared, plugin has no `write()` | nothing beyond storage - the "just an attribute" case | `get=STORED`, saying the plugin uses the value itself: refused otherwise |
| nothing declared, plugin defines `write(name, value)` | `plugin.write(channel, value)` | one `write()` handling every control name it's given |
| `set=callable` | `set(plugin, value)` instead of `write()` | the callable |
| `set='_method_name'` | sugar for `lambda plugin, value: plugin._method_name(value)` | that one-arg method |

Whichever applies (or none), `request_write` then **always** does `setattr(plugin, channel,
value)`. `pre_set=`/`post_set=` hook into that step specifically - they are **mutually exclusive**
with `set=`, not stackable with it:

| Hook | Runs | Can do |
|---|---|---|
| `pre_set=callable` or a method name string | before storage | reject the write (raise → `write_failed`, same as `set()`/`write()` raising; storage is then skipped) |
| `post_set=callable` or a method name string | after storage | a side effect that can rely on `plugin.<name>` already holding the new value |

All of this lives in `capabilities.apply_write(plugin, caps, name, value)`, which needs no thread and
no Qt; `request_write` just calls it on the device thread. To drive a plugin from a plain script or
test, call `apply_write` yourself. A bare `plugin.exposure = 50` only stores the value: it runs no
hooks and no `write()`. The plugin's `push_reading` is provided by whoever runs it: the hardware
thread, or `capabilities.store_pushed_readings(plugin)` in a script or test, which stores each pushed
reading as `plugin.<channel>`.

A string on any of `get=`/`set=`/`pre_set=`/`post_set=` is sugar for calling that plugin method by
name with the natural arguments (`post_set='_clamp_averaging'` instead of writing
`lambda plugin, value: plugin._clamp_averaging(value)`), resolved in
`Capabilities.__post_init__`, before anything else that reads `quantity.get`/`.set`/etc. sees it.
`Capabilities.from_device` resolves copies of the declarations: the `Quantity` objects on the class
(shared by every subclass) keep the strings and `readback=True` exactly as written.

`check_device_class(plugin_class)` (run by `DeviceRegistry.attach`, before the device thread starts)
raises a `ValueError` (section 2) if one of these names is not a method of the class, or if a polled
measurement (no `get=`, not `push=True`) needs a `read()` the plugin doesn't define. Without it, both
would only fail at the first read or write, on the device thread.

### What a control may be set to: its range and the user's bounds

`Controller.write` refuses a value before it reaches the device thread, raising `OutOfBounds` (a
`ValueError`), when the value is outside `Controller.limits(name)`:

- a continuous control: its declared `lo`/`hi` (or its backing setting's limits), narrowed by the
  user's bounds `set_bounds(name, (lo, hi))`, either end None for open; an array is checked element by
  element;
- a discrete control: its `values`, narrowed by `set_bounds(name, [allowed values])`.

Bounds only narrow: `limits` intersects them with the declared range, `bounds(name)` gives them back
as set, `set_bounds(name, None)` takes them away, and every change emits `quantity_updated(name)`.
Every writer goes through this check: the Dashboard row, a dock edit of a `setting=`-backed control,
the extensions (`DataDevice.write` turns the refusal into `on_failed`), a script. In both hosts (the
Dashboard and the standalone `DeviceWindow`), the row's settings (its gear) hold a **Bounds** group (Set bounds, Min, Max) for a continuous
control, **Allowed values** (a tick each) for a discrete one; the Dashboard saves them in the experiment with
the row's other settings, as the `bounds` quantity setting. The row's spinbox, slider and selector
show the limits: a forbidden value of a selector is greyed out.

### `setting=`: a quantity backed by an entry of the plugin's own settings

`measurement(setting='x')` / `control(setting='x')` keep the value in the `params` entry named `x`
(found by leaf name, inside groups too) instead of a plugin attribute, so the toolbar and the
Settings dock show one value:

| | |
|---|---|
| Domain | derived from the entry, never declared: `'list'` → `values` (a dict's keys), `'bool'` → `[False, True]`, `'float'`/`'int'`/`'slide'` → `lo`/`hi` from `limits` or `min`/`max`; any other type raises |
| Excludes | `get=`/`set=`/`pre_set=`/`post_set=`/`values=`/`lo=`/`hi=`: the entry answers both directions |
| Read | the entry's `Parameter` value, in the device thread's settings tree |
| Write | `apply_write(plugin, caps, name, value, settings)`: checked against the entry's own limits as they are now (pyqtgraph's `setValue` only coerces the type), set with the tree's signals blocked, then `commit_settings(param)`; the confirmed value is the `Parameter`'s own afterwards |
| Dock edit | of a control: rerouted through `write_requested`, the same pending/timeout/`written` path as a toolbar edit. Of a measurement: fanned out like a pushed reading |
| Plugin changes it | forwarded to the dock as any settings change; a measurement's entry also fans out as a pushed reading (`setting=` implies `push=True`) |
| Plugin changes its range or unit | a new `limits`, `min`/`max` or `suffix` on the entry (`setLimits` in `open()`, `param_from_q(..., update_units=True)`): the `Controller` replaces the quantity with one following it and emits `quantity_updated(name)`; the rows, the quantity modules and the data device ask the `Controller` for it, so they see the new one. The device thread checks a write against the entry itself, so it has nothing to follow. The units follow only a change of the suffix: units declared with the quantity are kept otherwise |
| Readback | `readback=True` or `readback='name'`, when no measurement of that name is declared but a usable settings entry is, creates a `setting=`-backed readback (the PID setpoint/temperature pair in the catalog example) |

### One owner of the quantities

The `Controller` holds the device's one live set of quantities: declared, made of settings entries, and following
their settings. `controller.quantity(name)`, `controller.quantities` and `controller.capabilities` (read-only) give
them as they are now. Nobody else keeps a `Quantity`: the rows, the viewers, the quantity gear, the quantity
modules, `DeviceWindow` and the Dashboard host keep the name and ask again. A quantity that changes is replaced,
never edited in place (`quantity_updated(name)`); the set changes when a settings entry is made a quantity or no
longer (`quantities_changed`). The device thread keeps a fixed table of what it dispatches (`get`/`set`, hooks,
actions, the backing setting's name), never edited.

### A settings entry made a quantity at run time, by the user

The same, without the plugin declaring it: `Controller.add_setting_quantity('x', 'control')` (or
`'measurement'`) makes the entry `x` a quantity of the device, built by `quantity_from_setting`
(named after the entry, its label the entry's title, its units its suffix, its domain derived as
above). Only entries with a domain can be one; a name found twice in the tree, or already a
quantity's or backing one, is refused. Entries the plugin adds in `open()` can be used once open
(the live tree is searched, not only the class `params`). The quantity has no property: it is
driven by name (`write`, `read`, `poll`, `read_step`, `listen`). `remove_setting_quantity('x')`
undoes it (refused while someone drives it); a declared quantity can't be removed.
`quantities_changed(added, removed)` announces each change, so a host or an extension updates
only those quantities; the device thread gets the new set through `extras_requested` →
`set_extra_quantities`, as plain dicts.

In the Dashboard, the user does it by right-clicking an entry of the device's settings tree (**Use
as a control** / **Use as a measurement** / **Stop using as a quantity**); the choice is saved in the
experiment's device entry (`setting_quantities`). The extensions follow: the device's
`DeviceSource` listens to an added quantity and forgets a removed one's channel, the Dashboard adds
or removes its quantity module, and an open extension takes the new lists from the modules
manager's `modules_added_signal` / `modules_removed_signal` (its selection kept for the others).

### Wrapping an existing instrument object (pymeasure or otherwise): compose, don't inherit

A question worth answering explicitly, since the "written in the pymeasure style" wording at the
top of `capabilities.py` invites it: if a plugin's actual hardware access goes through a
[pymeasure](https://pymeasure.readthedocs.io/) `Instrument` (or any other SDK object with its own
get/set-by-attribute convention), does declaring the same name with `control()`/`measurement()`
make `plugin.trigger = value` run *that* object's own property logic? **No** - and not just as a
missing feature, but structurally, for a reason worth understanding before reaching for it:

`Quantity` is itself a full data descriptor -
`__get__`/`__set__` (`capabilities.py`) - and `__set__` does nothing but
`instance.__dict__[self.name] = value`: plain storage, no device access at all. Writing
`trigger = control(...)` in a plugin's class body makes `plugin.trigger` resolve to *this*
descriptor from then on, for every instance of that class. If the plugin also happens to inherit
from a pymeasure `Instrument` subclass that already defines `trigger` as pymeasure's own
command-sending property, the plugin's own declaration **replaces** that name in the MRO - it
doesn't layer PyMoDAQ's metadata on top of pymeasure's descriptor, it shadows it outright, the same
rule `Capabilities.from_device` relies on deliberately for a subclass overriding its *own* parent's
quantities. Pymeasure's real `trigger` logic for that attribute name
simply stops being reachable on that class. Separately, and independently of any name collision:
with no `set=`/`write()` declared, `request_write` only ever reaches the unconditional storage step
above - "store it as a plain attribute," never "do whatever some other descriptor would have done
for this name."

The collision is always about **the same attribute name meaning two different things** - it isn't
specific to inheritance, and it isn't specific to pymeasure's own convention either. Which fix
applies depends on whether the wrapped driver's own API already uses distinctly-named methods, or
reuses the quantity's own name the way pymeasure's property-based `control()`/`measurement()` do.

**Different names (a driver with plain `get_x()`/`set_x()` methods): inherit, and reference the
method directly - no bridge code at all.** `get=`/`set=` already accept any
`Callable[[Any], Any]`, called as `getter(plugin)`/`setter(plugin, value)` - so a plain,
undecorated function reference works as-is, with no lambda, no string, the moment the plugin
actually *is* the driver through inheritance:

```python
class MyInstr:
    """The real driver - no PyMoDAQ import anywhere in this class."""
    def get_trigger(self):
        return self.ask('TRIG:SOUR?')

    def set_trigger(self, value):
        self.write(f'TRIG:SOUR {value}')

class MySpectrometer(MyInstr, Device):
    trigger = control(values=['internal', 'external'],
                       get=MyInstr.get_trigger, set=MyInstr.set_trigger)
```

`getter(plugin)` is literally `MyInstr.get_trigger(plugin)`, and since `plugin` *is* a `MyInstr`
through inheritance, every `self.ask(...)`/`self.write(...)` inside it resolves normally. This
works for a genuine pymeasure property too, as long as the PyMoDAQ-facing name is different from
pymeasure's own - reach into the property object's `fget`/`fset` instead of a method:
`get=SomePymeasureInstrument.trigger.fget` for a PyMoDAQ quantity named e.g. `trigger_source`
(accessing a `property` through the *class*, not an instance, returns the property object itself,
standard Python - no PyMoDAQ-specific magic involved).

**Same name, or composed rather than inherited (one plugin holding several instrument instances,
or simply not wanting to tie the plugin's own lifecycle to the driver's): compose, name the driver
once with `instrument()` (`instrument_paths.py`), and reach its attributes as attribute access:**

```python
from pymodaq.devices import Device, control, instrument, measurement

class LakeShore340(Device):
    controller = instrument(LakeShore340Driver)   # self.controller, assigned in open()

    def open(self, settings):
        self.controller = LakeShore340Driver(settings['com_port'])

    setpoint = control(controller.output_1.setpoint, units='K', lo=0)   # a pymeasure property
    heater_range = control(controller.output_1.heater_range)            # values from the driver
    heater_output = measurement(controller.output_1.output, units='%')
    trigger = control(get=controller.get_trigger, set=controller.set_trigger)   # two methods
```

`controller.output_1.setpoint` is an `InstrumentPath`, not a value. It is walked on the classes when
the class body runs - into a pymeasure `ChannelCreator`'s channel class, a `MultiChannelCreator`'s
channel by its name (`ch_A`), or the class an annotation names (`axis: Axis`, for an attribute the
driver creates in its own `__init__`; a string annotation is resolved from the driver's module, and one
that cannot be is still read and written, but not walked into) - so a name the class does not have
raises `AttributeError` at import, not at the first read. Called by the device
thread, after `open()`, it reads `self.controller.output_1.setpoint`, or writes it, or calls a method
with the value, the way `get=`/`set=` call any callable: `path(plugin)`, `path(plugin, value)`.

Given as the **first argument** of `control()`/`measurement()`, a property (or an annotated attribute)
answers the reads, and a control's writes too: `get=`/`set=` (and `pre_set=`/`post_set=`, `setting=`)
cannot be given with it. A pymeasure property also gives what it already declares
(`InstrumentPath.declared`): `values` from a `map_values` dict or list or a discrete-set validator
(`joined_validators` of discrete sets included), `lo`/`hi` from a range validator (`strict_discrete_range`
too, without its step), `docs` from its docstring, and whether it can be read or written at all: a
pymeasure `measurement` cannot be a `control`, and a write-only `setting` is a control read as with
`get=STORED`, the last value written. A `dynamic=True` property uses what its class sets
(`voltage_values = (0, 60)` in a model's subclass), not what an instance sets at run time. Like `setting=`, a domain is declared once: `values=`/`lo=`/`hi=`
raise when the property declares them, and are declared as usual when it does not (`lo=0` on
`setpoint` above). A reply pymeasure could not cast to the property's number (it keeps it as a string,
e.g. an empty reply) raises instead of reaching the GUI as a string. All of it ends up in the fields a
`Quantity` already has; nothing new is stored or serialized.

The pymeasure part reads the default arguments pymeasure (0.16) gives the getter and setter of its
properties, not a public API: a property without them (a plain Python one, or a pymeasure version that
changed them) gives no values, range or docs, and those are declared on the quantity.
`tests/control_modules/devices/test_instrument_paths.py` checks it against the real pymeasure when
installed. Run over all of pymeasure 0.16 (200 instrument classes, 2026-12-23), every property builds a
quantity; of the 3382 writable ones with a validator, 2659 give their values or range. The others are a
discrete set joined with a range (`MIN`/`MAX` or a number), values an instance sets at run time, or a
validator of the driver's own. A `MultiChannelCreator`'s channels are reached by the name pymeasure
gives them on the instance, prefix and id (`controller.ch_A`).

**Several paths in one measurement.** Readings that belong together (a temperature controller's
inputs, a meter's channels) are one quantity when `measurement()` is given an iterable of paths, or a
dict naming them:

```python
temperatures = measurement([controller.input_A.kelvin, controller.input_B.kelvin], units='K')
temperatures = measurement({'sample': controller.input_A.kelvin, 'shield': controller.input_B.kelvin},
                           units='K')
temperatures = measurement([channel.kelvin for channel in (controller.input_A, controller.input_B)],
                           units='K')
```

A read reads each path in turn and returns one `DataRaw`, one array per path (one plot, one curve
each, as for any `get=` returning a `DataRaw`, section 6). Curves are labelled by the dict's keys, or
by the segments where the paths differ (`input_A`, `input_B`; `voltage`, `current` for two properties of
one channel). A group shares `units`, has no `values`, cannot be a `control()` (a write would have no
single target), and is read on its own (`get=`), not through `read()`. In a comprehension, the class
body's names are only seen in the first `for` clause - Python's own scoping rule for class bodies - so
iterate over paths (third form), not over names looked up on `controller`. Readings that share one
query, or that settings choose (the LakeShore 340's unit and ticked inputs), still belong in `read()`.

`instrument(cls)` is typed as returning a *cls* instance, so an IDE completes `controller.output_1.` in
the class body and `self.controller.` in the methods; reading `self.controller` before `open()`
assigned it raises an `AttributeError` saying so. Its attribute name comes from the class body
(`controller = ...`), so `instrument(cls, attr=...)` is only needed for a path not assigned there.

`plugin.controller` (the driver's own state) and `plugin.setpoint` (PyMoDAQ's unconditional storage,
section 5 above) are two different attributes on two different objects, so there's nothing left to
collide.

A `proxy='_instr'` kwarg on `control()`/`measurement()` itself - generalizing `get=STORED` from
"answer from `plugin.<name>`" to "answer from `getattr(plugin, proxy).<name>`," so a quantity could
skip naming `get=`/`set=` at all - was considered and rejected: it only pays for itself
when the driver's own attribute name matches the PyMoDAQ quantity name exactly, it would need a
real decision about whether a proxied write still also does the unconditional storage step (two
copies of the value that could drift) and how it interacts with `pre_set=`/`post_set=`'s
exclusivity with `set=`, and a new `Quantity` field to maintain. The path form above names the driver's
attribute explicitly, keeps the storage step as it is, reaches the properties of a sub-object such as a
pymeasure channel, and resolves into `get`/`set` and the domain fields.

## 6. Reading one channel

| Form of `get=` | Resolves to | Effect on periodic batching |
|---|---|---|
| nothing (default) | the channel is answered through `plugin.read(names)`, shared with every other channel at the same poll period | included in the shared batch |
| `get=STORED` (controls only) | `lambda plugin: getattr(plugin, name)`: the last value written | **opts the channel out of batching** - read individually |
| `get='_method_name'` | `lambda plugin: plugin._method_name()` | opts out, same as above |
| `get=callable` | used as-is | opts out, same as above |

**What `read(names)` answers.** A dict `{name: reading}`, one entry per name asked, or anything with
`get_data_from_name(name)` (a `DataToExport`): the device thread takes each name's reading out of it
(`device_thread.reading_of`). A name the answer holds no reading for fails that quantity's read alone
(`read() gave no reading for 'name'`, through `read_failed`); the others are read as usual.

A single-channel request (Read/Snap, a one-shot subscription, `read_blocking`) always uses a
channel's own `get` if it has one. A *periodic* read (`DeviceThread._read_period`) batches every
channel sharing a poll period into one `plugin.read(names=[...])` call, but only for
the channels *without* their own `get` - declaring `get=` on one channel is therefore also a
decision to stop sharing hardware transactions with the others at that period, not only a question
of where the value comes from. A `setting=` channel never goes through `plugin.read`: a periodic
read answers it from its `Parameter`, exactly as a single-channel request does.

`readback=True` on a `control()` auto-creates `<name>_readback`, a measurement that answers "what is
the device actually doing," answered through the plugin's own `read()` (or declare the measurement
yourself to answer it differently). `readback='name'` links a measurement that must be declared on
the class; an undeclared name raises, so a typo can't silently become a measurement nothing answers. It never reuses the control's own `get`: with `get=STORED` that
would make the readback the setpoint itself, and settling within `epsilon` would always pass. A
control with no settling lag needs no readback at all.

## 7. Actions and timeouts

- **Actions** (`run_action(channel, action_name, checked)`): any number of named callbacks per
  channel, not only `stop=`. `action_done(channel, action_name, result)` /
  `action_failed(channel, action_name, msg)` mirror the write done/failed shape. `interrupts=True`
  on an `Action` (what `stop=` sets automatically) resolves whatever write timeout and settle watch
  are pending on that control; neither `settled` nor `write_failed` follows, `action_done` is the
  answer.
- **Settling: when a write is done.** `Controller.settled(name, value)` is the one "done" signal,
  for a GUI, a script or a scan alike. A control with a readback and a non-zero `epsilon` settles
  once its readback is within `epsilon` of the *confirmed* value carried by `written` (not the
  requested one: a `setting=` entry may change it, and a plugin changing its own `setting=`-backed
  setpoint emits `written` with no request at all); `value` is then the readback's reading.
  `Controller` re-reads the readback every `SETTLE_POLL_MS` (one read at a time: a slower readback is
  asked again once it answered) and gives up after `SETTLE_TIMEOUT_S`
  (both in the `[device_window]` config section), or the control's own `settle_timeout=`, with
  `write_failed(name, 'did not settle within ... s')`. Any other control settles right after `written`, with the confirmed value. A newer
  write request, an interrupting action or a disconnect ends the watch without emitting anything.
- **Timeouts: per quantity, config by default.** A write with no answer fails after
  `WRITE_TIMEOUT_S`, a read after `READ_TIMEOUT_S` (`write_failed`/`read_failed(name, 'no response
  within ... s')`), both from the `[device_window]` config section. A quantity declared with its
  own `timeout=` (seconds) uses it instead, for its reads and writes: a multi-second camera
  exposure next to a fast stage on the same device no longer shares one window. A `read_step`
  waits for the longest timeout among its quantities. `set_timeout(name, seconds)` overrides all of
  them for one quantity (reads, writes and settling), `None` goes back; `timeout(name)` is the one
  in force, `default_timeout(name)` the one without override (a control's settle timeout, a
  measurement's read timeout). The Dashboard's row gear has it as **Timeout (s)**, saved in the
  experiment like Wait time, as the legacy actuators' Timeout (s).
- **Ownership: one trigger owner per quantity.** `claim(names, owner)` makes *owner* (any name: an
  extension's, `'user'` for a takeover from a panel) the only one allowed to trigger those
  quantities until `release(names, owner)`; it returns an `Ownership` handle whose `release()` (or
  use as a context manager) frees them, even when the run raises. While a quantity is claimed,
  `write`, `read`, `read_blocking`, `poll`, `stop_poll` and `run_action` from anyone else - including
  the plain `controller.<name> = value`, a dock edit of a `setting=` control, and every call without
  `owner=` - raise `OwnershipError` naming the owner (a refused dock edit emits `write_failed` and
  puts the entry back to the confirmed value instead). An `interrupts=True` action (`stop=`) is
  always allowed. A claim is all or nothing: if another owner holds one of the names, it raises and
  claims none, unless `force=True`, which takes them over and emits `ownership_lost(names, previous
  owner, new owner)`; the previous owner's later `release` leaves the new owner's claim alone.
  `owner_changed(name, owner or None)` reports every change, `owner_of(name)` the current owner.
- **One acquisition per quantity.** A `poll(name, period_ms, owner=...)` is the quantity's
  acquisition, recorded with who started it (`None` for no owner; callers without an owner share
  one poll, as two windows on one device do). Nobody else polls it or stops it, and a `claim` of it
  by anyone else is refused while it runs - `force=True` stops it. `release` stops the releasing
  owner's own polls of the released names, so nothing keeps acquiring once a run has ended, and a
  takeover stops the previous owner's. Each of these ends emits `poll_stopped(name)`; a disconnect,
  which a window recovers from by restarting its grabs, does not.
- **Listeners are passive.** `listen(name, callback, policy)` returns a `Listener` receiving every
  reading of *name* that reaches the `Controller` - polls, one-shot reads (the settle watch's
  included), step reads - as `callback(data, read_time)`, whoever triggered it, exactly what
  `new_reading` carries (section 4); listening triggers nothing and works while another owner drives
  the quantity. `policy='all'` calls back on every reading; `'latest'` delivers from the event loop,
  only the last of a burst. `read_blocking` answers on the caller's own thread and is not relayed. **Stream mode** is an owner's `poll(..., policy='all')`
  plus an `'all'` listener: every reading, each with the wall-clock time the plugin's read returned
  (taken on the device thread), nothing waiting on any other quantity.
- **Step mode: `read_step(names, on_done, owner)`.** Reads several quantities of the device once,
  in one request to the device thread, where the channels without their own `get=`/`setting=`
  share one plugin `read` call (`DeviceThread._read_channels`, the periodic read's own helper).
  Returns a token; the step completes exactly once, with `step_done(token, readings, missing)` and
  `on_done(readings, missing)`, on the answer, on `READ_TIMEOUT_S` (everything missing), or when the
  device closes or disconnects. Each missing name is also reported by `read_failed`. An answer
  whose token is no longer pending is dropped, so the reply to a step that timed out can never
  complete a later one. Ownership applies as to `read`. Synchronizing steps across several devices
  is the caller's job (one token per device).
- **Timeouts, both directions:** every write and every single read has its own timer, owned by
  `Controller` (`WRITE_TIMEOUT_S`/`READ_TIMEOUT_S`, `pymodaq_utils.config`'s `[device_window]`
  section - not hardcoded). A write that never gets `write_done`/`write_failed` within the window
  emits `write_failed` itself; a read that never resolves emits the per-channel
  `read_failed(channel, message)`.
- **Settings sync** is two separate, deliberately asymmetric paths so neither loops back into the
  other: a GUI/script edit goes through `update_settings`, applied under a `QSignalBlocker` before
  `commit_settings` runs; the plugin changing its own settings (inside `commit_settings` itself, or
  anywhere else) fires the tree's real `sigTreeStateChanged`, forwarded as `settings_changed` and
  applied to `Controller.settings` with a re-entrancy flag (`_syncing_from_device`) set around the
  call, so that application doesn't get mistaken for a fresh edit and sent back out again.
  Forwards `'value'`, `'limits'`, `'options'` and `'childAdded'`, mirroring the legacy
  `send_param_status`/`ThreadStatus.UPDATE_SETTINGS` pair (`control_modules/plugin_base.py`/
  `utils.py`): the first three cross as plain data, `'childAdded'`'s own data
  (`(child, pos)`, *child* a live `Parameter` of the device thread's own tree) is serialized
  first (`child.saveState()`) and rebuilt fresh on the GUI side (`param.insertChild(pos, state)`),
  never reusing the original object across the thread boundary.

## 8. Starting a device thread: `gc.collect()` first

A rare, reproducible native segfault (Linux/PySide6; not reproduced on Windows) when one device's
`QThread.start()` happened to coincide with Python's cyclic GC collecting a `QTimer`/
`DeviceThread` left over from an earlier, already-closed, unrelated device - exactly the race
`QObject`'s own cross-thread-deletion warnings describe. Found by instrumenting `gc.callbacks`
alongside a thread-count sampler, not by guessing. Avoided with one `gc.collect()` call in
`DeviceRegistry._make_thread`, right before each new `QThread` starts, so a new thread's startup
can never race a GC pass collecting a leftover from an old one. Verified with a dedicated stress
test (10 runs per previously-crashing configuration, 0/10 after the fix, where the same
configurations had been crashing 60-100% of the time before it).

Two related, smaller issues were fixed alongside it: a `lambda`-based timer reconnection that
created an unnecessary `self → _timers → timer → (connection) → lambda → self` reference cycle
(now broken by disconnecting before `deleteLater()`), and a teardown path that could give up
waiting on a slow-to-stop thread instead of always waiting unconditionally.

## 9. Making a device findable: `[tool.pymodaq.devices]`

A plugin package lists its device classes in its `pyproject.toml`, one entry per class: the name
PyMoDAQ lists it under, and `module.path:ClassName`.

```toml
[tool.pymodaq.devices]
fake_stage = "pymodaq_plugins_mock.devices.stage:FakeStage"
```

- **Install.** The metadata hook of plugin packages (`pymodaq_utils/resources/hatch_build_plugins.py`)
  writes the table as entry points of the `pymodaq.devices` group. An entry that is not
  `module.path:ClassName`, a class outside the package, or a name that does not start with a letter
  or `_` and hold only letters, digits, `_` and `-` (no `/`: a quantity's key is `device/quantity`)
  stops the build. Entry points are only written at install: after editing the table of an editable
  install, run `pip install -e .` again (`check_plugin` reports the difference, PMQ113). The format
  is defined once, in `pymodaq_utils/plugin_tools/devices.py`.
- **Discovery** (`discovery.py`). `get_device_names()`/`get_device_entries()` read the package
  metadata and import nothing (computed once, cached). `load_device_class(name)` imports the one
  class, after registering the plugin configurations as `get_instrument_plugins()` does. A malformed
  entry point is skipped with a warning; a name declared by two packages keeps the first one found,
  with a warning.
- **Connection settings** (`connection.py`). A param marked `'connection': True` in a device's
  `params` (a port, an address, a serial number: what reaches the hardware) is kept in the experiment,
  which says which hardware is where; the other settings, the tuning, are the states'. An experiment
  entry holds these only (an older one holding all is read for these only), a state leaves them out
  (an older one setting one skips it, with a warning). The Dashboard writes a change of one back in the
  loaded experiment; devices sharing a controller share them, the first loaded wins if their entries
  disagree. A device opens with its settings as they are in the GUI (`Controller.open_device`), so one
  changed while it is closed is used. In the Dashboard they are edited in the device's Details, in the
  Instruments panel (read-only while it is open), and its settings tree hides them
  (`InstrumentBar.hide_connection_settings`); a standalone `DeviceWindow` shows them all.
- **Checks.** `check_plugin` imports every device class and runs what `DeviceRegistry.attach`
  would refuse (`declaration_problems`), plus at least one `control()` or `measurement()`; unknown units are a
  finding (PMQ340). `PluginPackageChecks.test_device`
  does the same, one test per installed device. A device module failing on a missing third-party
  module is a warning, as for instrument plugins.

## 10. Known gaps

- A quantity whose shape or values are known only once the hardware is open has no path yet: the place for one is
  the `Controller` replacing the quantity and emitting `quantity_updated(name)`, as for a setting's new range.
- Nothing here has run against real hardware yet; `pymodaq_plugins_mock`-backed plugins only.
- The page for plugin authors is `docs/src/developer_folder/device_plugins.rst` (its code is run by
  `tests/utils/device_plugin_doc_test.py`). This file is for who changes the devices package.

# Part 2: the GUI (`gui/`)

**The window is assembled from pieces** (`gui/`), each driven by the `Controller`
only, so that another host - the Dashboard - can place the same pieces its own way:

- `QuantityRow`: one row - a measurement, or a control with its readback and the controls merged
  into it - as a `QToolBar` with its own actions (`ActionManager`), status LED and
  pending/failed/reading/grabbing state. It reacts to the `Controller`'s signals for its own
  channels only and has its own action names, so rows of several devices declaring the same
  quantity name can share a host. Every row has the same columns in the same order, blank where it has nothing
  to show (`alignment`, `BlankCell`, `line_up`), then its `extras` (see section 11). What is the host's to decide goes out as signals: `message` (a
  status-line text) and `show_graph_toggled(channel, shown)` (the host places the view).
- `QuantityViewer`: a `Viewer0D`/`1D`/`2D` subscribed to one quantity (see Views below).
- `InstrumentBar`: the device's name, **Ini.**, **Settings**, **Snap all** and **Grab all** (one button) and status
  line as a toolbar, plus its settings tree. **Ini.** opens/closes the device through its `Controller`;
  `settings_toggled` leaves showing the tree to the host; `show_message` is how rows write to the status line. **Snap
  all** and **Grab all** stay hidden until the host gives the rows they act on (`set_collective_rows`); they trigger
  each row's own Snap/Read and Grab, as a compact dock's do. Grab all is checked while one of the rows given to
  `follow_row` grabs.
- `device_rows.py`, what both hosts (`DeviceWindow`, the Dashboard's `DeviceHost`) share: `AlignedRows` (rows shown
  together, a column none of them fills dropped), `DeviceRows` (a device's rows under its `InstrumentBar`, whose Snap
  all / Grab all act on them, lined up and fitting its width) and `QuantitySettings` (a row's own settings, its gear:
  bounds, epsilon, timeout, wait time while grabbed). The gear shows the controller's values and sends each edit once,
  cleaned, as `edited(entry, value)` (a default typed back is None, Min above Max is not sent); it applies nothing
  itself. `quantity_settings.apply_quantity_settings(controller, name, values)` puts timeout, epsilon and bounds on
  the controller, with no widget: the standalone window calls it on each edit, the Dashboard saves the edit in its
  model first and applies what the model holds (also at load, before any gear is shown). Wait time is one reader's
  poll period, not the controller's: each host gives it to its row. Leaving a host resets nothing: the controller is
  shared, and whoever attaches it next applies their own.

`DeviceWindow` lays a device out as the Dashboard shows it in its own dock: a `DockArea` holding the device's dock (a
`DeviceRows`: its `InstrumentBar` over one `QuantityRow` per row), one `QuantityViewer` per view dock, and a
Settings dock. Its `get_action`, `has_action`, `get_toolbar`/`has_toolbar` also look in its pieces.

The device is chosen in the window, as a DAQ_Move's or DAQ_Viewer's plugin: a selector before **Ini.** lists the
installed devices (`get_device_entries`, nothing imported until one is chosen), enabled while the device is closed.
Choosing another (`choose_device`, `set_device`) lets go of the device shown (views and settings closed, detached
from the registry) and builds the new one in the same docks; one that cannot be imported leaves the window as it
is, with the reason in the status line. A class given to the constructor and not installed is listed under its
class name. `device_window` (the console script, `device_window.main`) opens the window with no device. The
Dashboard's device docks have no selector: devices are chosen in the experiment.

## 11. Layout

```
+------------------------------------------------------------+------------+----------+
| device dock                                                | view docks | Settings |
| [device v] [Ini.] [Settings] [Grab all v]           status | (one per   | (shown   |
| ~ SPECTRUM    o [tune] [Grab v] display   [Show Graph]     |  Show      |  on      |
| ~ TEMPERATURE o [tune] [Grab v] display   [Show Graph]     |  Graph)    |  demand) |
| ~ EXPOSURE    o [tune]           [spinbox]                 |            |          |
| ~ TRIGGER     o [tune]           [selector]                |            |          |
+------------------------------------------------------------+------------+----------+
```

All docks of a `pymodaq_gui` `DockArea`: moved, stacked and resized as in the Dashboard.

- **Instrument bar** (heads the device dock): the device's name, **Ini.** (checkable - cable icon, red when
  closed, green when open; uncheck to close), **Settings** (shows/hides the plugin settings), **Snap all** (each
  row read once) and **Grab all** (each row grabbed) as one button, which stops them all as soon as one is grabbing, and
  the status text, right-aligned.
- **Rows** (under it): one `QuantityRow` toolbar per row - the icon of its kind, name, status LED, its own settings
  (the `tune` icon, not the device's gear: a control's bounds, wait time while grabbed, timeout, and for a control
  with a readback its epsilon, in the control's units), Stop (any `interrupts=True` action), **Read**/**Snap** and
  **Grab** as one button (a click repeats the last one picked in its dropdown, and stops a running grab), a display
  (for a measurement or a control's own readback: a single value; an array or a reading of several channels shows
  nothing, as a DAQ_Viewer's toolbar, its shape in the tooltip), a value widget (spinbox/selector/toggle, picked by
  `representations.py` from the quantity's access/domain), and **Show Graph** if it has one. What is needed most while
  running comes first, before anything whose width varies: Stop and Grab are at the same place on every row. Then come
  its extras, the other declared actions and the merged controls: each has a button on the row while it is pinned, and
  an entry in the `⋯` menu, where the user pins and unpins it (`Action.pinned` is the default). The mode of the button
  and the pins are kept in the user's configuration, per row (`<device title>/<quantity>`; the title is the class name
  in a `DeviceWindow`). Built once, from the **class-level** declared `Capabilities` (`_build_channels`, in
  `__init__`; `Capabilities.rows()` decides which quantities get a row) - before the device is even opened, and
  disabled (each row's own actions, but its name, LED and settings) until it actually connects, so a click can never
  silently reach a device thread that's not running yet.
- **Among legacy modules** (the Dashboard's Detectors and Actuators docks, `set_module_look`): a row is named as a
  module is. **In the Dashboard**, there or in the device's own dock, the icon a row starts with is its **source**
  button, whose menu switches the row to another quantity, opens or closes the device and removes the row. The icon
  (`kind_icons.py`) is a screen for a measurement, a slider for a control, with a drawing of its kind (a number, a
  curve, an image, a state) or the one the quantity declares (`icon=`). The button is the icon only, its device and
  quantity in the tooltip. Among legacy modules, a measurement has no display: a discrete one shows its last value after its name, the
  last value of a scalar is in the tooltip of Show Graph. Its columns are those of a legacy module's row (`alignment`,
  on both), blank where a row has nothing. The dock's lock disables what acts on the device, except Stop.
- **Too narrow** (`control_modules/row_fitting.py`, for the compact docks, a device's rows in its own dock or in a
  `DeviceWindow`, and the toolbar of a DAQ_Move or DAQ_Viewer on its own): the names are shortened first (down to
  `[compact_dock] name_min_chars`), then the pinned extras go in the `⋯` menu (last, the ones a DAQ_Move has next to
  its setpoint, in columns of their own: relative move, second setpoint), then the values get narrower. Rows are never
  given less than what is left, so Stop stays visible; a module's own toolbar can be, its end is then behind Qt's
  arrow.
- **Settings**: the device's settings and each row's own, each a panel in the Settings dock or floating (config
  `settings_as_popup`), as a control module's settings are. A row's timeout set here goes back to its default when
  the window is released (the controller may be shared).
- **Views** (right of the device dock): one closable dock per quantity with **Show Graph** open, each holding a
  `QuantityViewer` - picked by shape, `Viewer0D`/`Viewer1D`/`Viewer2D` for a scalar/1D/2D reading
  (`_viewer_type`, from `Quantity.dim`; anything past 2D is rejected at construction, in
  `QuantityRow._fill_toolbar`, not later inside a paint callback). A reading that's
  already a real `DataWithAxes`/`DataRaw` (several labeled curves, a real axis) is passed straight
  through, unexamined - see `get=`'s own docstring in `capabilities.py` and the catalog example's
  `channels` row.
- **Polling only happens with Grab** (continuous) or Snap/Read (one-shot); **Show Graph** never
  polls. A shown view is a passive subscriber (`Controller.listen`, `'latest'`): it shows every
  reading of its quantity reaching the `Controller` - Grab, Read, a settle watch's readback reads,
  an extension's own reads - and stops listening once hidden or closed.

## 12. Connecting

`__init__` builds every row from `controller.capabilities` - the class-level declared
`Capabilities` - synchronously, before the device has ever been opened. Pressing **Ini.** queues
`ini_hardware` onto the device thread (see section 2); once
`device_status(True, ...)` comes back, the
`InstrumentBar` checks **Ini.**, enables Snap all / Grab all and shows `open: <info>`, and each row's own
`QuantityRow._on_status`:

- Enables its toolbar.
- Re-starts Grab for any of its channels still in `grabbing` (a disconnect clears
  pending/failed/reading state, and `Controller` ends every settle watch, but Grab itself restarts
  automatically on reconnect, since `close_hardware` releases every subscription when the device
  closes), and checks its Grab button again: closing with **Ini.** unchecks every Grab button while
  the device is closed, and the grab resumes once it is open again - unless another owner now
  drives the quantity, which leaves the button unchecked and says so on the status line.
- Calls `_sync_initial_value` for each of its controls: one with its own `get=` gets a cheap
  one-shot read whose result goes straight into the widget - unlike a plain Read, which never
  touches widget sync (only a confirmed write does, via `_on_written`). A control declaring no `get=` has
  no way to be known from here at all (nothing above the device thread can read the plugin
  directly), so it just keeps its construction default (a spinbox at 0, a combo box's first item)
  until its first write confirms a real value.

## 13. Writing a value, and settling

A row stays **pending** (orange) from the moment a value is committed until `Controller` emits
`settled` for it. When a write is done is decided by `Controller`, not by this window, so a
script or a scan gets the same answer (see section 7, Actions and timeouts):

- `epsilon` is a plain number in the control's units, compared with the readback's value as is (no unit
  conversion): a readback declared apart (a measurement) must be in the control's units, the same as pint reads
  them ('mm' and 'millimeter'), or the declaration is refused. The units of a settings entry (its suffix) are not
  known at declaration: a readback backed by one is not checked. The user can change it
  (`Controller.set_epsilon`, the row's settings: 0 does not wait for the readback), as a DAQ_Move's Epsilon.
- a control with both `readback=` and a non-zero `epsilon` (e.g. a motor axis) settles once its
  readback is within `epsilon` of the *confirmed* value (not the requested one: a `setting=` entry
  may change it, and a plugin changing its own `setting=`-backed setpoint confirms a value nobody
  requested) - what replaces a separate "move done" signal;
- a control with neither settles the moment the write itself is confirmed.

```mermaid
sequenceDiagram
    participant W as Value widget
    participant M as DeviceWindow
    participant C as Controller
    participant T as DeviceThread
    participant P as Plugin

    W->>M: editingFinished - user commits a value
    Note over M: LED -> pending (orange)
    M->>C: setattr controller, name, value
    Note over C: ends the previous write's settle watch, starts the write watchdog
    C->>T: write_requested - queued across the thread boundary
    Note over T,P: pre_set, if declared, runs first - raise to reject
    Note over T,P: then set(), or write(), or neither
    Note over T: plugin.name = value - always, on success
    Note over T,P: post_set, if declared, runs after storage
    T->>C: write_done name, confirmed value
    Note over C: stops the write watchdog
    C->>M: written - widgets show the confirmed value

    alt no readback, or epsilon is 0
        C->>M: settled - LED idle (green)
    else readback and epsilon
        loop every SETTLE_POLL_MS, up to SETTLE_TIMEOUT_S
            C->>T: one-shot read of the readback
            T->>P: read names equals readback
            P->>T: value
            T->>C: reading
            Note over C: within epsilon of the confirmed value -> settled, watch ends
            Note over C: timeout exceeded -> write_failed "did not settle", watch ends
        end
        C->>M: settled (LED idle) or write_failed (LED rejected, red)
    end
```

The `WRITE_TIMEOUT_S` watchdog is independent of settling: a write that never gets
`write_done`/`write_failed` within the window is reported as `write_failed` the same way a real
failure would be - this covers "nobody ever heard back at all," which the settle watch alone
never did (it only starts once `write_done` has already arrived). `stop=`, or any
`interrupts=True` action, ends both the write watchdog and the settle watch: a control that's
mid-move has nothing left to settle towards once stopped. `Controller` then emits neither
`settled` nor `write_failed`; `action_done` is the answer, and this window clears the row's
pending state on it.

While another owner drives a quantity (an extension's run holding a `Controller.claim` on it, see
section 7), the window's own write, Read/Snap, Grab or non-interrupting action
on it is refused: the row turns rejected, the status line names the owner, nothing reaches the
plugin, an edited value widget goes back to the confirmed value and a Grab button unchecks itself.
Stop is never refused. The other way round, a Grab running in this window is an acquisition: a
claim of that quantity is refused while it runs, and a forced one stops it and unchecks the Grab
button (`Controller.poll_stopped`).

## 14. The channel LED's priority cascade

Simplified: the real check (`QuantityRow.led_state`) is one priority cascade over the row's own
sets (`pending`, `failed`, `reading`/`grabbing`, over all its channels), not a literal state
machine - drawn here as one, since the cascade's effect *is* a state machine from the outside.

```mermaid
stateDiagram-v2
    [*] --> closed
    closed --> idle : device opens
    idle --> pending : write sent
    pending --> idle : settled, or an interrupting action done
    pending --> rejected : write_failed - rejected, timed out, or never settled
    idle --> active : Read / Snap / Grab in flight
    active --> idle : reading arrived
    active --> rejected : read_failed
    rejected --> pending : a new write is retried
    rejected --> idle : a later read succeeds
    idle --> closed : device closes
    pending --> closed : device closes
    active --> closed : device closes
    rejected --> closed : device closes
```

A disconnect (`QuantityRow._on_status(False)`) clears `pending`/`failed`/`reading` outright, and
`Controller` ends every settle watch without emitting anything - a write, settle, or one-shot read
in flight when the device drops has no watcher left to ever confirm or fail it, so the row goes
back to idle rather than staying stuck.

## 15. Reading: poll, grab, one-shot

- **Grab** (`QuantityRow._set_grabbing(name, True)`): `controller.poll(name, grab_period_ms)`
  creates a `'latest'`-policy `Subscription`. One shared `QTimer` per distinct period serves every
  channel subscribed at it; each tick batches every channel sharing that period into one
  `plugin.read(names=...)` call - except a channel with its own `get=` or `setting=`,
  answered individually and so out of the plugin's batching. The reading becomes the quantity's last
  value and goes out as `new_reading` (section 4); the row's `_on_new_reading` updates its display
  label. A shown view gets the same reading through its own listener (see Views above).
- **Read / Snap** (`QuantityRow._read(name)`): `controller.read(name, ...)`, a `period_ms=None`
  one-shot subscription, released once it answers. The row shows the answer as it shows any other
  reading, through `new_reading`: a read made elsewhere (another window, an extension's step) shows
  in the row as well.

## 16. Actions: plain, checkable, stop

1. A button click calls `controller.run_action` -> `action_requested` -> `DeviceThread
   .request_action`, which looks up the named `Action` and calls `callback(plugin, checked)` if
   `checkable` else `callback(plugin)`.
2. `action_done`/`action_failed` mirror the write done/failed shape, but an action is never
   treated as a write - no settling, and the click is no guarantee it has run yet (a queued
   cross-thread call).
3. `QuantityRow._on_action_done`: only for an `interrupts=True` action (what `stop=` declares) does
   it clear the row's pending/failed state (`Controller` ends the settle watch itself) - specific to
   interrupting a move, not a general consequence of any action succeeding. A non-`None` result
   (e.g. `stop` reporting the position it froze at) fans out to every widget showing that channel,
   the same as a confirmed write, but without going through `_on_written`.
4. `QuantityRow._on_action_failed` marks the row failed (red), same as a rejected write, but
   leaves any settle watch alone - nothing about an in-progress move changed because *this* action
   failed.

## 17. `merge_into`: a control inside another row

Checked in `Capabilities.__post_init__` (the other README's own scope): the target must be
a declared quantity, a control can't merge into itself, and merges can't chain. At render time,
the merged button writes through the exact same path as a row of its own (`QuantityRow._write`), just drawn
inside another quantity's toolbar, with its checked state bound `FROM_SYNC` to that quantity's own
confirmed value like any other widget.

## 18. Pushed readings

A measurement declared `push=True` is delivered through `plugin.push_reading(channel, data)`,
callable from *any* thread (e.g. an SDK's own callback thread) - never given a poll timer, and
never batched with anything else. The device thread queues it to itself via a signal, then fans
it out exactly like a periodic reading would. Outside the thread (a script, a unit test),
`capabilities.store_pushed_readings(plugin)` provides a `push_reading` that stores each reading as
`plugin.<channel>`.

## 19. Settings: GUI edits vs. the plugin changing itself

Two paths land in the same tree, deliberately asymmetric so neither loops back into the other:

- **A GUI edit** fires `controller.settings`' own `sigTreeStateChanged` -> `Controller._relay_settings_change`
  -> `update_settings` on the device thread (via `settings_update_requested`), applied under a
  `QSignalBlocker` before `commit_settings` runs. Wired once on `Controller` itself, not per
  `DeviceWindow` window: every window sharing a device edits the same tree, so a per-window
  connection would double-apply a single edit (and vanish entirely the moment whichever window
  happened to register it was closed).
- **The plugin changing its own settings** (inside `commit_settings` itself, or anywhere else)
  fires the thread's own tree's real `sigTreeStateChanged` (not blocked) -> forwarded as
  `settings_changed` ('value'/'limits'/'options'/'childAdded', section 7) ->
  `Controller._on_device_settings_changed` applies it to `controller.settings` with a re-entrancy
  flag set around the call.

This module needs no signal of its own for either direction: its Settings dock shares
`controller.settings` directly, so once `Controller` has applied a change, the dock already shows
it.

A `setting=`-backed *control*'s own `'value'` edit in the dock reroutes through `write_requested`
instead - the same pending/timeout/`written` pipeline a toolbar edit uses, so the toolbar widget
stays live both ways. A `setting=`-backed *measurement*'s own `'value'` edit in the dock instead
fans out through `update_settings`'s own call to `_fan_out`, the same path `push_reading` uses -
so its toolbar display, any open graph and any poll subscriber all stay live too.

## 20. Known gaps

- `DeviceWindow` is the standalone window only. The Dashboard does not load it: it loads devices
  from the experiment and places the same pieces (`InstrumentBar`, `QuantityRow`, `QuantityViewer`)
  itself, through `utils/managers/instruments/host.py`.
- Missing widgets: `show_controls`, `save`, `history`. A quantity's `ui_add` can name them; they're
  skipped.
- Settings persistence: in the Dashboard, the loaded experiment keeps a device's connection
  settings (states keep the rest). A standalone `DeviceWindow` saves nothing: `make_plugin_settings`
  can load a saved state in, but nothing writes one back out on close.

### In the Dashboard's Experiment dock

The tree of the dock has a line per quantity. Its **Type** column says whether it is a control, a measurement or the
readback of a control, **Values** its range, its allowed values or the shape of its data, and **Unit** its unit. A
right-click on the header shows or hides these columns. The eye of a row shows its toolbar; the eye of a readback or
of a merged control, under the row, says whether that toolbar holds it. It is saved in the experiment
(`hidden_parts`). A move still settles on a hidden readback.

## See also

- `packages/pymodaq/examples/`: `device_window_minimal_example.py`, `device_window_example.py` (spectrometer),
  `device_window_stage_example.py`, `device_window_catalog_example.py`, and the companion
  `capabilities_read_write_catalog.md` indexing every `get=`/`set=`/`pre_set=`/
  `post_set=`/`readback=` combination to the example row that demonstrates it.
