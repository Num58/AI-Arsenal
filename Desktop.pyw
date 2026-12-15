# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
import argparse
from pathlib import Path

from desktop_ui import main

parser=argparse.ArgumentParser()
parser.add_argument("--data-dir",type=Path)
args=parser.parse_args()
if args.data_dir is None:
    main()
else:
    main(args.data_dir.resolve())
