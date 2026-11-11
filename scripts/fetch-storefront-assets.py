"""Download the storefront's Unsplash sample photography for local hosting."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen


DESTINATION = Path(__file__).resolve().parents[1] / "frontend" / "public" / "images"
PHOTOS = {
    "home.jpg": ("photo-1600210492486-724fe5c67fb0", 1600),
    "story.jpg": ("photo-1490312278390-ab64016e0aa9", 1000),
    "lamp.jpg": ("photo-1507473885765-e6ed057f782c", 800),
    "mug.jpg": ("photo-1514228742587-6b1558fcca3d", 800),
    "chair.jpg": ("photo-1598300042247-d088f8ab3a91", 800),
    "bag.jpg": ("photo-1553062407-98eeb64c6a62", 800),
    "vase.jpg": ("photo-1578749556568-bc2c40e68b61", 800),
    "notebook.jpg": ("photo-1531346878377-a5be20888e57", 800),
    "tray.jpg": ("photo-1608571423902-eed4a5ad8108", 800),
    "candle.jpg": ("photo-1603006905003-be475563bc59", 800),
}


def download(item):
    name, (photo, width) = item
    url = f"https://images.unsplash.com/{photo}?auto=format&fit=crop&w={width}&q=85&fm=jpg"
    request = Request(url, headers={"User-Agent": "MocStorefront/1.0"})
    with urlopen(request, timeout=35) as response:
        if not response.headers.get("Content-Type", "").startswith("image/"):
            raise RuntimeError(f"Not an image: {name}")
        data = response.read()
    (DESTINATION / name).write_bytes(data)
    return f"{name}: {len(data)} bytes"


if __name__ == "__main__":
    DESTINATION.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=5) as executor:
        for result in executor.map(download, PHOTOS.items()):
            print(result)
