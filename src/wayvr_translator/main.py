"""Entry point for WayVR Translator."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from .ui import WayVRTranslatorApp

    app = WayVRTranslatorApp()
    return app.run(sys.argv if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main())
