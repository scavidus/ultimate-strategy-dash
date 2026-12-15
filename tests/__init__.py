"""The tests open their windows on the spare monitor, not over the game."""

try:
    from tools.testscreen import open_there
    open_there()
except Exception:       # no display, or no tkinter: nothing to place
    pass
