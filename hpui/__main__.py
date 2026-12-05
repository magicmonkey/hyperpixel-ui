"""python -m hpui [--config FILE] [--demo] [--screenshot FILE] [--fetch-icons]"""
import argparse
import os
import signal
import sys

from . import config, icons


def main():
    p = argparse.ArgumentParser(prog="hpui", description=__doc__)
    p.add_argument("--config", help="path to config.toml")
    p.add_argument("--demo", action="store_true", help="fake Home Assistant states")
    p.add_argument("--screenshot", metavar="PNG", help="render one frame off-screen and exit")
    p.add_argument("--fetch-icons", action="store_true", help="download the mdi icon font")
    args = p.parse_args()

    if args.fetch_icons:
        icons.fetch()
        return

    if args.screenshot:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    else:
        os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

    from .app import run
    from .backlight import set_backlight
    from .ha import DemoHomeAssistant, HomeAssistant

    cfg = config.load(args.config)
    entities = config.entities(cfg)
    tok = None if args.demo else config.token(cfg)
    if tok:
        ha = HomeAssistant(cfg["homeassistant"]["url"], tok, entities, cfg["homeassistant"]["poll_seconds"])
    else:
        if not args.demo:
            print("No Home Assistant token found; running in demo mode.", file=sys.stderr)
        ha = DemoHomeAssistant(entities)

    def on_sigterm(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_sigterm)
    try:
        run(cfg, ha, screenshot=args.screenshot)
    except KeyboardInterrupt:
        pass
    finally:
        import pygame

        pygame.quit()
        if not args.screenshot:
            set_backlight(False)


if __name__ == "__main__":
    main()
