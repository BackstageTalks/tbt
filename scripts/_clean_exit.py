"""Finish a CLI whose work is done without running native library teardown.

pyarrow can abort while the interpreter shuts down ("terminate called without an
active exception", exit code 134). By then the output is complete, but the
caller sees a failed import or readback.
"""
import os
import sys


def run(main):
    main()  # Any exception, SystemExit included, keeps its normal failing exit.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
