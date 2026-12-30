"""Run the command line as ``python -m bayline``.

The console script and this module are the two ways an operator starts the
program, and they have to behave the same: same parser, same exit status, same
output. Keeping the shim this thin is what makes that true.
"""

from __future__ import annotations

import sys

from bayline.cli.app import main

if __name__ == "__main__":
    sys.exit(main())
