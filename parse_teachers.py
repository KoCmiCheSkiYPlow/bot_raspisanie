import re

with open("Страница с расписанием.txt", "r") as f:
    text = f.read()

pattern = r'href="/rasp\?staffId=(\d+)">\s*([^<]+?)\s*</a>'
matches = re.findall(pattern, text)
teachers = set(matches)
for staff_id, name in teachers:
    print(f'"{name.strip()}": "{staff_id}",')

