# System Lifecycle Agent · 系统设计文档 v1.0

> **从 CI/CD Agent → System Lifecycle Agent 的进化**
>
> 本质：一个「让系统学会自愈的训练环境」，而非一个 CI/CD 工具。
>
> Chaos Agent（注入故障）↔ SRE Agent（诊断修复）↔ Scoring Engine（打分评级）
>
> 三个子系统对抗协作，产出可量化、可复现的系统韧性评分。

---

## 0. 核心命题

```
传统 CI/CD 问：deploy 是否成功？
本系统问：     系统在真实扰动下还能不能恢复？

传统 On-Call 问：人工怎么修？
本系统问：     Agent 能不能自动修？修得有多快？修得好不好？
```

**这不是 CI/CD 工具，这是生产系统免疫力训练平台。**

---

## 1. 三层架构

```
                    ┌──────────────────────────────┐
                    │      Scoring Engine          │
                    │  系统韧性评分 + 统计报告       │
                    │  Success Rate / MTTR /       │
                    │  Blast Radius / Score        │
                    └──────────────┬───────────────┘
                                   │ 读 metrics + logs
         ┌─────────────────────────┼─────────────────────────┐
         │                         │                         │
┌────────▼────────┐     ┌──────────▼──────────┐     ┌───────▼────────┐
│  Chaos Agent    │     │  Kubernetes Sandbox │     │  SRE Agent     │
│                  │────▶│                      │────▶│                 │
│  注入故障：      │     │  staging 环境        │     │  诊断 + 修复：  │
│  - OOM          │     │  (可重置沙箱)         │     │  - 拉 metrics  │
│  - 网络分区     │     │                      │     │  - 读 logs     │
│  - 磁盘满       │     │  被观测目标系统        │     │  - 改配置      │
│  - 配置错误     │     │                      │     │  - 重启服务    │
│  - 级联故障     │     └──────────────────────┘     │  - 切流量      │
└─────────────────┘                                  └────────────────┘
```

---

## 2. 为什么是「对抗系统」而非「监控修补工具」

| 维度 | 传统 SRE 工具 | 本系统 |
|------|-------------|--------|
| 故障来源 | 等待真实故障发生 | Chaos Agent **主动注入**已知+未知故障 |
| 修复方式 | 人工跑 runbook | SRE Agent **对抗性自主修复** |
| 验证方式 | 修完看告警是否消失 | Scoring Engine **量化评分** |
| 学习能力 | 人从事故中学习 | **Agent 从对抗中学习**（future） |
| 可重复性 | 不可复现历史故障 | **故障场景可精确复现** |
| 演示价值 | 看监控面板 | **看双 Agent 对抗 + 自动修复时间线** |

核心区别：**Chaos Agent 不是"破坏者"，是"教练"**。它的目标是让 SRE Agent 变强，不是搞死系统。

---

## 3. 三个子系统详细设计

### 3.1 Chaos Agent（故障注入引擎）

#### 设计原则

- ❌ 不是随机搞破坏（那没用）
- ✅ 按**故障场景谱**阶梯式注入（从简单到复杂）
- ✅ 每次注入有明确目标：「测试 SRE Agent 能否修复 X 类故障」
- ✅ 注入后等待固定窗口（如 60s），观察 SRE Agent 是否恢复
- ✅ 每次注入后自动 clean 沙箱，保证隔离

#### 故障场景谱（MVP → Product）

##### MVP（1 周）：单点故障 × 5 类

| ID | 故障类型 | 注入方式 | 预期修复方式 | 难度 |
|----|---------|---------|-------------|------|
| F1 | **OOMKilled** | 调低 pod memory limits → Kubernetes OOM | `set_resource_limits(memory=2x)` + `restart` | ⭐ |
| F2 | **端口冲突** | 启动占位容器绑定目标端口 | `docker_stop` 冲突容器 | ⭐ |
| F3 | **错误配置** | 注入错误 env var（如 `DB_HOST=invalid`） | 识别错误 → 修正 env → restart | ⭐⭐ |
| F4 | **CPU 节流** | 设 CPU limits=10m → 响应超时 | `set_resource_limits(cpu=2x)` + `restart` | ⭐⭐ |
| F5 | **磁盘 I/O 慢** | 注入 disk latency（fio / stress-ng） | 检测 → 清理 / 扩容 | ⭐⭐⭐ |

##### Product（2-3 周）：多服务 + 级联故障

