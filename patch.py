#!/usr/bin/env python3
"""Entry point for the reversible Multiwfn screen-prompt localization patch."""

from __future__ import annotations

import sys

from multiwfn_i18n.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
