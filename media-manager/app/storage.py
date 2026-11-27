from contextlib import contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock


@contextmanager
def exclusive_state(state):
    # O inode permanece no volume. Removê-lo abriria outra identidade de lock.
    with (state / "manager.lock").open("a") as handle:
        try:
            flock(handle, LOCK_EX | LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Volume de estado em uso pelo Manager ou por outro backup/restore.") from error
        yield