| ID | 故障类型 | 注入方式 | 复杂度 |
|----|---------|---------|--------|
| F6 | **网络分区** | NetworkPolicy 阻断 pod 间通信 | 多服务 |
| F7 | **DNS 故障** | CoreDNS 故障 → 服务无法解析 | 级联 |
| F8 | **DB 连接耗尽** | 伪造大量连接 → pool 满 | 级联 |
| F9 | **部分失败** | 2/3 副本 crash → 剩下 1 存活 | 部分失败 |
| F10 | **级联故障** | DB down → API error → 前端 502 | 级联链 |

##### Advanced（未来）：自适应故障

- 根据上次评分自动选择「刚好没修好」的故障难度
- 同类型故障变体（参数不同）
- 混合故障（同时注入 2–3 个故障）

#### Chaos Agent 流程

```python
def chaos_run(scenario_id: str, target_namespace: str):
    """
    1. 验证沙箱干净（check sandbox health）
    2. 备份当前配置（undo snapshot）
    3. 注入故障
    4. 等待 T_wait（60s）
    5. 检查：SRE Agent 是否已修复？
    6. 记录结果
    7. 清理沙箱（恢复初始状态）
    """
```

---

### 3.2 SRE Agent（自愈引擎）

#### 设计原则

- **规则层优先**：已知故障（OOM/端口冲突/配置错误）走确定性规则 → 零 LLM 成本
- **LLM 兜底**：未知 / 复杂故障（级联、部分失败）走 Agent 综合诊断
- **安全阀**：危险操作（删数据、缩容到 0）标记 → 人工确认
- **可观测**：每一步都发事件到 Web UI

#### 三层修复策略（成本从低到高）

```
故障信号 → ┌─ L1: 规则匹配（免费，< 1s）
           │   命中 → 自动修复 → verify → 报告
           │
           └─ L2: LLM Agent（< $0.01/次）
               未命中 → Agent 拉 metrics/logs/events → 诊断 → 修复
               │
               └─ L3: 人工升级（无自动修复）
                   修复失败 3 次 或 高危操作 → 发通知
```

#### SRE Agent 工具集

| 工具 | 作用 | 成本 |
|------|------|------|
| `read metrics` | Prometheus API：CPU/mem/disk/QPS/latency | 免费 |
| `read logs` | Loki / kubectl logs | 免费 |
| `read events` | kubectl get events | 免费 |
| `read config` | 读 Deployment / ConfigMap / Secret | 免费 |
| `set_limits` | 改 CPU/memory limits + requests | 免费 |
| `patch_env` | 补 env vars → Deployment | 免费 |
| `restart` | rollout restart | 免费 |
| `scale` | 调 replicas | 免费 |
| `clean_disk` | 清日志 / docker prune | 免费 |
| `cert_renew` | 续期证书 | 免费 |
| `traffic_switch` | 切流量到备用 | 免费 |
| `diagnose` | LLM 综合分析（仅未知故障） | ~$0.005 |

#### 成本对比

```
CI/CD Agent（现）：每次 deploy 0–1 次 LLM 调用（仅失败时）
SRE Agent（新）：每次故障 0–1 次 LLM 调用（仅未知故障时）

Chaos + SRE 双 Agent：
  最差场景：10 轮 × 2 Agent × $0.005 = $0.10/次演练
  正常场景：10 轮 × 0 Agent（全部规则命中）= $0.00/次演练
```

**成本可控的关键**：Chaos Agent 不调 LLM（纯规则引擎），SRE Agent 80% 故障走 L1 规则。

---

### 3.3 Scoring Engine（韧性评分引擎）

#### 评分维度

```python
@dataclass
class ResilienceScore:
    # 基础指标
    total_scenarios: int           # 总演练次数
    detected: int                  # 成功检测到故障
    recovered: int                 # 成功恢复
    recovery_rate: float           # 恢复率 = recovered / detected

    # 时间指标
    avg_detection_time_s: float    # 平均检测耗时
    avg_recovery_time_s: float     # 平均修复耗时 (MTTR)

    # 影响面指标
    avg_blast_radius: str          # "low" | "medium" | "high"
    cascading_prevented: int       # 防止了级联的次数

    # 综合评分 (0–100)
    score: float                   # 加权计算

    # 成本
    total_llm_calls: int           # LLM 调用总次数
    total_llm_cost_estimate: float # 估算成本 ($)
```

#### 评分算法

```python
def calculate_score(s: ScoringData) -> float:
    """
    综合评分 = 恢复率 × 40 + 响应速度 × 25 + 自动化率 × 20 + 成本分 × 15

    恢复率分 (40%)：recovery_rate × 40
    响应速度分 (25%)：baseline 60s 为及格线，< 30s 满分
        30 - min(avg_recovery_time_s, 300) / 10
    自动化率 (20%)：(1 - manual_escalation_rate) × 20
    成本分 (15%)：LLM 调用越少越高
        15 - min(total_llm_calls / max_scenarios * 15, 15)
    """
```

