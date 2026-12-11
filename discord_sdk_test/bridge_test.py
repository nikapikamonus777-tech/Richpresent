import ctypes
import time

bridge = ctypes.CDLL("./libdiscord_bridge.so")

bridge.discord_start.argtypes = [ctypes.c_uint64]
bridge.discord_start.restype = ctypes.c_bool

bridge.discord_update.argtypes = [
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_uint64
]
bridge.discord_update.restype = ctypes.c_bool

bridge.discord_clear.argtypes = []
bridge.discord_stop.argtypes = []

print("Запускаем Discord SDK...")

if not bridge.discord_start(1576730250266546318):
    print("Не удалось запустить SDK")
    exit()

print("SDK запущен!")

start_time = int(time.time() * 1000)

result = bridge.discord_update(
    b"CustomPresence Test",
    b"Testing official Discord SDK",
    b"https://i.ibb.co/jPp5Z3GL/image.jpg",
    start_time
)

print("Результат отправки:", result)
print("Проверяем Discord в течение 30 секунд...")

time.sleep(30)

bridge.discord_clear()
bridge.discord_stop()

print("Тест завершён!")