"""兼容 shim：实现已迁到 qgm.integrations.plugin_logger，旧导入路径保持不变。"""

import sys as _sys

try:  # 以包方式加载（AstrBot）
    from .qgm.integrations import plugin_logger as _impl
except ImportError:  # 非包加载（插件目录在 sys.path）；仍需 astrbot 已安装
    from qgm.integrations import plugin_logger as _impl

_sys.modules[__name__] = _impl
