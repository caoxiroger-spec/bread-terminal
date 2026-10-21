"""Format conversion only: retain the PNG and create standard Windows ICO sizes."""
import argparse
from pathlib import Path
from PIL import Image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    with Image.open(args.source) as source:
        if source.width != source.height:
            raise ValueError("Expected square source; refusing to crop or alter artwork.")
        source.save(args.destination, format="ICO", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    with Image.open(args.destination) as result:
        print("ICO sizes:", sorted(result.ico.sizes()))


if __name__ == "__main__":
    main()
