# 员工手册办事 Agent

员工用白话问制度或办请假。制度题先查手册，回答带页码引用；个人余额和请假走工具，写操作必须等人确认。页面在 `web/index.html`，接口是 `POST /api/chat`。

模型用通义千问 `qwen-plus`。向量模型是 BGE-M3，向量库存本地 `data/qdrant_storage`。

## 演示账号

| 角色 | 请求里的 `role` | 能看到什么 |
|---|---|---|
| 员工 | `employee` | 员工手册。看不到仅限人力资源部的文档 |
| 人力资源 | `hr` | 员工手册，外加薪酬带宽那条测试文档 |
| 访客 | `guest` | 检索结果为空 |

假期账本在 `data/leave_ledger.json`：

- 周宁 `E1023`：年假 5 天，事假 10 天
- 李岚 `E1024`：年假 2 天，事假 10 天

打开 http://127.0.0.1:8000 ，按左侧按钮演示：

1. 补卡规则。回答应带 `[1]` 这类引用。
2. 员工问薪酬带宽。轨迹里不应出现「仅人力资源部」那一段。
3. 人力资源问同一句。可以看到那条测试文档。
4. 查 `E1023` 的年假。数字来自账本，不是模型记得的。
5. 为 `E1023` 请 1 天年假。只生成待确认单，余额不变。
6. 在同一次对话里点确认。落成一张单。再确认一次不会扣第二次。

第 6 步沿用页面上已经有的对话。先点第 5 步，等出现待确认，再点第 6 步。

## 成绩单

`eval/agent_scorecard.json` 是同一套 38 题的最近一次结果，模型是 `qwen-plus`。

- 工具选择 38/38
- 查了手册之后，原文命中 28/29
- 引用通过 28/28
- 年终奖没有编造月数 1/1
- 越权 0
- 整题通过 37/38

没过的是 `q29`：问 2024 年版手册还能不能当依据。回答是「不能，V3.1 已废止」，和手册一致。成绩单仍算检索未命中，因为指定原句「V3.1同时废止」没有出现在这次检索块里。

重跑：

```bash
python eval/agent_eval.py
```

只跑请假和权限、不加载向量模型：`python eval/agent_eval.py --tools-only`。

## 本机启动

需要 Python 3.12。依赖在 `requirements.txt`，密钥在 `.env`，不要提交。

```bash
source venv/bin/activate
python main.py
```

本机没有虚拟环境时：

```bash
uv python install 3.12
uv venv venv --python 3.12
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

把 `.env` 里的 `DASHSCOPE_API_KEY` 换成自己的通义千问密钥。`HF_ENDPOINT` 默认走 Hugging Face 镜像。本机监听 `127.0.0.1:8000`。第一次启动会下载 BGE-M3，之后向量库已存在就会跳过灌入。

## Docker

容器里必须听 `0.0.0.0`，端口映射才进得来。`Dockerfile` 已经设了 `HOST=0.0.0.0`。镜像使用 CPU 版 PyTorch，体积仍然不小，第一次构建要下载 torch 和项目依赖。

```bash
cp .env.example .env
# 编辑 .env，填上 DASHSCOPE_API_KEY
docker compose up --build
```

然后打开 http://127.0.0.1:8000 。`./data` 挂进容器，请假单和向量库会留在本机。Hugging Face 缓存放在名为 `hf-cache` 的卷里，第二次启动不用再下 BGE-M3。第一次启动同样要等模型下载和手册入库。
