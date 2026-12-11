# HardwareModule: the GUI

**Scope of this file:** `hardware_module.py`, the pieces (`instrument_bar.py`, `quantity_row.py`, `quantity_viewer.py`, `utils.py`) and `representations.py` - the
GUI layer, a `QMainWindow` built entirely from a device's declared `Capabilities`, talking to the
device only through `Controller` - never calling the plugin directly, never touching the hardware
thread. See `control_modules/devices/README.md` for that layer (declarations, the device thread,
the registry, `Controller` itself).

**The window is assembled from pieces** (this folder), each driven by the `Controller`
only, so that another host - the Dashboard - can place the same pieces its own way:

- `QuantityRow`: one row - a measurement, or a control with its readback and the controls merged
  into it - as a `QToolBar` with its own actions (`ActionManager`), status LED and
  pending/failed/reading/grabbing state. It reacts to the `Controller`'s signals for its own
  channels only and has its own action names, so rows of several devices declaring the same
  quantity name can share a host. What is the host's to decide goes out as signals: `message` (a
  status-line text) and `show_graph_toggled(channel, shown)` (the host places the view).
- `QuantityViewer`: a `Viewer0D`/`1D`/`2D` subscribed to one quantity (see Views below).
- `InstrumentBar`: the device's name, **Ini.**, **Settings** and status line as a toolbar, plus its
  settings tree. **Ini.** opens/closes the device itself (`about_to_close` first, so a host can
  uncheck its grabs); `settings_toggled` leaves showing the tree to the host; `show_message` is
  how rows write to the status line.

`HardwareModule` puts an `InstrumentBar` on top and its settings tree in a dock, one `QuantityRow`
per row into its channel dock, and one `QuantityViewer` per view dock. Its `get_action`,
`has_action`, `get_toolbar`/`has_toolbar` also look in its pieces.

## 1. Layout

```
[ Ini. | status | Settings ]                       <- instrument toolbar (top)
+----------------+------------------------------+
| Channels (dock)|  view docks (right)          |
| spectrum  [Snap] [Grab] [Show Graph]          |  <- one toolbar per quantity
| temperature [Read] [Show Graph]               |
| status    [Read]                              |
| exposure  [spinbox]                           |
| trigger   [selector]                          |
+----------------+------------------------------+
```

- **Instrument toolbar** (top): the device's name, **Ini.** (checkable - cable icon, red when
  closed, green when open; uncheck to close), **Settings** (opens/closes the plugin settings
  dock), and the status text, right-aligned.
