import requests
from .constants import get_weather_desc  # 🌟 引入常量字典

def get_weather(city: str) -> str:
    try:
        # 1. 查经纬度 (代码不变)
        geo_url = "https://geocoding-api.open-meteo.com/v1/search"
        geo_params = {"name": city, "count": 1, "language": "zh", "format": "json"}
        geo_res = requests.get(geo_url, params=geo_params, timeout=5)
        geo_data = geo_res.json()

        if not geo_data.get("results"):
            return f"抱歉，找不到城市「{city}」的位置信息。"

        location = geo_data["results"][0]
        lat = location["latitude"]
        lon = location["longitude"]
        city_name = location.get("name", city)

        # 2. 查当前天气 (代码不变)
        weather_url = "https://api.open-meteo.com/v1/forecast"
        weather_params = {
            "latitude": lat, "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "timezone": "auto"
        }
        weather_res = requests.get(weather_url, params=weather_params, timeout=5)
        weather_data = weather_res.json()

        current = weather_data.get("current", {})
        temp = current.get("temperature_2m")
        humidity = current.get("relative_humidity_2m")
        wind_speed = current.get("wind_speed_10m")
        weather_code = current.get("weather_code")

        # 🌟 用字典表替换写死的逻辑
        weather_desc = get_weather_desc(weather_code)

        return (
            f"{city_name}当前天气：{weather_desc}，"
            f"气温 {temp}°C，相对湿度 {humidity}%，"
            f"风速 {wind_speed} km/h。"
        )

    except requests.Timeout:
        return "天气查询超时，请稍后重试。"
    except Exception as e:
        print(f"天气查询异常: {e}")
        return f"查询「{city}」天气时出现错误，请稍后再试。"