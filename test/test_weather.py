from tools.weather import get_weather

# 测试几个城市
print(get_weather("北京"))
print(get_weather("上海"))
print(get_weather("London"))
print(get_weather("不存在的城市名"))