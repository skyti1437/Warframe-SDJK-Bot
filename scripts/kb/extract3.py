# -*- coding: utf-8 -*-
"""从 worldstate-data 与 drop-data 中提取本次补充所需的文件。

目录由环境变量指定（见 kb_lib.py 头部注释）：WF_KB_DATA=解包数据目录，
WF_KB_SRC=数据包 zip 所在目录；两者缺一即报错退出。
"""

import zipfile

from kb_lib import extract_zip_members, find_zip, kb_data_dir, zip_root

BASE = kb_data_dir()
WSD = find_zip("warframe-worldstate-data")
DROP = find_zip("warframe-drop-data")
want1 = [
    "archonShards",
    "steelPath",
    "sortieData",
    "synthTargets",
    "fissureModifiers",
    "missionTypes",
    "syndicatesData",
    "factionsData",
    "solNodes",
    "arcanes",
]
with zipfile.ZipFile(WSD) as archive:
    prefix = zip_root(archive) + "data/"
    outputs = {
        f"{prefix}{source_dir}{name}.json": f"{language}_{name}.json"
        for name in want1
        for source_dir, language in (("", "en"), ("zh/", "zh"))
    }
    members = (
        (info, outputs[info.filename]) for info in archive.infolist() if info.filename in outputs
    )
    print("wsd extracted: %d" % extract_zip_members(archive, BASE, "wsd", members))

with zipfile.ZipFile(DROP) as archive:
    prefix = zip_root(archive) + "data/"
    outputs = {
        prefix + name: name
        for name in ("all.json", "all.slim.json", "missionRewards.json", "syndicates.json")
    }
    members = (
        (info, outputs[info.filename]) for info in archive.infolist() if info.filename in outputs
    )
    extract_zip_members(archive, BASE, "drop", members)
print("drop extracted ok")
