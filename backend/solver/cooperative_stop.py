"""Interrupt an active CP search even before its first feasible incumbent."""
from threading import Event, Thread


def solve_interruptibly(solver, model, cancelled, *args):
    if not callable(cancelled) or not hasattr(solver, "stop_search"):
        return solver.solve(model, *args)
    done = Event()
    errors = []

    def monitor():
        while not done.wait(0.2):
            try:
                if cancelled():
                    solver.stop_search()
                    return
            except Exception as exc:
                errors.append(exc)
                solver.stop_search()
                return

    watcher = Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        result = solver.solve(model, *args)
    finally:
        done.set()
        watcher.join()
    if errors:
        raise errors[0]
    return result
