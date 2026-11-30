# Usage: python3 scripts/check_deps.py <addons paths, comma-separated> <modules, comma-separated>
# Prints any dependency not found in the given paths.
import ast,os,sys
paths=sys.argv[1].split(',')
want=sys.argv[2].split(',')
avail={}
for p in paths:
    for m in os.listdir(p):
        f=os.path.join(p,m,'__manifest__.py')
        if os.path.exists(f): avail[m]=ast.literal_eval(open(f).read())
missing=set();seen=set();stack=list(want)
while stack:
    m=stack.pop()
    if m in seen: continue
    seen.add(m)
    if m not in avail: missing.add(m); continue
    stack+=avail[m].get('depends',[])
print(' '.join(sorted(missing)))
