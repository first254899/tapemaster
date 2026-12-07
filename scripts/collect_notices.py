import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

notice_dir = Path(sys.argv[1]) / "licenses"
notice_dir.mkdir(exist_ok=True)
python_license = Path(sys.base_prefix) / "LICENSE.txt"
shutil.copyfile(python_license, notice_dir / "Python-LICENSE.txt")
for dist in distributions():
    name = dist.metadata["Name"]
    for entry in dist.files or ():
        if not any(part.upper().startswith(("LICENSE", "COPYING", "NOTICE", "THIRD_PARTY"))
                   for part in entry.parts):
            continue
        source = entry.locate()
        if source.is_file():
            folder = notice_dir / name
            folder.mkdir(exist_ok=True)
            shutil.copyfile(source, folder / "__".join(entry.parts[-3:]))
