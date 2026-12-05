# 架构说明

> 本文只描述当前模块结构与约束，不记录重构历史、阶段计划或路线图。  
> 目标：精简、易维护、易扩展；稳定优先，低配服务器可长期运行，不拖慢 AstrBot 主进程。

## 一、分层结构

（硬约束，测试守护）

```mermaid
flowchart TD
    MAIN[main.py<br/>入口与薄壳] --> COMMANDS[commands/<br/>命令解析与分发]
    MAIN --> WEB[web/<br/>Web API 注册]
    MAIN --> FEATURES[features/<br/>垂直业务切片]
    MAIN --> COMPAT[compat/<br/>宿主兼容补丁]
    FEATURES --> INTEGRATIONS[integrations/<br/>QQ API / 日志出口]
    FEATURES --> KERNEL[kernel/<br/>存储 / 文本 / 基础设施]
    INTEGRATIONS --> KERNEL
```

```
main.py            # 入口与薄壳：装饰器 + 生命周期，不写业务
qgm/
  commands/        # 命令解析、路由、运行观测
  web/             # Web API 注册与路由表
  compat/          # AstrBot / botpy 兼容补丁
  kernel/          # 纯工具/基础设施：禁止 import features、integrations、main
  integrations/    # QQ API、日志出口：只依赖 kernel
  features/        # 垂直切片：admin / approval / audit / config / groups / kick /
                   #              lexicon / members / mute / records / status / templates
```

1. **features 之间不得互相 import**；共享能力下沉 kernel，或经 `Deps` 注入。
2. `qgm` 内禁止 `import main`；`main.py` 负责装配 `qgm.commands` / `qgm.web` / `qgm.features`。
3. 业务落盘只走 `qgm/kernel/storage.py` 的原子写，禁止各处 `open(..., "w")`。
4. 日志统一走 `plugin_logger` + 上下文注入，不新增裸 `logging`。
5. `metadata.yaml` 的 `author` / `name` / `version` **保持不变**（市场身份），入口 `main.py`、包根结构不动。

已落地的守卫在 `tests/test_architecture.py`：
- kernel 依赖检查、qgm 禁 import main、原子写唯一实现、`main.py` 行数棘轮（只许下调）。

## 二、测试与守卫

`tests/test_loader_harness.py` 按 AstrBot 的方式 `QQGroupManager(context=..., config=...)` 真实构造插件，
验证：Star 子类、构造签名、63 个 Web API 只注册一次、处理器可调用、`terminate()` 不抛异常。
数据目录指向临时目录，不联网。搬迁类内部方法时必须跑这一组。

## 三、性能约束

- 主消息路径**零新增落盘**；统计类走短 TTL 缓存。
- 词库 / 拼音表 / 变体索引**按需构建**，不在启动时全量加载。
- 禁止事件循环内同步阻塞（`requests`、`time.sleep`、大文件读写）；重活 `asyncio.to_thread`。
- 并发预算：模型 3 / 动作 2 / JSONL 追加 1，全部带超时与放弃路径。
- 重构每个阶段对比：启动耗时、常驻内存、单次决策 p95；**退化即停**。

## 四、扩展点

**新增检测维度**（不改 pipeline）：

```python
from qgm.features.audit import detectors

class SpamScore:
    name = "spamscore"
    async def detect(self, ctx):
        # ctx: group / rep / settings / verdict / host
        score = await some_check(ctx["rep"])
        if score > 0.8:
            return detectors.Evidence(name=self.name, violation=True,
                                      severity="medium", confidence=score,
                                      category="spam", detail="外部风控打分")
        return None

detectors.register(SpamScore())   # 注册即生效
```

规则：
- 注册表默认空 → 零开销、零行为变化；
- 合并**只增强不削弱**（不能把已有违规判成无违规）；
- 单个 detector 异常只记 warning，不影响本次判定。

**追加处置动作**（例如记分、外部审计工单）：

```python
from qgm.features.audit import actions

class AuditTicket:
    name = "ticket"
    async def apply(self, ctx):      # ctx: group / rep / verdict / result / settings / host
        await create_ticket(ctx["result"])
        return {"ok": True}

actions.register(AuditTicket())
```

动作在处罚执行后、落记录前运行；异常隔离，不影响主处罚。

## 日志约定

- 输出统一走 `astrbot.api.logger`；`LogBuffer` 只作为 Handler 挂载
- 格式：`[组件][动作] key=value`
- 级别：
  - ERROR：数据损坏/丢失、核心链路不可用
  - WARNING：可恢复但需要关注：重试后失败、模型解析失败、适配器降级
  - INFO：生命周期、备份、审批、处罚、降级策略
  - DEBUG：正常流程、缓存命中、预期跳过
- 不打印 token、cookie、完整 OpenID、完整消息原文；ID 只保留前 6 后 4
- 预期跳过不用 WARNING，同一降级不重复刷屏

## 五、边界

- 不引入 DI 框架 / ORM / 事件总线 / 微服务；
- 不为解耦把代码拆成大量 <200 行的小文件；
- 不在重构 PR 里夹带行为变更（bugfix 单独 commit）；
- 不重写前端框架，不做动态插件加载。
