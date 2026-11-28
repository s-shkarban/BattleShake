# Battlesnake

Требуется Python 3.10 или новее.

```powershell
python -m pip install -r requirements.txt
python -m flask --app app run --host 0.0.0.0 --port 8000
```

Сервер слушает порт 8000. Маршрут `GET /` возвращает метаданные змейки, а `POST /move` принимает состояние игры и возвращает направление хода.
