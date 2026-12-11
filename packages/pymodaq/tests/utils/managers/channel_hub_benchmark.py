"""What the ChannelHub costs per reading - run it by hand, it is not a test:

    python packages/pymodaq/tests/utils/managers/channel_hub_benchmark.py

Two measures, for a scalar and a 2048x2048 image, with 0, 1 and 5 listeners:

- *bookkeeping*: ``ChannelHub.publish`` (latest, counter, waiting reads, listeners) against calling the listeners
  directly;
- *path*: a plugin's raw reading to its listeners. Before the hub, each listener converted the raw reading itself
  (``reading_to_data``); through the hub it is converted once and shared.

Readings are shared by reference: nothing here copies an image. No threshold yet (design doc §7): the numbers are
reported, a budget is set once real ones are known.
"""
from __future__ import annotations

import time

import numpy as np

from pymodaq.utils.managers.modules.channel_hub import ChannelHub
from pymodaq.utils.managers.modules.sources import reading_to_data

REPEATS = {'scalar': 200_000, 'image 2048x2048': 2_000}


def per_call_us(function, repeats: int) -> float:
    start = time.perf_counter()
    for _ in range(repeats):
        function()
    return (time.perf_counter() - start) / repeats * 1e6


def main() -> None:
    readings = {'scalar': np.array([1.5]), 'image 2048x2048': np.zeros((2048, 2048))}
    print(f"{'reading':<16} {'listeners':>9} {'direct us':>10} {'hub us':>10} {'added us':>9}   "
          f"{'old path us':>11} {'hub path us':>11}")
    for label, raw in readings.items():
        repeats = REPEATS[label]
        dwa = reading_to_data(raw, 'power', 'stage', 'W')
        for n_listeners in (0, 1, 5):
            hub = ChannelHub()
            sink = []
            listeners = [lambda _reading: sink.clear() for _ in range(n_listeners)]
            for listener in listeners:
                hub.listen('stage/power', listener)

            def direct() -> None:
                for listener in listeners:
                    listener(dwa)

            def through_hub() -> None:
                hub.publish('stage/power', dwa, 0.)

            def old_path() -> None:  # each listener converts the raw reading
                for listener in listeners:
                    listener(reading_to_data(raw, 'power', 'stage', 'W'))

            def hub_path() -> None:  # converted once, shared
                hub.publish('stage/power', reading_to_data(raw, 'power', 'stage', 'W'), 0.)

            direct_us, hub_us = per_call_us(direct, repeats), per_call_us(through_hub, repeats)
            old_us, new_us = per_call_us(old_path, repeats), per_call_us(hub_path, repeats)
            print(f'{label:<16} {n_listeners:>9} {direct_us:>10.2f} {hub_us:>10.2f} {hub_us - direct_us:>9.2f}   '
                  f'{old_us:>11.2f} {new_us:>11.2f}')


if __name__ == '__main__':
    main()
