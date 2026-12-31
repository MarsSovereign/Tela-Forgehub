import json,os,sys,opencc
rows=[l.rstrip("\n").split("|") for l in open(sys.argv[1],encoding="utf-8") if l.strip()]
bad=[r for r in rows if len(r)!=3]; assert not bad,bad
keys=[r[0] for r in rows]; assert len(set(keys))==len(keys),[k for k in keys if keys.count(k)>1]
cc=opencc.OpenCC("s2twp")
def block(f): return "\n".join(f"  {json.dumps(r[0])}: {json.dumps(f(r),ensure_ascii=False)}," for r in rows)
with open(sys.argv[2]+".tmp","w",encoding="utf-8",newline="\n") as f: f.write(f"// Texts of the create workspace.\nexport const createZhCN = {{\n{block(lambda r:r[1])}\n}};\n\nexport const createZhTW: Record<keyof typeof createZhCN, string> = {{\n{block(lambda r:cc.convert(r[1]))}\n}};\n\nexport const createEn: Record<keyof typeof createZhCN, string> = {{\n{block(lambda r:r[2])}\n}};\n")
os.replace(sys.argv[2]+".tmp",sys.argv[2]); print(len(rows))
