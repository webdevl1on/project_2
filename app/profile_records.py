"""Stable subject codes and presentation metadata for additional profile records."""
from app.geography import GEO_FIELDS
EDUCATION_LEVELS = {
    'general_secondary': 'Загальна середня освіта',
    'vocational': 'Професійна освіта',
    'professional_prehigher': 'Фахова передвища освіта',
    'higher_short': 'Вища освіта — короткий цикл',
    'higher_bachelor': 'Вища освіта — бакалавр',
    'higher_master': 'Вища освіта — магістр',
    'higher_specialist': 'Вища освіта — спеціаліст',
}

KINSHIP = dict(zip(
    ('wife','husband','mother','father','son','daughter','brother','sister','grandfather','grandmother','other','friend','close'),
    ('Дружина','Чоловік','Мати','Батько','Син','Донька','Брат','Сестра','Дідусь','Бабуся','Інший родич','Друг / подруга','Інша близька особа'),
))

# (key, label, control type, choices or maximum length, required)
FIELDS = {
    'education': [
        ('level_code', 'Рівень освіти', 'select', EDUCATION_LEVELS, True),
        ('started_on', 'Дата початку', 'date', None, False),
        ('ended_on', 'Дата закінчення', 'date', None, False),
        ('institution', 'Навчальний заклад', 'text', 500, False),
        ('faculty', 'Факультет', 'text', 500, False),
        ('specialty', 'Спеціальність', 'text', 500, False),
    ],
    'family': [
        ('kinship', 'Ким є для військовослужбовця', 'select', KINSHIP, True),
        ('full_name', 'ПІБ', 'text', 500, True),
        ('birth_on', 'Дата народження', 'date', None, False),
        ('death_on', 'Дата смерті', 'date', None, False),
        ('phone', 'Телефон', 'text', 100, False),
        ('address_text', 'Адреса згідно з документом / довільний текст', 'textarea', 2000, False),
        *[(key, label, 'geo', 250, False) for key, label in GEO_FIELDS.items()],
        ('settlement_type', 'Тип населеного пункту', 'text', 60, False),
        ('street', 'Назва вулиці', 'geo', 250, False),
        ('street_type', 'Тип вулиці', 'text', 250, False),
        *[(key, label, 'text', 250, False) for key, label in [('house','Будинок'),('corps','Корпус'),('building','Будівля'),('apartment','Квартира'),('room','Кімната')]],
    ],
    'directives': [
        ('number', 'Номер', 'text', 300, False),
        ('issued_on', 'Дата', 'date', None, False),
    ],
}
ANSWERS = {'yes': 'Є', 'no': 'Немає', 'unknown': 'Невідомо'}
LANGUAGE_LEVELS = {'native': 'Рідна', 'fluent': 'Вільно', 'intermediate': 'Середній рівень', 'beginner': 'Початковий рівень'}
MARK_KINDS = {'tattoo': 'Татуювання', 'scar': 'Шрам / рубець', 'birthmark': 'Родимка', 'other': 'Інше'}
HANDS = {'right': 'Права', 'left': 'Ліва'}


def _size(key, label):
    return (key, label, 'text', 30, False)


def _measure(key, label, low, high):
    return (key, label, 'number', {'min': low, 'max': high, 'step': 0.1}, False)