#### 报告输出

```markdown
# 系统韧性评估报告

## 概览
- **评分**：72/100（良好）
- **恢复率**：85%（17/20 恢复成功）
- **平均修复时间**：38s
- **自动修复率**：80%（规则 12 次 + LLM 4 次 + 人工 4 次）
- **LLM 成本**：$0.03

## 故障类型统计
| 故障类型 | 注入 | 检测 | 恢复 | 平均耗时 |
|---------|------|------|------|---------|
| OOM     | 5    | 5    | 5    | 12s     |
| 端口冲突 | 5    | 5    | 5    | 8s      |
| 配置错误 | 5    | 5    | 4    | 45s     |
| 网络分区 | 3    | 2    | 1    | 120s    |
| 级联故障 | 2    | 2    | 0    | —       |

## 薄弱环节
- 网络分区检测延迟过高（60s+）
- 级联故障恢复率 0%（需人工介入）

## 建议
1. 增加网络分区检测心跳频率
2. 级联故障场景需要预置 runbook
```

---

## 4. 三个版本规划

### V1: MVP（1 周）

**目标**：跑通双 Agent 对抗循环，5 类单点故障，10 次可重复演练

#### 代码量估算

| 模块 | 行数 | 说明 |
|------|------|------|
| `agent/` | 0 | **复用** CI/CD 项目 |
| `pipeline/` | 0 | **复用** |
| `envs/` | 0 | **复用** |
| `tools/_subprocess.py` | 0 | **复用** |
| `tools/domain_tools.py` | ~300 | 6 个新领域工具 |
| `chaos/engine.py` | ~200 | 故障注入引擎 |
| `sre/rules.py` | ~200 | L1 规则层（5 类故障） |
| `sre/diagnose.py` | ~100 | Agent 诊断编排 |
| `scoring/engine.py` | ~150 | 评分计算 + 报告生成 |
| `demo.py` | ~100 | CLI 入口 |
| `server/` | ~100 | Web UI 适配 |
| **总计** | **~1150** | |

#### MVP 验收标准

```bash
# 单次对抗演练
python demo.py --scenario oom --rounds 1

# 10 轮连续对抗（可复现）
python demo.py --scenario all --rounds 10

# 输出韧性评分
python demo.py --report

# 预期输出：
#   Total scenarios: 50 (5 fault types × 10 rounds)
#   Recovery rate: 80%+
#   MTTR: < 60s
#   LLM calls: < 5 (95% 规则命中)
#   Cost: < $0.05
```

### V2: Product（2–3 周）

**目标**：多服务拓扑、级联故障、Runbook 自动化、Incident Replay

#### 新增内容

| 模块 | 新增行数 |
|------|---------|
| 多服务拓扑定义（ci-hello + postgres + redis） | ~200 |
| 级联故障注入（netpol / DB 连接耗尽） | ~200 |
| Runbook 模板引擎 | ~200 |
| Incident Replay（录播 + 重放） | ~150 |
| "韧性评分 2.0"（MTTR / Blast Radius） | ~100 |
| 多轮对抗统计面板 | ~150 |
| **总计** | **~1000** |

#### Product 验收标准

- 3 服务拓扑（API + DB + Cache）
- 10 类故障场景
- Runbook 自动匹配 + 执行
- Incident Replay：可以重放一次真实的故障流程
- 韧性评分自动化

### V3: Advanced（未来）

- 自适应故障难度（根据上次评分动态调整）
- 从历史故障中学习（向量检索相似事件）
- 与企业监控系统集成（Prometheus + Grafana webhook）
- 自动生成"系统改进建议"（降分项 → 修什么能提分）
- CI/CD 联动：每次部署前自动跑对抗演练，评分不通过阻止上线

---

## 5. 与 CI/CD 项目的进化关系

```
                    CI/CD Agent
                         │
        ┌────────────────┼────────────────┐
        ▼                ▼                ▼
   build 成功        deploy 成功       verify 通过
        │                │                │
        └────────────────┴────────────────┘
                         │
                         ▼
              System Lifecycle Agent
                         │
        ┌────────────────┼────────────────┐
        ▼                ▼                ▼
   Chaos Agent       SRE Agent      Scoring Engine
   (注入故障)       (诊断修复)       (韧性评分)
```

**CI/CD 管"生"，Chaos+SRE 管"活"，Scoring 管"好不好"。**

---

## 6. 关键设计决策

### 6.1 为什么是「对抗」而非「测试」

| 测试系统 | 对抗系统 |
|---------|---------|
| 人写测试用例 | Chaos Agent **生成**故障 |
| 断言：预期结果 | SRE Agent **自主决策**修复 |
| 一次性执行 | **反复对抗**，分数提升 |
| 报告 pass/fail | **量化评分 + 趋势** |

