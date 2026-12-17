"""Install the project's pinned Go compiler inside this workspace."""

from pathlib import Path
import hashlib
import json
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "dependencies"
VERSION = "go1.25.6"


def main():
    if (DEST / "go/bin/go").exists():
        print(DEST / "go/bin/go")
        return
    with urllib.request.urlopen("https://go.dev/dl/?mode=json&include=all", timeout=45) as response:
        releases = json.load(response)
    release = next(item for item in releases if item["version"] == VERSION)
    package = next(item for item in release["files"] if item["os"] == "darwin" and item["arch"] == "arm64" and item["kind"] == "archive")
    DEST.mkdir(exist_ok=True)
    archive = DEST / package["filename"]
    with urllib.request.urlopen("https://go.dev/dl/" + package["filename"], timeout=60) as response:
        with archive.open("wb") as output:
            while block := response.read(1024 * 1024):
                output.write(block)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == package["sha256"], "Go archive checksum mismatch"
    with tarfile.open(archive) as package_file:
        for member in package_file.getmembers():
            path = (DEST / member.name).resolve()
            if not path.is_relative_to(DEST.resolve()) or member.issym() or member.islnk():
                raise ValueError("Unexpected Go archive member")
        package_file.extractall(DEST)
    print(f"Verified official {VERSION} archive and installed to {DEST / 'go/bin/go'}")


if __name__ == "__main__":
    main()
