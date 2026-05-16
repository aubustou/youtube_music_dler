from pathlib import Path

import cv2
import numpy as np

MUSIC_PATH = Path().home() / "Musique"


def crop_edges(image_path: Path, overwrite: bool = False) -> None:
    print(f"Cropping {image_path}")
    image = cv2.imread(str(image_path))
    if image is None:
        print(f"Cannot read image {image_path}")
        return

    y_nonzero, x_nonzero, _ = np.nonzero(image)
    if y_nonzero.size == 0 or x_nonzero.size == 0:
        return  # nothing to crop (all-black or empty)
    crop = image[
        np.min(y_nonzero) : np.max(y_nonzero), np.min(x_nonzero) : np.max(x_nonzero)
    ]

    new_path = image_path if overwrite else image_path.with_stem("cropped")
    if not cv2.imwrite(str(new_path), crop):
        print(f"Failed to write cropped image to {new_path}")


def main():
    for path in MUSIC_PATH.glob("**/*.jpg"):
        try:
            crop_edges(Path(path))
        except cv2.error as e:
            print(f"{path} cannot be opened: {e}")


if __name__ == "__main__":
    main()
