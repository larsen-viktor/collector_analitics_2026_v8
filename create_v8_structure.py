from pathlib import Path

# Папка, структуру которой описываем
ROOT = Path(
    r"C:\Users\boytsov\PycharmProjects\pythonProject\analytics\analitics_2026_v8"
)

# TXT появится рядом с этим скриптом
OUTPUT = Path(__file__).resolve().parent / "PROJECT_STRUCTURE.txt"

EXCLUDE = {
    ".git", ".idea", ".venv", ".venv1",
    "__pycache__", "venv", "node_modules"
}

def scan(folder, prefix=""):
    result = []

    items = sorted(
        [p for p in folder.iterdir()
         if p.name not in EXCLUDE
         and p.name != OUTPUT.name],
        key=lambda p: (p.is_file(), p.name.lower())
    )

    for i, item in enumerate(items):
        last = i == len(items) - 1
        result.append(prefix + ("└── " if last else "├── ") + item.name)

        if item.is_dir():
            result.extend(
                scan(item, prefix + ("    " if last else "│   "))
            )

    return result


if not ROOT.is_dir():
    print("ОШИБКА! Папка проекта не найдена:")
    print(ROOT)
else:
    lines = [
        f"PROJECT: {ROOT.name}",
        f"PATH: {ROOT}",
        "",
        ROOT.name + "/"
    ]

    lines.extend(scan(ROOT))
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")

    print("ГОТОВО!")
    print("Файл создан здесь:")
    print(OUTPUT)
