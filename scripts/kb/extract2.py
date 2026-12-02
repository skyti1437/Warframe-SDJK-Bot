# -*- coding: utf-8 -*-
"""提取 warframe-items 的 config/*.json（damageTypes/polarities/relicGrades 等枚举表）。

目录由环境变量指定（见 kb_lib.py 头部注释）：WF_KB_DATA=解包数据目录，
WF_KB_SRC=数据包 zip 所在目录；两者缺一即报错退出。
"""

import os
import zipfile

from kb_lib import extract_zip_members, find_zip, kb_data_dir, zip_root

BASE = kb_data_dir()
ZI = find_zip("warframe-items")
with zipfile.ZipFile(ZI) as archive:
    prefix = zip_root(archive) + "config/"
    members = (
        (info, info.filename.rsplit("/", 1)[-1])
        for info in archive.infolist()
        if info.filename.startswith(prefix) and info.filename.endswith(".json")
    )
    extract_zip_members(archive, BASE, "cfg", members)
print("cfg:", os.listdir(os.path.join(BASE, "cfg")))
