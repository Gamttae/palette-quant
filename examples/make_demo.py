"""Generate the demo images used by the README (no third-party libraries).

python examples/make_demo.py
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from palette_quant.png import encode_rgba, write_png  # noqa: E402


def lerp(a, b, t):
    return int(a + (b - a) * t + 0.5)


def clamp(value):
    return max(0, min(255, int(value)))


def demo_scene(width=160, height=120):
    pixels = bytearray(width * height * 4)
    sun_x, sun_y, sun_r = 118, 38, 13
    for y in range(height):
        sky = y / float(height)
        for x in range(width):
            offset = (y * width + x) * 4
            red = lerp(26, 246, sky)
            green = lerp(20, 148, sky)
            blue = lerp(62, 92, sky)

            # stars in the upper third
            if y < 42 and (x * 37 + y * 71) % 211 < 2:
                red, green, blue = 250, 246, 220

            # sun with a soft rim
            distance = math.hypot(x - sun_x, y - sun_y)
            if distance <= sun_r:
                red, green, blue = 255, 228, 120
            elif distance <= sun_r + 3:
                red, green, blue = 255, 196, 110

            # clouds
            for cx, cy, scale in ((34, 26, 1.0), (78, 16, 0.7), (140, 58, 0.6)):
                if ((x - cx) / (16 * scale)) ** 2 + ((y - cy) / (5 * scale)) ** 2 < 1:
                    red, green, blue = 246, 238, 228

            # two hill layers
            back = 74 + 10 * math.sin(x / 17.0) + 5 * math.sin(x / 6.5)
            front = 88 + 8 * math.sin(x / 11.0 + 2.0) + 4 * math.sin(x / 4.3)
            if y > back:
                shade = (y - back) / max(1.0, height - back)
                red, green, blue = lerp(58, 26, shade), lerp(96, 58, shade), lerp(58, 38, shade)
                if (x // 6 + y // 6) % 2 == 0:
                    red, green, blue = clamp(red + 8), clamp(green + 10), clamp(blue + 6)
            if y > front:
                shade = (y - front) / max(1.0, height - front)
                red, green, blue = lerp(34, 18, shade), lerp(66, 40, shade), lerp(42, 30, shade)

            # ground
            if y > height - 16:
                red, green, blue = 84, 58, 40
                if (x // 4 + y // 4) % 2 == 0:
                    red, green, blue = 96, 68, 46

            pixels[offset : offset + 4] = bytes((clamp(red), clamp(green), clamp(blue), 255))
    return width, height, bytes(pixels)


def demo_alpha(width=96, height=96):
    """A ship with a soft glow: alpha 0 background, partial alpha around the hull."""
    pixels = bytearray(width * height * 4)
    center_x, center_y = width / 2.0, height / 2.0
    for y in range(height):
        for x in range(width):
            offset = (y * width + x) * 4
            dx = x - center_x
            dy = y - center_y
            hull = abs(dx) * 1.6 + abs(dy) * 0.7
            glow = math.hypot(dx, dy)
            red = green = blue = 0
            alpha = 0
            if glow < 34:
                flame = max(0.0, 1.0 - glow / 34.0)
                red = clamp(90 + 165 * flame)
                green = clamp(40 + 90 * flame)
                blue = clamp(20 + 40 * flame)
                alpha = clamp(90 * flame)
            if hull < 22 and dy > -28:
                red, green, blue = 220, 228, 236
                alpha = 255
            if hull < 12 and dy > -20:
                red, green, blue = 90, 160, 240
                alpha = 255
            if abs(dx) < 4 and dy < -20 and dy > -30:
                red, green, blue = 250, 240, 200
                alpha = 255
            pixels[offset : offset + 4] = bytes((red, green, blue, alpha))
    return width, height, bytes(pixels)


def main():
    width, height, pixels = demo_scene()
    write_png(os.path.join(HERE, "demo.png"), encode_rgba(width, height, pixels))
    print("wrote examples/demo.png (%dx%d)" % (width, height))

    width, height, pixels = demo_alpha()
    write_png(os.path.join(HERE, "demo-alpha.png"), encode_rgba(width, height, pixels))
    print("wrote examples/demo-alpha.png (%dx%d)" % (width, height))


if __name__ == "__main__":
    main()