FIELDS.update({
    'assets': [
        ('kind', 'Вид (зброя, оптика, зв’язок тощо)', 'text', 200, True),
        ('number', 'Номер', 'text', 100, True),
        ('issued_on', 'Дата видачі', 'date', None, False),
        ('returned_on', 'Дата повернення', 'date', None, False),
        ('note', 'Примітка', 'text', 1000, False),
    ],
    'vehicles': [
        ('brand', 'Марка', 'text', 200, True),
        ('plate_number', 'Державний номер', 'text', 50, False),
        ('note', 'Примітка', 'text', 1000, False),
    ],
    'imei': [('imei', 'ІМЕІ (15 цифр)', 'text', 15, True), ('note', 'Примітка', 'text', 1000, False)],
    'languages': [('language', 'Мова', 'text', 100, True), ('level', 'Рівень', 'select', LANGUAGE_LEVELS, False)],
    'additional': [
        ('army_id', 'ID Армія+', 'text', 100, False),
        ('personal_weapon', 'Особиста зброя', 'select', ANSWERS, True),
        ('personal_weapon_note', 'Примітка про особисту зброю', 'text', 1000, False),
    ],
    'abroad': [
        ('relatives_abroad', 'Родичі за кордоном', 'select', ANSWERS, True),
        ('note', 'Примітка', 'text', 1000, False),
    ],
    'religion': [('religion', 'Релігія', 'text', 200, False)],
    'appearance': [
        ('measured_on', 'Дата вимірювання', 'date', None, False),
        _measure('height_cm', 'Зріст, см', 100, 250), _measure('weight_kg', 'Вага, кг', 30, 300),
        ('build', 'Статура', 'text', 100, False),
        _size('size_top', 'Розмір одягу (верх)'), _size('size_bottom', 'Розмір одягу (низ)'),
        _measure('chest_cm', 'Обхват грудей, см', 50, 200), _measure('waist_cm', 'Обхват талії, см', 40, 200),
        _measure('hips_cm', 'Обхват стегон, см', 50, 200),
        _size('collar_size', 'Розмір шиї (комір)'), _measure('head_cm', 'Розмір голови, см', 40, 75),
        _size('shoe_size', 'Розмір взуття'), _measure('foot_length_cm', 'Довжина стопи, см', 15, 40),
        _size('foot_width', 'Повнота стопи'), _size('glove_size', 'Розмір рукавиць'),
        ('dominant_hand', 'Ведуча рука', 'select', HANDS, False),
        ('eye_color', 'Колір очей', 'text', 100, False), ('hair_color', 'Колір волосся', 'text', 100, False),
        ('piercing', 'Пірсинг', 'text', 500, False),
        ('general_description', 'Загальний опис', 'textarea', 4000, False),
    ],
    'marks': [
        ('kind', 'Вид', 'select', MARK_KINDS, True),
        ('body_place', 'Місце на тілі', 'text', 300, True),
        ('description', 'Опис', 'textarea', 2000, False),
    ],
})
LABELS = {
    'education': 'Освіта', 'family': "Сім'я та близькі", 'directives': 'Особисті розпорядження',
    'assets': 'Зброя та засоби', 'vehicles': 'Автомобілі', 'imei': 'ІМЕІ телефонів', 'languages': 'Іноземні мови',
    'additional': 'Додаткові відомості', 'abroad': 'Родичі за кордоном', 'religion': 'Релігія',
    'appearance': 'Фізичні дані та прикмети', 'marks': 'Татуювання, шрами та інші прикмети',
}
# One card per person instead of a list; list records added later can be hidden, never deleted.
SINGLE = frozenset(('additional', 'abroad', 'religion', 'appearance'))
REMOVABLE = frozenset(('assets', 'vehicles', 'imei', 'languages', 'marks'))
_CATEGORIES = {'family': 'family', 'abroad': 'family', 'assets': 'service', 'religion': 'religion'}
# (tab key, tab label, panels in this tab)
TABS = (
    ('education', 'Освіта', ('education',)),
    ('family', 'Сім’я та близькі', ('family', 'abroad')),
    ('directives', 'Особисті розпорядження', ('directives',)),
    ('assets', 'Зброя та засоби', ('assets',)),
    ('appearance', 'Зовнішність', ('appearance', 'marks')),
    ('additional', 'Додаткові відомості', ('additional', 'vehicles', 'imei', 'languages', 'religion')),
)


def category(kind):
    """Access category that owns the kind; unknown kinds are rejected by the service."""
    return _CATEGORIES.get(kind, 'personal')
