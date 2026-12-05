import signal

from hyperpixel2r import Touch


def handle_touch(touch_id, x, y, state):
    print(touch_id, x, y, state)


def main():
    print("Hello from hyperpixel!")
    touch = Touch(bus=11, i2c_addr=0x15, interrupt_pin=27)
    touch.on_touch(handle_touch)
    signal.pause()  # keep running so the interrupt callback can fire


if __name__ == "__main__":
    main()
