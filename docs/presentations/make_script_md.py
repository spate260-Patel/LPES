"""Write LPES_Final_Demo_Script.md from final_demo_script.json (the same source as the deck's speaker notes)."""
import json, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
S = json.load(open("final_demo_script.json"))
tot = sum(len(l["say"].split()) for g in S for l in g["lines"])
o = ["# LPES final demo: script and screen directions\n",
     f"Planned length **about 4:57** (hard limit 5:00). {tot} spoken words, about {tot*60//156//60}:{tot*60//156%60:02d} at a normal pace; "
     "the rest is time to switch screens. Read it aloud once with a timer; if you run long, cut words rather than speak faster.\n",
     "Order: **Shreel** (intro) → **Jay** (data) → **Daksh** (what we built, 3 live demos, v2, readmission) → **Shreel** (new hospitals) → **Naimish** (completed / in progress).\n",
     open("script_prep.md").read(), "## Script, line by line\n"]
for g in S:
    o.append(f"### {g['start']}–{g['end']} · {g['speaker']} · slide {g['slide']}\n")
    o.append("| # | Show on screen | Say |\n|---|---|---|")
    o += [f"| {i} | {l['show']} | {l['say']} |" for i, l in enumerate(g["lines"], 1)]
    o.append("")
o.append(open("script_after.md").read())
open("LPES_Final_Demo_Script.md", "w").write("\n".join(o))
for g in S: print(f"{g['speaker']:8s} {g['start']}-{g['end']} slide {g['slide']:2d}: {sum(len(l['say'].split()) for l in g['lines'])} words")
print("total", tot)
