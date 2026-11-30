# tools/constants.py
"""
WMO 天气代码字典表
参考：https://open-meteo.com/en/docs
"""
from enum import Enum

class WeatherCode(Enum):
    CLEAR = 0
    MAINLY_CLEAR = 1
    PARTLY_CLOUDY = 2
    OVERCAST = 3
    FOG = 45
    DEPOSITING_RIME_FOG = 48
    DRIZZLE_LIGHT = 51
    DRIZZLE_MODERATE = 53
    DRIZZLE_DENSE = 55
    RAIN_SLIGHT = 61
    RAIN_MODERATE = 63
    RAIN_HEAVY = 65
    SNOW_FALL_SLIGHT = 71
    SNOW_FALL_MODERATE = 73
    SNOW_FALL_HEAVY = 75
    RAIN_SHOWERS_SLIGHT = 80
    RAIN_SHOWERS_MODERATE = 81
    RAIN_SHOWERS_VIOLENT = 82
    THUNDERSTORM = 95

# 字典映射表，供业务代码使用
WEATHER_DESC_MAP = {
    WeatherCode.CLEAR.value: "晴朗",
    WeatherCode.MAINLY_CLEAR.value: "大部晴朗",
    WeatherCode.PARTLY_CLOUDY.value: "多云",
    WeatherCode.OVERCAST.value: "阴天",
    WeatherCode.FOG.value: "有雾",
    WeatherCode.DEPOSITING_RIME_FOG.value: "雾凇",
    WeatherCode.DRIZZLE_LIGHT.value: "小毛毛雨",
    WeatherCode.DRIZZLE_MODERATE.value: "毛毛雨",
    WeatherCode.DRIZZLE_DENSE.value: "大毛毛雨",
    WeatherCode.RAIN_SLIGHT.value: "小雨",
    WeatherCode.RAIN_MODERATE.value: "中雨",
    WeatherCode.RAIN_HEAVY.value: "大雨",
    WeatherCode.SNOW_FALL_SLIGHT.value: "小雪",
    WeatherCode.SNOW_FALL_MODERATE.value: "中雪",
    WeatherCode.SNOW_FALL_HEAVY.value: "大雪",
    WeatherCode.RAIN_SHOWERS_SLIGHT.value: "小阵雨",
    WeatherCode.RAIN_SHOWERS_MODERATE.value: "阵雨",
    WeatherCode.RAIN_SHOWERS_VIOLENT.value: "强阵雨",
    WeatherCode.THUNDERSTORM.value: "雷暴"
}

def get_weather_desc(code: int) -> str:
    """根据 WMO 代码获取中文天气描述"""
    return WEATHER_DESC_MAP.get(code, "未知天气")