- **Channel dock** (left): one `QuantityRow` toolbar per row - name, a display (for a measurement
  or a control's own readback), a value widget (spinbox/selector/toggle, picked by
  `representations.py` from the quantity's access/domain), any declared actions, and **Show
  Graph** if it has one. Built once, from the **class-level** declared `Capabilities`
  (`_build_channels`, in `__init__`; `rows_of` decides which quantities get a row) - before the
  device is even opened, and disabled (each row's own toolbar, and `channels_dock` here) until it
  actually connects, so a click can never silently reach a hardware thread that's not running yet.
- **Views** (right): one dock per quantity with **Show Graph** open, each holding a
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

## 2. Connecting

`__init__` builds every row from `controller.capabilities` - the class-level declared
`Capabilities` - synchronously, before the device has ever been opened. Pressing **Ini.** queues
`ini_hardware` onto the hardware thread (see the other README's Lifecycle section); once
`device_status(True, ...)` comes back, the window's `_on_status` enables the channel dock, the
`InstrumentBar` checks **Ini.** and shows `open: <info>`, and each row's own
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
  no way to be known from here at all (nothing above the hardware thread can read the plugin
  directly), so it just keeps its construction default (a spinbox at 0, a combo box's first item)
  until its first write confirms a real value.

## 3. Writing a value, and settling

A row stays **pending** (orange) from the moment a value is committed until `Controller` emits
`settled` for it. When a write is done is decided by `Controller`, not by this window, so a
script or a scan gets the same answer (see `hardware/README.md` section 7, Actions and timeouts):

- a control with both `readback=` and a non-zero `epsilon` (e.g. a motor axis) settles once its
  readback is within `epsilon` of the *confirmed* value (not the requested one: a `setting=` entry
  may change it, and a plugin changing its own `setting=`-backed setpoint confirms a value nobody
  requested) - what replaces a separate "move done" signal;
- a control with neither settles the moment the write itself is confirmed.

```mermaid
sequenceDiagram
    participant W as Value widget
    participant M as HardwareModule
    participant C as Controller
    participant T as HardwareThread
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
`hardware/README.md` section 7), the window's own write, Read/Snap, Grab or non-interrupting action
on it is refused: the row turns rejected, the status line names the owner, nothing reaches the
plugin, an edited value widget goes back to the confirmed value and a Grab button unchecks itself.
Stop is never refused. The other way round, a Grab running in this window is an acquisition: a
claim of that quantity is refused while it runs, and a forced one stops it and unchecks the Grab
button (`Controller.poll_stopped`).

## 4. The channel LED's priority cascade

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

## 5. Reading: poll, grab, one-shot

- **Grab** (`QuantityRow._set_grabbing(name, True)`): `controller.poll(name, grab_period_ms)`
  creates a `'latest'`-policy `Subscription`. One shared `QTimer` per distinct period serves every
  channel subscribed at it; each tick batches every channel sharing that period into one
  `plugin.read(names=..., fresh=True)` call - except a channel with its own `get=` or `setting=`,
  answered individually and so out of the plugin's batching. `Controller._on_reading` caches the
  value and emits `new_reading`; the row's `_on_reading` updates its display label. A shown view
  gets the same reading through its own listener (see Views above).
- **Read / Snap** (`QuantityRow._read(name)`): `controller.read(name, cb)`, a `period_ms=None`
  one-shot subscription, released once it answers.

## 6. Actions: plain, checkable, stop

1. A button click calls `controller.run_action` -> `action_requested` -> `HardwareThread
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

## 7. `merge_into`: a control inside another row

Checked in `Capabilities.__post_init__` (the other README's own scope): the target must be
a declared quantity, a control can't merge into itself, and merges can't chain. At render time,
the merged button writes through the exact same path as a row of its own (`QuantityRow._write`), just drawn
inside another quantity's toolbar, with its checked state bound `FROM_SYNC` to that quantity's own
confirmed value like any other widget.

## 8. Pushed readings

A measurement declared `push=True` is delivered through `plugin.push_reading(channel, data)`,
callable from *any* thread (e.g. an SDK's own callback thread) - never given a poll timer, and
never batched with anything else. The hardware thread queues it to itself via a signal, then fans
it out exactly like a periodic reading would. Outside the thread (a script, a unit test),
`capabilities.store_pushed_readings(plugin)` provides a `push_reading` that stores each reading as
`plugin.<channel>`.

## 9. Settings: GUI edits vs. the plugin changing itself

Two paths land in the same tree, deliberately asymmetric so neither loops back into the other:

- **A GUI edit** fires `controller.settings`' own `sigTreeStateChanged` -> `Controller._relay_settings_change`
  -> `update_settings` on the hardware thread (via `settings_update_requested`), applied under a
  `QSignalBlocker` before `commit_settings` runs. Wired once on `Controller` itself, not per
  `HardwareModule` window: every window sharing a device edits the same tree, so a per-window
  connection would double-apply a single edit (and vanish entirely the moment whichever window
  happened to register it was closed).
- **The plugin changing its own settings** (inside `commit_settings` itself, or anywhere else)
  fires the thread's own tree's real `sigTreeStateChanged` (not blocked) -> forwarded as
  `settings_changed` ('value'/'limits'/'options'/'childAdded', see the other README) ->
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

## 10. Known gaps

- Not a `ControlModule` yet: the Dashboard, Dashboard presets, and `ModulesManager` can't load a
  `HardwareModule`.
- Missing widgets: `show_controls`, `save`. A control's `ui_add` can name them; they're skipped.
- Settings persistence is restore-only: `make_plugin_settings(plugin_class, params_state)` can
  load a previously-saved state in, but nothing anywhere calls `settings.saveState()` back out -
  no save-on-close, no file, no hook. Editing a plugin setting doesn't survive closing and
  reopening the module.
- A settings-tree action button (`'type': 'action'`, firing `sigActivated`) does nothing: unlike a
  value edit, a click never crosses the thread boundary at all - the GUI-side and thread-side
  settings trees are separate `Parameter` objects, and nothing relays `sigActivated` between them.
- Instance capabilities a plugin reports only after `open()` reach `Controller` but are only
  stored, never acted on here - no live-refresh path for a new quantity appearing, or an existing
  one's `units`/`shape`/values changing after `open()`.
- Nothing here has run against real hardware yet; `pymodaq_plugins_mock`-backed plugins only.

## See also

- `control_modules/devices/README.md`: the layer underneath this one - declarations, the device
  thread, the registry, `Controller`.
- `examples/hardware_module_minimal_example.py`, `hardware_module_example.py` (spectrometer),
  `hardware_module_stage_example.py`, `hardware_module_catalog_example.py`, and the companion
  `examples/capabilities_read_write_catalog.md` indexing every `get=`/`set=`/`pre_set=`/
  `post_set=`/`readback=` combination to the example row that demonstrates it.
