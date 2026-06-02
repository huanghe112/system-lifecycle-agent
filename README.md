# System Lifecycle Agent

> Chaos Agent ↔ SRE Agent 对抗训练平台 + 韧性评分引擎。
>
> **输入**：一个故障场景 → **Chaos Agent 注入** → **SRE Agent 修复** → **评分**。
>
> - 设计：[DESIGN.md](./DESIGN.md)（完整系统设计）
> - 产品：[PRD.md](./PRD.md)
> - 汇报：[汇报手册.md](./汇报手册.md)

## 快速开始

```powershell
cd "system-lifecycle-agent"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY
```

## CLI 演示

```powershell
# 列出所有故障场景
python demo.py --list

# 单故障对抗
python demo.py --scenario oom

# 5 类故障 × 10 轮连续演练 + 报告
python demo.py --scenario all --rounds 10 --report
```

## Web UI

```powershell
python serve.py
# 浏览器 http://localhost:8765
```

## 架构

```
Chaos Agent ──注入故障──▶ K8s Sandbox ◀──诊断修复── SRE Agent
                                │
                          Scoring Engine
                          (恢复率 / MTTR / 成本)
```

三层自愈：规则（免费）→ LLM Agent（~$0.005/次）→ 人工升级。
