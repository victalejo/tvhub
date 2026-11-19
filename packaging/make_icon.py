"""Genera tvhub/web/static/icon.png (180x180) para la pantalla de inicio del iPhone."""

import sys

from PIL import Image, ImageDraw

SIZE = 180


def main(out: str) -> None:
    img = Image.new("RGB", (SIZE, SIZE), "#0b0d12")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((28, 46, 152, 122), radius=12, outline="#4f8cff", width=9)
    d.line((70, 140, 110, 140), fill="#4f8cff", width=9)
    d.polygon([(80, 66), (80, 102), (110, 84)], fill="#f2f4f8")
    img.save(out)


if __name__ == "__main__":
    main(sys.argv[1])
