# mcp_server.py
from fastmcp import FastMCP
import requests
from tools.constants import get_weather_desc

mcp = FastMCP("Enterprise-Tools")

@mcp.tool()
def get_weather(city: str) -> str:
    """获取指定城市的真实天气情况"""
    try:
        geo_res = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "zh"}, timeout=5
        ).json()
        
        if not geo_res.get("results"):
            return f"抱歉，找不到城市「{city}」的位置信息。"
        
        loc = geo_res["results"][0]
        w_res = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": loc["latitude"], "longitude": loc["longitude"],
                "current": "temperature_2m,weather_code,wind_speed_10m",
                "timezone": "auto"
            }, timeout=5
        ).json()
        
        current = w_res["current"]
        desc = get_weather_desc(current["weather_code"])
        return f"{loc['name']}：{desc}，{current['temperature_2m']}°C，风速 {current['wind_speed_10m']}km/h"
    except Exception as e:
        return f"天气查询失败: {str(e)}"

@mcp.tool()
def get_stock_price(symbol: str) -> str:
    """获取指定美股公司的当前股价"""
    symbol = symbol.upper()
    
    # 🌟 方案 1：尝试国内极速的新浪财经接口（最稳定，无墙）
    try:
        # 美股代码在新浪通常需要加 gb_ 前缀（例如苹果 AAPL 就是 gb_aapl）
        url = f"https://hq.sinajs.cn/list=gb_{symbol.lower()}"
        headers = {
            "Referer": "https://finance.sina.com.cn", # 新浪接口必须带 Referer
            "User-Agent": "Mozilla/5.0"
        }
        res = requests.get(url, headers=headers, timeout=5)
        res.encoding = 'gbk' # 新浪默认是 gbk 编码
        
        # 返回格式如：var hq_str_gb_aapl="苹果公司,190.53,2023-10-25 16:00:00";
        parts = res.text.split('="')
        if len(parts) > 1:
            data = parts[1].split(",")
            if len(data) > 1:
                price = data[1]
                return f"{symbol}（通过新浪财经实时数据）当前股价：${price} USD"
    except Exception as e:
        print(f"新浪股票接口请求失败，准备降级到雅虎: {e}")
        
    # 🌟 方案 2（降级备用）：如果新浪失败，再尝试雅虎接口
    try:
        res = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}", timeout=5
        ).json()
        price = res["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return f"{symbol}（通过 Yahoo 备用数据）当前股价：${price} USD"
    except Exception as e:
        pass

    # 🌟 方案 3（最终兜底）：都挂了，给用户一个体面的回复
    return f"抱歉，由于金融接口网络波动，暂时无法获取 {symbol} 的实时股价，请稍后再试。"

if __name__ == "__main__":
    mcp.run(transport="stdio")