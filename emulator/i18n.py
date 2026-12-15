"""Interface texts in English, Russian, Greek and Arabic.

    t("key", name=value)  -> text in the current language
    set_language("el")    -> switch (the window rebuilds itself afterwards)

Every key has all four languages; tools/check_i18n.py checks that the tables
match. Right-to-left layout is used when is_rtl() is true.
"""
from __future__ import annotations

import locale

LANGS = {"en": "English", "ru": "Русский", "el": "Ελληνικά", "ar": "العربية"}
ORDER = ("en", "ru", "el", "ar")

# key: (English, Russian, Greek, Arabic)
TEXTS: dict[str, tuple[str, str, str, str]] = {
    # toolbar
    "tool": ("Tool:", "Инструмент:", "Εργαλείο:", "الأداة:"),
    "tool_robot": ("Robot", "Робот", "Ρομπότ", "الروبوت"),
    "tool_line": ("Line", "Линия", "Γραμμή", "خط"),
    "tool_rect": ("Obstacle ▭", "Препятствие ▭", "Εμπόδιο ▭", "عائق ▭"),
    "tool_circle": ("Obstacle ◯", "Препятствие ◯", "Εμπόδιο ◯", "عائق ◯"),
    "tool_erase": ("Erase", "Удалить", "Διαγραφή", "حذف"),
    "language": ("Language:", "Язык:", "Γλώσσα:", "اللغة:"),
    "world": ("World:", "Мир:", "Κόσμος:", "العالم:"),
    "open_world": ("Open world…", "Открыть мир…", "Άνοιγμα κόσμου…", "فتح عالم…"),
    "save_world": ("Save world…", "Сохранить мир…", "Αποθήκευση κόσμου…", "حفظ العالم…"),
    "clear": ("Clear", "Очистить", "Καθαρισμός", "مسح"),
    "start_here": ("Start = here", "Старт = здесь", "Αφετηρία = εδώ", "البداية = هنا"),
    "trail": ("Trail", "След", "Ίχνος", "الأثر"),
    "clear_trail": ("Clear trail", "Стереть след", "Σβήσιμο ίχνους", "مسح الأثر"),
    # sketch panel
    "sketch": ("Sketch", "Скетч", "Πρόγραμμα", "البرنامج"),
    "sketch_folder": ("Sketch folder…", "Папка скетча…", "Φάκελος προγράμματος…", "مجلد البرنامج…"),
    "build_run": ("▶ Build and run", "▶ Собрать и запустить", "▶ Μεταγλώττιση και εκτέλεση", "▶ ترجمة وتشغيل"),
    "reset": ("↻ Reset", "↻ Reset", "↻ Επανεκκίνηση", "↻ إعادة التشغيل"),
    "stop": ("■ Stop", "■ Стоп", "■ Διακοπή", "■ إيقاف"),
    "pause": ("⏸ Pause", "⏸ Пауза", "⏸ Παύση", "⏸ إيقاف مؤقت"),
    "resume": ("▶ Resume", "▶ Продолжить", "▶ Συνέχεια", "▶ متابعة"),
    "robot_to_start": ("Robot to start", "Робот на старт", "Ρομπότ στην αφετηρία", "الروبوت إلى البداية"),
    "watch": ("Rebuild when the .ino is saved", "Пересобирать при сохранении .ino",
              "Νέα μεταγλώττιση με την αποθήκευση του .ino", "إعادة الترجمة عند حفظ ملف ‎.ino"),
    "reset_pose": ("Put the robot at the start on launch", "Ставить робота на старт при запуске",
                   "Τοποθέτηση στην αφετηρία κατά την εκκίνηση", "وضع الروبوت عند البداية مع التشغيل"),
    "no_folder": ("(no folder chosen)", "(папка не выбрана)", "(δεν έχει επιλεγεί φάκελος)", "(لم يُختر مجلد)"),
    # status line
    "st_idle": ("Sketch is not running", "Скетч не запущен", "Το πρόγραμμα δεν εκτελείται", "البرنامج لا يعمل"),
    "st_building": ("Building…", "Сборка…", "Μεταγλώττιση…", "جارٍ الترجمة…"),
    "st_build_failed": ("Build failed — see the Log tab", "Ошибка сборки — см. вкладку «Журнал»",
                        "Η μεταγλώττιση απέτυχε — δείτε την καρτέλα «Αρχείο»", "فشلت الترجمة — انظر تبويب «السجل»"),
    "st_exited": ("Sketch exited (code {code})", "Скетч завершился (код {code})",
                  "Το πρόγραμμα τερματίστηκε (κωδικός {code})", "انتهى البرنامج (الرمز {code})"),
    "st_stopped": ("Sketch stopped", "Скетч остановлен", "Το πρόγραμμα σταμάτησε", "تم إيقاف البرنامج"),
    "st_running": ("Running: {state}", "Работает: {state}", "Εκτελείται: {state}", "يعمل: {state}"),
    "st_paused": ("PAUSED: {state}", "ПАУЗА: {state}", "ΠΑΥΣΗ: {state}", "متوقف مؤقتًا: {state}"),
    "state_starting": ("starting", "запуск", "εκκίνηση", "بدء التشغيل"),
    "loops": ("loop/s≈{rate}", "loop/с≈{rate}", "loop/δ≈{rate}", "loop/s≈{rate}"),
    # robot panel
    "robot": ("Robot", "Робот", "Ρομπότ", "الروبوت"),
    "ri_pose": ("Position, cm", "Положение, см", "Θέση, εκ.", "الموضع، سم"),
    "ri_heading": ("Heading", "Курс", "Κατεύθυνση", "الاتجاه"),
    "ri_wheels": ("Wheels, cm/s", "Колёса, см/с", "Τροχοί, εκ./δ", "العجلات، سم/ث"),
    "ri_us": ("Ultrasound, cm", "Ультразвук, см", "Υπέρηχος, εκ.", "الموجات فوق الصوتية، سم"),
    "ri_bump": ("COLLISION!", "УДАР!", "ΣΥΓΚΡΟΥΣΗ!", "اصطدام!"),
    "no_echo": ("no echo", "нет эха", "χωρίς ηχώ", "لا صدى"),
    "digital": ("digital", "цифр", "ψηφ.", "رقمي"),
    "analog": ("analog", "аналог", "αναλ.", "تماثلي"),
    # controller
    "controller": ("Controller (TCP client, like the Java program)", "Пульт (TCP-клиент, как Java-программа)",
                   "Χειριστήριο (πελάτης TCP, όπως το πρόγραμμα Java)", "وحدة التحكم (عميل TCP مثل برنامج Java)"),
    "connect": ("Connect", "Подключить", "Σύνδεση", "اتصال"),
    "disconnect": ("Disconnect", "Отключить", "Αποσύνδεση", "قطع الاتصال"),
    "connected": ("connected", "подключён", "συνδεδεμένο", "متصل"),
    "disconnected": ("disconnected", "отключён", "αποσυνδεδεμένο", "غير متصل"),
    "speed": ("Speed", "Скорость", "Ταχύτητα", "السرعة"),
    "btn_auto": ("Auto M1", "Авто M1", "Αυτόματα M1", "آلي M1"),
    "btn_manual": ("Manual M0", "Ручн. M0", "Χειροκίν. M0", "يدوي M0"),
    "btn_line": ("Line G", "Линия G", "Γραμμή G", "خط G"),
    "btn_calib": ("Calibr. C", "Калибр. C", "Βαθμον. C", "معايرة C"),
    "send": ("Send", "Отправить", "Αποστολή", "إرسال"),
    "keys": ("Keys (click the field first): W/S — forward/back, A/D — sideways, Q/E — turn, space — stop",
             "Клавиши (кликните по полю): W/S — вперёд/назад, A/D — вбок, Q/E — поворот, пробел — стоп",
             "Πλήκτρα (κάντε πρώτα κλικ στο πεδίο): W/S — εμπρός/πίσω, A/D — πλάγια, Q/E — στροφή, κενό — στοπ",
             "المفاتيح (انقر على الساحة أولًا): W/S — أمام/خلف، A/D — جانبًا، Q/E — دوران، المسافة — توقف"),
    "telemetry": ("Telemetry: {v}", "Телеметрия: {v}", "Τηλεμετρία: {v}", "القياس عن بُعد: {v}"),
    # tabs
    "tab_serial": ("Serial", "Serial", "Serial", "Serial"),
    "tab_plot": ("Plot", "График", "Γράφημα", "الرسم البياني"),
    "tab_pins": ("Pins", "Пины", "Ακροδέκτες", "الأطراف"),
    "tab_log": ("Log", "Журнал", "Αρχείο", "السجل"),
    "eol_none": ("none", "нет", "κανένα", "بدون"),
    "pin": ("Pin", "Пин", "Ακροδέκτης", "الطرف"),
    "pin_mode": ("Mode", "Режим", "Λειτουργία", "الوضع"),
    "pin_value": ("Value", "Значение", "Τιμή", "القيمة"),
    "adc": ("ADC", "АЦП", "ADC", "ADC"),
    "us_unit": ("µs", "мкс", "μs", "ميكروثانية"),
    "echo": ("echo", "эхо", "ηχώ", "صدى"),
    "not_connected": ("not connected", "не подключён", "μη συνδεδεμένος", "غير موصول"),
    "skipped": ("… {n} lines skipped (output too fast) …", "… пропущено {n} строк (слишком быстрый вывод) …",
                "… παραλείφθηκαν {n} γραμμές (πολύ γρήγορη έξοδος) …", "… عدد الأسطر المتخطاة: {n} (إخراج سريع جدًا) …"),
    "sketch_start": ("sketch started", "запуск скетча", "εκκίνηση προγράμματος", "بدء البرنامج"),
    # field and hints
    "field": ("{w} × {h} cm, 10 cm grid", "{w} × {h} см, сетка 10 см", "{w} × {h} εκ., πλέγμα 10 εκ.",
              "{w} × {h} سم، شبكة 10 سم"),
    "cm": ("cm", "см", "εκ.", "سم"),
    "hint_robot": ("Drag the robot with the mouse; right button or wheel turns it.",
                   "Тяните робота мышью; правая кнопка или колесо — поворот.",
                   "Σύρετε το ρομπότ με το ποντίκι· δεξί κουμπί ή ροδέλα — στροφή.",
                   "اسحب الروبوت بالفأرة؛ الزر الأيمن أو العجلة للتدوير."),
    "hint_line": ("Click to add points; double click or right button finishes "
                  "(near the first point closes the line). Esc cancels.",
                  "Клики добавляют точки линии; двойной клик или правая кнопка — закончить "
                  "(рядом с первой точкой — замкнуть). Esc — отмена.",
                  "Κλικ για προσθήκη σημείων· διπλό κλικ ή δεξί κουμπί — τέλος "
                  "(κοντά στο πρώτο σημείο η γραμμή κλείνει). Esc — ακύρωση.",
                  "انقر لإضافة نقاط؛ النقر المزدوج أو الزر الأيمن للإنهاء "
                  "(قرب النقطة الأولى يُغلق الخط). Esc للإلغاء."),
    "hint_rect": ("Drag to draw a rectangular obstacle.", "Тяните, чтобы нарисовать прямоугольное препятствие.",
                  "Σύρετε για να σχεδιάσετε ορθογώνιο εμπόδιο.", "اسحب لرسم عائق مستطيل."),
    "hint_circle": ("Drag from the centre to draw a round obstacle.",
                    "Тяните от центра, чтобы нарисовать круглое препятствие.",
                    "Σύρετε από το κέντρο για να σχεδιάσετε κυκλικό εμπόδιο.", "اسحب من المركز لرسم عائق دائري."),
    "hint_erase": ("Click an obstacle or a line to delete it.", "Клик по препятствию или линии удаляет его.",
                   "Κάντε κλικ σε εμπόδιο ή γραμμή για διαγραφή.", "انقر على عائق أو خط لحذفه."),
    # dialogs
    "dlg_folder": ("Sketch folder (.ino)", "Папка скетча (.ino)", "Φάκελος προγράμματος (.ino)",
                   "مجلد البرنامج (.ino)"),
    "dlg_open": ("Open world", "Открыть мир", "Άνοιγμα κόσμου", "فتح عالم"),
    "dlg_save": ("Save world", "Сохранить мир", "Αποθήκευση κόσμου", "حفظ العالم"),
    "dlg_world": ("World", "Мир", "Κόσμος", "العالم"),
    "dlg_launch": ("Launch", "Запуск", "Εκκίνηση", "التشغيل"),
    "dlg_controller": ("Controller", "Пульт", "Χειριστήριο", "وحدة التحكم"),
    "err_read": ("Could not read: {e}", "Не удалось прочитать: {e}", "Αδύνατη η ανάγνωση: {e}", "تعذرت القراءة: {e}"),
    "err_launch": ("Could not start the sketch:\n{e}", "Не удалось запустить скетч:\n{e}",
                   "Αδύνατη η εκκίνηση του προγράμματος:\n{e}", "تعذر تشغيل البرنامج:\n{e}"),
    "err_connect": ("Could not connect: {e}\n\nIs the sketch running and has it called server.begin()? "
                    "Only one client can be connected to a robot.",
                    "Не удалось подключиться: {e}\n\nСкетч запущен и уже вызвал server.begin()? "
                    "К одному роботу может быть подключён только один клиент.",
                    "Αδύνατη η σύνδεση: {e}\n\nΕκτελείται το πρόγραμμα και έχει καλέσει το server.begin(); "
                    "Μόνο ένας πελάτης μπορεί να συνδεθεί σε κάθε ρομπότ.",
                    "تعذر الاتصال: {e}\n\nهل البرنامج يعمل وقد استدعى server.begin()؟ "
                    "يمكن لعميل واحد فقط الاتصال بالروبوت."),
    "ask_clear": ("Delete all lines and obstacles?", "Удалить все линии и препятствия?",
                  "Διαγραφή όλων των γραμμών και εμποδίων;", "حذف كل الخطوط والعوائق؟"),
    # log
    "log_changed": ("Sketch files changed — rebuilding.", "Файлы скетча изменились — пересборка.",
                    "Τα αρχεία άλλαξαν — νέα μεταγλώττιση.", "تغيرت ملفات البرنامج — إعادة الترجمة."),
    "log_build": ("Building {path}", "Сборка {path}", "Μεταγλώττιση {path}", "ترجمة {path}"),
    "log_done": ("Done in {s} s", "Готово за {s} с", "Ολοκληρώθηκε σε {s} δ", "تم خلال {s} ث"),
    "b_no_folder": ("Sketch folder not found: {path}", "Папка скетча не найдена: {path}",
                    "Ο φάκελος δεν βρέθηκε: {path}", "لم يُعثر على مجلد البرنامج: {path}"),
    "b_no_ino": ("No .ino files in {path}", "Нет файлов .ino в {path}", "Δεν υπάρχουν αρχεία .ino στο {path}",
                 "لا توجد ملفات ‎.ino في {path}"),
    "b_no_gxx": ("C++ compiler not found. Set \"gxx\" in config.json.",
                 "Компилятор C++ не найден. Укажите \"gxx\" в config.json.",
                 "Δεν βρέθηκε μεταγλωττιστής C++. Ορίστε το \"gxx\" στο config.json.",
                 "لم يُعثر على مترجم C++. حدد \"gxx\" في config.json."),
    "b_pp_cli": ("Preprocessing with arduino-cli …", "Препроцессор arduino-cli …",
                 "Προεπεξεργασία με arduino-cli …", "معالجة أولية باستخدام arduino-cli …"),
    "b_pp_fallback": ("Falling back to the built-in preprocessor.", "Переход на встроенный препроцессор.",
                      "Χρήση του ενσωματωμένου προεπεξεργαστή.", "التحول إلى المعالج الأولي المدمج."),
    "b_pp_builtin": ("Preprocessing (built-in) …", "Препроцессор (встроенный) …",
                     "Προεπεξεργασία (ενσωματωμένη) …", "معالجة أولية (مدمجة) …"),
    "b_unpack": ("First start: unpacking the compiler (only once) …",
                 "Первый запуск: распаковка компилятора (только один раз) …",
                 "Πρώτη εκκίνηση: αποσυμπίεση του μεταγλωττιστή (μόνο μία φορά) …",
                 "التشغيل الأول: فك ضغط المترجم (مرة واحدة فقط) …"),
    "b_core": ("Compiling the emulator core …", "Компиляция ядра эмулятора …",
               "Μεταγλώττιση του πυρήνα …", "ترجمة نواة المحاكي …"),
    "b_lib": ("library: {path}", "библиотека: {path}", "βιβλιοθήκη: {path}", "مكتبة: {path}"),
    "b_file": ("compiling {name}", "компиляция {name}", "μεταγλώττιση {name}", "ترجمة {name}"),
    "b_sketch": ("Compiling the sketch …", "Компиляция скетча …", "Μεταγλώττιση του προγράμματος …",
                 "ترجمة البرنامج …"),
    "b_link": ("Linking …", "Компоновка …", "Σύνδεση …", "ربط …"),
    "b_ok": ("Build OK → {path}", "Сборка успешна → {path}", "Επιτυχής μεταγλώττιση → {path}",
             "نجحت الترجمة ← {path}"),
    "b_hint": ("Hint:", "Подсказка:", "Υπόδειξη:", "تلميح:"),
    "b_hint_header": ("A library header was not found. The emulator provides WiFi101, SPI, Wire and Servo; "
                      "other libraries must be installed in Documents/Arduino/libraries.",
                      "Не найден заголовок библиотеки. Эмулятор предоставляет WiFi101, SPI, Wire и Servo; "
                      "остальные библиотеки должны быть в Documents/Arduino/libraries.",
                      "Δεν βρέθηκε αρχείο κεφαλίδας. Ο προσομοιωτής παρέχει WiFi101, SPI, Wire και Servo· "
                      "οι άλλες βιβλιοθήκες πρέπει να βρίσκονται στο Documents/Arduino/libraries.",
                      "لم يُعثر على ملف ترويسة لمكتبة. يوفر المحاكي WiFi101 وSPI وWire وServo؛ "
                      "ويجب تثبيت المكتبات الأخرى في Documents/Arduino/libraries."),
    "b_hint_regs": ("The code uses SAMD21 registers directly; the emulator only emulates the Arduino API.",
                    "Код напрямую обращается к регистрам SAMD21; эмулятор поддерживает только Arduino API.",
                    "Ο κώδικας χρησιμοποιεί απευθείας καταχωρητές SAMD21· ο προσομοιωτής υποστηρίζει μόνο το Arduino API.",
                    "يستخدم الكود سجلات SAMD21 مباشرة؛ والمحاكي يدعم واجهة Arduino API فقط."),
    # plotter
    "points": ("Points:", "Точек:", "Σημεία:", "النقاط:"),
    "detach": ("Separate window", "В отдельном окне", "Ξεχωριστό παράθυρο", "نافذة منفصلة"),
    "plot_hint": ("Print numbers to Serial, for example:", "Выведите числа в Serial, например:",
                  "Στείλτε αριθμούς στο Serial, για παράδειγμα:", "اطبع أرقامًا عبر Serial، مثلًا:"),
    "rate": ("≈{rate} lines/s, ≈{span} s on screen", "≈{rate} строк/с, на экране ≈{span} с",
             "≈{rate} γραμμές/δ, στην οθόνη ≈{span} δ", "≈{rate} سطر/ث، على الشاشة ≈{span} ث"),
    "rate_hint": (" — print less often (e.g. every 50 ms) or raise Points",
                  " — печатайте реже (например, раз в 50 мс) или увеличьте «Точек»",
                  " — τυπώνετε πιο αραιά (π.χ. κάθε 50 ms) ή αυξήστε τα «Σημεία»",
                  " — اطبع بوتيرة أقل (مثلًا كل 50 ms) أو زد «النقاط»"),
}

_lang = "en"


def detect() -> str:
    """Language of the operating system, English if it is not one of ours."""
    name = (locale.getlocale()[0] or "").lower()
    for code, words in {"ru": ("ru", "russian"), "el": ("el", "greek"), "ar": ("ar", "arabic")}.items():
        if name.startswith(words):
            return code
    return "en"


def set_language(code: str | None) -> str:
    """Anything unknown (or "auto") means the language of the operating system."""
    global _lang
    _lang = code if code in LANGS else detect()
    return _lang


def language() -> str:
    return _lang


def is_rtl() -> bool:
    return _lang == "ar"


def embed(text: str) -> str:
    """Marks each line of an Arabic text as right-to-left. Tk lays text out
    left-to-right, so mixed Arabic/Latin text and punctuation need this."""
    if not is_rtl():
        return text
    return "\n".join(f"\u202b{line}\u202c" if line else line for line in text.split("\n"))


def t(key: str, **kw) -> str:
    text = TEXTS[key][ORDER.index(_lang)]
    return embed(text.format(**kw) if kw else text)
