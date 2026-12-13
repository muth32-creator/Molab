"""Starts the Python language server (pylsp) for Molab's code tools.

Same as "python -m pylsp", except that anything pylsp or its helpers print as errors goes to
.molab/pylsp.log instead of the black Molab window, and call signatures in hover tips are
shown as they are (pylsp would start a separate "black" process to reformat each one).
"""
import os
import sys


def main() -> None:
    args = sys.argv[1:]
    if "--log-file" in args:
        log = args[args.index("--log-file") + 1]
        try:
            os.makedirs(os.path.dirname(log), exist_ok=True)
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
            os.dup2(fd, 2)  # stderr of pylsp and of anything it starts
            sys.stderr = open(2, "w", encoding="utf-8", errors="replace", closefd=False)
        except OSError:
            pass
    try:
        import pylsp._utils as utils

        if hasattr(utils, "format_signature"):
            utils.format_signature = lambda signature, *a, **k: signature
    except Exception:
        pass
    from pylsp.__main__ import main as pylsp_main

    sys.argv = ["pylsp", *args]
    pylsp_main()


if __name__ == "__main__":
    main()
