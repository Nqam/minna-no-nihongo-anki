# Формат файлов уроков (`lesson_XX.json`)

Каждый файл `data/lessons/lesson_XX.json` представляет собой JSON-массив объектов (по одному объекту на слово из урока).

## Схема записи

| Поле | Тип | Описание |
| --- | --- | --- |
| `word_id` | `string` | Уникальный стабильный ID слова (например, `"L34-001"`). Используется для генерации GUID в Anki, чтобы при обновлении колоды не терялся прогресс изучения. |
| `lesson` | `int` | Номер урока (`1..50`). |
| `index` | `int` | Порядковый номер слова внутри урока (`1..N`). |
| `word` | `string` | Слово на японском (с кандзи, если они есть в источнике). |
| `word_furigana` | `string` | HTML-разметка фуриганы для слова: `<ruby>漢字<rt>かんじ</rt></ruby>` (каждый кандзи должен быть обёрнут в `<ruby>`, окуригана и кана — снаружи). |
| `reading` | `string` | Чтение слова каной. |
| `meaning_ru` | `string` | Перевод слова на русский язык. |
| `sentence` | `string` | Пример предложения на японском (без HTML-тегов). |
| `sentence_furigana` | `string` | То же предложение с `<ruby>...</ruby>` на каждом кандзи. |
| `sentence_ru` | `string` | Перевод предложения на русский язык. |
| `audio_file` | `string` | Имя MP3-файла озвучки предложения (`mnh_l{lesson:02d}_{index:03d}_sent.mp3`). |
| `notes` | `string` | Краткая грамматическая или лексическая пометка (может быть `""`). |

## Как добавить новый урок (например, 34-й)

```bash
python scripts/extract_source.py --lessons 34 --edition 2
python scripts/extract_source.py --scaffold-template 34 --edition 2
# Заполните data/lessons/lesson_34.json
python scripts/validate_data.py --lesson 34
python scripts/generate_audio.py --lessons 1-34
python scripts/build_deck.py --lessons 1-34 --output dist/Minna_no_Nihongo_RU.apkg
```
