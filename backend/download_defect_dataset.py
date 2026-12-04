"""Fetch the reviewed public dataset without fetching repository source or scripts."""
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from defect_risk_train import DATASET_HASH, SOURCE


def main():
    directory = Path(".defect-risk")
    directory.mkdir(exist_ok=True)
    target = directory / "commits.parquet"
    digest = sha256()
    with urlopen(f"{SOURCE}/resolve/main/commits.parquet", timeout=30) as response:
        with target.with_suffix(".download").open("wb") as output:
            size = 0
            while chunk := response.read(256 * 1024):
                size += len(chunk)
                if size > 25 * 1024 * 1024:
                    raise ValueError("Dataset exceeds the 25 MiB download limit")
                output.write(chunk)
                digest.update(chunk)
    if digest.hexdigest() != DATASET_HASH:
        raise ValueError("Publisher file changed. Verify the dataset release before training.")
    target.with_suffix(".download").replace(target)
    print(target)


if __name__ == "__main__":
    main()
