# run_research.py
import subprocess
import sys
import time
from pathlib import Path

QUERIES = {
    "1_perm_pstu": ["Пермь", "--domain", "pstu.ru", "--limit", "10", "--show-text"],
    "2_itas": ["ИТАС", "--domain", "pstu.ru", "--limit", "10", "--show-text"],
    "3_msu_mipt": ["--domain", "msu.ru", "mipt.ru", "--limit", "30"],
    "4_pasternak_perm": ["Пастернак", "Пермь", "--domain", "pstu.ru", "psu.ru", "perm.ru",
                         "--limit", "10", "--show-text"],
}

OUTER_RETRIES = 3          # сколько раз пробовать весь запрос целиком
RETRY_DELAY_SECONDS = 300  # пауза между попытками (5 минут)


def main():
    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    script = Path(__file__).parent / "practice1.py"

    for name, args in QUERIES.items():
        print(f"\n== Запрос: {name}: {' '.join(args)}", flush=True)
        success = False
        for attempt in range(1, OUTER_RETRIES + 1):
            print(f"   Попытка {attempt}/{OUTER_RETRIES}...", flush=True)
            result = subprocess.run([sys.executable, str(script), *args],
                                    capture_output=True, text=True, encoding="utf-8")

            if result.returncode == 0:
                success = True
                header = f"$ python practice1.py {' '.join(args)}\n(код возврата {result.returncode})\n\n"
                (out_dir / f"{name}.txt").write_text(header + result.stdout + result.stderr,
                                                     encoding="utf-8")
                print(f"   Успех -> results/{name}.txt", flush=True)
                break
            else:
                print(f"   Неудача (код {result.returncode}).", flush=True)
                if attempt < OUTER_RETRIES:
                    print(f"   Ждём {RETRY_DELAY_SECONDS // 60} минут и пробуем снова...", flush=True)
                    time.sleep(RETRY_DELAY_SECONDS)

        if not success:
            print(f"   !!! Запрос {name} не удался после {OUTER_RETRIES} попыток.", flush=True)
            # Сохраняем хотя бы вывод последней неудачной попытки для отладки
            header = f"$ python practice1.py {' '.join(args)}\n(код возврата {result.returncode})\n\n"
            (out_dir / f"{name}_FAILED.txt").write_text(header + result.stdout + result.stderr,
                                                       encoding="utf-8")

    print(f"\nГотово: {out_dir}")


if __name__ == "__main__":
    main()