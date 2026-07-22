# Contributing

Bug reports, bindings you found useful, and support for other controllers are
all welcome.

## Getting set up

```console
git clone https://github.com/olartgabo/boxMouse
cd boxMouse
pip install -e ".[dev]"
python -m pytest tests -q
```

The tests do not need a controller attached — the stick maths, config merging
and layer state machine are all pure logic. `tests/test_engine.py` swaps in a
recording dispatcher so nothing reaches the real desktop.

## Working on it

- **Standard library only.** The zero-dependency property is the point. New
  Windows APIs go through `ctypes` in `sendinput.py`, `xinput.py` or `focus.py`.
- **Keep the maths testable.** Anything shaped like a curve, threshold or state
  machine belongs in `curve.py` or `engine.py` where it can be tested without
  hardware.
- **Bindings are data.** New capabilities should be a new *verb* in
  `actions.py`, configurable from TOML — not a hard-coded button.
- Run `ruff check .` before opening a pull request.

## Testing changes by hand

```console
python -m boxmouse --probe          # live stick and button values
python -m boxmouse --bindings       # what is currently bound
python -m boxmouse --no-komorebi -v # run with debug logging
```

Remember that wireless 360 controllers sleep after inactivity; press `Guide` to
wake one before assuming something is broken.

## Adding an action verb

1. Add the verb to `HOLD_VERBS`, `REPEAT_VERBS` or leave it one-shot in
   `actions.py`.
2. Handle it in `Dispatcher._press` (output) or `Engine._handle_press` (engine
   state).
3. Validate its argument in `config.validate` so typos fail at startup.
4. Document it in `config.example.toml` and the README.
5. Add a test in `tests/test_engine.py`.

## Reporting a bug

Please include the output of `python -m boxmouse --probe`, your controller and
receiver model, and your `config.toml` if you have one.
