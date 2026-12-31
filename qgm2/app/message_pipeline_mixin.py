"""消息链路聚合 mixin（兼容入口），实际实现拆在 message_ingest / moderation 中。"""

from __future__ import annotations

from .message_ingest_mixin import MessageIngestMixin
from .moderation_mixin import ModerationMixin

class MessagePipelineMixin(MessageIngestMixin, ModerationMixin):
    """类 MessagePipelineMixin：message_pipeline_mixin 模块的数据/业务对象。"""
    pass
