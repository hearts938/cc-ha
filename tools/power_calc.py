"""Инженерный расчёт: полезная и потребляемая мощность ИТ-инфраструктуры
контакт-центра с учётом КПД блоков питания, ИБП и распределительной сети.
Запуск: python3 -m tools.power_calc
"""

# (узел, количество, полезная мощность одного узла, Вт)
EQUIPMENT = [
    ("lb (Kamailio, nginx)", 2, 120),
    ("pbx (Asterisk)", 2, 180),
    ("api (CTI-API)", 2, 110),
    ("db (PostgreSQL)", 2, 220),
    ("rec (записи)", 1, 160),
    ("mon (мониторинг)", 1, 120),
    ("ci (сборка)", 1, 130),
    ("backup (копии)", 1, 150),
    ("коммутатор L3", 2, 80),
]
ETA_PSU = 0.92   # блоки питания 80 PLUS Platinum при нагрузке 20-50 %
ETA_UPS = 0.95   # ИБП с двойным преобразованием
ETA_NET = 0.98   # распределительная сеть, PDU, кабели
COP = 3.0        # холодильный коэффициент кондиционера
HOURS_DAY, DAYS_YEAR = 24, 365
CALLS_DAY = 4000
TARIFF = 9.0     # руб./кВт·ч
K_RES, COS_PHI = 1.25, 0.9


def calc(eta_psu=ETA_PSU, eta_ups=ETA_UPS, eta_net=ETA_NET):
    p_use = sum(n * p for _, n, p in EQUIPMENT)
    p_psu = p_use / eta_psu
    p_ups = p_psu / eta_ups
    p_in = p_ups / eta_net
    eta = eta_psu * eta_ups * eta_net
    p_cool = p_in / COP
    p_total = p_in + p_cool
    e_day = p_total * HOURS_DAY / 1000
    return {
        "P_пол, Вт": p_use, "P_БП (вход БП), Вт": p_psu,
        "P_ИБП (вход ИБП), Вт": p_ups, "P_потр, Вт": p_in,
        "КПД цепи": eta, "Потери, Вт": p_in - p_use,
        "P_охл, Вт": p_cool, "P_сум, Вт": p_total,
        "PUE": p_total / p_psu,
        "E_сут, кВт·ч": e_day, "E_год, кВт·ч": e_day * DAYS_YEAR,
        "Затраты, тыс. руб./год": e_day * DAYS_YEAR * TARIFF / 1000,
        "E на вызов, Вт·ч": e_day * 1000 / CALLS_DAY,
        "S_ИБП, В·А": K_RES * p_psu / COS_PHI,
    }


if __name__ == "__main__":
    for name, n, p in EQUIPMENT:
        print(f"{name:<22} {n} x {p} Вт = {n * p} Вт")
    base = calc()
    bronze = calc(eta_psu=0.85)
    print(f"{'Показатель':<28}{'Platinum':>12}{'Bronze':>12}")
    for k in base:
        print(f"{k:<28}{base[k]:>12.3f}{bronze[k]:>12.3f}")
