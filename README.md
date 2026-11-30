# agent-server

本地知识库检索加上工具调用的聊天接口。启动时加载一份考勤手册，`POST /api/chat` 以 SSE 流式返回答案。

## 环境

需要 Python 3.12。依赖写在 `requirements.txt`，密钥写在 `.env`（不要提交）。

本机系统 Python 是 3.9，虚拟环境用的是单独安装的 3.12。已经建好的环境直接激活即可：

```bash
source venv/bin/activate
```

如果要重建环境：

```bash
uv python install 3.12
uv venv venv --python 3.12
./venv/bin/python -m ensurepip --upgrade
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

把 `.env` 里的 `DASHSCOPE_API_KEY` 换成自己的通义千问密钥。`HF_ENDPOINT` 默认走 Hugging Face 镜像，方便国内下载 embedding 模型。

## 启动

```bash
python main.py
```

服务监听 `http://127.0.0.1:8000`。