### 6.2 为什么 Chaos Agent 不调 LLM

Chaos Agent 的任务是「精确注入已知故障」，不需要创造力。它需要的是：
- 故障注入的精确性（参数可控）
- 清理的可靠性（不留下脏状态）
- 注入顺序的智能性（按场景谱阶梯递进）

这些都是纯代码逻辑，LLM 在这里**只会增加不确定性和成本**。

### 6.3 为什么沙箱隔离是硬要求

每个故障场景必须在**独立、可重置的沙箱**中执行：
- Docker Compose（MVP）或 K8s namespace（Product）
- 每轮对抗前后自动 `docker-compose down && up` 或 `kubectl delete ns && create ns`
- 失败的修复不允许影响下一轮

---

## 7. 技术选型

| 维度 | 选择 | 理由 |
|------|------|------|
| 语言 | Python 3.11+ | 与 CI/CD 项目一致 |
| LLM | DeepSeek（你已接入） | 便宜、够用 |
| Agent 核心 | 复用 `agent/core.py` | ReAct loop 零改动 |
| Pipeline | 复用 `pipeline/` 基类 | Stage / Runner / Events 全复用 |
| 沙箱 | Docker Compose（MVP） / K8s namespace（Prod） | 可重置 |
| Web UI | 复用 `server/` FastAPI 骨架 | 事件类型 + 前端换 |
| 前端 | 同上 3 栏布局 | 左：战情面板 中：对抗时间线 右：韧性雷达 |

---

## 8. 风险与缓解

| 风险 | 缓解 |
|------|------|
| Chaos Agent 逻辑不严谨 → demo 玩具 | 每个故障场景独立测试注入+清理，10 轮可重复验证 |
| 双 Agent 循环 → LLM 成本爆炸 | 规则层覆盖 80% 故障，LLM 仅未知故障调 1–2 次 |
| 评分流于形式 | 从真实恢复数据中计算，不人工干预 |
| 沙箱隔离不足 → 故障泄漏 | Docker Compose 独立网络 + 每轮完整重建 |
| Web UI 太简单 | 沿用 CI/CD 项目已验证的 WebSocket + 事件流架构 |

---

## 9. 项目结构

```
system-lifecycle-agent/
├── DESIGN.md              ← 本文档（完整设计）
├── PRD.md
├── 汇报手册.md
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
│
├── demo.py                ← CLI 入口
├── serve.py               ← Web UI 启动
│
├── agent/                 ← 复用 CI/CD 项目（ReAct loop）
├── pipeline/              ← 复用 CI/CD 项目（Stage/Runner/Events）
├── envs/                  ← 复用 CI/CD 项目（bootstrap.py）
│
├── chaos/                 ← Chaos Agent（新增）
│   ├── engine.py          # 故障注入引擎
│   ├── scenarios.py       # 故障场景谱定义
│   └── sandbox.py         # 沙箱管理（docker-compose / ns）
│
├── sre/                   ← SRE Agent（新增）
│   ├── rules.py           # L1 规则层
│   ├── diagnose.py        # Agent 诊断编排
│   └── verify.py          # 修复后验证
│
├── scoring/               ← 评分引擎（新增）
│   ├── engine.py          # 计算 + 统计
│   └── report.py          # Markdown 报告生成
│
├── tools/                 ← 领域工具（新增）
│   ├── metrics.py         # Prometheus API
│   ├── logs.py            # Loki / kubectl logs
│   ├── k8s_config.py      # 改 K8s 配置
│   ├── chaos_ops.py       # 故障注入操作
│   └── notification.py    # 通知发送
│
├── sandboxes/             ← 沙箱定义
│   ├── docker-compose.yml # MVP 沙箱
│   └── k8s/               # Product 沙箱
│
├── server/                ← Web UI（适配）
│   ├── app.py
│   └── static/
│
└── runs/                  ← 执行 trace + 报告
    └── reports/           # 每次演练的 Markdown 报告
```

## 10. 下一步

如果你说「写」，我按这个顺序：

1. **Day 1–2**：`chaos/engine.py` + `chaos/scenarios.py`（5 类故障 × 沙箱管理）
2. **Day 3–4**：`sre/rules.py` + `sre/diagnose.py`（规则层 + Agent 诊断）
3. **Day 5**：`scoring/engine.py`（评分 + 报告）
4. **Day 6**：`demo.py` + 10 轮连续演练验证
5. **Day 7**：Web UI 适配 + 汇报手册

---

*文档版本：2026-06-02 · V1.0 · 待评审*
