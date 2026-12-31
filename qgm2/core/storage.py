"""SQLite 存储门面。

对外继续暴露 SQLiteStore；真正的连接/schema 在 base_repository.py，各业务表
按领域拆在同目录的 repositories/ 下，方法名保持不变以兼容现有调用与测试。"""
from __future__ import annotations

import sqlite3

from .repositories.base_repository import BaseRepository, SCHEMA_VERSION, StorageUnavailable
from .repositories.template_repository import TemplateRepository
from .repositories.group_repository import GroupRepository
from .repositories.member_repository import MemberRepository
from .repositories.lexicon_repository import LexiconRepository
from .repositories.moderation_repository import ModerationRepository



class SQLiteStore(
    BaseRepository,
    TemplateRepository,
    GroupRepository,
    MemberRepository,
    LexiconRepository,
    ModerationRepository,
):
    """类 SQLiteStore：storage 模块的数据/业务对象。"""
    pass
