"""运行链路聚合 mixin，组合消息、模板、申诉按钮、QQ 事件等实现；main 只需继承这里。"""
from .message_pipeline_mixin import MessagePipelineMixin
from .template_sender_mixin import TemplateSenderMixin
from .qq_events_mixin import QQEventsMixin


class RuntimeMixin(MessagePipelineMixin, TemplateSenderMixin, QQEventsMixin):
    """类 RuntimeMixin：runtime_mixin 模块的数据/业务对象。"""
    pass
