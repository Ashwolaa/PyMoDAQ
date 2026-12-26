# Devices

Devices are the Capabilities way of writing an instrument plugin: one class declaring the quantities of one physical
device, run on its own thread and driven through a Controller, next to the legacy DAQ_Move / DAQ_Viewer plugins.

## Language

### Declaring

**Device**:
One physical instrument as PyMoDAQ opens and closes it, and the plugin class declaring it, which derives from `Device`.
_Avoid_: hardware, module (a module is a legacy DAQ_Move / DAQ_Viewer)

**Quantity**:
One named thing of a device that can be read or set, a **Measurement** or a **Control**. Its key outside the device
is `device/quantity`.
_Avoid_: channel (inside the devices package), property, attribute

**Measurement**:
A quantity that is only read (a temperature, a spectrum).

**Control**:
A quantity that is set (a setpoint, an exposure, a trigger mode), and may also be read.
_Avoid_: actuator, parameter

**Readback**:
The measurement saying what the device actually does for a control (the position a stage reached for its target).

**Domain**:
What a control may be set to: its list of values, or its range. **Bounds** are the user's narrowing of it.
_Avoid_: limits (for the declared domain)

**Instrument**:
The driver object a plugin composes and declares with `instrument()` (a pymeasure instrument, an SDK object). Its
attributes are reached through **instrument paths**.
_Avoid_: controller (for the driver)

**Panel instrument** (`utils/managers/instruments/model.Instrument`):
One group of the Dashboard's Instruments panel: a device, or a legacy controller (a Master with its Slaves). The
panel drives it only through what it states of itself (removable, accepts Slaves, has its own dock, what goes with
it on removal), its **Details** (facts the panel shows; an edit goes back as `set_detail`), its rows and who
launches them. Its status (off, idle, running, error) is the panel's and is kept apart from the Controller's
device status; a shared workflow state machine is upstream PR #1656's.
_Avoid_: instrument (alone, where the driver could be meant)

**Details**:
What a panel instrument's experiment says of it: for a device its controller ID, Open at load and connection
settings (read-only while it is open); for a legacy controller its modules' entries.

**Setting-backed quantity**:
A quantity whose value is an entry of the device's settings, declared with `setting=`.

**Setting quantity**:
A quantity the user made from a settings entry at run time ("Use as a control / measurement"), saved with the
experiment. It has no property on the Controller: it is used by name only.
_Avoid_: extra, extra quantity

### Driving

**Controller**:
The one object through which anything outside the devices package drives a device, shared by everyone attached to
it.

**Reading**:
One value of a quantity returned by the device: from a poll, a one-shot read or a step. Every reading reaches every
listener of the quantity and becomes its **last value**, whoever triggered it.

**Last value**:
The latest value known for a quantity: its last reading or its last confirmed write, whichever came last. Reading
it never asks the device.
_Avoid_: current value (it is not read live)

**Acquisition**:
The one poll of a quantity running at a time, started by its owner (a Grab, a stream).

**Step**:
One synchronized read of several quantities of a device, answered together (a scan point).

**Owner**:
Who may trigger a quantity (write, read, poll) while it is claimed: an extension's run, or the user after a takeover.
Listening and reading the last value are open to anyone.

**Settled**:
A write is settled when its readback is within epsilon of the confirmed value, or right after it is confirmed when
there is no readback. "Done" means settled.

**Quantity settings**:
What the user chooses for one quantity in its row's gear. **Timeout**, **epsilon** and **bounds** hold for every
writer, so they are the Controller's (shared: last set wins, nothing is reset when a window or the Dashboard lets
go). **Wait time** is one reader's pause between readings while it grabs, so it is the row's, never the
Controller's.
_Avoid_: row settings (they belong to the quantity, not to where it is shown)
