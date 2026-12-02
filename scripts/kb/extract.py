# -*- coding: utf-8 -*-
"""从两个 zip 中提取本次建模需要的 JSON 到 WF_KB_DATA 下，避免反复解压大包。

目录由环境变量指定（见 kb_lib.py 头部注释）：WF_KB_DATA=解包数据目录，
WF_KB_SRC=数据包 zip 所在目录；两者缺一即报错退出。
"""

import os
import time
import zipfile

from kb_lib import extract_zip_members, find_zip, kb_data_dir, zip_root

BASE = kb_data_dir()
Z_ITEMS = find_zip("warframe-items")
Z_PEP = find_zip("warframe-public-export-plus")

print("数据包:", os.path.basename(Z_ITEMS), "/", os.path.basename(Z_PEP))

t0 = time.time()

# --- warframe-items: data/json/*.json ---
# ★ 2026-10-16：**保留 data/json/ 下的子目录**（不再一律 basename 拍平）。
#   上游 2026-09-24 起把 i18n.json 拆成 data/json/i18n/<14 语言>.json，
#   拍平后落成 items/<lang>.json ⇒ 两处都错：
#     ① kb_lib.load_i18n 的新布局判据是 items/i18n/ **目录** ⇒ 找不到，抛 FileNotFoundError；
#     ② Sources.__init__ 遍历 IDIR 时会把 zh.json/de.json 当成**物品表**载入（污染 items）。
#   顶层文件（Mods.json 等）仍然平铺在 items/ 下，行为不变。
with zipfile.ZipFile(Z_ITEMS) as archive:
    prefix = zip_root(archive) + "data/json/"
    members = (
        (info, info.filename.removeprefix(prefix))
        for info in archive.infolist()
        if info.filename.startswith(prefix) and info.filename.endswith(".json")
    )
    print("items json extracted: %d" % extract_zip_members(archive, BASE, "items", members))

# --- pep: Export*.json + dict.zh/en/tc + languages.csv ---
with zipfile.ZipFile(Z_PEP) as archive:
    prefix = zip_root(archive)
    members = []
    for info in archive.infolist():
        if not info.filename.startswith(prefix):
            continue
        name = info.filename.rsplit("/", 1)[-1]
        if (name.startswith("Export") and name.endswith(".json")) or name in (
            "dict.zh.json",
            "dict.en.json",
            "dict.tc.json",
            "languages.csv",
            "index.d.ts",
        ):
            members.append((info, name))
    print("pep extracted: %d" % extract_zip_members(archive, BASE, "pep", members))
print("elapsed %.1fs" % (time.time() - t0))
