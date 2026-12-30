"""后台数据刷新。宿主负责创建、取消和等待，任务只处理各自的刷新与状态。"""

from .ranking import RankingTasks
from .snapshots import SnapshotTasks


class SourceTasks(RankingTasks, SnapshotTasks):
    """与宿主共用单个 client、后台状态表和请求预算。"""
