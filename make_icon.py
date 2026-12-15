"""Δημιουργεί ένα απλό placeholder λογότυπο (TV + play symbol) ως logo.ico / logo.png."""

from PIL import Image, ImageDraw

BG = (21, 32, 43, 255)
TV_BODY = (33, 150, 243, 255)
TV_STAND = (33, 150, 243, 255)
SCREEN = (13, 20, 28, 255)
PLAY = (76, 175, 80, 255)


def draw_logo(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = size * 0.08
    body_top = size * 0.16
    body_bottom = size * 0.72
    draw.rounded_rectangle(
        [pad, body_top, size - pad, body_bottom],
        radius=size * 0.06,
        fill=TV_BODY,
    )

    screen_pad = size * 0.06
    draw.rounded_rectangle(
        [pad + screen_pad, body_top + screen_pad, size - pad - screen_pad, body_bottom - screen_pad],
        radius=size * 0.03,
        fill=SCREEN,
    )

    stand_w = size * 0.22
    stand_top = body_bottom
    stand_bottom = size * 0.84
    cx = size / 2
    draw.rectangle([cx - stand_w / 2, stand_top, cx + stand_w / 2, stand_bottom], fill=TV_STAND)

    base_w = size * 0.4
    draw.rounded_rectangle(
        [cx - base_w / 2, stand_bottom - size * 0.02, cx + base_w / 2, stand_bottom + size * 0.04],
        radius=size * 0.02,
        fill=TV_STAND,
    )

    screen_cx = size / 2
    screen_cy = (body_top + body_bottom) / 2
    tri = size * 0.16
    draw.polygon(
        [
            (screen_cx - tri * 0.6, screen_cy - tri),
            (screen_cx - tri * 0.6, screen_cy + tri),
            (screen_cx + tri * 0.9, screen_cy),
        ],
        fill=PLAY,
    )

    return img


if __name__ == "__main__":
    sizes = [16, 32, 48, 64, 128, 256]
    master = draw_logo(256)
    master.save("logo.png")
    master.save("logo.ico", format="ICO", sizes=[(s, s) for s in sizes])
    print("Created logo.png, logo.ico")
