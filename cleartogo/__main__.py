"""Entry point: python -m cleartogo"""

import sys

from cleartogo.ui.app import SETUP_BUILDER_ARG, run, run_setup_builder

if __name__ == "__main__":
    raise SystemExit(run_setup_builder() if SETUP_BUILDER_ARG in sys.argv[1:] else run())
