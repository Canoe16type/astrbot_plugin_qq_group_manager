"""模板链路聚合 mixin（兼容入口），实际实现拆在 template_sending / appeal_button 中。"""

from __future__ import annotations

from .template_sending_mixin import TemplateSendingMixin
from .appeal_button_mixin import AppealButtonMixin

class TemplateSenderMixin(TemplateSendingMixin, AppealButtonMixin):
    """类 TemplateSenderMixin：template_sender_mixin 模块的数据/业务对象。"""
    pass
