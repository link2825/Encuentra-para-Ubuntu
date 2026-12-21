"""Name Encuentra's user processes in Linux process lists."""

from pathlib import Path


def set_process_name():
    try:
        Path('/proc/self/comm').write_text('Encuentra', encoding='ascii')
    except OSError:
        # A restricted /proc should not prevent the application from starting.
        pass
