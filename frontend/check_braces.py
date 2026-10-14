with open('src/app/admin/page.tsx', 'r') as f:
    content = f.read()

balance = 0
for i, ch in enumerate(content):
    if ch == '{':
        balance += 1
    elif ch == '}':
        balance -= 1
        if balance < 0:
            print(f'Negative at {i}')

print(f'Final balance: {balance}')
print(f'Total {{: {content.count("{")}')
print(f'Total }}: {content.count("}")}')
