import shutil
import sys
import tempfile
from pathlib import Path

from . import run


def main():
    sums = []
    for i in (1, 2):
        base = Path(tempfile.mkdtemp(prefix=f"verify{i}_"))
        shutil.copytree(run.ROOT / "data", base / "data")
        run.main(["--base", str(base), "--fresh"])
        sums.append((base / "outputs" / "CHECKSUMS.txt").read_text())
    if sums[0] == sums[1]:
        print("\nVERIFY OK: два прогона с нуля дали одинаковые результаты")
        print(sums[0])
        return 0
    print("\nVERIFY FAILED:\n--- прогон 1\n" + sums[0] + "--- прогон 2\n" + sums[1])
    return 1


if __name__ == "__main__":
    sys.exit(main())
