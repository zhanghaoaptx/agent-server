# 环境变量读取
import os
from dotenv import load_dotenv

# 默认不覆盖同名已有环境变量
load_dotenv()

# 国内访问 Hugging Face 使用镜像（需在加载模型前生效）
os.environ.setdefault("HF_ENDPOINT", os.getenv("HF_ENDPOINT", "https://hf-mirror.com"))

class Settings:
    DASHSCOPE_API_KEY: str = os.getenv("DASHSCOPE_API_KEY", "") # 大模型API密钥，获取不到则使用空字符串
    MODEL_NAME: str = "qwen-plus" # 大模型名称，默认使用qwen-plus
    HF_ENDPOINT: str = os.environ["HF_ENDPOINT"]

settings = Settings()