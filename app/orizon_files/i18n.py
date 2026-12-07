"""Tiny translation layer: English source strings, Russian table. Language comes from the environment."""
import os

def _detect():
    for var in ("ORIZON_FILES_LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "")
        if v:
            return "ru" if v.lower().startswith("ru") else "en"
    return "en"

LANG = _detect()

RU = {
    "Files": "Файлы",
    "Home": "Домашняя папка", "Desktop": "Рабочий стол", "Documents": "Документы", "Downloads": "Загрузки",
    "Pictures": "Изображения", "Music": "Музыка", "Videos": "Видео", "Trash": "Корзина",
    "Quick access": "Быстрый доступ", "Devices": "Устройства", "Computer": "Компьютер",
    "File system": "Файловая система",
    "Back": "Назад", "Forward": "Вперёд", "Up": "Вверх", "Refresh": "Обновить",
    "Search": "Поиск", "Search in this folder": "Поиск в этой папке", "Search in {name}": "Поиск: {name}",
    "New": "Создать", "Cut": "Вырезать", "Copy": "Копировать", "Paste": "Вставить", "Rename": "Переименовать",
    "Delete": "Удалить", "Sort": "Сортировка", "View": "Вид", "More": "Ещё",
    "Folder": "Папка", "Text file": "Текстовый документ", "Empty file": "Пустой файл",
    "New folder": "Новая папка", "New file": "Новый файл", "New text file": "Новый текстовый документ.txt",
    "Open": "Открыть", "Open with": "Открыть с помощью", "Open with…": "Открыть с помощью…",
    "Other application…": "Другое приложение…",
    "Open in new tab": "Открыть в новой вкладке", "Open in new window": "Открыть в новом окне",
    "Pin to Quick access": "Закрепить в быстром доступе", "Unpin from Quick access": "Открепить от быстрого доступа",
    "Copy path": "Копировать путь", "Open terminal here": "Открыть терминал здесь",
    "Compress to ZIP": "Сжать в ZIP", "Compress to tar.gz": "Сжать в tar.gz",
    "Extract here": "Извлечь сюда", "Extract to folder": "Извлечь в папку",
    "Properties": "Свойства", "Select all": "Выделить всё", "Select none": "Снять выделение",
    "Invert selection": "Обратить выделение", "Show hidden files": "Показывать скрытые файлы",
    "Details pane": "Область сведений", "Options": "Параметры", "About Files": "О программе",
    "Name": "Имя", "Size": "Размер", "Type": "Тип", "Date modified": "Дата изменения",
    "Ascending": "По возрастанию", "Descending": "По убыванию",
    "Details": "Таблица", "Icons": "Значки", "List": "Список",
    "Extra large icons": "Огромные значки", "Large icons": "Крупные значки", "Medium icons": "Обычные значки",
    "Small icons": "Мелкие значки",
    "Restore": "Восстановить", "Restore all": "Восстановить всё", "Empty Trash": "Очистить корзину",
    "Delete permanently": "Удалить навсегда", "Move to Trash": "Переместить в корзину",
    "Restore selected items": "Восстановить выбранное",
    "New tab": "Новая вкладка", "Close tab": "Закрыть вкладку", "Close other tabs": "Закрыть другие вкладки",
    "Duplicate tab": "Дублировать вкладку", "New window": "Новое окно",
    "Minimize": "Свернуть", "Maximize": "Развернуть", "Restore down": "Восстановить", "Close": "Закрыть",
    "{n} items": "{n} {w}", "{n} selected": "Выбрано: {n}",
    "Cancel": "Отмена", "OK": "ОК", "Yes": "Да", "No": "Нет", "Skip": "Пропустить", "Replace": "Заменить",
    "Keep both": "Оставить оба", "Apply to all": "Применить ко всем",
    "Copying": "Копирование", "Moving": "Перемещение", "Deleting": "Удаление", "Compressing": "Сжатие",
    "Extracting": "Извлечение", "Moving to Trash": "Перемещение в корзину", "Restoring": "Восстановление",
    "Emptying Trash": "Очистка корзины", "Working…": "Выполняется…",
    "File already exists": "Файл уже существует",
    "A file named “{name}” already exists in this location.": "Файл «{name}» уже есть в этой папке.",
    "A folder named “{name}” already exists in this location.": "Папка «{name}» уже есть в этой папке.",
    "Replace the existing one, skip it, or keep both?": "Заменить существующий, пропустить или оставить оба?",
    "Merge": "Объединить",
    "Delete permanently?": "Удалить навсегда?",
    "“{name}” will be deleted permanently. This cannot be undone.": "«{name}» будет удалён навсегда. Это действие нельзя отменить.",
    "{n} items will be deleted permanently. This cannot be undone.": "Элементов будет удалено навсегда: {n}. Это действие нельзя отменить.",
    "Empty the Trash?": "Очистить корзину?",
    "All items in the Trash will be deleted permanently.": "Все элементы в корзине будут удалены навсегда.",
    "Could not open “{name}”": "Не удалось открыть «{name}»",
    "Location not found": "Путь не найден", "“{path}” does not exist.": "«{path}» не существует.",
    "Permission denied": "Отказано в доступе", "You do not have access to “{path}”.": "Нет доступа к «{path}».",
    "Error": "Ошибка", "Some items could not be processed:": "Не все элементы удалось обработать:",
    "Could not rename the item.": "Не удалось переименовать.",
    "Could not create “{name}”: {err}": "Не удалось создать «{name}»: {err}",
    "This folder is empty": "Эта папка пуста", "The Trash is empty": "Корзина пуста",
    "No results": "Ничего не найдено", "Searching…": "Поиск…", "Results for “{q}”": "Результаты для «{q}»",
    "Location": "Расположение", "Folder (location)": "Папка",
    "General": "Общие", "Permissions": "Права", "Owner": "Владелец", "Group": "Группа", "Others": "Остальные",
    "Read": "Чтение", "Write": "Запись", "Execute": "Выполнение",
    "Created": "Создан", "Modified": "Изменён", "Accessed": "Открыт", "Contents": "Содержимое",
    "Opens with": "Открывается в", "Link target": "Цель ссылки", "Calculating…": "Вычисление…",
    "{files} files, {folders} folders": "Файлов: {files}, папок: {folders}",
    "Mount": "Подключить", "Unmount": "Отключить", "Eject": "Извлечь", "Could not mount “{name}”": "Не удалось подключить «{name}»",
    "Free: {free} of {total}": "Свободно {free} из {total}",
    "Appearance": "Оформление", "Theme": "Тема", "System": "Системная", "Light": "Светлая", "Dark": "Тёмная",
    "Show image thumbnails": "Показывать миниатюры изображений",
    "System title bar (restart required)": "Системный заголовок окна (нужен перезапуск)",
    "Confirm before deleting permanently": "Спрашивать перед удалением навсегда",
    "Choose an application": "Выбор приложения", "Always use this application": "Всегда использовать это приложение",
    "Filter applications": "Фильтр приложений",
    "Files — a file manager for ORIZON": "Файлы — файловый менеджер для ORIZON",
    "Drop here to copy or move": "Перетащите сюда",
    "Nothing to paste": "Нечего вставлять",
    "Show": "Показать", "Hide": "Скрыть", "Show thumbnails": "Показывать миниатюры",
    "Select a file to see its details": "Выберите файл, чтобы увидеть сведения",
    "{n} items selected": "Выбрано элементов: {n}",
    "Path": "Путь", "Deleted from": "Удалено из", "Date deleted": "Дата удаления",
    "Group by": "Группировка", "None": "Нет",
    "Done": "Готово", "Speed": "Скорость", "Remaining": "Осталось",
    "Open Trash": "Открыть корзину", "Address": "Адрес", "Edit path": "Изменить путь",
    "Show more": "Показать ещё", "Zoom in": "Увеличить", "Zoom out": "Уменьшить",
    "unknown": "неизвестно", "Unknown": "Неизвестно", "Symbolic link": "Символическая ссылка",
    "{n} byte": "{n} байт", "Program": "Программа",
    "Compress to": "Сжать в", "Could not move to Trash from this location": "Отсюда нельзя переместить в корзину",
    "Existing": "Существующий", "Incoming": "Новый", "Restart Files to apply the changes.": "Перезапустите «Файлы», чтобы применить изменения.",
    "Settings": "Настройки", "About": "О программе", "Window": "Окно", "Restart": "Перезапустить",
    "Could not restart Files": "Не удалось перезапустить «Файлы»",
    "Application logo": "Логотип приложения", "Own image": "Своё изображение", "Choose image…": "Выбрать изображение…",
    "Choose a logo": "Выбор логотипа", "Images": "Изображения",
    "Shown in the title bar, the task bar and the application menu.": "Показывается в заголовке окна, на панели задач и в меню приложений.",
    "Default view": "Вид по умолчанию", "Actions": "Действия", "Full screen": "На весь экран", "Exit full screen": "В окне",
    "Restore default Quick access": "Вернуть быстрый доступ по умолчанию", "Pinned to Quick access": "Закреплено в быстром доступе",
    "Could not eject “{name}”": "Не удалось извлечь «{name}»",
    "Used": "Занято", "Free": "Свободно", "Capacity": "Ёмкость", "Not mounted": "Не подключён",
    "Mount point": "Точка подключения", "File system": "Файловая система", "Label": "Метка", "UUID": "UUID",
    "Read only": "Только чтение", "Mount options": "Параметры подключения", "Block size": "Размер блока",
    "Hardware": "Устройство", "Device": "Устройство", "Parent disk": "Физический диск", "Model": "Модель", "Vendor": "Производитель",
    "Serial number": "Серийный номер", "Interface": "Интерфейс", "Drive type": "Тип накопителя", "Removable": "Съёмный",
    "Device size": "Размер устройства", "Partition table": "Таблица разделов", "Partition name": "Имя раздела",
    "Partition type": "Тип раздела", "PARTUUID": "PARTUUID",
    "Hard disk (HDD)": "Жёсткий диск (HDD)", "Solid state (SSD / flash)": "Твердотельный (SSD / флеш)",
    "Partition": "Раздел", "Disk": "Диск", "Loop device": "Loop-устройство", "Encrypted volume": "Зашифрованный том",
    "LVM volume": "Том LVM", "Optical drive": "Оптический привод", "RAID": "RAID",
    "Close": "Закрыть", "Files": "Файлы",
    "Copy": "Копировать", "Appearance": "Оформление",
    "Split view": "Разделённый вид", "Open in split view": "Открыть рядом (разделить)", "Close split view": "Закрыть разделение",
    "This PC": "Этот компьютер", "Folders": "Папки", "Main screen": "Главный экран", "Home folder": "Домашняя папка",
    "Move up": "Выше", "Move down": "Ниже",
    "Version": "Версия", "Website": "Сайт",
    "Undo": "Отменить", "Redo": "Повторить", "New item": "Новый элемент",
    "Undone: {name}": "Отменено: {name}", "Redone: {name}": "Повторено: {name}",
    "Nothing to undo": "Нечего отменять", "Nothing to redo": "Нечего повторять",
    "It is not in the Trash any more": "Его уже нет в корзине",
}

def _(s):
    if LANG == "ru":
        return RU.get(s, s)
    return s

def plural_items(n):
    """'1 item', '5 items' / '1 элемент', '2 элемента', '5 элементов'."""
    if LANG == "ru":
        a = abs(n) % 100
        b = a % 10
        if 10 < a < 20:
            w = "элементов"
        elif b == 1:
            w = "элемент"
        elif 2 <= b <= 4:
            w = "элемента"
        else:
            w = "элементов"
        return "%d %s" % (n, w)
    return "%d item%s" % (n, "" if n == 1 else "s")
